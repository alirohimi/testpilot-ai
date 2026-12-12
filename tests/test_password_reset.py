"""Password-reset flow tests.

Covers the three endpoints + security guarantees:
- request-password-reset: anti-enumeration, token creation/hashing, rate limit.
- verify-reset-token: valid / unknown states.
- reset-password: happy path, single-use, expiry, weak password, unknown token.

The app's DB session is overridden to an in-memory engine owned by the
``client_ctx`` fixture; introspection helpers operate on that same engine.
"""

import os
import sys
from datetime import timedelta

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from api.auth import (
    create_password_reset_token,
)
from api.database import get_db_session
from api.main import app
from api.models import Base, PasswordResetToken, User

SQLALCHEMY_DATABASE_URL = "sqlite:///:memory:"


def _fresh_engine():
    return create_engine(
        SQLALCHEMY_DATABASE_URL,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )


@pytest.fixture()
def client_ctx():
    """Owns the engine + session the app is pointed at; yields (client, session)."""
    engine = _fresh_engine()
    Session = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    session = Session()
    Base.metadata.create_all(bind=engine)

    def _override():
        yield session

    app.dependency_overrides[get_db_session] = _override
    try:
        with TestClient(app) as client:
            yield client, session
    finally:
        app.dependency_overrides.clear()
        session.close()
        engine.dispose()


@pytest.fixture()
def client(client_ctx):
    return client_ctx[0]


@pytest.fixture()
def app_session(client_ctx):
    return client_ctx[1]


@pytest.fixture()
def registered_user(client):
    email = "reset@testpilot.dev"
    password = "OldPassword123!"
    r = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password, "full_name": "Reset Tester"},
    )
    assert r.status_code == 200, r.text
    return email, password


def _reset_limiter():
    from api.rate_limiter import rate_limit

    rate_limit._stores = {}  # noqa: B010  (intentional test isolation)


def _make_token(email, app_session, ttl=timedelta(hours=1)):
    """Create a reset grant through the real helper; return its plaintext token."""
    user = app_session.query(User).filter_by(email=email).first()
    token, _row = create_password_reset_token(app_session, user, ttl=ttl)
    return token


# =====================
# request-password-reset
# =====================


class TestRequestPasswordReset:
    def test_unknown_email_same_body_as_known(self, client, registered_user):
        email, _ = registered_user
        known = client.post(
            "/api/v1/auth/request-password-reset", json={"email": email}
        )
        unknown = client.post(
            "/api/v1/auth/request-password-reset", json={"email": "nobody@example.com"}
        )
        assert known.status_code == 200
        assert unknown.status_code == 200
        assert known.json() == unknown.json()

    def test_known_email_persists_hashed_unused_token(
        self, client, registered_user, app_session
    ):
        email, _ = registered_user
        _reset_limiter()
        r = client.post("/api/v1/auth/request-password-reset", json={"email": email})
        assert r.status_code == 200
        user = app_session.query(User).filter_by(email=email).first()
        rows = (
            app_session.query(PasswordResetToken)
            .filter(PasswordResetToken.user_id == user.id)
            .all()
        )
        assert len(rows) == 1
        assert rows[0].used_at is None
        # stored value is a 64-char hash, never the plaintext
        assert len(rows[0].token_hash) == 64

    def test_invalid_email_422(self, client):
        r = client.post(
            "/api/v1/auth/request-password-reset", json={"email": "not-an-email"}
        )
        assert r.status_code == 422

    def test_rate_limited_on_6th_request(self, client, registered_user):
        email, _ = registered_user
        _reset_limiter()
        codes = [
            client.post(
                "/api/v1/auth/request-password-reset", json={"email": email}
            ).status_code
            for _ in range(6)
        ]
        assert codes[:5] == [200] * 5
        assert codes[5] == 429


# =====================
# verify-reset-token
# =====================


class TestVerifyResetToken:
    def test_valid_token_true(self, client, registered_user, app_session):
        email, _ = registered_user
        token = _make_token(email, app_session)
        r = client.post("/api/v1/auth/verify-reset-token", json={"token": token})
        assert r.status_code == 200
        assert r.json() == {"valid": True}

    def test_unknown_token_false(self, client, registered_user):
        r = client.post("/api/v1/auth/verify-reset-token", json={"token": "z" * 32})
        assert r.status_code == 200
        assert r.json() == {"valid": False}


# =====================
# reset-password
# =====================


class TestResetPassword:
    def test_full_flow_old_fails_new_works(self, client, registered_user, app_session):
        email, old_password = registered_user
        token = _make_token(email, app_session)

        r = client.post(
            "/api/v1/auth/reset-password",
            json={"token": token, "password": "NewPassword456!"},
        )
        assert r.status_code == 200

        assert (
            client.post(
                "/api/v1/auth/login", json={"email": email, "password": old_password}
            ).status_code
            == 401
        )
        r_new = client.post(
            "/api/v1/auth/login", json={"email": email, "password": "NewPassword456!"}
        )
        assert r_new.status_code == 200
        assert "access_token" in r_new.json()

    def test_token_single_use(self, client, registered_user, app_session):
        email, _ = registered_user
        token = _make_token(email, app_session)
        assert (
            client.post(
                "/api/v1/auth/reset-password",
                json={"token": token, "password": "FirstUse789!aa"},
            ).status_code
            == 200
        )
        r2 = client.post(
            "/api/v1/auth/reset-password",
            json={"token": token, "password": "SecondUse789!aa"},
        )
        assert r2.status_code == 400
        assert "already been used" in r2.json()["detail"]

    def test_expired_token_rejected(self, client, registered_user, app_session):
        email, _ = registered_user
        token = _make_token(email, app_session, ttl=timedelta(seconds=-1))
        r = client.post(
            "/api/v1/auth/reset-password",
            json={"token": token, "password": "Expired12345!"},
        )
        assert r.status_code == 400
        assert "expired" in r.json()["detail"]

    def test_weak_password_422(self, client, registered_user, app_session):
        email, _ = registered_user
        token = _make_token(email, app_session)
        r = client.post(
            "/api/v1/auth/reset-password",
            json={"token": token, "password": "short"},
        )
        assert r.status_code == 422

    def test_unknown_token_400(self, client, registered_user):
        r = client.post(
            "/api/v1/auth/reset-password",
            json={"token": "q" * 32, "password": "Whatever123!aa"},
        )
        assert r.status_code == 400
        assert "Invalid or unknown" in r.json()["detail"]
