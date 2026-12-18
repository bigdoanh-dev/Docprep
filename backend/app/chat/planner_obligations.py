"""Literal language obligations, not clinical inference or a second planner."""
import re
from app.chat.reference_resolver import norm

ACTION=r'(?:giải thích|diễn giải|phân tích|mô tả|trình bày)'

def request(q):
 from app.chat.conversation_request import clauses,request_surface
 text,_=clauses(request_surface(q))
 text=re.sub(r'^(?:(?:hãy|vui lòng|bây giờ)\s+)+','',text.strip(),flags=re.I)
 task='compare' if re.match(r'^(?:lập bảng\s+)?so sánh\b',text,re.I) else 'explain' if re.match(r'^'+ACTION+r'\b',text,re.I) else None
 definition=bool(re.search(r'\S.*\s+(?:là\s+gì|la\s+gi)\s*[?.!]*$',text,re.I))
 if task is None and definition:task='explain'
 axes=[];origin=None
 if task=='compare':
  m=re.search(r'\bvề\s+(.+)',text,re.I)
  if m:axes=[x.strip(' .?!') for x in re.split(r'[,;]|\s+và\s+',m[1]) if x.strip(' .?!')];origin='current_axis_span'
 else:
  m=re.match(r'^'+ACTION+r'\s+(.+?)\s+của\s+.+',text,re.I)
  if m:axes=[m[1].strip()];origin='current_axis_span'
  elif re.match(r'^'+ACTION+r'\s+khái niệm\b',text,re.I):axes=['khái niệm'];origin='current_axis_span'
  elif definition:axes=['khái niệm'];origin='definition_obligation'
  elif task=='explain':
   axes=[w for w in ('triệu chứng','chẩn đoán','phòng bệnh','điều trị','yếu tố nguy cơ','phân loại','điều kiện','ngoại lệ') if w in norm(q)]
   origin='current_literal_obligation' if axes else 'requested_content'
   if not axes:axes=['nội dung']
 # Lexical content obligations outside action-front form. The generic span path
 # above handles axes absent from this compatibility vocabulary.
 if not axes:
  axes=[w for w in ('triệu chứng','chẩn đoán','phòng bệnh','điều trị','yếu tố nguy cơ','phân loại','điều kiện','ngoại lệ') if w in norm(q)]
  if axes:origin='current_literal_obligation'
 return {'task':task,'axes':list(dict.fromkeys(axes)),'axis_origin':origin}

def placeholder(axis,entities):
 v=norm(axis)
 return v in {'nó','đó','ấy','bệnh','đối tượng','đối tượng thứ hai','chủ đề','phần vừa rồi','nội dung đó','trường hợp đó'} or v in {norm(n) for n in entities}

def fulfilled_slots(pending,q):
 """Only explicit answer surfaces or exact authorized option matches. Unknown stays missing."""
 slots=pending.get('required_slots',[]);done=[];v=norm(q).strip(' .?!')
 for slot in slots:
  if not isinstance(slot,str):continue
  options=[o for o in pending.get('options',[]) if isinstance(o,dict) and (o.get('slot')==slot or len(slots)==1)]
  if any(v==norm(o.get('query',o.get('label_vi',''))) for o in options):done.append(slot)
  elif slot in ('age','population','độ tuổi') and re.fullmatch(r'(?:ở |cho |với )?(?:trẻ em|người lớn|người cao tuổi|trẻ \d+ tuổi)',v):done.append(slot)
  elif slot in ('setting','bối cảnh') and re.fullmatch(r'(?:ở |tại |trong )?(?:bệnh viện|cộng đồng|nông thôn|thành thị)',v):done.append(slot)
 return done

def pending_observation(plan,trace,text):
 f=trace.get('reference_facts',{});prior=f.get('pending') or {}
 if f.get('pending_completion'):
  return {**prior,'question':text,'required_slots':f['pending_completion']['remaining'],'slot_values':f['pending_completion']['slot_values'],'slot_version':1}
 if plan.topic_action=='clarification_partial' and prior:
  done=f.get('fulfilled_slots',[])
  return {**prior,'question':text,'required_slots':[s for s in prior.get('required_slots',[]) if s not in done]}
 return {'question':text,'options':[],'required_slots':trace.get('clarification_requirements',[])}


def failed_router_pending(trace,text):
 """Preserve missing structural slots; never promote the rejected proposal to Memory."""
 if trace.get('cross_session_pending'):
  return {'question':text,'options':[],'required_slots':['cross_session_reference'],
          'cross_session':trace['cross_session_pending']},'clarify'
 f=trace.get('reference_facts',{});prior=f.get('pending') or {}
 slots=list(dict.fromkeys('reference' if x=='ordinal_unresolved' else 'task' if x=='ambiguous_task' else x for x in f.get('unresolved_slots') or f.get('issues',[])))
 if prior:return {**prior,'question':text,'required_slots':prior.get('required_slots',[])},'clarification_partial'
 return {'question':text,'options':[],'required_slots':slots or ['request_scope']},'clarify'
