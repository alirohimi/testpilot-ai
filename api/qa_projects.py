"""Synthetic project workflow. External targets and secrets are not supported."""

import hashlib
import json
import os
import re
import secrets
import sqlite3
import threading
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from release_qa import deploy, run
from release_qa.flows import FIXTURES, run_flow

from .auth import get_current_user
from .release_console import operator

router = APIRouter(prefix="/release-qa/projects")


def root():
    path = Path(os.getenv("RELEASE_QA_HOME", "qa-console-data")).resolve() / "projects"
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    return path


@contextmanager
def database():
    db = sqlite3.connect(root() / "projects.sqlite3", timeout=10)
    db.row_factory = sqlite3.Row
    db.executescript(
        """CREATE TABLE IF NOT EXISTS projects (id TEXT PRIMARY KEY, name TEXT NOT NULL,
        owner INTEGER NOT NULL, journey TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS clients (project TEXT NOT NULL, user INTEGER NOT NULL,
        PRIMARY KEY(project,user));
    CREATE TABLE IF NOT EXISTS runs (id TEXT PRIMARY KEY, project TEXT NOT NULL,
        approved INTEGER NOT NULL DEFAULT 0);"""
    )
    db.execute(
        "CREATE TABLE IF NOT EXISTS invitations (digest TEXT PRIMARY KEY, "
        "project TEXT NOT NULL, expires REAL NOT NULL)"
    )
    db.execute(
        "CREATE TABLE IF NOT EXISTS local_owner (singleton INTEGER PRIMARY KEY "
        "CHECK(singleton=1), user INTEGER NOT NULL)"
    )
    db.execute("CREATE TABLE IF NOT EXISTS local_operators (user INTEGER PRIMARY KEY)")
    if "role" not in {r["name"] for r in db.execute("PRAGMA table_info(invitations)")}:
        try:
            db.execute(
                "ALTER TABLE invitations ADD COLUMN role TEXT NOT NULL DEFAULT 'client'"
            )
        except sqlite3.OperationalError as exc:
            if "duplicate column" not in str(exc):
                raise
    try:
        with db:
            yield db
    finally:
        db.close()


def is_operator(user_id):
    allowed = {
        x.strip()
        for x in os.getenv("RELEASE_QA_OPERATOR_IDS", "").split(",")
        if x.strip()
    }
    if str(user_id) in allowed:
        return True
    with database() as db:
        return (
            db.execute(
                "SELECT 1 FROM local_operators WHERE user=?", (user_id,)
            ).fetchone()
            is not None
        )


def local_setup_request(request: Request):
    local = {"127.0.0.1", "::1"}
    server = request.scope.get("server")
    return bool(
        request.client
        and request.client.host in local
        and server
        and server[0] in local
        and not any(
            h in request.headers
            for h in ("forwarded", "x-forwarded-for", "x-forwarded-host")
        )
    )


@router.post("/bootstrap")
def bootstrap(request: Request, user=Depends(get_current_user)):
    if not local_setup_request(request):
        raise HTTPException(403, "Local setup only")
    if os.getenv("RELEASE_QA_OPERATOR_IDS", "").strip():
        raise HTTPException(409, "Operator access already configured")
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT 1 FROM local_owner").fetchone():
            raise HTTPException(409, "Owner already configured")
        db.execute("INSERT INTO local_owner VALUES (1,?)", (user.id,))
        db.execute("INSERT INTO local_operators VALUES (?)", (user.id,))
    return {"owner": True}


def project(db, project_id, user, write=True):
    p = db.execute("SELECT * FROM projects WHERE id=?", (project_id,)).fetchone()
    if (
        p is None
        or (p["owner"] == user.id and not is_operator(user.id))
        or (
            p["owner"] != user.id
            and (
                write
                or not db.execute(
                    "SELECT 1 FROM clients WHERE project=? AND user=?",
                    (project_id, user.id),
                ).fetchone()
            )
        )
    ):
        raise HTTPException(404, "Project not found")
    return p


class Project(BaseModel):
    name: str = Field(min_length=1, max_length=80, pattern=r"^[a-zA-Z0-9 _.-]+$")


class Journey(BaseModel):
    steps: list[Literal["login", "booking", "confirmation"]]
    booking_time: Literal["09:00", "14:00"]

    @field_validator("steps")
    @classmethod
    def require_journeys(cls, value):
        if len(value) != 3 or set(value) != {"login", "booking", "confirmation"}:
            raise ValueError("All three journeys must occur once")
        return value


DEFAULT = Journey(steps=["login", "booking", "confirmation"], booking_time="14:00")


@router.get("/access")
def access(request: Request, user=Depends(get_current_user)):
    with database() as db:
        owner = (
            db.execute("SELECT 1 FROM local_owner WHERE user=?", (user.id,)).fetchone()
            is not None
        )
        configured = db.execute("SELECT 1 FROM local_owner").fetchone() is not None
    setup_available = (
        local_setup_request(request)
        and not configured
        and not os.getenv("RELEASE_QA_OPERATOR_IDS", "").strip()
    )
    return {
        "operator": is_operator(user.id),
        "owner": owner,
        "setup_available": setup_available,
    }


