"""Reusable FastAPI router, without dependencies on DocPrep DB/AI services."""
import json
from pathlib import Path

from fastapi import APIRouter, HTTPException

from .engine import assess_profiles
from .policy import POLICY_VERSION, policy_dict
from .schemas import AssessmentRequest, AssessmentResult

MOCK_DIR = Path(__file__).resolve().parent / "mock"
router = APIRouter(prefix="/v1/dgnl", tags=["DGNL"])


@router.get("/policy")
def get_policy() -> dict:
    return {"version": POLICY_VERSION, "source": "hardcoded", "policy": policy_dict()}


@router.get("/scenarios")
def list_scenarios() -> list[dict]:
    return json.loads((MOCK_DIR / "scenarios.json").read_text(encoding="utf-8"))


@router.get("/scenarios/{filename}")
def get_scenario(filename: str) -> dict:
    if filename not in {s["file"] for s in list_scenarios()}:
        raise HTTPException(status_code=404, detail="Không có bộ mock này")
    return json.loads((MOCK_DIR / filename).read_text(encoding="utf-8"))


@router.post("/assess", response_model=AssessmentResult)
def assess(payload: AssessmentRequest) -> dict:
    return assess_profiles(payload.model_dump(mode="json", exclude_unset=True))
