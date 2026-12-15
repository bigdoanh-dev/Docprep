"""Conservative structural referents. Hints are conversation provenance, never evidence.
No dataset vocabulary or medical facts. Unknown/ambiguous order remains unresolved.
"""
import re
import unicodedata

def norm(s):return ' '.join(unicodedata.normalize('NFC',s).casefold().split()).strip(' .?!:')

def correction(question):
    m=re.search(r'\bkhông phải\s+(.+?)\s+mà\s+(?:là\s+)?(.+?)[.!?]*$',question,re.I)
    if m:return {'rejected':m[1].strip(' ,.!?'),'replacement':m[2].strip(' ,.!?')}
    m=re.search(r'\b(?:ý tôi là|đính chính(?: sang)?|tôi nhầm[, ]*(?:ý tôi là)?)\s*[: ,]*([^.!?]+)',question,re.I)
    return {'rejected':None,'replacement':re.sub(r'^ý tôi là\s*','',m[1],flags=re.I).strip()} if m else None

def views(pack):
    return sorted(pack.data.get('recent_messages',[])+pack.data.get('relevant_historical_turns',[])+(pack.data.get('conversation_summary') or {}).get('entries',[]), key=lambda v:int(v.get('turn','T0')[1:]) if re.fullmatch(r'T\d+',v.get('turn','')) else 0)

def named(question):
    """Only syntactically explicit subject spans; never infer a disease from symptoms."""
    from app.chat.conversation_request import clauses,request_surface
    q=request_surface(question).strip(' .?!');q=re.sub(r'^(?:hãy |vui lòng |bây giờ )','',q,flags=re.I)
    q,_=clauses(q)
    conversation_reference=bool(re.search(r'(?:cuộc (?:hội thoại|trò chuyện)|phiên)\s+(?:trước|cũ)',q,re.I))
    # Conversation position/time is a reference descriptor, not part of an entity.
    q=re.sub(r'^(giải thích)\s+(?:tiếp|tiếp về)\s+',r'\1 ',q,flags=re.I)
    q=re.sub(r'\s+(?:ở|trong|từ)\s+(?:cuộc (?:hội thoại|trò chuyện)|phiên)\s+(?:trước|cũ)[.!?]*$','',q,flags=re.I)
    if re.search(r'\b(?:bệnh|chủ đề|đối tượng)\s+(?:tôi|mình)\s+(?:đã )?hỏi\s+hôm (?:qua|kia)',q,re.I):return []
    quoted=re.findall(r'[“\"]([^”\"]+)[”\"]',q)
    if re.match(r'^(?:lập bảng\s+)?so sánh\b',q,re.I) and len(quoted)>=2:return quoted
    if len(quoted)==1 and re.match(r'^(?:giải thích|diễn giải|phân tích|mô tả|trình bày)',q,re.I):return quoted
    textbook=re.match(r'^theo giáo trình\s+([^,]+),',q,re.I)
    if textbook:return [textbook[1].strip()]
    c=correction(q)
    if c:return [c['replacement']]
    if re.match(r'^(?:lập bảng\s+)?so sánh\s+(?:cả\s+)?hai\s+(?:chủ đề|bệnh|đối tượng)\b',q,re.I):return []
    m=re.search(r'^(?:lập bảng\s+)?(?:so sánh|hai bệnh)\s+(.+?)(?:\s+về\s+|\s+khác nhau|$)',q,re.I)
    if m:
        return [] if re.search(r'\b(cả hai|đó|này|ấy)\b',m[1],re.I) else [n for s in re.split(r'\s+(?:và|với)\s+',m[1],flags=re.I) if (n:=s.strip(' ,')) and not ordinal_request(n) and not re.search(r'\b(nó|đó|ấy|này)\b',n,re.I)]
    m=re.match(r'^(?:giải thích\s+)?(.+?)\s+(?:là gì|có (?:những |các )?(?:triệu chứng|biểu hiện|biến chứng|đặc điểm|mức độ)|được định nghĩa)',q,re.I)
    if not m:
        audience=re.match(r'^giải thích\s+(.+?)\s+cho\s+(?:đối tượng|nhóm)',q,re.I)
        if audience:return [audience[1]]
        direct=re.match(r'^(?:giải thích|diễn giải|phân tích|mô tả|trình bày)\s+(.+)$',q,re.I)
        if not direct:return []
        subject=re.sub(r'^(?:thêm\s+về|về)\s+','',direct[1],flags=re.I)
        if ' của ' in subject:subject=subject.split(' của ',1)[1]
        subject=re.sub(r'^khái niệm\s+','',subject,flags=re.I)
        subject=re.split(r'\s+(?:về|nếu|trong điều kiện|ngoại trừ)\s+',subject,maxsplit=1,flags=re.I)[0].strip(' .?!')
        if conversation_reference and norm(subject) in ('bệnh','chủ đề','đối tượng','nội dung','phần'):return []
        return [] if re.search(r'\b(nó|đó|ấy|này|thứ|đầu tiên|vừa rồi|thêm)\b',subject,re.I) else [subject]
    s=m[1].strip();return [] if s.casefold().startswith(('công thức','cả hai','hai bệnh')) or re.search(r'\b(nó|đó|ấy|này|thứ|đầu tiên|cả hai)\b',s,re.I) else [s]

