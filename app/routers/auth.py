import re
import hashlib

from fastapi import APIRouter, Request, Depends, Form
from fastapi.responses import RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.database import get_async_db
from app.models.user import User
from app.models.course import Course
from app.models.group import Group
from app.templating import templates

router = APIRouter(tags=["auth"])


def _hash_password(password: str) -> str:
    return hashlib.sha256(password.encode()).hexdigest()


def _validate_password(password: str) -> list[str]:
    errors = []
    if len(password) < 6:
        errors.append("Пароль должен содержать не менее 6 символов.")
    if len(password) > 128:
        errors.append("Пароль не должен превышать 128 символов.")
    if not re.search(r'[A-Za-zА-Яа-яёЁ]', password):
        errors.append("Пароль должен содержать хотя бы одну букву.")
    if not re.search(r'[0-9]', password):
        errors.append("Пароль должен содержать хотя бы одну цифру.")
    return errors


# ─── Вход ───────────────────────────────────────────────

@router.get("/login")
async def login_page(request: Request):
    return templates.TemplateResponse(request, "auth/login.html", {})


@router.post("/login")
async def login(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
    db: AsyncSession = Depends(get_async_db),
):
    username = username.strip()

    result = await db.execute(
        select(User).where(User.display_name == username)
    )
    user = result.scalar_one_or_none()

    if not user:
        return templates.TemplateResponse(request, "auth/login.html", {
            "errors": ["Пользователь не найден."],
            "username": username,
        }, status_code=401)

    if user.password_hash and user.password_hash != _hash_password(password):
        return templates.TemplateResponse(request, "auth/login.html", {
            "errors": ["Неверный пароль."],
            "username": username,
        }, status_code=401)

    # Находим курс пользователя (любой доступный)
    result = await db.execute(select(Course).limit(1))
    course = result.scalar_one_or_none()
    course_id = course.id if course else None

    request.session["user"] = {
        "id": user.id,
        "display_name": user.display_name,
        "role": user.role,
        "course_id": course_id,
        "group_id": user.group_id,
    }

    if user.role == "teacher":
        return RedirectResponse("/teacher/assignments", status_code=303)
    elif user.role == "admin":
        return RedirectResponse("/admin/", status_code=303)
    return RedirectResponse("/student/assignments", status_code=303)


# ─── Регистрация (только студенты) ─────────────────────

@router.get("/register")
async def register_page(request: Request, db: AsyncSession = Depends(get_async_db)):
    result = await db.execute(select(Group).order_by(Group.name))
    groups = result.scalars().all()
    return templates.TemplateResponse(request, "auth/register.html", {"groups": groups})


@router.post("/register")
async def register(
    request: Request,
    username: str = Form(...),
    display_name: str = Form(...),
    email: str = Form(...),
    password: str = Form(...),
    group_id: int = Form(...),
    db: AsyncSession = Depends(get_async_db),
):
    errors = []

    username = username.strip()
    display_name = display_name.strip()
    email = email.strip().lower()

    if len(username) < 3 or len(username) > 50:
        errors.append("Логин должен содержать от 3 до 50 символов.")
    if not re.match(r'^[a-zA-Z0-9_.]+$', username):
        errors.append("Логин может содержать только латинские буквы, цифры, точки и подчёркивания.")

    if len(display_name) < 3:
        errors.append("Укажите ФИО (не менее 3 символов).")

    if not re.match(r'^[^@]+@[^@]+\.[^@]+$', email):
        errors.append("Некорректный email.")

    errors.extend(_validate_password(password))

    # Проверяем что группа существует
    group = await db.execute(select(Group).where(Group.id == group_id))
    if not group.scalar_one_or_none():
        errors.append("Выберите группу из списка.")

    result_groups = await db.execute(select(Group).order_by(Group.name))
    all_groups = result_groups.scalars().all()

    if errors:
        return templates.TemplateResponse(request, "auth/register.html", {
            "errors": errors,
            "username": username,
            "display_name": display_name,
            "email": email,
            "group_id": group_id,
            "groups": all_groups,
        }, status_code=422)

    # Проверяем уникальность
    existing = await db.execute(
        select(User).where(User.display_name == username)
    )
    if existing.scalar_one_or_none():
        return templates.TemplateResponse(request, "auth/register.html", {
            "errors": ["Пользователь с таким логином уже существует."],
            "username": username,
            "display_name": display_name,
            "email": email,
            "group_id": group_id,
            "groups": all_groups,
        }, status_code=409)

    user = User(
        display_name=username,
        full_name=display_name,
        email=email,
        role="student",
        password_hash=_hash_password(password),
        group_id=group_id,
    )
    db.add(user)
    await db.commit()

    return RedirectResponse("/login?registered=1", status_code=303)


# ─── Выход ──────────────────────────────────────────────

@router.get("/logout")
async def logout(request: Request):
    request.session.clear()
    return RedirectResponse("/login", status_code=303)
