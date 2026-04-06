import csv
import io
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, Request, Depends, UploadFile, File, Form, HTTPException, BackgroundTasks
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from sqlalchemy.orm import selectinload
from werkzeug.utils import secure_filename

from app.config import settings
from app.database import get_async_db
from app.models.assignment import Assignment, Criterion
from app.models.submission import Submission, SubmissionFile
from app.models.feedback import FeedbackItem, FeedbackHistory
from app.models.grade import Grade
from app.models.plagiarism import PlagiarismReport
from app.schemas.schemas import (
    AssignmentCreate,
    AssignmentUpdate,
    CriterionCreate,
    CriterionUpdate,
    FeedbackModerateRequest,
    TestCasesUpdate,
    SubmissionStatusResponse,
)
from app.services.audit_service import log_action

router = APIRouter(prefix="/api", tags=["api"])


def get_user(request: Request):
    user = request.session.get("user")
    if not user:
        raise HTTPException(status_code=401, detail="Not authenticated")
    return user


def require_teacher(request: Request):
    user = get_user(request)
    if user.get("role") not in ("teacher", "admin"):
        raise HTTPException(status_code=403, detail="Teacher role required")
    return user


ALLOWED_CODE_EXTENSIONS = {".py", ".zip", ".java", ".c", ".cpp", ".h", ".hpp", ".js", ".ts", ".rb", ".go", ".rs", ".cs", ".kt", ".swift", ".r", ".m"}
ALLOWED_REPORT_EXTENSIONS = {".docx", ".pdf", ".txt", ".md", ".odt", ".rtf"}


def _validate_file_extension(filename: str | None, allowed: set[str], label: str):
    if not filename:
        return
    ext = Path(filename).suffix.lower()
    if ext not in allowed:
        allowed_str = ", ".join(sorted(allowed))
        raise HTTPException(
            status_code=400,
            detail=f"Недопустимое расширение файла {label}: '{ext}'. Допустимые: {allowed_str}",
        )


@router.post("/submissions")
async def create_submission(
    request: Request,
    assignment_id: int = Form(...),
    code_file: UploadFile | None = File(None),
    report_file: UploadFile | None = File(None),
    db: AsyncSession = Depends(get_async_db),
):
    user = get_user(request)

    result = await db.execute(select(Assignment).where(Assignment.id == assignment_id))
    assignment = result.scalar_one_or_none()
    if not assignment:
        raise HTTPException(status_code=404, detail="Assignment not found")

    if assignment.deadline and datetime.utcnow() > assignment.deadline:
        raise HTTPException(status_code=400, detail="Дедлайн сдачи истёк")

    if code_file and code_file.filename:
        _validate_file_extension(code_file.filename, ALLOWED_CODE_EXTENSIONS, "кода")
    if report_file and report_file.filename:
        _validate_file_extension(report_file.filename, ALLOWED_REPORT_EXTENSIONS, "отчёта")

    result = await db.execute(
        select(func.count(Submission.id)).where(
            Submission.assignment_id == assignment_id,
            Submission.student_id == user["id"],
        )
    )
    attempts_used = result.scalar()
    if attempts_used >= assignment.max_attempts:
        raise HTTPException(status_code=400, detail="Maximum attempts exceeded")

    submission = Submission(
        assignment_id=assignment_id,
        student_id=user["id"],
        attempt_number=attempts_used + 1,
        status="created",
    )
    db.add(submission)
    await db.flush()

    upload_dir = settings.upload_path / str(submission.id)
    upload_dir.mkdir(parents=True, exist_ok=True)

    async def save_file(file: UploadFile, file_type: str):
        safe_name = secure_filename(file.filename or "unnamed")
        file_dir = upload_dir / file_type
        file_dir.mkdir(exist_ok=True)
        file_path = file_dir / safe_name
        content = await file.read()
        file_path.write_bytes(content)

        sf = SubmissionFile(
            submission_id=submission.id,
            file_type=file_type,
            original_name=file.filename or "unnamed",
            stored_path=str(file_path),
            file_size=len(content),
        )
        db.add(sf)

    if code_file and code_file.filename:
        await save_file(code_file, "code")
    if report_file and report_file.filename:
        await save_file(report_file, "report")

    await db.commit()

    await log_action(db, user["id"], "submission_created", "submission", submission.id)
    await db.commit()

    import threading

    def _safe_run(sid):
        try:
            _run_check_sync(sid)
        except Exception as e:
            import traceback
            traceback.print_exc()

    t = threading.Thread(target=_safe_run, args=(submission.id,))
    t.daemon = True
    t.start()

    return {"submission_id": submission.id, "status": submission.status}


