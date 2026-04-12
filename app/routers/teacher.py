from fastapi import APIRouter, Request, Depends
from fastapi.responses import RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.database import get_async_db
from app.models.assignment import Assignment
from app.models.submission import Submission
from app.models.group import Group
from app.templating import templates

router = APIRouter(prefix="/teacher", tags=["teacher"])


def require_teacher(request: Request):
    user = request.session.get("user")
    if not user or user.get("role") not in ("teacher", "admin"):
        return None
    return user


@router.get("/assignments")
async def assignments_list(request: Request, db: AsyncSession = Depends(get_async_db)):
    user = require_teacher(request)
    if not user:
        return RedirectResponse("/login", status_code=303)

    course_id = user.get("course_id")
    result = await db.execute(
        select(Assignment)
        .options(selectinload(Assignment.criteria))
        .where(
            Assignment.course_id == course_id,
            Assignment.created_by == user["id"],
        )
        .order_by(Assignment.created_at.desc())
    )
    assignments = result.scalars().all()

    result = await db.execute(select(Group).order_by(Group.name))
    groups = result.scalars().all()

    return templates.TemplateResponse(request, "teacher/assignments.html", {
        "user": user,
        "assignments": assignments,
        "groups": groups,
    })


@router.get("/assignment/{assignment_id}/setup")
async def assignment_setup(request: Request, assignment_id: int, db: AsyncSession = Depends(get_async_db)):
    user = require_teacher(request)
    if not user:
        return RedirectResponse("/login", status_code=303)

    result = await db.execute(
        select(Assignment)
        .options(selectinload(Assignment.criteria))
        .where(Assignment.id == assignment_id)
    )
    assignment = result.scalar_one_or_none()
    if not assignment:
        return RedirectResponse("/teacher/assignments", status_code=303)

    return templates.TemplateResponse(request, "teacher/assignment_setup.html", {
        "user": user,
        "assignment": assignment,
    })


@router.get("/assignment/{assignment_id}/submissions")
async def submissions_list(request: Request, assignment_id: int, db: AsyncSession = Depends(get_async_db)):
    user = require_teacher(request)
    if not user:
        return RedirectResponse("/login", status_code=303)

    result = await db.execute(select(Assignment).where(Assignment.id == assignment_id))
    assignment = result.scalar_one_or_none()
    if not assignment:
        return RedirectResponse("/teacher/assignments", status_code=303)

    result = await db.execute(
        select(Submission)
        .options(selectinload(Submission.student), selectinload(Submission.grade))
        .where(Submission.assignment_id == assignment_id)
        .order_by(Submission.submitted_at.desc())
    )
    submissions = result.scalars().all()

    return templates.TemplateResponse(request, "teacher/submissions.html", {
        "user": user,
        "assignment": assignment,
        "submissions": submissions,
    })


@router.get("/submission/{submission_id}/moderate")
async def moderate_page(request: Request, submission_id: int, db: AsyncSession = Depends(get_async_db)):
    user = require_teacher(request)
    if not user:
        return RedirectResponse("/login", status_code=303)

    result = await db.execute(
        select(Submission)
        .options(
            selectinload(Submission.assignment).selectinload(Assignment.criteria),
            selectinload(Submission.student),
            selectinload(Submission.checks),
            selectinload(Submission.feedback_items),
            selectinload(Submission.grade),
            selectinload(Submission.plagiarism_reports),
            selectinload(Submission.files),
        )
        .where(Submission.id == submission_id)
    )
    submission = result.scalar_one_or_none()
    if not submission:
        return RedirectResponse("/teacher/assignments", status_code=303)

    criteria = {c.id: c for c in submission.assignment.criteria}

    checks = {c.check_type: c for c in submission.checks}

    return templates.TemplateResponse(request, "teacher/moderate.html", {
        "user": user,
        "submission": submission,
        "criteria": criteria,
        "checks": checks,
    })


@router.get("/assignment/{assignment_id}/dashboard")
async def assignment_dashboard(request: Request, assignment_id: int, db: AsyncSession = Depends(get_async_db)):
    user = require_teacher(request)
    if not user:
        return RedirectResponse("/login", status_code=303)

    result = await db.execute(
        select(Assignment)
        .options(selectinload(Assignment.criteria))
        .where(Assignment.id == assignment_id)
    )
    assignment = result.scalar_one_or_none()
    if not assignment:
        return RedirectResponse("/teacher/assignments", status_code=303)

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

    # Distribution by ranges
    ranges = {'0-20': 0, '21-40': 0, '41-60': 0, '61-80': 0, '81-100': 0}
    for sc in scores:
        pct = (sc / assignment.max_score * 100) if assignment.max_score > 0 else 0
        if pct <= 20:
            ranges['0-20'] += 1
        elif pct <= 40:
            ranges['21-40'] += 1
        elif pct <= 60:
            ranges['41-60'] += 1
        elif pct <= 80:
            ranges['61-80'] += 1
        else:
            ranges['81-100'] += 1

    return templates.TemplateResponse(request, "teacher/dashboard.html", {
        "user": user,
        "assignment": assignment,
        "total_submissions": total,
        "unique_students": len(students_set),
        "by_status": by_status,
        "avg_score": avg_score,
        "max_score_val": max_score_val,
        "min_score_val": min_score_val,
        "score_ranges": ranges,
        "scores": scores,
    })
