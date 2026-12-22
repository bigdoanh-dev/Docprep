"""Owned preview of the Stage 2 Router input. No LLM call and no learner-profile export."""
from fastapi import APIRouter, Request, Query
from pydantic import Field,field_validator
from uuid import UUID
from app.api.access import Learner,access,conflict
from app.api.deps import Conn
from app.schemas.base import RequestSchema,Schema
from app.chat import context_pack
from app.repo import dialogue

router=APIRouter(tags=['chat'])


class ContextQuestion(RequestSchema):
    question: str=Field(min_length=1,max_length=8000)

    @field_validator('question')
    @classmethod
    def nonblank(cls,value):
        if not value.strip():raise ValueError('question must not be blank')
        return value.strip()


class ContextPreview(Schema):
    context: dict
    token_count: int
    token_limit: int
    diagnostics: dict


class ConversationSummaryPage(Schema):
    summary: dict
    state_version: int
    memory_revision: int
    total_visible_turns: int
    next_cursor: int | None


@router.get('/chat/sessions/{session_id}/summary',response_model=ConversationSummaryPage,
            summary='Read an owned source-linked dialogue recap without a model call',
            **access('learner',responses=conflict('summary_changed; summary_source_missing; context history provenance or recovery conflict')))
def conversation_recap(request:Request,session_id:int,after:int=Query(0,ge=0),limit:int=Query(20,ge=1,le=64),
                      state_version:int|None=Query(None,ge=0),memory_revision:int|None=Query(None,ge=0),conn=Conn,learner=Learner):
    from app.chat.conversation_summary import page, build
    if request.app.state.mode=='mock':
        return ConversationSummaryPage(summary=build([],{}),state_version=0,memory_revision=0,total_visible_turns=0,next_cursor=None)
    return page(conn,learner['id'],session_id,after=after,limit=limit,state_version=state_version,memory_revision=memory_revision)


class LearningPreference(RequestSchema):
    source_turn_id: UUID
    content: str=Field(min_length=1,max_length=400)
    module_id: str | None=Field(default=None,min_length=1,max_length=80)


class LearningPreferenceRef(Schema):
    id: str


@router.post('/chat/sessions/{session_id}/preferences',response_model=LearningPreferenceRef,
             summary='Save an explicitly stated learning preference with live personalization consent',**access('learner'))
def remember_learning_preference(request:Request,session_id:int,body:LearningPreference,conn=Conn,learner=Learner):
    if request.app.state.mode=='mock':
        return LearningPreferenceRef(id='00000000-0000-0000-0000-000000000001')
    ident=dialogue.remember_preference(conn,learner['id'],session_id,body.source_turn_id,body.content,body.module_id)
    return LearningPreferenceRef(id=str(ident))


@router.post('/chat/sessions/{session_id}/context-preview',response_model=ContextPreview,
             summary='Build authorized conversation context without a model call',**access('learner'))
def preview_context(request:Request,session_id:int,body:ContextQuestion,conn=Conn,learner=Learner):
    if request.app.state.mode=='mock':
        return ContextPreview(context={},token_count=0,token_limit=0,diagnostics={'mode':'mock'})
    gateway=getattr(request.app.state,'model_gateway',None)
    model=getattr(getattr(gateway,'hosted',None),'model',None) or getattr(getattr(gateway,'cfg',None),'generator',None)
    if model is None:
        from app.config import app_env
        if app_env() not in ('dev','test'):
            from app.errors import ApiError
            raise ApiError(503,'context_tokenizer_model_unknown','Chưa xác minh model dùng để đếm token.')
        model=context_pack.config()['model']
    pack=context_pack.build(conn,learner['id'],session_id,body.question,tok=context_pack.tokenizer(model),
                            context_window=getattr(getattr(gateway,'cfg',None),'context',None),
                            cache=context_pack.DialogueCache(request.app.state.admission.r,request.app.state.admission.p))
    return ContextPreview(context=pack.data,token_count=pack.token_count,token_limit=pack.token_limit,diagnostics=pack.diagnostics)
