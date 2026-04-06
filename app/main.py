from fastapi import FastAPI, Request, Depends
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware
from contextlib import asynccontextmanager

from app.config import settings
from app.database import async_engine, Base
from app.routers import lti, student, teacher, admin, api, auth


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with async_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield


app = FastAPI(title="LabAssistant", version="1.0.0", lifespan=lifespan)

app.add_middleware(SessionMiddleware, secret_key=settings.SECRET_KEY)

app.mount("/static", StaticFiles(directory="app/static"), name="static")

templates = Jinja2Templates(directory="app/templates")

app.include_router(auth.router)
app.include_router(lti.router)
app.include_router(student.router)
app.include_router(teacher.router)
app.include_router(admin.router)
app.include_router(api.router)


@app.get("/")
async def root(request: Request):
    user = request.session.get("user")
    if user:
        role = user.get("role", "student")
        if role == "teacher":
            return RedirectResponse("/teacher/assignments", status_code=303)
        elif role == "admin":
            return RedirectResponse("/admin/", status_code=303)
        else:
            return RedirectResponse("/student/assignments", status_code=303)
    return RedirectResponse("/login", status_code=303)
