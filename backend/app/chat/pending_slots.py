"""Explicit generic slot choices from owned visible conversation, never model claims.
Only exact reference options and compatible explain-family task choices are consumed.
"""
import re,unicodedata
from copy import deepcopy
from app.chat import reference_resolver as rr
from app.chat.route_plan import privacy_guard,safety
from app.chat.ordinals import read
from app.errors import ApiError
TASKS={'giải thích':'explain','phân tích':'explain','mô tả':'explain','trình bày':'explain'}
NOUNS=('câu trả lời','câu hỏi','câu','lượt hỏi','lượt','chủ đề','đối tượng','bệnh','mức độ')

def task_choice(q):return TASKS.get(rr.norm(q))

def ref_options(pack):
 options={}
 for v in rr.views(pack):
  if v.get('turn') not in pack.reference_map:continue
  names=rr.named(v.get('question',''))
  names+=re.findall(r'(?:^|\n|[:;])\s*\d+[.)]\s*([^;\n]+)',v.get('assistant') or '')
  for name in names:
   name=name.strip(' .;');key=rr.norm(name)
   if not key or len(name)>200:continue
   item=options.setdefault(key,{'name':name,'source_turn_ids':[]})
   item['source_turn_ids']=list(dict.fromkeys(item['source_turn_ids']+[pack.reference_map[v['turn']]]))
 return options

def ref_choice(q,options):
 value=re.sub(r'^(?:đối tượng là|đối tượng:|ý tôi là|là)\s*','',rr.norm(q),flags=re.I)
 return deepcopy(options.get(value))

def reference_span(q):
 for noun in NOUNS:
  r=read(q,noun)
  if r.get('present'):return r.get('span')
 return None

def augment(q,pack,f):
 pending=f.get('pending')
 if not pending or not set(pending.get('required_slots',[]))<=set(('reference','task')):return f
 if not pending.get('required_slots') and not pending.get('slot_values'):return f
 views={pack.reference_map[v['turn']]:v for v in rr.views(pack) if v.get('turn') in pack.reference_map}
 origin=views.get(pending.get('origin_turn_id'));original=pending.get('original_question')
 if not origin or origin.get('truncated') or not isinstance(original,str) or rr.norm(origin.get('question',''))!=rr.norm(original):
  raise ApiError(409,'pending_original_unavailable','Cần đọc lại yêu cầu gốc hợp lệ trước khi điền slot.')
 opts=ref_options(pack);new_ref=ref_choice(q,opts);new_task=task_choice(q)
 # Full new questions/corrections are handled by existing topic policy, not coerced into a slot.
 if rr.correction(q) or (rr.named(q) and not new_ref) or re.match(r'^(?:thôi|hủy|huỷ|bỏ câu hỏi|chuyển sang)',rr.norm(q)):return f
 values=deepcopy(pending.get('slot_values') or {})
 if not isinstance(values,dict) or set(values)-{'reference','task'}:raise ApiError(409,'pending_slot_value_invalid','Slot không hợp lệ.')
 for key,value in values.items():
  if not isinstance(value,dict):raise ApiError(409,'pending_slot_value_invalid','Slot không hợp lệ.')
  author=value.get('author_turn_id');av=views.get(author)
  if not av:raise ApiError(403,'route_reference_forbidden','Nguồn lựa chọn slot không còn được phép đọc.')
  if key=='reference':
   name=value.get('name');src=value.get('source_turn_ids')
   if not isinstance(name,str) or not isinstance(src,list) or not src or not set(src)<=set(pack.source_turn_ids):raise ApiError(403,'route_reference_forbidden','Reference slot nằm ngoài nguồn được phép.')
   chosen=ref_choice(av.get('question',''),opts)
   if not chosen or rr.norm(chosen['name'])!=rr.norm(name) or not set(src)<=set(chosen['source_turn_ids']):raise ApiError(409,'pending_slot_value_invalid','Reference slot không có lựa chọn gốc hợp lệ.')
  elif value.get('kind')!='explain' or task_choice(av.get('question',''))!=value['kind']:raise ApiError(409,'pending_slot_value_invalid','Task slot không có lựa chọn gốc hợp lệ.')
 newly=[]
 if 'reference' in pending.get('required_slots',[]) and new_ref:values['reference']=new_ref;newly.append('reference')
 if 'task' in pending.get('required_slots',[]) and new_task:values['task']={'kind':new_task};newly.append('task')
 if not newly:return f
 remaining=[x for x in pending['required_slots'] if x not in newly]
 name=(values.get('reference') or {}).get('name');source=(values.get('reference') or {}).get('source_turn_ids',[])
 if name:privacy_guard(name)
 refs=list(dict.fromkeys([*source,pending['origin_turn_id'],*[v['author_turn_id'] for v in values.values() if v.get('author_turn_id')]]))
 if not set(refs)<=set(pack.source_turn_ids):raise ApiError(403,'route_reference_forbidden','Nguồn pending nằm ngoài phạm vi được phép.')
 inv={v:k for k,v in pack.reference_map.items()};aliases=[inv[x] for x in refs]
 catalog=[{'id':'E1','name':name,'sources':[inv[x] for x in source],'provenance':{'source':'explicit_pending_choice','span':None}}] if name else []
 task=(values.get('task') or {}).get('kind');restored=None;axes=[]
 if not remaining:
  original=unicodedata.normalize('NFC',original);span=reference_span(original)
  if not span or not name:raise ApiError(409,'pending_original_unavailable','Không được cắt suy đoán phạm vi yêu cầu gốc.')
  restored=original[:span[0]]+name+original[span[1]:]
  privacy_guard(restored)
  if safety(restored):raise ApiError(422,'route_safety_blocked','Yêu cầu khôi phục cần xử lý safety.')
  from app.chat.planner_obligations import request
  axes=request(restored)['axes']
  if not axes:
   from app.chat.conversation_request import clauses
   pred=re.search(r'\bcó\s+(.+?)\s+(?:gì|nào)(?:[?.]|$)',clauses(restored)[0],re.I)
   axes=[pred[1].strip()] if pred else ['giải thích']
 f.update(locked=True,catalog=catalog,target_ids=['E1'] if name else [],sources=aliases,kind='pending_explicit',task_locked=task,axes_locked=axes,axis_origin='restored_original_request' if axes else None,
          fulfilled_slots=newly,unresolved_slots=remaining,issues=['missing_constraint:'+s for s in remaining],information_requirement='retrieve' if task else 'unknown',complete=not remaining,restored_question=restored,
          pending_completion={'version':1,'slot_values':values,'remaining':remaining,'partial':bool(remaining)})
 return f
