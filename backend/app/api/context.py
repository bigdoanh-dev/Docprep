"""Owned preview of the Stage 2 Router input. No LLM call and no learner-profile export."""
from fastapi import APIRouter, Request
from pydantic import Field,field_validator
from uuid import UUID
from app.api.access import Learner,access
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
