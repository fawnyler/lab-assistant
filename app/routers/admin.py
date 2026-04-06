from fastapi import APIRouter, Request, Depends, HTTPException
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, text, inspect

from app.database import get_async_db, Base
from app.models.lti import LtiConfig
from app.models.user import User
from app.models.assignment import Assignment
from app.models.submission import Submission
from app.models.audit import AuditLog
from app.schemas.schemas import LtiConfigCreate

router = APIRouter(prefix="/admin", tags=["admin"])
templates = Jinja2Templates(directory="app/templates")


def require_admin(request: Request):
    user = request.session.get("user")
    if not user or user.get("role") != "admin":
        return None
    return user


@router.get("/")
async def admin_dashboard(request: Request, db: AsyncSession = Depends(get_async_db)):
    user = require_admin(request)
    if not user:
        return RedirectResponse("/login", status_code=303)

    users_count = (await db.execute(select(func.count(User.id)))).scalar()
    students_count = (await db.execute(
        select(func.count(User.id)).where(User.role == "student")
    )).scalar()
    teachers_count = (await db.execute(
        select(func.count(User.id)).where(User.role == "teacher")
    )).scalar()
    assignments_count = (await db.execute(select(func.count(Assignment.id)))).scalar()
    submissions_count = (await db.execute(select(func.count(Submission.id)))).scalar()

    by_status = {}
    result = await db.execute(
        select(Submission.status, func.count(Submission.id)).group_by(Submission.status)
    )
    for status, count in result.all():
        by_status[status] = count

    return templates.TemplateResponse(request, "admin/dashboard.html", {
        "user": user,
        "users_count": users_count,
        "students_count": students_count,
        "teachers_count": teachers_count,
        "assignments_count": assignments_count,
        "submissions_count": submissions_count,
        "by_status": by_status,
    })


@router.get("/users")
async def users_list(request: Request, db: AsyncSession = Depends(get_async_db)):
    user = require_admin(request)
    if not user:
        return RedirectResponse("/login", status_code=303)

    result = await db.execute(select(User).order_by(User.created_at.desc()))
    users = result.scalars().all()

    return templates.TemplateResponse(request, "admin/users.html", {
        "user": user,
        "users_list": users,
    })


@router.post("/users/{user_id}/role")
async def change_user_role(
    request: Request,
    user_id: int,
    db: AsyncSession = Depends(get_async_db),
):
    admin = require_admin(request)
    if not admin:
        raise HTTPException(status_code=403, detail="Admin required")

    data = await request.json()
    new_role = data.get("role")
    if new_role not in ("student", "teacher", "admin"):
        raise HTTPException(status_code=400, detail="Invalid role")

    result = await db.execute(select(User).where(User.id == user_id))
    target_user = result.scalar_one_or_none()
    if not target_user:
        raise HTTPException(status_code=404, detail="User not found")

    target_user.role = new_role
    await db.commit()
    return {"status": "ok", "new_role": new_role}


@router.get("/audit")
async def audit_log(request: Request, db: AsyncSession = Depends(get_async_db)):
    user = require_admin(request)
    if not user:
        return RedirectResponse("/login", status_code=303)

    page = int(request.query_params.get("page", 1))
    per_page = 50
    offset = (page - 1) * per_page

    action_filter = request.query_params.get("action", "")

    query = select(AuditLog).order_by(AuditLog.created_at.desc())
    count_query = select(func.count(AuditLog.id))

    if action_filter:
        query = query.where(AuditLog.action == action_filter)
        count_query = count_query.where(AuditLog.action == action_filter)

    total = (await db.execute(count_query)).scalar()
    result = await db.execute(query.offset(offset).limit(per_page))
    logs = result.scalars().all()

    user_ids = {log.user_id for log in logs if log.user_id}
    users_map = {}
    if user_ids:
        result = await db.execute(select(User).where(User.id.in_(user_ids)))
        for u in result.scalars().all():
            users_map[u.id] = u.display_name

    actions_result = await db.execute(
        select(AuditLog.action).distinct()
    )
    all_actions = [a[0] for a in actions_result.all()]

    total_pages = (total + per_page - 1) // per_page

    return templates.TemplateResponse(request, "admin/audit.html", {
        "user": user,
        "logs": logs,
        "users_map": users_map,
        "page": page,
        "total_pages": total_pages,
        "total": total,
        "action_filter": action_filter,
        "all_actions": all_actions,
    })


