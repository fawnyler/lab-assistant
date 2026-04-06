import subprocess
import json
import re
from pathlib import Path


def analyze_code_quality(code_files: list[Path]) -> dict:
    issues = []
    metrics = {}

    file_args = [str(f) for f in code_files]

    # pylint
    try:
        result = subprocess.run(
            ["pylint", "--output-format=json2", "--disable=C0114,C0115,C0116"] + file_args,
            capture_output=True, text=True, timeout=30,
        )
        if result.stdout:
            try:
                data = json.loads(result.stdout)
                for msg in data.get("messages", []):
                    issues.append({
                        "rule": msg.get("message-id", ""),
                        "severity": msg.get("type", "convention"),
                        "file": msg.get("path", ""),
                        "line": msg.get("line", 0),
                        "message": msg.get("message", ""),
                    })
            except json.JSONDecodeError:
                pass
    except (subprocess.TimeoutExpired, FileNotFoundError):
        pass

    # flake8
    try:
        result = subprocess.run(
            ["flake8", "--max-line-length=120"] + file_args,
            capture_output=True, text=True, timeout=30,
        )
        pattern = re.compile(r"^(.+?):(\d+):(\d+): (\w+\d+) (.+)$")
        for line in result.stdout.strip().split("\n"):
            m = pattern.match(line)
            if m:
                issues.append({
                    "rule": m.group(4),
                    "severity": "convention",
                    "file": m.group(1),
                    "line": int(m.group(2)),
                    "message": m.group(5),
                })
    except (subprocess.TimeoutExpired, FileNotFoundError):
        pass

    # radon cc
    try:
        result = subprocess.run(
            ["radon", "cc", "--json"] + file_args,
            capture_output=True, text=True, timeout=30,
        )
        if result.stdout:
            try:
                cc_data = json.loads(result.stdout)
                complexities = []
                for file_blocks in cc_data.values():
                    for block in file_blocks:
                        complexities.append(block.get("complexity", 0))
                if complexities:
                    metrics["cyclomatic_complexity_avg"] = round(
                        sum(complexities) / len(complexities), 2
                    )
            except json.JSONDecodeError:
                pass
    except (subprocess.TimeoutExpired, FileNotFoundError):
        pass

    # radon mi
    try:
        result = subprocess.run(
            ["radon", "mi", "--json"] + file_args,
            capture_output=True, text=True, timeout=30,
        )
        if result.stdout:
            try:
                mi_data = json.loads(result.stdout)
                mi_values = list(mi_data.values())
                if mi_values:
                    mi_nums = []
                    for v in mi_values:
                        if isinstance(v, dict):
                            mi_nums.append(v.get("mi", 0))
                        elif isinstance(v, (int, float)):
                            mi_nums.append(v)
                    if mi_nums:
                        metrics["maintainability_index"] = round(
                            sum(mi_nums) / len(mi_nums), 2
                        )
            except (json.JSONDecodeError, TypeError):
                pass
    except (subprocess.TimeoutExpired, FileNotFoundError):
        pass

    # LOC и функции через AST
    import ast

    total_loc = 0
    functions_count = 0
    for f in code_files:
        try:
            source = f.read_text(encoding="utf-8", errors="ignore")
            total_loc += len(source.splitlines())
            tree = ast.parse(source)
            functions_count += sum(
                1 for node in ast.walk(tree)
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            )
        except Exception:
            pass

    metrics["loc"] = total_loc
    metrics["functions_count"] = functions_count

    return {"metrics": metrics, "issues": issues}
