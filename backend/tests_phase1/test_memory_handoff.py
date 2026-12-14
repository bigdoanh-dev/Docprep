"""Final scope: owned cross-session preference reuse and consent, no model inference."""
from .test_dialogue_context import memory,complete,pack
from .test_turn_orchestration import paused
from app.db import connect
from app.repo import consent,dialogue,chat
from app.chat import context_pack
from app.chat.worker import utcnow
from app.config import settings

def test_owned_new_session_reuses_only_consented_preference(memory):
 paused,m,tok=memory;world,learner,sid=paused
 with connect(world[3]) as c:consent.give(c,learner['id'],'personalization',settings()['consent']['version'],utcnow())
 source=complete(memory,'Tôi thích học bằng sơ đồ.')
 with connect(world[3]) as c:
  dialogue.remember_preference(c,learner['id'],sid,source['id'],'Tôi thích học bằng sơ đồ.')
  new_sid=chat.create_session(c,learner['pseudonym_id'],utcnow(),module_id='g1')
  p=context_pack.build(c,learner['id'],new_sid,'Sở thích học của tôi?',tok=tok)
 assert p.data['authorized_learner_preferences'][0]['content']=='Tôi thích học bằng sơ đồ.'
 assert str(source['id']) not in p.source_turn_ids # preference provenance is not conversational/corpus evidence
 with connect(world[3]) as c:consent.withdraw(c,learner['id'],'personalization',utcnow())
 with connect(world[3]) as c:p=context_pack.build(c,learner['id'],new_sid,'Sở thích học của tôi?',tok=tok)
 assert not p.data['authorized_learner_preferences']