@router.post("")
def create_project(data: Project, user=Depends(operator)):
    project_id = uuid.uuid4().hex
    with database() as db:
        db.execute(
            "INSERT INTO projects VALUES (?,?,?,?)",
            (project_id, data.name, user.id, DEFAULT.model_dump_json()),
        )
    return {"id": project_id, "name": data.name}


@router.get("")
def list_projects(user=Depends(get_current_user)):
    with database() as db:
        rows = db.execute(
            "SELECT DISTINCT p.id,p.name,p.owner FROM projects p "
            "LEFT JOIN clients c ON p.id=c.project WHERE p.owner=? OR c.user=?",
            (user.id, user.id),
        ).fetchall()
    return [
        {
            "id": r["id"],
            "name": r["name"],
            "role": "operator" if r["owner"] == user.id else "client",
        }
        for r in rows
        if r["owner"] != user.id or is_operator(user.id)
    ]


class InviteAcceptance(BaseModel):
    token: str = Field(min_length=40, max_length=100)


@router.post("/operator-invitation")
def operator_invitation(user=Depends(operator)):
    token = secrets.token_urlsafe(32)
    with database() as db:
        if not db.execute(
            "SELECT 1 FROM local_owner WHERE user=?", (user.id,)
        ).fetchone():
            raise HTTPException(403, "Only the local owner can invite operators")
        digest = hashlib.sha256(token.encode()).hexdigest()
        db.execute(
            "INSERT INTO invitations (digest,project,expires,role) VALUES (?,?,?,?)",
            (digest, "", time.time() + 86400, "operator"),
        )
    return {"token": token, "expires_in_seconds": 86400}


@router.post("/{project_id}/invitations")
def create_invitation(project_id: str, user=Depends(operator)):
    token = secrets.token_urlsafe(32)
    digest = hashlib.sha256(token.encode()).hexdigest()
    with database() as db:
        project(db, project_id, user)
        db.execute(
            "INSERT INTO invitations (digest,project,expires) VALUES (?,?,?)",
            (digest, project_id, time.time() + 86400),
        )
    return {"token": token, "expires_in_seconds": 86400}


@router.post("/accept-invitation")
def accept_invitation(request: InviteAcceptance, user=Depends(get_current_user)):
    digest = hashlib.sha256(request.token.encode()).hexdigest()
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            "SELECT project,role FROM invitations WHERE digest=? AND expires>?",
            (digest, time.time()),
        ).fetchone()
        if row is None:
            raise HTTPException(404, "Invitation invalid or expired")
        db.execute("DELETE FROM invitations WHERE digest=?", (digest,))
        if row["role"] == "operator":
            db.execute("INSERT OR IGNORE INTO local_operators VALUES (?)", (user.id,))
        else:
            db.execute(
                "INSERT OR IGNORE INTO clients VALUES (?,?)", (row["project"], user.id)
            )
    return {"joined": True}


@router.put("/{project_id}/clients/{client_id}")
def add_client(project_id: str, client_id: int, user=Depends(operator)):
    if client_id <= 0 or client_id == user.id:
        raise HTTPException(422, "Invalid client")
    with database() as db:
        project(db, project_id, user)
        db.execute(
            "INSERT OR IGNORE INTO clients VALUES (?,?)", (project_id, client_id)
        )
    return {"added": True}


@router.delete("/{project_id}/clients/{client_id}")
def remove_client(project_id: str, client_id: int, user=Depends(operator)):
    with database() as db:
        project(db, project_id, user)
        db.execute(
            "DELETE FROM clients WHERE project=? AND user=?", (project_id, client_id)
        )
    return {"added": False}


@router.get("/{project_id}/journey")
def get_journey(project_id: str, user=Depends(operator)):
    with database() as db:
        return json.loads(project(db, project_id, user)["journey"])


@router.put("/{project_id}/journey")
def put_journey(project_id: str, journey: Journey, user=Depends(operator)):
    with database() as db:
        project(db, project_id, user)
        db.execute(
            "UPDATE projects SET journey=? WHERE id=?",
            (journey.model_dump_json(), project_id),
        )
    return journey


