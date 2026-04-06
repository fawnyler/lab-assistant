def calc_code_correctness_score(test_result: dict, max_points: float) -> float:
    summary = test_result.get("summary", {})
    if summary.get("compile_error"):
        return 0.0
    total = summary.get("total", 0)
    if total == 0:
        return 0.0
    passed = summary.get("passed", 0)
    return round((passed / total) * max_points, 2)


def calc_code_quality_score(quality_result: dict, max_points: float) -> float:
    issues = quality_result.get("issues", [])
    metrics = quality_result.get("metrics", {})

    errors = sum(1 for i in issues if i.get("severity") in ("error", "fatal"))
    warnings = sum(1 for i in issues if i.get("severity") == "warning")
    conventions = sum(1 for i in issues if i.get("severity") in ("convention", "refactor"))

    error_penalty = min(errors * 0.20, 0.60)
    warning_penalty = min(warnings * 0.10, 0.30)
    convention_penalty = min(conventions * 0.02, 0.10)

    total_penalty = min(error_penalty + warning_penalty + convention_penalty, 1.0)
    score = max_points * (1 - total_penalty)

    # Бонус за хороший maintainability index
    mi = metrics.get("maintainability_index", 0)
    if mi > 80:
        score += max_points * 0.10

    return round(min(score, max_points), 2)
