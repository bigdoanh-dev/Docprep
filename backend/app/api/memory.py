"""Controlled Remember/Forget endpoints for learner memory management."""
from uuid import UUID

from fastapi import APIRouter, Request

from app.api.access import Learner, access
from app.api.deps import Conn
from app.api.stub import mock_example
from app.chat.long_memory import forget_memory
from app.errors import ApiError
from app.repo import memory as memory_repo
from app.schemas.memory import ForgetRequest, ForgetResult, MemoryItem, MemoryList

router = APIRouter(tags=["memory"])
LEARNER = access("learner")


def _to_item(row: dict) -> MemoryItem:
    return MemoryItem(
        id=str(row["id"]),
        memory_type=row["memory_type"],
        purpose=row["purpose"],
        module_id=row["module_id"],
        semantic_key=row["semantic_key"],
        content=row["content"],
        source_session_id=row["source_session_id"],
        source_message_ids=list(row["source_message_ids"] or []),
        status=row["status"],
        version=int(row["version"]),
        created_at=row["created_at"],
    )


@router.get("/memory", response_model=MemoryList, summary="List active learner memories", **LEARNER)
def list_memories(request: Request, conn=Conn, learner=Learner):
    mocked = mock_example(request, MemoryList)
    if mocked is not None:
        return mocked
    rows = memory_repo.list_active_memories(conn, learner["id"])
    epoch = memory_repo.get_memory_epoch(conn, learner["id"])
    return MemoryList(items=[_to_item(r) for r in rows], memory_epoch=epoch)


@router.delete("/memory/{memory_id}", response_model=ForgetResult, summary="Forget one learner memory", **LEARNER)
def delete_memory(request: Request, memory_id: str, conn=Conn, learner=Learner):
    mocked = mock_example(request, ForgetResult)
    if mocked is not None:
        return mocked
    try:
        UUID(memory_id)
    except ValueError:
        raise ApiError(404, "memory_not_found", "Không tìm thấy mục bộ nhớ.")
    existing = conn.execute(
        "select id from learner_memory where id = %s::uuid and learner_id = %s and status in ('active', 'archived', 'superseded')",
        (memory_id, learner["id"]),
    ).fetchone()
    if not existing:
        raise ApiError(404, "memory_not_found", "Không tìm thấy mục bộ nhớ.")
    res = forget_memory(conn, learner["id"], learner["pseudonym_id"], memory_id=memory_id, mode="deleted")
    return ForgetResult(**res)


@router.post("/memory/forget", response_model=ForgetResult, summary="Forget memories by scope", **LEARNER)
def forget_memories(request: Request, body: ForgetRequest, conn=Conn, learner=Learner):
    mocked = mock_example(request, ForgetResult)
    if mocked is not None:
        return mocked
    if not body.all and not body.memory_id and not body.topic:
        raise ApiError(422, "invalid_request", "Cần chỉ rõ memory_id, topic hoặc all=true.")
    if body.memory_id is not None:
        try:
            UUID(body.memory_id)
        except ValueError:
            raise ApiError(404, "memory_not_found", "Không tìm thấy mục bộ nhớ.")
    res = forget_memory(
        conn,
        learner["id"],
        learner["pseudonym_id"],
        memory_id=body.memory_id,
        topic=body.topic,
        all_memories=body.all,
        mode=body.mode,
    )
    return ForgetResult(**res)