@router.get("/submissions/{submission_id}/status")
async def submission_status(
    request: Request,
    submission_id: int,
    db: AsyncSession = Depends(get_async_db),
):
    user = get_user(request)
    result = await db.execute(select(Submission).where(Submission.id == submission_id))
    submission = result.scalar_one_or_none()
    if not submission:
        raise HTTPException(status_code=404, detail="Submission not found")

    return SubmissionStatusResponse(status=submission.status, updated_at=submission.updated_at)


@router.post("/submissions/{submission_id}/moderate")
async def moderate_submission(
    request: Request,
    submission_id: int,
    body: FeedbackModerateRequest,
    db: AsyncSession = Depends(get_async_db),
):
    user = require_teacher(request)

    for item in body.feedback_items:
        result = await db.execute(
            select(FeedbackItem).where(
                FeedbackItem.submission_id == submission_id,
                FeedbackItem.criterion_id == item.criterion_id,
            )
        )
        fi = result.scalar_one_or_none()
        if not fi:
            continue

        old_comment = fi.teacher_comment or fi.auto_comment
        new_comment = item.teacher_comment or fi.auto_comment
        old_score = fi.teacher_score if fi.teacher_score is not None else fi.auto_score
        new_score = item.teacher_score if item.teacher_score is not None else fi.auto_score

        has_changes = (old_comment != new_comment) or (old_score != new_score)

        if has_changes:
            history = FeedbackHistory(
                feedback_item_id=fi.id,
                changed_by=user["id"],
                old_comment=old_comment,
                new_comment=new_comment,
                old_score=old_score,
                new_score=new_score,
            )
            db.add(history)

            await log_action(db, user["id"], "feedback_modified", "feedback_item", fi.id, {
                "teacher_score": item.teacher_score,
            })

        if item.teacher_comment is not None:
            fi.teacher_comment = item.teacher_comment
        if item.teacher_score is not None:
            fi.teacher_score = item.teacher_score
        if has_changes:
            fi.is_modified = True

    await db.commit()
    return {"status": "ok"}


@router.post("/submissions/{submission_id}/approve")
async def approve_submission(
    request: Request,
    submission_id: int,
    db: AsyncSession = Depends(get_async_db),
):
    user = require_teacher(request)

    result = await db.execute(
        select(Submission)
        .options(
            selectinload(Submission.feedback_items),
            selectinload(Submission.grade),
            selectinload(Submission.assignment),
        )
        .where(Submission.id == submission_id)
    )
    submission = result.scalar_one_or_none()
    if not submission:
        raise HTTPException(status_code=404, detail="Submission not found")

    final_score = sum(
        fi.teacher_score if fi.teacher_score is not None else fi.auto_score
        for fi in submission.feedback_items
    )

    grade = submission.grade
    if grade:
        grade.final_score = final_score
        grade.approved_by = user["id"]
        grade.approved_at = datetime.utcnow()
    else:
        grade = Grade(
            submission_id=submission.id,
            draft_score=final_score,
            final_score=final_score,
            max_score=submission.assignment.max_score,
            approved_by=user["id"],
            approved_at=datetime.utcnow(),
        )
        db.add(grade)

    submission.status = "approved"

    await log_action(db, user["id"], "grade_approved", "grade", grade.id if grade.id else 0, {
        "final_score": final_score,
    })

    await db.commit()

    try:
        from app.services.lti_service import send_grade_passback
        await send_grade_passback(submission_id, db)
        submission.status = "sent_to_lms"
        grade.sent_to_lms = True
        grade.sent_at = datetime.utcnow()
        await db.commit()
    except Exception:
        pass  # LTI может быть не настроен

    return {"status": submission.status, "final_score": final_score}


@router.post("/assignments")
async def create_assignment(
    request: Request,
    body: AssignmentCreate,
    db: AsyncSession = Depends(get_async_db),
):
    user = require_teacher(request)

    assignment = Assignment(
        course_id=body.course_id,
        title=body.title,
        description=body.description,
        assignment_type=body.assignment_type.value,
        max_score=body.max_score,
        max_attempts=body.max_attempts,
        deadline=body.deadline,
        time_limit_sec=body.time_limit_sec,
        memory_limit_mb=body.memory_limit_mb,
        test_cases=[tc.model_dump() for tc in body.test_cases] if body.test_cases else None,
        required_sections=body.required_sections,
    )
    db.add(assignment)
    await db.commit()
    await db.refresh(assignment)

    return {"id": assignment.id, "title": assignment.title}


@router.put("/assignments/{assignment_id}")
async def update_assignment(
    request: Request,
    assignment_id: int,
    body: AssignmentUpdate,
    db: AsyncSession = Depends(get_async_db),
):
    user = require_teacher(request)

    result = await db.execute(select(Assignment).where(Assignment.id == assignment_id))
    assignment = result.scalar_one_or_none()
    if not assignment:
        raise HTTPException(status_code=404, detail="Assignment not found")

    for field, value in body.model_dump(exclude_unset=True).items():
        if field == "assignment_type" and value is not None:
            value = value.value if hasattr(value, "value") else value
        setattr(assignment, field, value)

    await db.commit()
    return {"status": "ok"}


