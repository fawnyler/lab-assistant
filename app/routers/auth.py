import re
import hashlib

from fastapi import APIRouter, Request, Depends, Form
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.database import get_async_db
from app.models.user import User
from app.models.course import Course

router = APIRouter(tags=["auth"])
templates = Jinja2Templates(directory="app/templates")


@router.get("/login")
async def login_page(request: Request):
    return templates.TemplateResponse(request, "auth/login.html", {})


@router.post("/login")
async def login(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
    role: str = Form("student"),
    db: AsyncSession = Depends(get_async_db),
):
    errors = []

    username = username.strip()
    if len(username) < 3:
        errors.append("Логин должен содержать не менее 3 символов.")
    if len(username) > 50:
        errors.append("Логин не должен превышать 50 символов.")
    if not re.match(r'^[a-zA-Zа-яА-ЯёЁ0-9_.\- ]+$', username):
        errors.append("Логин может содержать только буквы, цифры, пробелы, точки, дефисы и подчёркивания.")

    if len(password) < 6:
        errors.append("Пароль должен содержать не менее 6 символов.")
    if len(password) > 128:
        errors.append("Пароль не должен превышать 128 символов.")
    if not re.search(r'[A-Za-zА-Яа-яёЁ]', password):
        errors.append("Пароль должен содержать хотя бы одну букву.")
    if not re.search(r'[0-9]', password):
        errors.append("Пароль должен содержать хотя бы одну цифру.")

    if errors:
        return templates.TemplateResponse(request, "auth/login.html", {
            "errors": errors,
            "username": username,
            "role": role,
        }, status_code=422)

    password_hash = hashlib.sha256(password.encode()).hexdigest()

    result = await db.execute(
        select(User).where(User.display_name == username)
    )
    user = result.scalar_one_or_none()

    if not user:
        user = User(
            display_name=username,
            email=f"{username.lower()}@dev.local",
            role=role,
            password_hash=password_hash,
        )
        db.add(user)
        await db.commit()
        await db.refresh(user)
    else:
        if user.password_hash and user.password_hash != password_hash:
            return templates.TemplateResponse(request, "auth/login.html", {
                "errors": ["Неверный пароль."],
                "username": username,
                "role": role,
            }, status_code=401)

        if user.role != role:
            user.role = role
            await db.commit()

    result = await db.execute(select(Course).where(Course.external_id == "dev-course"))
    course = result.scalar_one_or_none()
    if not course:
        course = Course(
            external_id="dev-course",
            title="Курс для разработки",
            owner_id=user.id,
        )
        db.add(course)
        await db.commit()
        await db.refresh(course)

    request.session["user"] = {
        "id": user.id,
        "display_name": user.display_name,
        "role": user.role,
        "course_id": course.id,
    }

    if role == "teacher":
        return RedirectResponse("/teacher/assignments", status_code=303)
    elif role == "admin":
        return RedirectResponse("/admin/", status_code=303)
    return RedirectResponse("/student/assignments", status_code=303)


@router.get("/logout")
async def logout(request: Request):
    request.session.clear()
    return RedirectResponse("/login", status_code=303)
