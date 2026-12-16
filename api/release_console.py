"""Operator-only local synthetic release QA console."""

import fcntl
import json
import os
import re
import threading
import time
import uuid
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from release_qa import DEMO, EXPECTED, deploy, run

from .auth import get_current_user

router = APIRouter(prefix="/release-qa")


class Config(BaseModel):
    project: str = Field(
        default="Demo project",
        min_length=1,
        max_length=80,
        pattern=r"^[a-zA-Z0-9 _.-]+$",
    )
    scenario: Literal["normal", "intermittent", "repeat", "missing", "blocked"] = (
        "normal"
    )
    retry_limit: Literal[0, 1] = 1
    booking_time: Literal["09:00", "14:00"] = "14:00"


def operator(user=Depends(get_current_user)):
    allowed = {
        x.strip().casefold()
        for x in os.getenv("RELEASE_QA_OPERATOR_IDS", "").split(",")
        if x.strip()
    }
    if str(user.id) not in allowed:
        from .qa_projects import is_operator

        if not is_operator(user.id):
            raise HTTPException(403, "Operator access required")
    return user


def home(user):
    base = Path(os.getenv("RELEASE_QA_HOME", "qa-console-data")).resolve()
    path = base / str(int(user.id))
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    return path


def config_for(user):
    path = home(user) / "config.json"
    return Config.model_validate_json(path.read_text()) if path.exists() else Config()


@router.get("/config")
def get_config(user=Depends(operator)):
    return config_for(user)


@router.put("/config")
def save_config(config: Config, user=Depends(operator)):
    path = home(user) / "config.json"
    tmp = path.with_name(f"{uuid.uuid4().hex}.tmp")
    tmp.write_text(config.model_dump_json())
    tmp.replace(path)
    return config


def stage_for(user, build):
    if not re.fullmatch(r"[0-9a-f]{32}", build):
        raise HTTPException(404, "Run not found")
    path = home(user) / "runs" / build
    if not path.is_dir():
        raise HTTPException(404, "Run not found")
    return path


def execute(stage, retry_limit, booking_time):
    try:
        run(stage, retry_limit=retry_limit, booking_time=booking_time)
    except Exception:
        (stage / "failed").write_text("Run could not complete")


class RunRequest(BaseModel):
    id: str = Field(pattern=r"^[0-9a-f]{32}$")


