"""A narrow, access-gated wrapper for the synthetic project preview."""

import base64
import hashlib
import hmac
import os

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse


def required(name, length):
    value = os.environ.get(name, "")
    if len(value) < length:
        raise RuntimeError(
            f"{name} must be provisioned with at least {length} characters"
        )
    return value


GATE = required("DEMO_GATE_PASSWORD", 32)
LOGIN_PASSWORD = required("DEMO_LOGIN_PASSWORD", 24)
SIGNING = required("SECRET_KEY", 32)
os.environ["APP_ENV"] = "production"
os.environ.pop("TESTING", None)

from api.auth import get_password_hash  # noqa: E402
from api.database import SessionLocal, init_db  # noqa: E402
from api.main import app as inner  # noqa: E402
from api.models import User  # noqa: E402

COOKIE = hmac.new(
    SIGNING.encode(), ("gate:" + GATE).encode(), hashlib.sha256
).hexdigest()
DEMO_EMAIL = "operator@demo.invalid"


def provision_operator():
    with SessionLocal() as db:
        user = db.query(User).filter(User.email == DEMO_EMAIL).first()
        if user is None:
            user = User(
                email=DEMO_EMAIL, hashed_password=get_password_hash(LOGIN_PASSWORD)
            )
            db.add(user)
        else:
            user.hashed_password = get_password_hash(LOGIN_PASSWORD)
        db.commit()
        db.refresh(user)
        os.environ["RELEASE_QA_OPERATOR_IDS"] = str(user.id)


app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


@app.on_event("startup")
def initialize_demo():
    init_db()
    provision_operator()


def valid_basic(header):
    try:
        scheme, value = header.split(" ", 1)
        username, password = (
            base64.b64decode(value, validate=True).decode().split(":", 1)
        )
        return (
            scheme.lower() == "basic"
            and hmac.compare_digest(username, "operator")
            and hmac.compare_digest(password, GATE)
        )
    except (ValueError, UnicodeError):
        return False


@app.middleware("http")
async def gate(request: Request, call_next):
    path = request.url.path
    if path == "/health":
        return PlainTextResponse("ok")
    basic = valid_basic(request.headers.get("authorization", ""))
    cookie = request.cookies.get("demo_gate", "")
    if not basic and not hmac.compare_digest(cookie, COOKIE):
        return PlainTextResponse(
            "Authentication required",
            401,
            headers={"WWW-Authenticate": 'Basic realm="TestPilot demo"'},
        )
    allowed = path in {
        "/",
        "/api/v1/auth/login",
        "/testpilot-ai/qa-projects.html",
    } or path.startswith("/release-qa/projects")
    if not allowed or path.endswith("/bootstrap") or "invitation" in path:
        return JSONResponse({"detail": "Not found"}, status_code=404)
    response = await call_next(request)
    if basic:
        response.set_cookie(
            "demo_gate", COOKIE, secure=True, httponly=True, samesite="strict", path="/"
        )
    response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/")
def index():
    from pathlib import Path

    return HTMLResponse((Path(__file__).parent / "index.html").read_text())


@app.get("/testpilot-ai/qa-projects.html")
def project_page():
    from pathlib import Path

    html = (
        Path(__file__).resolve().parent.parent / "web/ui/qa-projects.html"
    ).read_text()
    restrictions = (
        "<style>#make-invite,#invite-link,#member,#owner-invites,"
        "#owner-setup,label[for=invite-link]{display:none!important}</style>"
    )
    return HTMLResponse(html.replace("</head>", restrictions + "</head>"))


app.mount("/", inner)
