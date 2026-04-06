import subprocess
import time
import sys
import logging
from pathlib import Path

logger = logging.getLogger("labassistant.runner")


def run_in_sandbox(
    code_dir: Path,
    test_cases: list[dict],
    time_limit_sec: int,
    memory_limit_mb: int,
) -> dict:
    """Запускает студенческий код и прогоняет тесты через subprocess."""
    solution_file = _find_solution(code_dir)

    if not solution_file:
        return {
            "summary": {
                "passed": 0, "total": len(test_cases),
                "compile_error": "Файл решения не найден (ожидается main.py или solution.py)",
                "runtime_error": None,
            },
            "cases": [],
        }

    try:
        compile(solution_file.read_text(encoding="utf-8", errors="ignore"), str(solution_file), "exec")
    except SyntaxError as e:
        return {
            "summary": {
                "passed": 0, "total": len(test_cases),
                "compile_error": f"SyntaxError: {e.msg} (строка {e.lineno})",
                "runtime_error": None,
            },
            "cases": [],
        }

    results = []
    passed = 0

    for i, tc in enumerate(test_cases):
        name = f"test_{i + 1}"
        start = time.time()
        try:
            test_input = tc.get("input", "").encode().decode("unicode_escape")
            proc = subprocess.run(
                [sys.executable, str(solution_file)],
                input=test_input,
                capture_output=True,
                text=True,
                timeout=min(time_limit_sec, 10),
            )
            elapsed_ms = int((time.time() - start) * 1000)

            if proc.returncode != 0:
                results.append({
                    "name": name, "status": "error", "time_ms": elapsed_ms,
                    "message": proc.stderr.strip()[:500],
                })
            elif proc.stdout.strip() == tc.get("expected_output", "").strip():
                results.append({
                    "name": name, "status": "passed", "time_ms": elapsed_ms,
                    "message": None,
                })
                passed += 1
            else:
                results.append({
                    "name": name, "status": "failed", "time_ms": elapsed_ms,
                    "message": f"Ожидалось '{tc.get('expected_output', '').strip()}', получено '{proc.stdout.strip()[:200]}'",
                })
        except subprocess.TimeoutExpired:
            elapsed_ms = int((time.time() - start) * 1000)
            results.append({
                "name": name, "status": "timeout", "time_ms": elapsed_ms,
                "message": "Превышен лимит времени",
            })
        except Exception as e:
            elapsed_ms = int((time.time() - start) * 1000)
            results.append({
                "name": name, "status": "error", "time_ms": elapsed_ms,
                "message": str(e)[:500],
            })

    return {
        "summary": {
            "passed": passed, "total": len(test_cases),
            "compile_error": None, "runtime_error": None,
        },
        "cases": results,
    }


def _find_solution(code_dir: Path) -> Path | None:
    for name in ["main.py", "solution.py"]:
        path = code_dir / name
        if path.exists():
            return path
    py_files = [f for f in code_dir.iterdir() if f.suffix == ".py" and f.name != "test_cases.json"]
    if len(py_files) == 1:
        return py_files[0]
    return None
