from fastapi import APIRouter, Request, Depends
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.database import get_async_db
from app.models.assignment import Assignment
from app.models.submission import Submission
from app.models.course import Course

router = APIRouter(prefix="/student", tags=["student"])
templates = Jinja2Templates(directory="app/templates")


def get_user(request: Request):
    user = request.session.get("user")
    if not user:
        return None
    return user


@router.get("/assignments")
async def assignments_list(request: Request, db: AsyncSession = Depends(get_async_db)):
    user = get_user(request)
    if not user:
        return RedirectResponse("/login", status_code=303)

    course_id = user.get("course_id")
    result = await db.execute(
        select(Assignment).where(Assignment.course_id == course_id).order_by(Assignment.created_at.desc())
    )
    assignments = result.scalars().all()

    assignment_data = []
    for a in assignments:
        result = await db.execute(
            select(Submission).where(
                Submission.assignment_id == a.id,
                Submission.student_id == user["id"],
            )
        )
        submissions = result.scalars().all()
        latest = max(submissions, key=lambda s: s.attempt_number) if submissions else None
        assignment_data.append({
            "assignment": a,
            "attempts_used": len(submissions),
            "latest_submission": latest,
        })

    return templates.TemplateResponse(request, "student/assignments.html", {
        "user": user,
        "assignment_data": assignment_data,
    })


@router.get("/submit/{assignment_id}")
async def submit_page(request: Request, assignment_id: int, db: AsyncSession = Depends(get_async_db)):
    user = get_user(request)
    if not user:
        return RedirectResponse("/login", status_code=303)

    result = await db.execute(select(Assignment).where(Assignment.id == assignment_id))
    assignment = result.scalar_one_or_none()
    if not assignment:
        return RedirectResponse("/student/assignments", status_code=303)

    result = await db.execute(
        select(Submission).where(
            Submission.assignment_id == assignment_id,
            Submission.student_id == user["id"],
        )
    )
    submissions = result.scalars().all()
    attempts_used = len(submissions)

    return templates.TemplateResponse(request, "student/submit.html", {
        "user": user,
        "assignment": assignment,
        "attempts_used": attempts_used,
    })


@router.get("/submission/{submission_id}")
async def result_page(request: Request, submission_id: int, db: AsyncSession = Depends(get_async_db)):
    user = get_user(request)
    if not user:
        return RedirectResponse("/login", status_code=303)

    result = await db.execute(
        select(Submission)
        .options(
            selectinload(Submission.assignment),
            selectinload(Submission.checks),
            selectinload(Submission.feedback_items),
            selectinload(Submission.grade),
            selectinload(Submission.files),
        )
        .where(Submission.id == submission_id)
    )
    submission = result.scalar_one_or_none()
    if not submission or submission.student_id != user["id"]:
        return RedirectResponse("/student/assignments", status_code=303)

    criteria = {}
    if submission.feedback_items:
        from app.models.assignment import Criterion
        crit_ids = [fi.criterion_id for fi in submission.feedback_items]
        result = await db.execute(select(Criterion).where(Criterion.id.in_(crit_ids)))
        for c in result.scalars().all():
            criteria[c.id] = c

    result = await db.execute(
        select(Submission)
        .where(
            Submission.assignment_id == submission.assignment_id,
            Submission.student_id == user["id"],
        )
        .order_by(Submission.attempt_number)
    )
    all_submissions = result.scalars().all()

    return templates.TemplateResponse(request, "student/result.html", {
        "user": user,
        "submission": submission,
        "criteria": criteria,
        "all_submissions": all_submissions,
    })