@router.post("/assignments/{assignment_id}/criteria")
async def add_criterion(
    request: Request,
    assignment_id: int,
    body: CriterionCreate,
    db: AsyncSession = Depends(get_async_db),
):
    user = require_teacher(request)

    criterion = Criterion(
        assignment_id=assignment_id,
        title=body.title,
        description=body.description,
        max_points=body.max_points,
        category=body.category.value,
        sort_order=body.sort_order,
    )
    db.add(criterion)
    await db.commit()
    await db.refresh(criterion)

    return {"id": criterion.id, "title": criterion.title}


@router.put("/criteria/{criterion_id}")
async def update_criterion(
    request: Request,
    criterion_id: int,
    body: CriterionUpdate,
    db: AsyncSession = Depends(get_async_db),
):
    user = require_teacher(request)

    result = await db.execute(select(Criterion).where(Criterion.id == criterion_id))
    criterion = result.scalar_one_or_none()
    if not criterion:
        raise HTTPException(status_code=404, detail="Criterion not found")

    for field, value in body.model_dump(exclude_unset=True).items():
        if field == "category" and value is not None:
            value = value.value if hasattr(value, "value") else value
        setattr(criterion, field, value)

    await db.commit()
    return {"status": "ok"}


@router.delete("/criteria/{criterion_id}")
async def delete_criterion(
    request: Request,
    criterion_id: int,
    db: AsyncSession = Depends(get_async_db),
):
    user = require_teacher(request)

    result = await db.execute(select(Criterion).where(Criterion.id == criterion_id))
    criterion = result.scalar_one_or_none()
    if not criterion:
        raise HTTPException(status_code=404, detail="Criterion not found")

    await db.delete(criterion)
    await db.commit()
    return {"status": "ok"}


@router.post("/assignments/{assignment_id}/test-cases")
async def save_test_cases(
    request: Request,
    assignment_id: int,
    body: TestCasesUpdate,
    db: AsyncSession = Depends(get_async_db),
):
    user = require_teacher(request)

    result = await db.execute(select(Assignment).where(Assignment.id == assignment_id))
    assignment = result.scalar_one_or_none()
    if not assignment:
        raise HTTPException(status_code=404, detail="Assignment not found")

    assignment.test_cases = [tc.model_dump() for tc in body.test_cases]
    await db.commit()
    return {"status": "ok", "count": len(body.test_cases)}


@router.get("/assignments/{assignment_id}/plagiarism")
async def plagiarism_report(
    request: Request,
    assignment_id: int,
    db: AsyncSession = Depends(get_async_db),
):
    user = require_teacher(request)

    result = await db.execute(
        select(PlagiarismReport)
        .join(Submission, PlagiarismReport.submission_id == Submission.id)
        .where(Submission.assignment_id == assignment_id)
        .where(PlagiarismReport.similarity_score > 0.6)
        .order_by(PlagiarismReport.similarity_score.desc())
    )
    reports = result.scalars().all()

    return [
        {
            "submission_id": r.submission_id,
            "compared_submission_id": r.compared_submission_id,
            "similarity_score": r.similarity_score,
            "method": r.method,
            "matched_fragments": r.matched_fragments,
        }
        for r in reports
    ]


@router.get("/assignments/{assignment_id}/export/csv")
async def export_grades_csv(
    request: Request,
    assignment_id: int,
    db: AsyncSession = Depends(get_async_db),
):
    user = require_teacher(request)

    result = await db.execute(select(Assignment).where(Assignment.id == assignment_id))
    assignment = result.scalar_one_or_none()
    if not assignment:
        raise HTTPException(status_code=404, detail="Assignment not found")

    result = await db.execute(
        select(Submission)
        .options(
            selectinload(Submission.student),
            selectinload(Submission.grade),
            selectinload(Submission.feedback_items),
        )
        .where(Submission.assignment_id == assignment_id)
        .order_by(Submission.student_id, Submission.attempt_number)
    )
    submissions = result.scalars().all()

    result = await db.execute(
        select(Criterion)
        .where(Criterion.assignment_id == assignment_id)
        .order_by(Criterion.sort_order)
    )
    criteria = result.scalars().all()

    output = io.StringIO()
    writer = csv.writer(output, delimiter=';')

    header = ['Студент', 'Попытка', 'Статус', 'Дата отправки']
    for c in criteria:
        header.append(f'{c.title} (авто)')
        header.append(f'{c.title} (итог)')
    header.extend(['Черновой балл', 'Итоговый балл', 'Макс. балл'])
    writer.writerow(header)

    for s in submissions:
        row = [
            s.student.display_name if s.student else '?',
            s.attempt_number,
            s.status,
            s.submitted_at.strftime('%d.%m.%Y %H:%M') if s.submitted_at else '',
        ]
        fi_map = {fi.criterion_id: fi for fi in s.feedback_items}
        for c in criteria:
            fi = fi_map.get(c.id)
            row.append(fi.auto_score if fi else '')
            row.append(fi.teacher_score if fi and fi.teacher_score is not None else (fi.auto_score if fi else ''))
        row.append(s.grade.draft_score if s.grade else '')
        row.append(s.grade.final_score if s.grade and s.grade.final_score is not None else '')
        row.append(s.grade.max_score if s.grade else assignment.max_score)
        writer.writerow(row)

    output.seek(0)
    bom = '\ufeff'
    content = bom + output.getvalue()

    return StreamingResponse(
        iter([content]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f"attachment; filename=grades_{assignment_id}.csv"},
    )


