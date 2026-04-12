import tempfile
import shutil
import zipfile
from datetime import datetime
from pathlib import Path

from sqlalchemy.orm import Session
from sqlalchemy import select

from app.models.submission import Submission, SubmissionFile
from app.models.assignment import Assignment, Criterion
from app.models.check import SubmissionCheck
from app.models.plagiarism import PlagiarismReport
from app.services.audit_service import log_action_sync

CODE_EXTENSIONS = {
    ".py", ".java", ".c", ".cpp", ".h", ".hpp", ".js", ".ts",
    ".rb", ".go", ".rs", ".cs", ".kt", ".swift", ".r", ".m",
}


class ValidationError(Exception):
    pass


class ExtractionError(Exception):
    pass


def run_code_check(submission_id: int, db: Session):
    submission = db.execute(
        select(Submission).where(Submission.id == submission_id)
    ).scalar_one()

    assignment = db.execute(
        select(Assignment).where(Assignment.id == submission.assignment_id)
    ).scalar_one()

    code_files_db = db.execute(
        select(SubmissionFile).where(
            SubmissionFile.submission_id == submission_id,
            SubmissionFile.file_type == "code",
        )
    ).scalars().all()

    if not code_files_db:
        raise ValidationError("Не найдены файлы с кодом")

    code_dir = Path(tempfile.mkdtemp(prefix="labassist_"))

    try:
        for sf in code_files_db:
            src = Path(sf.stored_path)
            if not src.exists():
                raise ValidationError(f"Файл не найден: {sf.original_name}")

            if src.suffix.lower() == ".zip":
                _extract_zip(src, code_dir)
            elif src.suffix.lower() in CODE_EXTENSIONS:
                shutil.copy2(str(src), str(code_dir / src.name))
            else:
                raise ValidationError(f"Недопустимое расширение: {src.suffix}")

        all_code_files = [
            f for f in code_dir.rglob("*")
            if f.is_file() and f.suffix.lower() in CODE_EXTENSIONS
        ]
        if not all_code_files:
            raise ValidationError("Не найдены файлы с кодом в загруженном архиве")

        py_files = [f for f in all_code_files if f.suffix.lower() == ".py"]

        # --- Функциональные тесты (только Python) ---
        test_check = SubmissionCheck(
            submission_id=submission_id,
            check_type="tests",
            status="running",
            started_at=datetime.utcnow(),
        )
        db.add(test_check)
        db.flush()

        log_action_sync(db, None, "check_started", "submission_check", test_check.id)

        if assignment.test_cases and py_files:
            from app.sandbox.runner import run_in_sandbox
            test_payload = run_in_sandbox(
                code_dir, assignment.test_cases,
                assignment.time_limit_sec, assignment.memory_limit_mb,
            )
        else:
            test_payload = {
                "summary": {"passed": 0, "total": 0, "compile_error": None, "runtime_error": None},
                "cases": [],
            }

        test_check.payload = test_payload
        test_check.status = "completed"
        test_check.completed_at = datetime.utcnow()
        log_action_sync(db, None, "check_completed", "submission_check", test_check.id)

        # --- Статический анализ pylint/flake8/radon (только Python) ---
        if py_files:
            quality_check = SubmissionCheck(
                submission_id=submission_id,
                check_type="quality",
                status="running",
                started_at=datetime.utcnow(),
            )
            db.add(quality_check)
            db.flush()

            log_action_sync(db, None, "check_started", "submission_check", quality_check.id)

            from app.services.code_checker import analyze_code_quality
            quality_payload = analyze_code_quality(py_files)

            quality_check.payload = quality_payload
            quality_check.status = "completed"
            quality_check.completed_at = datetime.utcnow()
            log_action_sync(db, None, "check_completed", "submission_check", quality_check.id)

        # --- LLM-анализ кода (любой язык) ---
        _run_code_llm_check(submission_id, assignment, all_code_files, db)

        # --- Антиплагиат (Python) ---
        if py_files:
            _run_plagiarism_check(submission_id, submission, assignment, code_dir, py_files, db)

        db.flush()

    finally:
        shutil.rmtree(str(code_dir), ignore_errors=True)


