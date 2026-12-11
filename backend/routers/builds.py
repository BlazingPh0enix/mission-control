"""Builds: save / list / load / outcome, scoped to the caller (phase 4)."""
from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field

from backend.auth import current_user
from kerbal_copilot.models import Build, BuildReport
from kerbal_copilot.tools.delta_v import evaluate

router = APIRouter(prefix="/builds", tags=["builds"])


class BuildIn(BaseModel):
    build: dict
    report: dict | None = None
    name: str | None = Field(default=None, max_length=80)


class OutcomeIn(BaseModel):
    status: str = Field(pattern="^(draft|flown|retired)$")
    outcome: str = Field(default="", max_length=500)


def _user_db(request: Request):
    return request.app.state.user_db


def _db(request: Request):
    return request.app.state.parts_db


@router.post("", status_code=status.HTTP_201_CREATED)
def save_build(request: Request, body: BuildIn,
               uid: int = Depends(current_user)) -> dict:
    try:
        build = Build.model_validate(body.build)
        report = BuildReport.model_validate(body.report) if body.report else None
    except Exception as exc:  # invalid part names / schema → back to the caller
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc
    build_id = _user_db(request).save_build(build, report, body.name, user_id=uid)
    return {"id": build_id}


@router.get("")
def list_builds(request: Request, uid: int = Depends(current_user)) -> list[dict]:
    return _user_db(request).list_builds(user_id=uid)


@router.get("/{build_id}")
def load_build(request: Request, build_id: int,
               uid: int = Depends(current_user)) -> dict:
    try:
        build, report = _user_db(request).load_build(build_id, user_id=uid)
    except KeyError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Build not found") from exc
    return {"build": build.model_dump(),
            "report": report.model_dump() if report else None}


@router.post("/{build_id}/outcome")
def set_outcome(request: Request, build_id: int, body: OutcomeIn,
                uid: int = Depends(current_user)) -> dict:
    try:
        _user_db(request).set_outcome(build_id, body.status, body.outcome, user_id=uid)
    except KeyError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Build not found") from exc
    return {"ok": True}


@router.post("/evaluate")
def evaluate_build(request: Request, body: BuildIn) -> dict:
    """Evaluate a build without saving it (the viewer's evaluate button)."""
    try:
        build = Build.model_validate(body.build)
        return evaluate(build, _db(request)).model_dump()
    except Exception as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc
