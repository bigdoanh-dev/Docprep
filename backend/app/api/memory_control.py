"""Learner-controlled Memory management, independent of model/release availability."""
from datetime import datetime
from uuid import UUID
from fastapi import APIRouter,Query,Request
from pydantic import Field,field_validator,model_validator
from app.api.access import IDEMPOTENCY,ERROR,Learner,access
from app.api.deps import Conn
from app.schemas.base import RequestSchema,Schema
from app.repo import memory_control

router=APIRouter(tags=['chat'])
CONTROL_ERRORS={409:{**ERROR,'description':'idempotency_conflict; memory_ambiguous; memory_operation_superseded; memory_forget_scope_too_large'},
                429:{**ERROR,'description':'memory_rate_limited; retry with the same Idempotency-Key'}}


class RememberNote(RequestSchema):
    content:str=Field(min_length=1,max_length=1200)
    module_id:str|None=Field(default=None,min_length=1,max_length=80)

    @field_validator('content')
    @classmethod
    def nonblank(cls,value):
        if not value.strip():raise ValueError('Nội dung ghi nhớ không được rỗng.')
        return value.strip()


class ForgetNote(RequestSchema):
    memory_id:UUID|None=None
    query:str|None=Field(default=None,min_length=1,max_length=1200)
    all_memories:bool=False

    @model_validator(mode='after')
    def one_target(self):
        if sum((self.memory_id is not None,self.query is not None,self.all_memories))!=1:
            raise ValueError('Chọn đúng một mục, nội dung hoặc tất cả bộ nhớ.')
        return self


class MemoryItem(Schema):
    id:str
    content:str
    kind:str
    module_id:str|None
    version:int
    source_turn_id:str|None
    source_operation_id:str|None
    created_at:datetime
    verification:str
    medical_evidence:bool


class MemoryList(Schema):
    items:list[MemoryItem]
    next_cursor:str|None
    revision:int


class MemoryMutation(Schema):
    operation_id:str
    changed:bool
    revision:int
    memory_id:str|None=None
    forgotten_count:int|None=None


@router.get('/chat/memory',response_model=MemoryList,**access('learner'))
def list_owned_memory(request:Request,limit:int=Query(50,ge=1,le=100),cursor:int|None=Query(None,ge=0,le=4096),conn=Conn,learner=Learner):
    if request.app.state.mode=='mock':return MemoryList(items=[],next_cursor=None,revision=0)
    return memory_control.list_memory(conn,learner['id'],limit=limit,before=cursor)


@router.post('/chat/memory',response_model=MemoryMutation,**access('learner',responses=CONTROL_ERRORS))
def remember_owned_note(request:Request,body:RememberNote,idempotency_key:str|None=IDEMPOTENCY,conn=Conn,learner=Learner):
    if request.app.state.mode=='mock':return MemoryMutation(operation_id='mock',changed=False,revision=0)
    return memory_control.remember(conn,learner['id'],idempotency_key,body.content,body.module_id)


@router.post('/chat/memory/forget',response_model=MemoryMutation,**access('learner',consent=False,responses=CONTROL_ERRORS))
def forget_owned_memory(request:Request,body:ForgetNote,idempotency_key:str|None=IDEMPOTENCY,conn=Conn,learner=Learner):
    if request.app.state.mode=='mock':return MemoryMutation(operation_id='mock',changed=False,revision=0)
    return memory_control.forget(conn,learner['id'],idempotency_key,memory_id=body.memory_id,query=body.query,all_memories=body.all_memories)
