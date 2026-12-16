"""A narrow, access-gated wrapper for the synthetic project preview."""

import base64
import hashlib
import hmac
import os
import threading
import time
from collections import deque
from urllib.parse import parse_qs

from fastapi import FastAPI, Request
from fastapi.responses import (
    HTMLResponse,
    JSONResponse,
    PlainTextResponse,
    RedirectResponse,
)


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


ATTEMPTS = deque()
ATTEMPTS_LOCK = threading.Lock()


def permit_attempt():
    now = time.monotonic()
    with ATTEMPTS_LOCK:
        while ATTEMPTS and ATTEMPTS[0] <= now - 60:
            ATTEMPTS.popleft()
        if len(ATTEMPTS) >= 10:
            return False
        ATTEMPTS.append(now)
        return True


def rate_limited():
    return PlainTextResponse(
        "Please try again later",
        429,
        headers={"Cache-Control": "no-store", "Retry-After": "60"},
    )


def unlock_page(message=""):
    content = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Unlock TestPilot demo</title>
<style>body{{font:16px system-ui;background:#f2f5f8;color:#172b3d;margin:0;padding:24px}}
main{{max-width:26rem;margin:8vh auto;background:white;padding:24px;border-radius:14px}}
input,button{{box-sizing:border-box;width:100%;font:inherit;padding:14px;margin-top:12px}}
button{{background:#146c73;color:white;border:0;border-radius:8px}}p{{line-height:1.5}}</style>
</head><body><main><h1>Unlock demo</h1><p>Enter your demo access password to continue.</p>
<form method="post" action="/unlock"><label for="password">Access password</label>
<input id="password" name="password" type="password" autocomplete="current-password" required>
<button type="submit">Continue</button></form><p role="alert">{message}</p></main></body></html>"""
    return HTMLResponse(
        content,
        status_code=401 if message else 200,
        headers={"Cache-Control": "no-store"},
    )


async def unlock(request):
    if request.method == "GET":
        return unlock_page()
    if request.method != "POST":
        return PlainTextResponse(
            "Method not allowed", 405, headers={"Cache-Control": "no-store"}
        )
    if not permit_attempt():
        return rate_limited()
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > 4096:
            return PlainTextResponse(
                "Invalid request", 400, headers={"Cache-Control": "no-store"}
            )
    try:
        values = parse_qs(body.decode("utf-8"), max_num_fields=4)
        password = values.get("password", [""])[0]
    except (UnicodeError, ValueError):
        password = ""
    if not hmac.compare_digest(password.encode(), GATE.encode()):
        return unlock_page("Invalid access password.")
    response = RedirectResponse(
        "/", status_code=303, headers={"Cache-Control": "no-store"}
    )
    response.set_cookie(
        "demo_gate", COOKIE, secure=True, httponly=True, samesite="strict", path="/"
    )
    return response


@app.middleware("http")
async def gate(request: Request, call_next):
    path = request.url.path
    if path == "/health":
        return PlainTextResponse("ok")
    if path == "/unlock":
        return await unlock(request)
    authorization = request.headers.get("authorization", "")
    cookie_valid = hmac.compare_digest(request.cookies.get("demo_gate", ""), COOKIE)
    if (
        not cookie_valid
        and authorization.lower().startswith("basic ")
        and not permit_attempt()
    ):
        return rate_limited()
    basic = not cookie_valid and valid_basic(authorization)
    if not basic and not cookie_valid:
        if request.method == "GET" and path in {"/", "/testpilot-ai/qa-projects.html"}:
            return RedirectResponse(
                "/unlock", status_code=303, headers={"Cache-Control": "no-store"}
            )
        return PlainTextResponse(
            "Authentication required", 401, headers={"Cache-Control": "no-store"}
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