def run_report_check(submission_id: int, db: Session):
    submission = db.execute(
        select(Submission).where(Submission.id == submission_id)
    ).scalar_one()

    assignment = db.execute(
        select(Assignment).where(Assignment.id == submission.assignment_id)
    ).scalar_one()

    report_files_db = db.execute(
        select(SubmissionFile).where(
            SubmissionFile.submission_id == submission_id,
            SubmissionFile.file_type == "report",
        )
    ).scalars().all()

    if not report_files_db:
        raise ValidationError("Не найдены файлы отчёта")

    report_file = Path(report_files_db[0].stored_path)
    if not report_file.exists():
        raise ValidationError(f"Файл отчёта не найден: {report_files_db[0].original_name}")

    from app.services.report_analyzer import extract_text, check_structure, analyze_semantics

    try:
        report_text = extract_text(report_file)
    except Exception as e:
        raise ExtractionError(f"Не удалось извлечь текст: {str(e)}")

    if not report_text.strip():
        raise ExtractionError("Извлечённый текст пуст")

    struct_check = SubmissionCheck(
        submission_id=submission_id,
        check_type="report_structure",
        status="running",
        started_at=datetime.utcnow(),
    )
    db.add(struct_check)
    db.flush()

    log_action_sync(db, None, "check_started", "submission_check", struct_check.id)

    required_sections = assignment.required_sections or []
    struct_payload = check_structure(report_text, required_sections)

    struct_check.payload = struct_payload
    struct_check.status = "completed"
    struct_check.completed_at = datetime.utcnow()
    log_action_sync(db, None, "check_completed", "submission_check", struct_check.id)

    sem_check = SubmissionCheck(
        submission_id=submission_id,
        check_type="report_semantic",
        status="running",
        started_at=datetime.utcnow(),
    )
    db.add(sem_check)
    db.flush()

    log_action_sync(db, None, "check_started", "submission_check", sem_check.id)

    criteria = db.execute(
        select(Criterion).where(
            Criterion.assignment_id == assignment.id,
            Criterion.category == "report_content",
        )
    ).scalars().all()

    criteria_parts = [f"- {c.title}: {c.description}" for c in criteria]

    # Добавляем критерии из разделов отчёта (если заданы преподавателем)
    sections = assignment.required_sections or []
    for section in sections:
        if isinstance(section, dict) and section.get("criteria"):
            criteria_parts.append(
                f"- Раздел «{section['name']}»: {section['criteria']}"
            )

    criteria_list = "\n".join(criteria_parts) if criteria_parts else "Общее качество отчёта"

    sem_payload = analyze_semantics(
        report_text=report_text,
        assignment_description=assignment.description,
        criteria_list=criteria_list,
    )

    sem_check.payload = sem_payload
    sem_check.status = "completed"
    sem_check.completed_at = datetime.utcnow()
    log_action_sync(db, None, "check_completed", "submission_check", sem_check.id)

    db.flush()


def _run_code_llm_check(
    submission_id: int,
    assignment: Assignment,
    code_files: list[Path],
    db: Session,
):
    """Запускает LLM-анализ кода по критериям преподавателя."""
    from app.services.code_analyzer_llm import analyze_code_with_llm

    criteria = db.execute(
        select(Criterion).where(
            Criterion.assignment_id == assignment.id,
            Criterion.category.in_(["code_semantic", "code_quality"]),
        )
    ).scalars().all()

    criteria_list = "\n".join(
        f"- {c.title}: {c.description}" for c in criteria
    ) if criteria else "Общее качество кода, читаемость, структура"

    llm_check = SubmissionCheck(
        submission_id=submission_id,
        check_type="code_semantic",
        status="running",
        started_at=datetime.utcnow(),
    )
    db.add(llm_check)
    db.flush()

    log_action_sync(db, None, "check_started", "submission_check", llm_check.id)

    llm_payload = analyze_code_with_llm(
        code_files=code_files,
        assignment_description=assignment.description or assignment.title,
        criteria_list=criteria_list,
    )

    llm_check.payload = llm_payload
    llm_check.status = "completed"
    llm_check.completed_at = datetime.utcnow()
    log_action_sync(db, None, "check_completed", "submission_check", llm_check.id)
    db.flush()


def _extract_zip(zip_path: Path, dest_dir: Path):
    with zipfile.ZipFile(str(zip_path), "r") as zf:
        total_size = 0
        file_count = 0
        for info in zf.infolist():
            if ".." in info.filename or info.filename.startswith("/"):
                raise ValidationError(f"Небезопасный путь в архиве: {info.filename}")
            total_size += info.file_size
            file_count += 1
            if total_size > 50 * 1024 * 1024:  # 50 МБ
                raise ValidationError("Размер распакованных файлов превышает 50 МБ")
            if file_count > 100:
                raise ValidationError("Слишком много файлов в архиве (>100)")

        zf.extractall(str(dest_dir))


def _run_plagiarism_check(
    submission_id: int,
    submission: Submission,
    assignment: Assignment,
    code_dir: Path,
    py_files: list[Path],
    db: Session,
):
    from app.services.plagiarism_checker import compare_submissions

    current_code = "\n".join(f.read_text(encoding="utf-8", errors="ignore") for f in py_files)
    if not current_code.strip():
        return

    other_submissions = db.execute(
        select(Submission).where(
            Submission.assignment_id == assignment.id,
            Submission.student_id != submission.student_id,
            Submission.status.in_(["awaiting_moderation", "approved", "sent_to_lms"]),
        )
    ).scalars().all()

    for other_sub in other_submissions:
        other_files = db.execute(
            select(SubmissionFile).where(
                SubmissionFile.submission_id == other_sub.id,
                SubmissionFile.file_type == "code",
            )
        ).scalars().all()

        other_code_parts = []
        for sf in other_files:
            p = Path(sf.stored_path)
            if p.exists() and p.suffix == ".py":
                other_code_parts.append(p.read_text(encoding="utf-8", errors="ignore"))

        other_code = "\n".join(other_code_parts)
        if not other_code.strip():
            continue

        result = compare_submissions(current_code, other_code)

        if result["similarity_score"] > 0.6:
            report = PlagiarismReport(
                submission_id=submission_id,
                compared_submission_id=other_sub.id,
                similarity_score=result["similarity_score"],
                matched_fragments=result["matched_fragments"],
                method=result["method"],
            )
            db.add(report)
