import pytest
from app.chat.dialogue_memory import Observation
from app.db import connect
from app.repo import dialogue
from .test_dialogue_context import memory,complete,pack
from .test_turn_orchestration import paused


def test_pending_slots_survive_partial_terminal_commit_and_recovery(memory):
 first=complete(memory,'Giải thích Alpha cho đối tượng nào?',Observation(action='clarify',pending={'required_slots':['age','setting']}),state='needs_clarification')
 before=pack(memory,'Còn thiếu gì?').data['pending_clarification'];assert before['required_slots']==['age','setting']
 complete(memory,'Ở trẻ em.',Observation(action='clarification_partial',pending={'required_slots':['setting']}),state='needs_clarification')
 paused=memory[0]
 with connect(paused[0][3]) as c:
  c.execute("update dialogue_state set schema_version=999 where session_id=%s",(paused[2],))
 after=pack(memory,'Còn thiếu gì?',cache=None).data['pending_clarification']
 assert after['origin_turn_id']==str(first['id']) and after['original_question']=='Giải thích Alpha cho đối tượng nào?'
 assert after['required_slots']==['setting'] and after['partial_answers']==['Ở trẻ em.'] and after['attempts']==1
