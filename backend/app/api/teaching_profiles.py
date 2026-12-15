"""The learner's imported test snapshot, owned by Business, not by Chat."""
import json
from datetime import datetime

from fastapi import APIRouter, Request
from pydantic import Field

from app.api.access import Learner, access, conflict
from app.api.deps import Conn, Now
from app.api.stub import mock_example
from app.chat.teaching import normalize_profiles, topics as routing_topics
from app.config import app_env, settings
from app.errors import ApiError
from app.privacy import clean_tree
from app.repo import consent, teaching_profiles
from app.schemas.base import RequestSchema, Schema, with_example

router = APIRouter(tags=["account"])


class TeachingProfileImport(RequestSchema):
    profiles: dict = Field(description="Existing assessment output or profiles.json. Imported as an unverified demo snapshot only.")
    model_config = with_example({'profiles': {'learningProfile': {'profileKind': 'learning', 'topics': [
        {'topicId': 'sang-loc', 'topicLabel': 'Sàng lọc', 'bloomEstimate': {'estimatedBloomLevel': 'B1', 'status': 'estimated_demo'}}]}}})


class TeachingProfileView(Schema):
    profiles: dict | None = None
    source: str | None = None
    updated_at: datetime | None = None
    imports_allowed: bool = False
    personalization_enabled: bool = False
    topics: list[dict] = []

    model_config = with_example({"profiles": None, "source": None, "updated_at": None,
                                "imports_allowed": True, "personalization_enabled": False, "topics": routing_topics()})


def _view(request, conn, learner_id):
    allowed = app_env() in ("dev", "test")
    row = teaching_profiles.get(conn, learner_id)
    if row and row['source'] == 'imported_demo' and not allowed:
        row = None
    personal = consent.active(conn, learner_id, "personalization")
    return {**(row or {}), "imports_allowed": allowed,
            "personalization_enabled": bool(personal and personal["version"] == settings()["consent"]["version"]
                and personal.get('policy_version') == settings()['production_controls']['policy_version']
                and settings()['personalization']['enabled']),
            "topics": routing_topics(row["profiles"] if row else None)}


def _allow_import():
    if app_env() not in ("dev", "test"):
        raise ApiError(403, "profile_import_disabled", "Nạp hồ sơ mô phỏng chỉ mở ở môi trường dev/test.")


@router.get("/me/teaching-profile", response_model=TeachingProfileView,
            summary="Own assessment snapshot for adaptive teaching", **access("learner"))
def get_teaching_profile(request: Request, conn=Conn, learner=Learner):
    return mock_example(request, TeachingProfileView) or _view(request, conn, learner["id"])


@router.put("/me/teaching-profile", response_model=TeachingProfileView,
            summary="Import an unverified demo profile (dev/test only)",
            **access("learner", responses=conflict('`business_profile_exists`: cannot overwrite a Business-published snapshot.')))
def import_teaching_profile(request: Request, body: TeachingProfileImport, conn=Conn, now=Now, learner=Learner):
    if result := mock_example(request, TeachingProfileView):
        return result
    _allow_import()
    if len(json.dumps(body.profiles, ensure_ascii=False).encode()) > 4 * 1024 * 1024:
        raise ApiError(413, "profile_too_large", "Hồ sơ vượt giới hạn 4 MB.")
    try:
        normalized = normalize_profiles(clean_tree(body.profiles))
    except ValueError as exc:
        raise ApiError(422, "invalid_teaching_profile", str(exc)) from None
    # Serialize against another import or account deletion; never replace a Business assessment.
    conn.execute("select id from learner where id=%s for update", (learner["id"],))
    existing = teaching_profiles.get(conn, learner["id"])
    if existing and existing["source"] != "imported_demo":
        raise ApiError(409, "business_profile_exists", "Không ghi đè hồ sơ do hệ thống đánh giá xuất bản.")
    teaching_profiles.put(conn, learner["id"], normalized, now, source="imported_demo")
    return _view(request, conn, learner["id"])


@router.delete("/me/teaching-profile", response_model=TeachingProfileView,
               summary="Remove own imported demo profile (dev/test only)", **access("learner"))
def remove_teaching_profile(request: Request, conn=Conn, learner=Learner):
    if result := mock_example(request, TeachingProfileView):
        return result
    _allow_import()
    teaching_profiles.delete_imported(conn, learner["id"])
    return _view(request, conn, learner["id"])
