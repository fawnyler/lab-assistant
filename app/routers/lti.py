from fastapi import APIRouter, Request, Depends
from fastapi.responses import RedirectResponse, JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_async_db
from app.services.lti_service import (
    handle_oidc_login,
    handle_launch,
    get_jwks,
    send_grade_passback,
)

router = APIRouter(prefix="/lti", tags=["lti"])


@router.api_route("/login", methods=["GET", "POST"])
async def lti_login(request: Request, db: AsyncSession = Depends(get_async_db)):
    return await handle_oidc_login(request, db)


@router.post("/launch")
async def lti_launch(request: Request, db: AsyncSession = Depends(get_async_db)):
    return await handle_launch(request, db)


@router.get("/jwks")
async def lti_jwks(request: Request, db: AsyncSession = Depends(get_async_db)):
    jwks = await get_jwks(db)
    return JSONResponse(content=jwks)


@router.post("/grade-passback")
async def grade_passback(
    request: Request,
    submission_id: int,
    db: AsyncSession = Depends(get_async_db),
):
    result = await send_grade_passback(submission_id, db)
    return JSONResponse(content=result)
