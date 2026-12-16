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
from release_qa.flows import FIXTURES, run_flow, run_suite
from release_qa.agentic import compile_scripts
from release_qa.brief_planner import PlanningError, plan_brief
from release_qa.provider_config import ProviderDisabled, ProviderUnavailable, build_planner
from release_qa.client_projection import project_report, PublicationDenied
from release_qa import omniflow_demo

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
    db.execute("CREATE TABLE IF NOT EXISTS restricted_projects (project TEXT PRIMARY KEY, revision INTEGER NOT NULL DEFAULT 0, suite TEXT)")
    if "demo_kind" not in {r["name"] for r in db.execute("PRAGMA table_info(restricted_projects)")}:
        try:
            db.execute("ALTER TABLE restricted_projects ADD COLUMN demo_kind TEXT NOT NULL DEFAULT 'booking'")
        except sqlite3.OperationalError as exc:
            if "duplicate column" not in str(exc): raise
    db.execute("CREATE TABLE IF NOT EXISTS restricted_runs (run TEXT PRIMARY KEY, project TEXT NOT NULL, revision INTEGER NOT NULL, suite TEXT NOT NULL, published TEXT)")
    db.execute("CREATE TABLE IF NOT EXISTS agentic_plans (project TEXT PRIMARY KEY, approved_revision INTEGER, approved_suite TEXT, scripts TEXT)")
    if "generation" not in {r["name"] for r in db.execute("PRAGMA table_info(agentic_plans)")}:
        try:
            db.execute("ALTER TABLE agentic_plans ADD COLUMN generation TEXT")
        except sqlite3.OperationalError as exc:
            if "duplicate column" not in str(exc):
                raise
    if "planner" not in {r["name"] for r in db.execute("PRAGMA table_info(agentic_plans)")}:
        try:
            db.execute("ALTER TABLE agentic_plans ADD COLUMN planner TEXT NOT NULL DEFAULT 'simulated'")
        except sqlite3.OperationalError as exc:
            if "duplicate column" not in str(exc):
                raise
    if "reviewed" not in {r["name"] for r in db.execute("PRAGMA table_info(restricted_runs)")}:
        try:
            db.execute("ALTER TABLE restricted_runs ADD COLUMN reviewed TEXT")
        except sqlite3.OperationalError as exc:
            if "duplicate column" not in str(exc):
                raise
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
    mode: Literal["demo", "restricted_fixture", "omniflow_fixture"] = "demo"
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
        if data.mode in ("restricted_fixture", "omniflow_fixture"):
            db.execute("INSERT INTO restricted_projects(project,demo_kind) VALUES (?,?)", (project_id, 'omniflow' if data.mode == 'omniflow_fixture' else 'booking'))
    return {"id": project_id, "name": data.name, "mode": data.mode}