@router.get("/lti")
async def lti_config_page(request: Request, db: AsyncSession = Depends(get_async_db)):
    user = require_admin(request)
    if not user:
        return RedirectResponse("/login", status_code=303)

    result = await db.execute(select(LtiConfig).order_by(LtiConfig.id.desc()))
    configs = result.scalars().all()

    return templates.TemplateResponse(request, "admin/lti_config.html", {
        "user": user,
        "configs": configs,
    })


@router.post("/api/lti")
async def save_lti_config(
    request: Request,
    body: LtiConfigCreate,
    db: AsyncSession = Depends(get_async_db),
):
    admin = require_admin(request)
    if not admin:
        raise HTTPException(status_code=403, detail="Admin required")

    config = LtiConfig(
        issuer=body.issuer,
        client_id=body.client_id,
        auth_login_url=body.auth_login_url,
        auth_token_url=body.auth_token_url,
        key_set_url=body.key_set_url,
        deployment_id=body.deployment_id,
        private_key=body.private_key,
        public_key=body.public_key,
    )
    db.add(config)
    await db.commit()
    await db.refresh(config)

    return {"status": "ok", "id": config.id}


@router.delete("/api/lti/{config_id}")
async def delete_lti_config(
    request: Request,
    config_id: int,
    db: AsyncSession = Depends(get_async_db),
):
    admin = require_admin(request)
    if not admin:
        raise HTTPException(status_code=403, detail="Admin required")

    result = await db.execute(select(LtiConfig).where(LtiConfig.id == config_id))
    config = result.scalar_one_or_none()
    if not config:
        raise HTTPException(status_code=404, detail="Config not found")

    await db.delete(config)
    await db.commit()
    return {"status": "ok"}


# ============================================================
# Встроенный браузер БД
# ============================================================

@router.get("/db")
async def db_tables(request: Request, db: AsyncSession = Depends(get_async_db)):
    user = require_admin(request)
    if not user:
        return RedirectResponse("/login", status_code=303)

    table_info = []
    for table_name, table in Base.metadata.tables.items():
        count_result = await db.execute(text(f'SELECT COUNT(*) FROM "{table_name}"'))
        count = count_result.scalar()
        cols = [c.name for c in table.columns]
        table_info.append({"name": table_name, "count": count, "columns": cols})

    table_info.sort(key=lambda t: t["name"])

    return templates.TemplateResponse(request, "admin/db_tables.html", {
        "user": user,
        "tables": table_info,
    })


@router.get("/db/{table_name}")
async def db_table_view(request: Request, table_name: str, db: AsyncSession = Depends(get_async_db)):
    user = require_admin(request)
    if not user:
        return RedirectResponse("/login", status_code=303)

    if table_name not in Base.metadata.tables:
        raise HTTPException(status_code=404, detail="Table not found")

    table = Base.metadata.tables[table_name]
    columns = [c.name for c in table.columns]

    page = int(request.query_params.get("page", 1))
    per_page = 50
    offset_val = (page - 1) * per_page

    count_result = await db.execute(text(f'SELECT COUNT(*) FROM "{table_name}"'))
    total = count_result.scalar()

    result = await db.execute(
        text(f'SELECT * FROM "{table_name}" ORDER BY ROWID DESC LIMIT :limit OFFSET :offset')
        .bindparams(limit=per_page, offset=offset_val)
    )
    rows = [dict(row._mapping) for row in result.fetchall()]

    total_pages = (total + per_page - 1) // per_page

    return templates.TemplateResponse(request, "admin/db_view.html", {
        "user": user,
        "table_name": table_name,
        "columns": columns,
        "rows": rows,
        "page": page,
        "total_pages": total_pages,
        "total": total,
    })


@router.delete("/db/{table_name}/{row_id}")
async def db_delete_row(
    request: Request,
    table_name: str,
    row_id: int,
    db: AsyncSession = Depends(get_async_db),
):
    admin = require_admin(request)
    if not admin:
        raise HTTPException(status_code=403, detail="Admin required")

    if table_name not in Base.metadata.tables:
        raise HTTPException(status_code=404, detail="Table not found")

    table = Base.metadata.tables[table_name]
    pk_col = list(table.primary_key.columns)[0].name

    await db.execute(
        text(f'DELETE FROM "{table_name}" WHERE "{pk_col}" = :id').bindparams(id=row_id)
    )
    await db.commit()
    return {"status": "ok"}
