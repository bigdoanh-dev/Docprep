"""Schemas for Hierarchical Adaptive Memory management endpoints."""
from datetime import datetime
from typing import Literal

from pydantic import Field

from app.schemas.base import RequestSchema, Schema, with_example


class MemoryItem(Schema):
    id: str
    memory_type: Literal["learning_open_question", "learning_goal", "learning_preference", "correction"]
    purpose: Literal["cross_session_context", "personalization_preference"]
    module_id: str | None = None
    semantic_key: str
    content: str
    source_session_id: int | None = None
    source_message_ids: list[int]
    status: Literal["active", "superseded", "archived", "revoked", "deleted"]
    version: int
    created_at: datetime


class MemoryList(Schema):
    items: list[MemoryItem]
    memory_epoch: int

    model_config = with_example({
        "items": [
            {
                "id": "00000000-0000-4000-8000-000000000103",
                "memory_type": "learning_open_question",
                "purpose": "cross_session_context",
                "module_id": "g1",
                "semantic_key": "gia tri du bao duong",
                "content": "Muốn học tiếp giá trị dự báo dương",
                "source_session_id": 42,
                "source_message_ids": [128],
                "status": "active",
                "version": 1,
                "created_at": "2026-10-10T02:05:00Z",
            }
        ],
        "memory_epoch": 1,
    })


class ForgetRequest(RequestSchema):
    memory_id: str | None = None
    topic: str | None = Field(default=None, min_length=1, max_length=200)
    all: bool = False
    mode: Literal["revoked", "deleted"] = "revoked"

    model_config = with_example({"topic": "giá trị dự báo dương", "all": False, "mode": "revoked"})


class ForgetResult(Schema):
    revoked_count: int
    new_epoch: int
    mode: Literal["revoked", "deleted"]

    model_config = with_example({"revoked_count": 1, "new_epoch": 2, "mode": "revoked"})
