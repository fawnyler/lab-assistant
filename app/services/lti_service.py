import logging
from datetime import datetime

from fastapi import Request
from fastapi.responses import RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

logger = logging.getLogger(__name__)

from app.models.lti import LtiConfig
from app.models.user import User
from app.models.course import Course


def resolve_role(roles_claim: list[str]) -> str:
    for role in roles_claim:
        if "Instructor" in role:
            return "teacher"
        if "Administrator" in role:
            return "admin"
    return "student"


async def handle_oidc_login(request: Request, db: AsyncSession):
    params = dict(request.query_params) if request.method == "GET" else dict(await request.form())

    issuer = params.get("iss", "")
    login_hint = params.get("login_hint", "")
    target_link_uri = params.get("target_link_uri", "")
    lti_message_hint = params.get("lti_message_hint", "")

    logger.warning("LTI LOGIN: method=%s issuer=%s login_hint=%s target=%s",
                    request.method, issuer, login_hint, target_link_uri)

    result = await db.execute(
        select(LtiConfig).where(LtiConfig.issuer == issuer)
    )
    config = result.scalar_one_or_none()

    if not config:
        logger.error("LTI LOGIN: config not found for issuer=%s", issuer)
        return RedirectResponse("/login?error=lti_config_not_found", status_code=302)

    import secrets
    state = secrets.token_urlsafe(32)
    nonce = secrets.token_urlsafe(32)

    request.session["lti_state"] = state
    request.session["lti_nonce"] = nonce

    import urllib.parse
    auth_params = urllib.parse.urlencode({
        "scope": "openid",
        "response_type": "id_token",
        "client_id": config.client_id,
        "redirect_uri": target_link_uri or str(request.url_for("lti_launch")),
        "login_hint": login_hint,
        "state": state,
        "nonce": nonce,
        "response_mode": "form_post",
        "lti_message_hint": lti_message_hint,
        "prompt": "none",
    })

    redirect_url = f"{config.auth_login_url}?{auth_params}"
    return RedirectResponse(redirect_url, status_code=302)


async def handle_launch(request: Request, db: AsyncSession):
    form = await request.form()
    id_token = form.get("id_token", "")
    state = form.get("state", "")

    expected_state = request.session.get("lti_state")
    logger.warning("LTI LAUNCH: state=%s expected=%s id_token_len=%s",
                    state[:20] if state else "NONE",
                    expected_state[:20] if expected_state else "NONE",
                    len(id_token) if id_token else 0)

    if state != expected_state:
        logger.error("LTI LAUNCH: state mismatch!")
        return RedirectResponse("/login?error=invalid_state", status_code=302)

    import jwt
    import httpx

    result = await db.execute(select(LtiConfig).limit(1))
    config = result.scalar_one_or_none()

    if not config:
        return RedirectResponse("/login?error=lti_config_not_found", status_code=302)

    try:
        # Получаем публичные ключи платформы (Moodle) через JWKS
        async with httpx.AsyncClient(timeout=10) as client:
            jwks_resp = await client.get(config.key_set_url)
            jwks_data = jwks_resp.json()

        jwk_client = jwt.PyJWKClient.__new__(jwt.PyJWKClient)
        jwk_set = jwt.PyJWKSet.from_dict(jwks_data)

        # Декодируем заголовок для получения kid
        header = jwt.get_unverified_header(id_token)
        kid = header.get("kid")

        signing_key = None
        for key in jwk_set.keys:
            if key.key_id == kid:
                signing_key = key
                break
        if not signing_key and jwk_set.keys:
            signing_key = jwk_set.keys[0]

        claims = jwt.decode(
            id_token,
            signing_key.key if signing_key else config.public_key,
            algorithms=["RS256"],
            audience=config.client_id,
            options={"verify_exp": True},
        )
    except Exception as e:
        return RedirectResponse(f"/login?error=jwt_error&detail={str(e)[:100]}", status_code=302)

    external_id = claims.get("sub", "")
    display_name = claims.get("name", "Unknown")
    email = claims.get("email")
    roles = claims.get("https://purl.imsglobal.org/spec/lti/claim/roles", [])
    context = claims.get("https://purl.imsglobal.org/spec/lti/claim/context", {})
    resource_link = claims.get("https://purl.imsglobal.org/spec/lti/claim/resource_link", {})

    role = resolve_role(roles)

    result = await db.execute(select(User).where(User.external_id == external_id))
    user = result.scalar_one_or_none()

    if not user:
        user = User(external_id=external_id, display_name=display_name, email=email, role=role)
        db.add(user)
    else:
        user.display_name = display_name
        user.role = role

    await db.flush()

    context_id = context.get("id", "default")
    context_title = context.get("title", "Курс")

    result = await db.execute(select(Course).where(Course.external_id == context_id))
    course = result.scalar_one_or_none()

    if not course:
        course = Course(external_id=context_id, title=context_title, owner_id=user.id)
        db.add(course)
    else:
        course.title = context_title

    await db.flush()

    request.session["user"] = {
        "id": user.id,
        "display_name": user.display_name,
        "role": user.role,
        "course_id": course.id,
    }

    endpoint = claims.get("https://purl.imsglobal.org/spec/lti-ags/claim/endpoint", {})
    logger.warning("LTI LAUNCH: AGS endpoint = %s", endpoint)
    if endpoint:
        request.session["lti_ags"] = endpoint

    await db.commit()

    if role == "teacher":
        return RedirectResponse("/teacher/assignments", status_code=303)
    elif role == "admin":
        return RedirectResponse("/admin/lti", status_code=303)
    return RedirectResponse("/student/assignments", status_code=303)