@router.post("/runs", status_code=202)
def start_run(request: RunRequest, user=Depends(operator)):
    root = home(user) / "runs"
    root.mkdir(exist_ok=True)
    with (root / ".start-lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        stage = root / request.id
        if stage.exists():
            return {"id": request.id, "status": describe(stage)["status"]}
        config = config_for(user)
        stage = deploy(root, request.id, config.scenario)
        (stage / "config.json").write_text(config.model_dump_json())
        threading.Thread(
            target=execute,
            args=(stage, config.retry_limit, config.booking_time),
            daemon=True,
        ).start()
        return {"id": request.id, "status": "RUNNING"}


def describe(stage):
    report = stage / "slack.json"
    if report.exists():
        data = json.loads(report.read_text())
        return {
            "id": stage.name,
            "status": data["text"].split(" · ")[0],
            "report": data,
            "config": json.loads((stage / "config.json").read_text()),
        }
    return {
        "id": stage.name,
        "status": (
            "BLOCKED"
            if (stage / "failed").exists()
            or time.time() - (stage / "config.json").stat().st_mtime > 45
            else "RUNNING"
        ),
        "config": json.loads((stage / "config.json").read_text()),
    }


@router.get("/runs")
def list_runs(user=Depends(operator)):
    root = home(user) / "runs"
    if not root.exists():
        return []
    return [
        describe(p)
        for p in sorted(root.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True)
        if p.is_dir()
        and re.fullmatch(r"[0-9a-f]{32}", p.name)
        and (p / "config.json").exists()
    ]


@router.get("/runs/{build}")
def get_run(build: str, user=Depends(operator)):
    return describe(stage_for(user, build))


@router.get("/runs/{build}/evidence/{filename}")
def evidence(build: str, filename: str, user=Depends(operator)):
    stage = stage_for(user, build)
    report = stage / "slack.json"
    if not report.exists() or filename not in {
        row["proof"] for row in json.loads(report.read_text())["checks"]
    }:
        raise HTTPException(404, "Evidence not found")
    path = stage / filename
    if not path.is_file() or path.is_symlink():
        raise HTTPException(404, "Evidence not found")
    return FileResponse(
        path, media_type="image/png", headers={"Cache-Control": "no-store"}
    )


class ShareRequest(BaseModel):
    client_id: int = Field(gt=0)


def grant_path(stage, client_id):
    return stage / f"client-{int(client_id)}.grant"


@router.put("/runs/{build}/share")
def share_run(build: str, request: ShareRequest, user=Depends(operator)):
    stage = stage_for(user, build)
    if not (stage / "slack.json").is_file():
        raise HTTPException(409, "Run is not complete")
    if (
        not (stage / "index.html").is_file()
        or (stage / "index.html").read_bytes() != DEMO.read_bytes()
    ):
        raise HTTPException(409, "Only the bundled synthetic demo can be shared")
    grant_path(stage, request.client_id).touch(mode=0o600)
    return {"shared": True}


@router.delete("/runs/{build}/share/{client_id}")
def revoke_share(build: str, client_id: int, user=Depends(operator)):
    if client_id <= 0:
        raise HTTPException(404, "Not found")
    grant_path(stage_for(user, build), client_id).unlink(missing_ok=True)
    return {"shared": False}


def shared_stage(owner_id, build, user):
    if owner_id <= 0 or not re.fullmatch(r"[0-9a-f]{32}", build):
        raise HTTPException(404, "Not found")
    base = Path(os.getenv("RELEASE_QA_HOME", "qa-console-data")).resolve()
    stage = base / str(owner_id) / "runs" / build
    if (
        not stage.is_dir()
        or not grant_path(stage, user.id).is_file()
        or not (stage / "slack.json").is_file()
    ):
        raise HTTPException(404, "Not found")
    return stage


def client_report(stage, owner_id):
    data = json.loads((stage / "slack.json").read_text())
    config = json.loads((stage / "config.json").read_text())
    checks = []
    for row in data["checks"]:
        journey = row.get("journey")
        if journey not in EXPECTED:
            continue
        actual = row.get("actual")
        if actual not in (
            *EXPECTED.values(),
            "Reserved 09:00",
            "Unavailable",
            "unknown",
        ):
            actual = "unknown"
        proof = row.get("proof", "")
        if not re.fullmatch(r"[0-9]+-(login|booking|confirmation)\.png", proof):
            continue
        expected = (
            f"Reserved {config.get('booking_time', '14:00')}"
            if journey == "booking"
            else EXPECTED[journey]
        )
        checks.append(
            {
                "journey": journey,
                "expected": expected,
                "actual": actual,
                "passed": actual == expected,
                "proof": proof,
            }
        )
    status = data["text"].split(" · ")[0]
    if status not in {
        "PASS",
        "BLOCKED",
        "INTERMITTENT",
        "REPRODUCIBLE FAILURE",
        "NEEDS REVIEW",
    }:
        status = "NEEDS REVIEW"
    return {
        "owner_id": owner_id,
        "id": stage.name,
        "project": config["project"],
        "status": status,
        "checks": checks,
    }


@router.get("/shared")
def shared_list(user=Depends(get_current_user)):
    base = Path(os.getenv("RELEASE_QA_HOME", "qa-console-data")).resolve()
    if not base.exists():
        return []
    results = []
    for owner in base.iterdir():
        if not owner.name.isdecimal() or not (owner / "runs").is_dir():
            continue
        for stage in (owner / "runs").iterdir():
            if (
                re.fullmatch(r"[0-9a-f]{32}", stage.name)
                and grant_path(stage, user.id).is_file()
                and (stage / "slack.json").is_file()
            ):
                results.append(client_report(stage, int(owner.name)))
    return results


@router.get("/shared/{owner_id}/{build}")
def shared_run(owner_id: int, build: str, user=Depends(get_current_user)):
    return client_report(shared_stage(owner_id, build, user), owner_id)


@router.get("/shared/{owner_id}/{build}/evidence/{filename}")
def shared_evidence(
    owner_id: int, build: str, filename: str, user=Depends(get_current_user)
):
    stage = shared_stage(owner_id, build, user)
    data = json.loads((stage / "slack.json").read_text())
    if not re.fullmatch(
        r"[0-9]+-(login|booking|confirmation)\.png", filename
    ) or filename not in {r["proof"] for r in data["checks"]}:
        raise HTTPException(404, "Not found")
    path = stage / filename
    if not path.is_file() or path.is_symlink():
        raise HTTPException(404, "Not found")
    return FileResponse(
        path, media_type="image/png", headers={"Cache-Control": "no-store"}
    )