@router.get("")
def list_projects(user=Depends(get_current_user)):
    with database() as db:
        rows = db.execute(
            "SELECT DISTINCT p.id,p.name,p.owner, CASE WHEN rp.project IS NULL THEN 'demo' WHEN rp.demo_kind='omniflow' THEN 'omniflow_fixture' ELSE 'restricted_fixture' END AS mode FROM projects p "
            "LEFT JOIN restricted_projects rp ON rp.project=p.id "
            "LEFT JOIN clients c ON p.id=c.project WHERE p.owner=? OR c.user=?",
            (user.id, user.id),
        ).fetchall()
    return [
        {
            "id": r["id"],
            "name": r["name"],
            "role": "operator" if r["owner"] == user.id else "client",
            "mode": r["mode"],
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
            self.value not in {*FIXTURES, '/omniflow'} or self.target is not None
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


class SuiteJourney(Flow):
    name: str = Field(min_length=1, max_length=60, pattern=r"^[a-zA-Z0-9 _.-]+$")
    safe_retry: bool = False


class Suite(BaseModel):
    journeys: list[SuiteJourney] = Field(min_length=3, max_length=3)


@router.put("/{project_id}/suite")
def put_suite(project_id: str, suite: Suite, user=Depends(operator)):
    with database() as db:
        project(db, project_id, user)
        restricted = db.execute("SELECT demo_kind FROM restricted_projects WHERE project=?", (project_id,)).fetchone()
        if restricted:
            names = [j.name for j in suite.journeys]
            if len(set(names)) != 3 or any(sum(step.action == "verify" for step in j.steps) != 1 or j.steps[-1].action != "verify" or any(step.action == "open" for step in j.steps[1:]) for j in suite.journeys):
                raise HTTPException(422, "Three distinct journeys with one assertion each are required")
            if restricted['demo_kind'] == 'omniflow':
                try: omniflow_demo.validate_plan(suite.model_dump(exclude_none=True))
                except ValueError: raise HTTPException(422, "Invalid OmniFlow demo plan") from None
            elif any(step.action == 'open' and step.value == '/omniflow' for journey in suite.journeys for step in journey.steps):
                raise HTTPException(422, "Use an approved synthetic route")
            db.execute("UPDATE restricted_projects SET revision=revision+1,suite=? WHERE project=?", (suite.model_dump_json(exclude_none=True), project_id))
            return suite.model_dump(exclude_none=True)
    directory = root() / project_id
    directory.mkdir(exist_ok=True, mode=0o700)
    temporary = directory / (uuid.uuid4().hex + ".tmp")
    temporary.write_text(suite.model_dump_json(exclude_none=True))
    temporary.replace(directory / "suite.json")
    return suite.model_dump(exclude_none=True)


@router.get("/{project_id}/suite")
def get_suite(project_id: str, user=Depends(operator)):
    with database() as db:
        project(db, project_id, user)
        restricted = db.execute("SELECT suite FROM restricted_projects WHERE project=?", (project_id,)).fetchone()
        if restricted is not None:
            return Suite.model_validate_json(restricted["suite"]).model_dump(exclude_none=True) if restricted["suite"] else {"journeys": []}
    path = root() / project_id / "suite.json"
    return Suite.model_validate_json(path.read_text()).model_dump(exclude_none=True) if path.exists() else {"journeys": []}


class PlanBrief(BaseModel):
    model_config = ConfigDict(extra="forbid")
    brief: str = Field(min_length=1, max_length=1000)
    provider: Literal["fixture", "openai", "groq"] = "fixture"


def planner_for(name):
    try:
        return build_planner(name)
    except ProviderDisabled:
        raise HTTPException(403, "Real planner is disabled") from None
    except ProviderUnavailable:
        raise HTTPException(503, "Real planner is not configured") from None


class PlanApproval(BaseModel):
    revision: int = Field(ge=0)


@router.get('/{project_id}/execution-capability')
def execution_capability(project_id: str, user=Depends(operator)):
    with database() as db:
        project(db, project_id, user)
        row = db.execute('SELECT demo_kind FROM restricted_projects WHERE project=?', (project_id,)).fetchone()
        if not row or row['demo_kind'] != 'omniflow':
            raise HTTPException(404, 'Not found')
    return {'available': bool(omniflow_demo.boundary_verified())}


@router.post("/{project_id}/agent-plan/propose")
def propose_agent_plan(project_id: str, request: PlanBrief, user=Depends(operator)):
    generation = uuid.uuid4().hex
    with database() as db:
        project(db, project_id, user)
        state = db.execute("SELECT revision,demo_kind FROM restricted_projects WHERE project=?", (project_id,)).fetchone()
        if not state:
            raise HTTPException(404, "Restricted fixture project required")
        revision = state["revision"]
        db.execute("INSERT INTO agentic_plans(project,generation) VALUES (?,?) ON CONFLICT(project) DO UPDATE SET approved_revision=NULL, approved_suite=NULL, scripts=NULL,generation=excluded.generation", (project_id,generation))
    try:
        provider = planner_for(request.provider)
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(503, "Planner unavailable") from None
    try:
        suite = plan_brief(request.brief, provider)
    except PlanningError as exc:
        message = str(exc)
        if message == "Unsupported synthetic brief":
            raise HTTPException(422, "Choose a supported synthetic brief") from None
        raise HTTPException(503, "Planner unavailable or response rejected") from None
    label = "simulated" if request.provider == "fixture" else request.provider
    with database() as db:
        project(db, project_id, user)
        updated = db.execute("UPDATE agentic_plans SET planner=?,generation=NULL WHERE project=? AND generation=? AND EXISTS (SELECT 1 FROM restricted_projects WHERE project=? AND revision=?)", (label, project_id, generation, project_id, revision))
        if updated.rowcount != 1:
            raise HTTPException(409, "A newer proposal replaced this request")
    return {"planner": label, "message": "Fixture planner used the selected synthetic brief." if label == "simulated" else "Model proposal validated against the synthetic fixture contract.", "suite": suite}


@router.get("/{project_id}/agent-plan")
def get_agent_plan(project_id: str, user=Depends(operator)):
    with database() as db:
        project(db, project_id, user)
        state = db.execute("SELECT p.revision,p.suite,a.approved_revision,a.scripts,a.planner,a.generation FROM restricted_projects p JOIN agentic_plans a ON a.project=p.project WHERE p.project=?", (project_id,)).fetchone()
        if not state:
            return {"enabled": False}
        approved = state["generation"] is None and state["approved_revision"] is not None and state["approved_revision"] == state["revision"]
        return {"enabled": True, "planner": state["planner"], "revision": state["revision"], "approved": approved, "pending": state["generation"] is not None, "scripts": json.loads(state["scripts"]) if approved else []}


@router.post("/{project_id}/agent-plan/approve")
def approve_agent_plan(project_id: str, request: PlanApproval, user=Depends(operator)):
    with database() as db:
        project(db, project_id, user)
        db.execute("BEGIN IMMEDIATE")
        state = db.execute("SELECT p.revision,p.suite,p.demo_kind,a.generation FROM restricted_projects p JOIN agentic_plans a ON a.project=p.project WHERE p.project=?", (project_id,)).fetchone()
        if not state or state["generation"] is not None or not state["suite"] or state["revision"] != request.revision:
            raise HTTPException(409, "Plan changed or is not saved")
        suite = Suite.model_validate_json(state["suite"]).model_dump(exclude_none=True)
        if state['demo_kind'] == 'omniflow':
            try: omniflow_demo.validate_plan(suite)
            except ValueError: raise HTTPException(422, 'Invalid OmniFlow demo plan') from None
        elif any(step.action == "open" and step.value != "/booking" for journey in Suite.model_validate(suite).journeys for step in journey.steps):
            raise HTTPException(422, "Only the bundled booking fixture is supported")
        scripts = omniflow_demo.compile_scripts(suite) if state['demo_kind'] == 'omniflow' else compile_scripts(suite)
        db.execute("UPDATE agentic_plans SET approved_revision=?,approved_suite=?,scripts=? WHERE project=?", (state["revision"], state["suite"], json.dumps(scripts), project_id))
        return {"approved": True, "scripts": scripts, "execution": "structured fixture runner; scripts are not executed"}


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


def execute(stage, booking_time, steps, flow=None, suite=None, demo_kind=None):
    try:
        if demo_kind == 'omniflow':
            omniflow_demo.run_suite(stage, suite)
        elif suite is not None:
            run_suite(stage, suite)
        elif flow is None:
            run(stage, booking_time=booking_time, steps=steps)
        else:
            run_flow(stage, flow)
    except Exception:
        (stage / "failed").touch()


@router.post("/{project_id}/runs")
def create_run(project_id: str, user=Depends(operator)):
    with database() as db:
        p = project(db, project_id, user)
        db.execute("BEGIN IMMEDIATE")
        journey = Journey.model_validate_json(p["journey"])
        flow_path = root() / project_id / "flow.json"
        flow = (
            Flow.model_validate_json(flow_path.read_text()).model_dump(
                exclude_none=True
            )["steps"]
            if flow_path.exists()
            else None
        )
        restricted = db.execute("SELECT * FROM restricted_projects WHERE project=?", (project_id,)).fetchone()
        suite_path = root() / project_id / "suite.json"
        if restricted is not None:
            if not restricted["suite"]:
                raise HTTPException(409, "Save a suite before running")
            agent = db.execute("SELECT * FROM agentic_plans WHERE project=?", (project_id,)).fetchone()
            if restricted['demo_kind'] == 'omniflow' and not agent:
                raise HTTPException(409, 'Approve the current test plan before running')
            if agent and (agent["generation"] is not None or agent["approved_revision"] != restricted["revision"] or agent["approved_suite"] != restricted["suite"] or not agent["scripts"]):
                raise HTTPException(409, "Approve the current test plan before running")
            if agent:
                approved_suite = Suite.model_validate_json(agent["approved_suite"]).model_dump(exclude_none=True)
                compiled = omniflow_demo.compile_scripts(approved_suite) if restricted['demo_kind'] == 'omniflow' else compile_scripts(approved_suite)
                if compiled != json.loads(agent["scripts"]):
                    raise HTTPException(409, "Compiled plan is invalid")
                suite = approved_suite["journeys"]
            else:
                suite = Suite.model_validate_json(restricted["suite"]).model_dump(exclude_none=True)["journeys"]
        else:
            suite = Suite.model_validate_json(suite_path.read_text()).model_dump(exclude_none=True)["journeys"] if suite_path.exists() else None
        demo_kind = restricted['demo_kind'] if restricted is not None else None
        if demo_kind == 'omniflow' and not omniflow_demo.boundary_verified():
            raise HTTPException(409, 'OmniFlow isolation boundary not verified')
        run_id = uuid.uuid4().hex
        stage = deploy(root() / project_id, run_id)
        (stage / "journey.json").write_text(journey.model_dump_json())
        db.execute("INSERT INTO runs(id,project) VALUES (?,?)", (run_id, project_id))
        if restricted is not None:
            db.execute("INSERT INTO restricted_runs(run,project,revision,suite) VALUES (?,?,?,?)", (run_id, project_id, restricted["revision"], restricted["suite"]))
    threading.Thread(
        target=execute,
        args=(stage, journey.booking_time, journey.steps, flow, suite, demo_kind),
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


def restricted_projection(db, project_id, run_id):
    row = db.execute(
        "SELECT r.suite,r.revision,p.revision AS current_revision FROM restricted_runs r "
        "JOIN restricted_projects p ON p.project=r.project WHERE r.run=? AND r.project=?",
        (run_id, project_id),
    ).fetchone()
    if not row or row["revision"] != row["current_revision"]:
        raise HTTPException(409, "Run is stale or unavailable")
    try:
        suite = Suite.model_validate_json(row["suite"]).model_dump(exclude_none=True)["journeys"]
        stage = root() / project_id / run_id
        payload = json.loads((stage / "slack.json").read_text())
        status = payload["text"].split(" · ")[0]
        checks = payload["checks"]
        if not isinstance(checks, list) or len(checks) not in (3, 4):
            raise ValueError("Incomplete checks")
        for index, (item, journey) in enumerate(zip(checks[:3], suite, strict=True)):
            if item["journey"] != journey["name"] or type(item["attempt"]) is not int or item["attempt"] != 1 or type(item["passed"]) is not bool:
                raise ValueError("Invalid check")
        failed = [i for i, item in enumerate(checks[:3]) if not item["passed"]]
        retry = checks[3] if len(checks) == 4 else None
        if retry is not None:
            if len(failed) != 1 or not suite[failed[0]]["safe_retry"] or retry["journey"] != suite[failed[0]]["name"] or type(retry["attempt"]) is not int or retry["attempt"] != 2 or type(retry["passed"]) is not bool:
                raise ValueError("Invalid retry")
        expected = ("PASS" if not failed and retry is None else
                    "NEEDS REVIEW" if failed and retry is None else
                    "INTERMITTENT" if retry and retry["passed"] else
                    "REPRODUCIBLE FAILURE" if retry else "INVALID")
        if status != expected:
            raise ValueError("Invalid verdict")
        for index, item in enumerate(checks):
            proof = item["proof"]
            if proof != f"{index}-flow.png":
                raise ValueError("Invalid evidence")
            path = stage / proof
            if path.is_symlink() or not path.is_file():
                raise ValueError("Missing evidence")
            with path.open("rb") as image:
                if image.read(8) != b"\x89PNG\r\n\x1a\n":
                    raise ValueError("Invalid evidence")
            if type(item["elapsed_ms"]) is not int or not 0 <= item["elapsed_ms"] <= 30000:
                raise ValueError("Invalid duration")
        plan = {"id": run_id, "build_id": run_id, "journeys": [{"id": f"j{i}", "name": j["name"]} for i,j in enumerate(suite)]}
        results = []
        for i, item in enumerate(checks[:3]):
            again = retry if failed == [i] else None
            if item["passed"]:
                outcome, reason = "PASS", "ASSERTIONS_PASSED"
            elif again is None:
                outcome, reason = "NEEDS_REVIEW", "ASSERTION_FAILED"
            elif again["passed"]:
                outcome, reason = "INTERMITTENT", "PASSED_ON_RETRY"
            else:
                outcome, reason = "REPRODUCIBLE_FAILURE", "ASSERTION_FAILED_TWICE"
            elapsed = item["elapsed_ms"] + (again["elapsed_ms"] if again else 0)
            results.append({"id": f"j{i}", "outcome": outcome, "reason": reason, "attempts": 2 if again else 1, "elapsed_ms": elapsed})
        sensitive = [step["value"] for journey in suite for step in journey["steps"] if step["action"] == "fill"]
        return project_report(plan, {"plan_id": run_id, "approved": True, "journeys": results}, sensitive_values=sensitive)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, PublicationDenied):
        raise HTTPException(409, "Run requires complete, consistent evidence") from None


@router.get("/{project_id}/restricted-runs")
def restricted_runs(project_id: str, user=Depends(operator)):
    with database() as db:
        project(db, project_id, user)
        current = db.execute("SELECT revision FROM restricted_projects WHERE project=?", (project_id,)).fetchone()
        if current is None:
            raise HTTPException(404, "Not found")
        rows = db.execute("SELECT run,revision,reviewed,published FROM restricted_runs WHERE project=? ORDER BY rowid DESC", (project_id,)).fetchall()
        output = []
        for row in rows:
            stage = root() / project_id / row["run"]
            if row["revision"] != current["revision"]:
                status = "STALE"
            elif row["published"]:
                status = "PUBLISHED"
            elif not (stage / "slack.json").is_file() and not (stage / "failed").exists():
                status = "RUNNING"
            else:
                try:
                    projection = restricted_projection(db, project_id, row["run"])
                    status = "REVIEWED" if row["reviewed"] and json.loads(row["reviewed"]) == projection else "READY"
                except (HTTPException, ValueError, TypeError):
                    status = "BLOCKED"
            output.append({"id": row["run"], "status": status})
        return output


@router.get("/{project_id}/restricted-review/{run_id}")
def restricted_review(project_id: str, run_id: str, user=Depends(operator)):
    with database() as db:
        project(db, project_id, user)
        return restricted_projection(db, project_id, run_id)


@router.put("/{project_id}/restricted-review/{run_id}")
def record_restricted_review(project_id: str, run_id: str, user=Depends(operator)):
    with database() as db:
        project(db, project_id, user)
        db.execute("BEGIN IMMEDIATE")
        projection = restricted_projection(db, project_id, run_id)
        db.execute("UPDATE restricted_runs SET reviewed=? WHERE run=? AND project=?", (json.dumps(projection), run_id, project_id))
        return projection


@router.get("/{project_id}/restricted-results")
def restricted_results(project_id: str, user=Depends(get_current_user)):
    with database() as db:
        project(db, project_id, user, write=False)
        if not db.execute("SELECT 1 FROM restricted_projects WHERE project=?", (project_id,)).fetchone():
            raise HTTPException(404, "Not found")
        rows = db.execute("SELECT r.published FROM restricted_runs r JOIN restricted_projects p ON p.project=r.project WHERE r.project=? AND r.revision=p.revision AND r.published IS NOT NULL", (project_id,)).fetchall()
        return [json.loads(row["published"]) for row in rows]


@router.get("/{project_id}/results")
def results(project_id: str, user=Depends(get_current_user)):
    with database() as db:
        p = project(db, project_id, user, write=False)
        if db.execute("SELECT 1 FROM restricted_projects WHERE project=?", (project_id,)).fetchone():
            raise HTTPException(404, "Not found")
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
        restricted = db.execute("SELECT 1 FROM restricted_projects WHERE project=?", (project_id,)).fetchone()
        if restricted:
            db.execute("BEGIN IMMEDIATE")
            projection = restricted_projection(db, project_id, run_id)
            reviewed = db.execute("SELECT reviewed FROM restricted_runs WHERE run=? AND project=?", (run_id, project_id)).fetchone()
            if not reviewed or not reviewed["reviewed"] or json.loads(reviewed["reviewed"]) != projection:
                raise HTTPException(409, "Review the current report before sharing")
            db.execute("UPDATE restricted_runs SET published=? WHERE run=? AND project=?", (json.dumps(projection), run_id, project_id))
            db.execute("UPDATE runs SET approved=1 WHERE id=? AND project=?", (run_id, project_id))
            return {"approved": True}
        stage = root() / project_id / run_id
        try:
            data = json.loads((stage / "slack.json").read_text())
            checks = data.get("checks")
            if data.get("text", "").split(" · ")[0] in ("BLOCKED", "RUNNING") or not isinstance(checks, list) or not checks:
                raise ValueError("Report has no publishable evidence")
            for check in checks:
                proof = check.get("proof", "")
                if not isinstance(proof, str) or not re.fullmatch(r"[0-9]+-(login|booking|confirmation|flow)\.png", proof):
                    raise ValueError("Invalid evidence reference")
                path = stage / proof
                if path.is_symlink() or not path.is_file():
                    raise ValueError("Missing evidence")
                with path.open("rb") as image:
                    if image.read(8) != b"\x89PNG\r\n\x1a\n":
                        raise ValueError("Invalid evidence")
        except (OSError, ValueError, TypeError, AttributeError):
            raise HTTPException(409, "Report requires valid evidence before sharing")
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
        if db.execute("SELECT 1 FROM restricted_projects WHERE project=?", (project_id,)).fetchone():
            raise HTTPException(404, "Not found")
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