def ordinal_request(question):
    from app.chat.ordinals import read
    for noun,kind in [('câu trả lời','turn'),('câu hỏi','turn'),('câu','turn'),('lượt hỏi','turn'),('lượt','turn'),('chủ đề','topic'),('đối tượng','entity'),('bệnh','entity_or_topic'),('mức độ','entity')]:
        parsed=read(question,noun)
        if parsed['present']:return kind,parsed['value'] or 0
    return None

def resolve(question,pack):
    request=ordinal_request(question);vs=views(pack);out={'version':'reference-resolver-v1','kind':None,'entities':[],'turn_aliases':[],'certain':False}
    if not request:return out
    kind,n=request;out['kind']=kind
    if pack.data.get('memory_controls',{}).get('history_redacted') and kind!='turn':return out
    if n<1:return out
    if kind=='turn':
        selected=[v for v in vs if v.get('turn')==f'T{n}']
        if selected:out.update(turn_aliases=[f'T{n}'],certain=True)
        return out
    # Only explicit ordered lists, never the order of words in arbitrary prose.
    if kind in ('entity','entity_or_topic'):
        lists=[]
        for v in vs:
            assistant=v.get('assistant') or ''
            entries=re.findall(r'(?:^|\n|[:;])\s*\d+[.)]\s*([^;\n]+)',assistant)
            if entries:lists.append((v['turn'],[e.strip(' .;') for e in entries]))
        if len(lists)>1:return out
        if lists:
            alias,entries=lists[-1]
            if n<=len(entries):out.update(entities=[entries[n-1]],turn_aliases=[alias],certain=True)
            return out
        if kind=='entity':return out
    registry=pack.data.get('topic_registry')
    if registry is None:
        numbers=sorted({int(v['turn'][1:]) for v in vs if re.fullmatch(r'T\d+',v.get('turn',''))})
        if not numbers or numbers!=list(range(1,max(numbers)+1)):return out
        # v1 Oracle topics are insertion ordered and include full history. Bind by
        # literal occurrence, not by active_topic (which can differ from target).
        registry=[]
        from app.chat.dialogue_memory import topic_id
        topics=list({norm(n):{'id':topic_id(n),'title':n} for v in vs for n in named(v.get('question',''))}.values())
        for i,t in enumerate(topics,1):
            aliases=[v['turn'] for v in vs if norm(t['title']) in norm(v.get('question',''))]
            registry.append({**t,'ordinal':i,'source_turns':aliases})
    target=next((t for t in registry if t.get('ordinal')==n),None)
    if target:
        aliases=[a for a in target.get('source_turns',[]) if a in pack.reference_map]
        if aliases:out.update(entities=[target['title']],turn_aliases=aliases[:1],topic_id=target['id'],certain=True)
    return out


def comparison_references(question,pack):
    # A counted recent group is a reference, never an entity name. Resolve only
    # distinct explicit subject spans from owned ContextPack turns.
    if re.match(r'^(?:lập bảng\s+)?so sánh\s+(?:cả\s+)?hai\s+(?:chủ đề|bệnh|đối tượng)\s+(?:vừa rồi|vừa nêu|ở trên)(?:\s+về\s+.+)?[.!?]*$',question.strip(),re.I):
        selected=[];seen=set()
        for v in reversed(views(pack)):
            if v.get('turn') not in pack.reference_map:continue
            subjects=named(v.get('question',''))
            if len(subjects)>2:return {'certain':False,'entities':[],'turn_aliases':[],'kind':'recent_pair'}
            for n in reversed(subjects):
                if norm(n) not in seen:selected.append((n,v['turn']));seen.add(norm(n))
                if len(selected)==2:break
            if len(selected)==2:break
        selected.reverse()
        return {'certain':len(selected)==2,'entities':[n for n,a in selected],
                'turn_aliases':list(dict.fromkeys(a for n,a in selected)),'kind':'recent_pair'}
    m=re.match(r'^(?:lập bảng\s+)?so sánh\s+(.+?)(?:\s+về\s+|$)',question.strip(' .?!'),re.I)
    if not m:return None
    parts=re.split(r'\s+(?:và|với)\s+',m[1],flags=re.I)
    if len(parts)<2 or not any(ordinal_request(x) for x in parts):return None
    names=[];aliases=[];certain=True
    for part in parts:
        if ordinal_request(part):
            r=resolve(part,pack);certain=certain and r['certain'];aliases+=r['turn_aliases']
            ns=r['entities'] or [n for a in r['turn_aliases'] for v in views(pack) if v.get('turn')==a for n in named(v.get('question',''))]
            names+=ns
        else:
            ns=named('Giải thích '+part+'.');names+=ns;certain=certain and bool(ns)
    return {'certain':certain,'entities':list(dict.fromkeys(names)),'turn_aliases':list(dict.fromkeys(aliases)),'kind':'mixed_comparison'}
