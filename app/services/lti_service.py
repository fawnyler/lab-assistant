from fastapi import Request
from fastapi.responses import RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.models.lti import LtiConfig
from app.models.user import User
from app.models.course import Course
from app.models.assignment import Assignment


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

    result = await db.execute(
        select(LtiConfig).where(LtiConfig.issuer == issuer)
    )
    config = result.scalar_one_or_none()

    if not config:
        return RedirectResponse("/login?error=lti_config_not_found")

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
    return RedirectResponse(redirect_url)


async def handle_launch(request: Request, db: AsyncSession):
    form = await request.form()
    id_token = form.get("id_token", "")
    state = form.get("state", "")

    expected_state = request.session.get("lti_state")
    if state != expected_state:
        return RedirectResponse("/login?error=invalid_state")

    import jwt

    result = await db.execute(select(LtiConfig).limit(1))
    config = result.scalar_one_or_none()

    if not config:
        return RedirectResponse("/login?error=lti_config_not_found")

    try:
        # TODO валидация через JWKS в проде
        claims = jwt.decode(
            id_token,
            config.public_key,
            algorithms=["RS256"],
            audience=config.client_id,
            options={"verify_exp": True},
        )
    except Exception as e:
        return RedirectResponse(f"/login?error=jwt_error&detail={str(e)[:100]}")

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
    from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicNumbers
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
    from app.models.submission import Submission
    from app.models.grade import Grade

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

    # TODO отправка через AGS API
    return {
        "status": "ok",
        "message": "Grade passback placeholder — LTI AGS integration required",
        "score": grade.final_score,
        "max_score": grade.max_score,
    }
