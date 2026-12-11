"""Render: part geometry JSON for the 3D ship viewer (phase 5).

No meshes exist for KSP parts, so the viewer consumes parametric geometry:
diameters from the part's bulkhead size, lengths estimated per role (tanks from
their fuel volume). The client only positions and draws what this returns.
"""
import math

from fastapi import APIRouter, Depends, HTTPException, Request

from backend.auth import current_user
from kerbal_copilot.models import Build

router = APIRouter(prefix="/render", tags=["render"])

DIAMETER_M = {"size0": 0.625, "size1": 1.25, "size1p5": 1.875, "size2": 2.5,
              "size3": 3.75, "size4": 5.0}
# Fixed lengths (m) for non-tank roles, scaled by diameter/1.25
_ROLE_LENGTH = {"engine": 0.9, "command": 0.7, "decoupler": 0.12, "parachute": 0.3,
                "power": 0.4, "science": 0.4}


def _role(part) -> str:
    for role in ("command", "engine", "decoupler", "parachute", "tank", "power",
                 "science"):
        if role in part.roles:
            return role
    return "other"


def _part_geometry(part, qty: int) -> dict:
    role = _role(part)
    dia = DIAMETER_M.get(part.size or "", 1.25)
    radius = dia / 2
    fuel_l = sum(part.resources.values())
    if role == "tank" and fuel_l > 0:
        length = fuel_l / 1000 / (math.pi * radius * radius)  # L → m³
        length = max(0.25, min(5.0, length))
    elif role in _ROLE_LENGTH:
        length = _ROLE_LENGTH[role] * max(0.6, dia / 1.25)
    else:
        length = max(0.25, 0.5 * dia / 1.25)
    return {
        "name": part.name, "title": part.title or part.name, "role": role,
        "size": part.size or "size1", "diameter_m": dia, "length_m": round(length, 3),
        "mass_t": part.mass_t, "qty": qty,
        "fuel_l": fuel_l if role == "tank" else 0.0,
        "placement": "radial",
    }


def _build_payload(request: Request, build: Build) -> dict:
    """Visual order: payload top, stages bottom-up; boosters beside their stage."""
    db = request.app.state.parts_db
    visual: list[dict] = []

    def stage_dict(label, stack_refs, radial_refs) -> dict:
        stack = []
        for ref in stack_refs:
            part = db.get(ref.name)
            geo = _part_geometry(part, ref.qty)
            geo["placement"] = ref.placement
            stack.append(geo)
        radial = []
        for ref in radial_refs:
            part = db.get(ref.name)
            geo = _part_geometry(part, ref.qty)
            geo["placement"] = "radial"
            radial.append(geo)
        return {"label": label, "stack": stack, "radial": radial}

    if build.payload:
        visual.append(stage_dict("Payload", build.payload, []))

    merged: set[int] = set()
    for k in range(len(build.stages) - 1, -1, -1):  # bottom-up firing → top-down visual
        stage = build.stages[k]
        stack_refs = [r for r in stage.parts if r.placement == "stack"]
        radial_refs = [r for r in stage.parts if r.placement == "radial"]
        label = stage.label
        if k > 0 and build.stages[k - 1].fires_with_next:
            boost = build.stages[k - 1]
            radial_refs += [r for r in boost.parts if r.placement == "radial"]
            merged.add(k - 1)
            label = f"{boost.label} + {stage.label}"
        visual.append(stage_dict(label, stack_refs, radial_refs))

    return {"name": build.name, "mission": build.mission, "stages": visual}


def _render(build: Build, request: Request) -> dict:
    from kerbal_copilot.models import BuildReport  # noqa: F401  (docs reference)

    try:
        return _build_payload(request, build)
    except KeyError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/")
def render_build(request: Request, body: dict) -> dict:
    """Geometry JSON for an ad-hoc build (the streaming result's build JSON)."""
    try:
        build = Build.model_validate(body.get("build") or {})
    except Exception as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return _render(build, request)


@router.get("/{build_id}")
def render_saved(request: Request, build_id: int,
                 uid: int = Depends(current_user)) -> dict:
    try:
        build, _report = request.app.state.user_db.load_build(build_id, user_id=uid)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Build not found") from exc
    return _render(build, request)
