from sqlalchemy.orm import Session
from sqlalchemy import select

from app.models.submission import Submission
from app.models.assignment import Criterion
from app.models.check import SubmissionCheck
from app.models.feedback import FeedbackItem
from app.models.grade import Grade
from app.services.grade_calculator import calc_code_correctness_score, calc_code_quality_score


def find_check(checks: list[SubmissionCheck], check_type: str) -> SubmissionCheck | None:
    return next((c for c in checks if c.check_type == check_type), None)


def format_test_feedback(payload: dict) -> str:
    summary = payload.get("summary", {})

    if summary.get("compile_error"):
        return f"Ошибка компиляции: {summary['compile_error']}"

    passed = summary.get("passed", 0)
    total = summary.get("total", 0)
    lines = [f"Пройдено {passed} из {total} тестов."]

    cases = payload.get("cases", [])
    failed = [c for c in cases if c.get("status") != "passed"]
    if failed:
        failed_names = []
        for c in failed[:5]:  # не более 5
            msg = c.get("message", "")
            name = c.get("name", "test")
            status = c.get("status", "failed")
            if msg:
                failed_names.append(f"{name} ({msg})")
            else:
                failed_names.append(f"{name} ({status})")
        lines.append("Не пройдены: " + ", ".join(failed_names))

    return " ".join(lines)


def format_quality_feedback(payload: dict) -> str:
    issues = payload.get("issues", [])
    metrics = payload.get("metrics", {})

    if not issues:
        lines = ["Замечаний по качеству кода не выявлено."]
    else:
        warnings = sum(1 for i in issues if i.get("severity") == "warning")
        conventions = sum(1 for i in issues if i.get("severity") in ("convention", "refactor"))
        errors = sum(1 for i in issues if i.get("severity") in ("error", "fatal"))

        parts = []
        if errors:
            parts.append(f"{errors} ошибок")
        if warnings:
            parts.append(f"{warnings} предупреждений")
        if conventions:
            parts.append(f"{conventions} замечаний по стилю")

        lines = [f"Найдено {len(issues)} замечаний ({', '.join(parts)})."]

        # Показать не более 5 самых серьёзных
        severity_order = {"fatal": 0, "error": 1, "warning": 2, "refactor": 3, "convention": 4}
        sorted_issues = sorted(issues, key=lambda i: severity_order.get(i.get("severity", ""), 5))
        for issue in sorted_issues[:5]:
            lines.append(
                f"  - строка {issue.get('line', '?')}: {issue.get('message', '')}"
            )

    cc = metrics.get("cyclomatic_complexity_avg")
    if cc is not None:
        lines.append(f"Средняя цикломатическая сложность: {cc}")

    mi = metrics.get("maintainability_index")
    if mi is not None:
        lines.append(f"Индекс сопровождаемости: {mi}")

    return "\n".join(lines)


def calc_structure_score(payload: dict, max_points: float) -> float:
    sections = payload.get("required_sections", [])
    found = sum(1 for s in sections if s.get("found"))
    total = len(sections) if sections else 1
    score = (found / total) * max_points
    if payload.get("text_length", 0) < 500:
        score *= 0.5
    return round(score, 2)


def format_structure_feedback(payload: dict) -> str:
    sections = payload.get("required_sections", [])
    found_names = [s["name"] for s in sections if s.get("found")]
    missing_names = [s["name"] for s in sections if not s.get("found")]

    lines = []
    if found_names:
        lines.append("Найдены разделы: " + ", ".join(found_names) + ".")
    if missing_names:
        lines.append("Отсутствуют: " + ", ".join(missing_names) + ".")

    warnings = payload.get("warnings", [])
    for w in warnings:
        lines.append(f"Предупреждение: {w}")

    text_length = payload.get("text_length", 0)
    if text_length < 500:
        lines.append(f"Объём текста ({text_length} символов) ниже минимального (500).")

    return "\n".join(lines) if lines else "Структура отчёта проверена."


def calc_semantic_score_and_feedback(payload: dict, criterion: Criterion) -> tuple[float, str]:
    findings = payload.get("findings", [])
    errors = [f for f in findings if f.get("severity") == "error"]
    warnings = [f for f in findings if f.get("severity") == "warning"]
    infos = [f for f in findings if f.get("severity") == "info"]

    penalty = len(errors) * 0.30 + len(warnings) * 0.15 + len(infos) * 0.05
    penalty = min(penalty, 1.0)
    score = round(criterion.max_points * (1 - penalty), 2)
    score = max(score, 0.0)

    lines = [f"[{f['severity'].upper()}] {f['message']}" for f in findings]
    if payload.get("overall_assessment"):
        lines.append(f"\nОбщая оценка: {payload['overall_assessment']}")
    comment = "\n".join(lines) if lines else "Замечаний не выявлено."

    return score, comment


def generate_feedback_items(submission_id: int, db: Session):
    submission = db.execute(
        select(Submission).where(Submission.id == submission_id)
    ).scalar_one()

    criteria = db.execute(
        select(Criterion)
        .where(Criterion.assignment_id == submission.assignment_id)
        .order_by(Criterion.sort_order)
    ).scalars().all()

    checks = db.execute(
        select(SubmissionCheck).where(SubmissionCheck.submission_id == submission_id)
    ).scalars().all()

    total_score = 0.0

    for criterion in criteria:
        score = 0.0
        comment = "Проверка не выполнена."

        if criterion.category == "code_correctness":
            test_check = find_check(checks, "tests")
            if test_check and test_check.payload:
                score = calc_code_correctness_score(test_check.payload, criterion.max_points)
                comment = format_test_feedback(test_check.payload)

        elif criterion.category == "code_quality":
            quality_check = find_check(checks, "quality")
            if quality_check and quality_check.payload:
                score = calc_code_quality_score(quality_check.payload, criterion.max_points)
                comment = format_quality_feedback(quality_check.payload)

        elif criterion.category == "code_semantic":
            code_sem_check = find_check(checks, "code_semantic")
            if code_sem_check and code_sem_check.payload:
                score, comment = calc_semantic_score_and_feedback(code_sem_check.payload, criterion)

        elif criterion.category == "report_structure":
            struct_check = find_check(checks, "report_structure")
            if struct_check and struct_check.payload:
                score = calc_structure_score(struct_check.payload, criterion.max_points)
                comment = format_structure_feedback(struct_check.payload)

        elif criterion.category == "report_content":
            sem_check = find_check(checks, "report_semantic")
            if sem_check and sem_check.payload:
                score, comment = calc_semantic_score_and_feedback(sem_check.payload, criterion)

        feedback_item = FeedbackItem(
            submission_id=submission_id,
            criterion_id=criterion.id,
            auto_comment=comment,
            auto_score=score,
        )
        db.add(feedback_item)
        total_score += score

    # Штраф за просроченный дедлайн
    penalty = getattr(submission, 'late_penalty', 0.0) or 0.0
    if penalty > 0:
        total_score = max(0, total_score - penalty)
        penalty_item = FeedbackItem(
            submission_id=submission_id,
            criterion_id=None,
            auto_comment=f"Штраф за сдачу после дедлайна: -{penalty} баллов",
            auto_score=-penalty,
        )
        db.add(penalty_item)

    from app.models.assignment import Assignment
    assignment = db.execute(
        select(Assignment).where(Assignment.id == submission.assignment_id)
    ).scalar_one()

    grade = Grade(
        submission_id=submission_id,
        draft_score=round(total_score, 2),
        max_score=assignment.max_score,
    )
    db.add(grade)
    db.flush()