@router.get("/assignments/{assignment_id}/stats")
async def assignment_stats(
    request: Request,
    assignment_id: int,
    db: AsyncSession = Depends(get_async_db),
):
    user = require_teacher(request)

    result = await db.execute(
        select(Submission)
        .options(selectinload(Submission.grade), selectinload(Submission.student))
        .where(Submission.assignment_id == assignment_id)
    )
    submissions = result.scalars().all()

    total = len(submissions)
    by_status = {}
    scores = []
    students_set = set()

    for s in submissions:
        by_status[s.status] = by_status.get(s.status, 0) + 1
        students_set.add(s.student_id)
        if s.grade:
            score = s.grade.final_score if s.grade.final_score is not None else s.grade.draft_score
            if score is not None:
                scores.append(score)

    avg_score = round(sum(scores) / len(scores), 2) if scores else 0
    max_score_val = max(scores) if scores else 0
    min_score_val = min(scores) if scores else 0

    return {
        "total_submissions": total,
        "unique_students": len(students_set),
        "by_status": by_status,
        "avg_score": avg_score,
        "max_score": max_score_val,
        "min_score": min_score_val,
        "scores": scores,
    }


def _run_check_sync(submission_id: int):
    import logging, traceback, sys
    logging.basicConfig(level=logging.INFO)
    logger = logging.getLogger("labassistant.dev")
    print(f"[DEV-THREAD] Started check for submission {submission_id}", file=sys.stderr, flush=True)

    from app.database import SyncSessionLocal
    from app.services.submission_service import (
        run_code_check, run_report_check, ValidationError, ExtractionError,
    )
    from app.services.feedback_generator import generate_feedback_items
    from app.services.audit_service import log_action_sync

    db = SyncSessionLocal()
    try:
        submission = db.execute(
            select(Submission).where(Submission.id == submission_id)
        ).scalar_one()
        assignment = db.execute(
            select(Assignment).where(Assignment.id == submission.assignment_id)
        ).scalar_one()

        submission.status = "checking"
        db.commit()
        logger.info(f"[DEV] Checking submission {submission_id}...")

        has_critical_error = False

        if assignment.assignment_type in ("code", "code_and_report"):
            try:
                run_code_check(submission_id, db)
                logger.info(f"[DEV] Code check done for {submission_id}")
            except ValidationError as e:
                submission.status = "needs_fix"
                db.commit()
                logger.warning(f"[DEV] Validation error: {e}")
                return
            except Exception as e:
                has_critical_error = True
                logger.error(f"[DEV] Code check error: {e}")

        if assignment.assignment_type in ("report", "code_and_report"):
            try:
                run_report_check(submission_id, db)
                logger.info(f"[DEV] Report check done for {submission_id}")
            except (ValidationError, ExtractionError) as e:
                submission.status = "needs_fix"
                db.commit()
                logger.warning(f"[DEV] Report error: {e}")
                return
            except Exception as e:
                has_critical_error = True
                logger.error(f"[DEV] Report check error: {e}")

        if has_critical_error:
            submission.status = "needs_fix"
            db.commit()
            logger.error(f"[DEV] Submission {submission_id} has critical errors")
            return

        generate_feedback_items(submission_id, db)

        submission.status = "awaiting_moderation"
        db.commit()
        logger.info(f"[DEV] Submission {submission_id} ready for moderation!")

    except Exception as e:
        db.rollback()
        logger.error(f"[DEV] Fatal error for submission {submission_id}: {e}")
        traceback.print_exc()
        try:
            submission = db.execute(
                select(Submission).where(Submission.id == submission_id)
            ).scalar_one()
            submission.status = "needs_fix"
            db.commit()
            logger.info(f"[DEV] Set submission {submission_id} to needs_fix after fatal error")
        except Exception as inner_e:
            logger.error(f"[DEV] Could not update status: {inner_e}")
    finally:
        db.close()
        logger.info(f"[DEV] Thread finished for submission {submission_id}")