async def get_jwks(db: AsyncSession) -> dict:
    result = await db.execute(select(LtiConfig).limit(1))
    config = result.scalar_one_or_none()

    if not config:
        return {"keys": []}

    from cryptography.hazmat.primitives.serialization import load_pem_public_key
    import base64

    try:
        public_key = load_pem_public_key(config.public_key.encode())
        numbers = public_key.public_numbers()

        def _int_to_base64(n):
            data = n.to_bytes((n.bit_length() + 7) // 8, byteorder="big")
            return base64.urlsafe_b64encode(data).rstrip(b"=").decode()

        return {
            "keys": [
                {
                    "kty": "RSA",
                    "alg": "RS256",
                    "use": "sig",
                    "n": _int_to_base64(numbers.n),
                    "e": _int_to_base64(numbers.e),
                }
            ]
        }
    except Exception:
        return {"keys": []}


async def send_grade_passback(submission_id: int, db: AsyncSession) -> dict:
    """Отправляет оценку в Moodle через REST API."""
    from app.models.submission import Submission
    from app.models.assignment import Assignment
    from app.models.grade import Grade
    from app.models.user import User
    from app.config import settings
    import httpx

    result = await db.execute(
        select(Submission).where(Submission.id == submission_id)
    )
    submission = result.scalar_one_or_none()
    if not submission:
        return {"error": "Submission not found"}

    result = await db.execute(
        select(Grade).where(Grade.submission_id == submission_id)
    )
    grade = result.scalar_one_or_none()
    if not grade or grade.final_score is None:
        return {"error": "Grade not approved yet"}

    if not settings.MOODLE_URL or not settings.MOODLE_WS_TOKEN:
        logger.warning("MOODLE_URL or MOODLE_WS_TOKEN not set, skipping grade passback")
        return {"error": "Moodle REST API not configured"}

    # Определяем Moodle user_id
    result = await db.execute(select(User).where(User.id == submission.student_id))
    student = result.scalar_one_or_none()
    if not student:
        return {"error": "Student not found"}

    moodle_userid = int(student.external_id) if student.external_id else 3  # fallback для демо

    # Определяем ltiid в Moodle (соответствует assignment_id в LabAssistant)
    ltiid = submission.assignment_id

    async with httpx.AsyncClient(timeout=10) as client:
        resp = await client.get(
            f"{settings.MOODLE_URL}/local/labassistant_grade.php",
            params={
                "token": settings.MOODLE_WS_TOKEN,
                "userid": moodle_userid,
                "score": grade.final_score,
                "maxscore": grade.max_score,
                "ltiid": ltiid,
            },
        )
        logger.warning("Grade passback: ltiid=%s userid=%s score=%s resp=%s %s",
                        ltiid, moodle_userid, grade.final_score, resp.status_code, resp.text[:200])

    if resp.status_code == 200:
        data = resp.json()
        if data.get("status") == "ok":
            return {"status": "ok", "score": grade.final_score, "max_score": grade.max_score}
        return {"error": data.get("error", "Unknown error")}

    return {"error": f"Moodle API error: {resp.status_code}"}