class FlowStep(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["open", "fill", "click", "verify"]
    target: str | None = Field(default=None, max_length=80)
    value: str | None = Field(default=None, max_length=100)

    @model_validator(mode="after")
    def validate_action(self):
        if self.action == "open" and (
            self.value not in FIXTURES or self.target is not None
        ):
            raise ValueError("Use an approved synthetic route")
        if self.action == "fill" and (not self.target or not self.value):
            raise ValueError("Fill needs a label and a synthetic value")
        if self.action == "click" and (not self.target or self.value is not None):
            raise ValueError("Click needs a button name")
        if self.action == "verify" and (not self.value or self.target is not None):
            raise ValueError("Verify needs text")
        return self


class Flow(BaseModel):
    steps: list[FlowStep] = Field(min_length=2, max_length=20)

    @model_validator(mode="after")
    def validate_sequence(self):
        if self.steps[0].action != "open" or not any(
            x.action == "verify" for x in self.steps
        ):
            raise ValueError("Start with an approved route and include a verification")
        return self


@router.put("/{project_id}/flow")
def put_flow(project_id: str, flow: Flow, user=Depends(operator)):
    with database() as db:
        project(db, project_id, user)
    directory = root() / project_id
    directory.mkdir(exist_ok=True, mode=0o700)
    temporary = directory / (uuid.uuid4().hex + ".tmp")
    temporary.write_text(flow.model_dump_json(exclude_none=True))
    temporary.replace(directory / "flow.json")
    return flow.model_dump(exclude_none=True)


@router.get("/{project_id}/flow")
def get_flow(project_id: str, user=Depends(operator)):
    with database() as db:
        project(db, project_id, user)
    path = root() / project_id / "flow.json"
    if not path.exists():
        return {"steps": []}
    return Flow.model_validate_json(path.read_text()).model_dump(exclude_none=True)


def execute(stage, booking_time, steps, flow=None):
    try:
        if flow is None:
            run(stage, booking_time=booking_time, steps=steps)
        else:
            run_flow(stage, flow)
    except Exception:
        (stage / "failed").touch()


@router.post("/{project_id}/runs")
def create_run(project_id: str, user=Depends(operator)):
    with database() as db:
        p = project(db, project_id, user)
        journey = Journey.model_validate_json(p["journey"])
        flow_path = root() / project_id / "flow.json"
        flow = (
            Flow.model_validate_json(flow_path.read_text()).model_dump(
                exclude_none=True
            )["steps"]
            if flow_path.exists()
            else None
        )
        run_id = uuid.uuid4().hex
        stage = deploy(root() / project_id, run_id)
        (stage / "journey.json").write_text(journey.model_dump_json())
        db.execute("INSERT INTO runs(id,project) VALUES (?,?)", (run_id, project_id))
    threading.Thread(
        target=execute,
        args=(stage, journey.booking_time, journey.steps, flow),
        daemon=True,
    ).start()
    return {"id": run_id, "status": "RUNNING"}


def run_record(db, project_id, run_id, user):
    p = project(db, project_id, user, write=False)
    r = db.execute(
        "SELECT * FROM runs WHERE id=? AND project=?", (run_id, project_id)
    ).fetchone()
    if not r or (p["owner"] != user.id and not r["approved"]):
        raise HTTPException(404, "Run not found")
    return r


def report(project_id, run_id):
    path = root() / project_id / run_id / "slack.json"
    if not path.is_file():
        return {
            "id": run_id,
            "status": "BLOCKED" if (path.parent / "failed").exists() else "RUNNING",
        }
    data = json.loads(path.read_text())
    return {
        "id": run_id,
        "status": data["text"].split(" · ")[0],
        "checks": data["checks"],
    }


@router.get("/{project_id}/results")
def results(project_id: str, user=Depends(get_current_user)):
    with database() as db:
        p = project(db, project_id, user, write=False)
        records = db.execute(
            "SELECT * FROM runs WHERE project=?"
            + ("" if p["owner"] == user.id else " AND approved=1"),
            (project_id,),
        ).fetchall()
    return [{**report(project_id, r["id"]), "approved": bool(r["approved"])} for r in records]


@router.put("/{project_id}/runs/{run_id}/approve")
def approve(project_id: str, run_id: str, user=Depends(operator)):
    with database() as db:
        project(db, project_id, user)
        run_record(db, project_id, run_id, user)
        if not (root() / project_id / run_id / "slack.json").is_file():
            raise HTTPException(409, "Run is not complete")
        db.execute(
            "UPDATE runs SET approved=1 WHERE id=? AND project=?", (run_id, project_id)
        )
    return {"approved": True}


@router.get("/{project_id}/runs/{run_id}/evidence/{filename}")
def evidence(
    project_id: str, run_id: str, filename: str, user=Depends(get_current_user)
):
    with database() as db:
        run_record(db, project_id, run_id, user)
    r = report(project_id, run_id)
    if not re.fullmatch(
        r"[0-9]+-(login|booking|confirmation|flow)\.png", filename
    ) or filename not in {x["proof"] for x in r.get("checks", [])}:
        raise HTTPException(404, "Not found")
    p = root() / project_id / run_id / filename
    if not p.is_file() or p.is_symlink():
        raise HTTPException(404, "Not found")
    return FileResponse(
        p, media_type="image/png", headers={"Cache-Control": "no-store"}
    )
