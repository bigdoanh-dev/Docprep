"""Conservative structural referents. Hints are conversation provenance, never evidence.
No dataset vocabulary or medical facts. Unknown/ambiguous order remains unresolved.
"""
import re
import unicodedata

def norm(s):return ' '.join(unicodedata.normalize('NFC',s).casefold().split()).strip(' .?!:')


def literal_spans(question,text):
    """Case/NFC matching with offsets back into the untouched original string."""
    normalized=[];starts=[];ends=[];i=0
    while i<len(question):
        end=i+1
        while end<len(question) and unicodedata.combining(question[end]):end+=1
        cluster=unicodedata.normalize('NFC',question[i:end])
        normalized.append(cluster);starts.extend([i]*len(cluster));ends.extend([end]*len(cluster));i=end
    value=''.join(normalized)
    return [(starts[m.start()],ends[m.end()-1]) for m in re.finditer(re.escape(unicodedata.normalize('NFC',text)),value,re.I)
        if m.end()>m.start()]

def correction(question):
    # Only an utterance-level correction. Quotes, conditions and analysis requests
    # containing this construction are content, not permission to supersede Memory.
    q=unicodedata.normalize('NFC',question).strip()
    if re.search(r'[“”"\n]',q) or q.endswith('?'):return None
    m=re.fullmatch(r'(?:(?:tôi nhầm|đính chính|ý tôi là)[: ,]*)?không phải\s+(.+?)\s+mà\s+(?:là\s+)?([^.!?]+)[.!?]*',q,re.I)
    if m and re.search(r'\b(?:nếu|khi|thì|hay|đúng không)\b',m[2],re.I):return None
    if m:return {'rejected':m[1].strip(' ,.!?'),'replacement':m[2].strip(' ,.!?')}
    m=re.fullmatch(r'(?:ý tôi là|đính chính(?: sang)?|tôi nhầm[, ]*(?:ý tôi là)?)\s*[: ,]*([^.!?]+)[.!?]*',q,re.I)
    return {'rejected':None,'replacement':re.sub(r'^ý tôi là\s*','',m[1],flags=re.I).strip()} if m else None


def is_reference(text):
    """Conversational descriptors cannot become fresh model-proposed entities."""
    from app.text import unaccent
    v=norm(text);plain=unaccent(v)
    return bool(ordinal_request(text) or re.search(r'\b(?:nó|đó|ấy|này|vừa rồi|hiện tại|đầu tiên)\b',v)
        or re.fullmatch(r'(?:một\s+)?(?:bệnh|chủ đề|đối tượng)\s+(?:mới|khác)',v)
        or re.fullmatch(r'(?:(?:benh|chu de|doi tuong|noi dung|phan)\s+)?(?:no|do|ay|nay|vua roi|hien tai|dau tien|thu nhat|thu hai)',plain)
        or plain in {'benh','chu de','doi tuong','noi dung','phan','giai thich','trieu chung'})

def views(pack):
    return sorted(pack.data.get('recent_messages',[])+pack.data.get('relevant_historical_turns',[])+(pack.data.get('conversation_summary') or {}).get('entries',[]), key=lambda v:int(v.get('turn','T0')[1:]) if re.fullmatch(r'T\d+',v.get('turn','')) else 0)

def named(question):
    """Only syntactically explicit subject spans; never infer a disease from symptoms."""
    from app.chat.conversation_request import clauses,request_surface
    from app.chat.route_plan import format_only
    if format_only(question):return []
    q=request_surface(question).strip(' .?!');q=re.sub(r'^(?:hãy |vui lòng |bây giờ )','',q,flags=re.I)
    q=re.sub(r'^theo\s+(?:khuyến cáo|hướng dẫn(?:\s+của\s+bộ\s+y\s+tế)?|tài liệu|giáo trình(?:\s+hiện\s+hành)?)\s*,\s*','',q,flags=re.I)
    # An explicit transition and the following request are separate surfaces.
    # Preserve both named subjects when they disagree; never silently erase one.
    switch=re.match(r'^(?:thôi[, ]+)?(?:chuyển|đổi)\s+sang\s+(“[^”]+”|"[^"]+"|[^.!?;\n]+)[.!?;]\s*(\S.*)$',q,re.I|re.S)
    if switch:
        target=clauses(switch[1])[0].strip(' “"”')
        names=[target,*named(switch[2])]
        return list({norm(n):n for n in names if n}.values())
    # Keep the literal dose/population descriptor, excluding the action verb.
    # This is syntax, not a vaccine catalogue or an inferred medical indication.
    timing=re.match(r'^(.+?)\s+(?:được\s+)?tiêm\s+(?:khi nào|lúc nào|ở đâu|như thế nào)\b',q,re.I)
    if timing:
        subject=timing[1].strip()
        return [] if demonstrative_request(subject) else [subject]
    q,_=clauses(q)
    # Generic retrieval framing is not part of an explicitly named subject.
    # Only the extraction surface changes; the original request still carries
    # its source requirement, conditions and negations through plan validation.
    source=re.search(r'\s+(?:(?:dựa trên|theo)\s+(?:nguồn(?: tài liệu)?|tài liệu)\s+(?:trong|của)\s+thư viện|theo\s+(?:khuyến cáo|hướng dẫn(?:\s+của\s+bộ\s+y\s+tế)?|tài liệu|giáo trình(?:\s+hiện\s+hành)?))[.!?]*$',q,re.I)
    if source and not any(a<=source.start()+1<b for a,b in (m.span() for m in re.finditer(r'[“\"][^”\"]+[”\"]',q))):
        q=q[:source.start()].rstrip(' ,;:')
    conversation_reference=bool(re.search(r'(?:cuộc (?:hội thoại|trò chuyện)|phiên)\s+(?:trước|cũ)',q,re.I))
    # Conversation position/time is a reference descriptor, not part of an entity.
    q=re.sub(r'^(giải thích)\s+(?:tiếp|tiếp về)\s+',r'\1 ',q,flags=re.I)
    q=re.sub(r'\b(?:chủ đề|bệnh|đối tượng)\s+(?:tôi|mình|em)\s+(?:đã\s+)?hỏi\s+về\s+','',q,flags=re.I)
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
        return [] if re.search(r'\b(cả hai|đó|này|ấy)\b',m[1],re.I) else [n for s in re.split(r'\s+(?:và|với)\s+',m[1],flags=re.I) if (n:=s.strip(' ,')) and not ordinal_request(n) and not re.match(r'^thứ\b',n,re.I) and not re.search(r'\b(nó|đó|ấy|này|vừa rồi|hiện tại|một bệnh mới)\b',n,re.I)]
    m=re.match(r'^(?:giải thích\s+)?(.+?)\s+(?:là gì|la gi|có (?:những |các )?(?:triệu chứng|biểu hiện|biến chứng|đặc điểm|mức độ)|được định nghĩa)',q,re.I)
    if not m:
        audience=re.match(r'^giải thích\s+(.+?)\s+cho\s+(?:đối tượng|nhóm)',q,re.I)
        if audience:return [audience[1]]
        direct=re.match(r'^(?:giải thích|diễn giải|phân tích|mô tả|trình bày)\s+(.+)$',q,re.I)
        if not direct:return []
        subject=re.sub(r'^(?:thêm\s+về|về)\s+','',direct[1],flags=re.I)
        if re.match(r'^(?:lại\s+)?(?:câu trả lời|nội dung)(?:\s|$)',subject,re.I):return []
        if ' của ' in subject:subject=subject.split(' của ',1)[1]
        subject=re.sub(r'^khái niệm\s+','',subject,flags=re.I)
        subject=re.split(r'\s+(?:bằng|dưới dạng|thành)\s+(?:bảng|gạch đầu dòng|sơ đồ)\b',subject,maxsplit=1,flags=re.I)[0]
        subject=re.split(r'\s+(?:về|nếu|trong điều kiện|ngoại trừ)\s+',subject,maxsplit=1,flags=re.I)[0].strip(' .?!')
        if conversation_reference and norm(subject) in ('bệnh','chủ đề','đối tượng','nội dung','phần'):return []
        return [] if is_reference(subject) or re.search(r'\b(nó|đó|ấy|này|thứ(?!\s+(?:phát|cấp|yếu|tự)\b)|đầu tiên|vừa rồi|thêm|nội dung|triệu chứng)\b',subject,re.I) else [subject]
    s=m[1].strip()
    aspect_prefix=('công thức','cả hai','hai bệnh','nguyên nhân','các nội dung','nội dung','các dấu hiệu','dấu hiệu','các biện pháp','biện pháp','nguyên tắc','quy định','trách nhiệm','cách ','phương pháp','vai trò','ý nghĩa','mục tiêu','nhu cầu','đoàn điều tra')
    return [] if s.casefold().startswith(aspect_prefix) or re.search(r'\b(nó|đó|ấy|này|thứ(?!\s+(?:phát|cấp|yếu|tự)\b)|đầu tiên|cả hai)\b',s,re.I) else [s]

def ordinal_request(question):
    from app.chat.ordinals import read
    for noun,kind in [('câu trả lời','turn'),('câu hỏi','turn'),('câu','turn'),('lượt hỏi','turn'),('lượt','turn'),('chủ đề','topic'),('đối tượng','entity'),('bệnh','entity_or_topic'),('mức độ','entity')]:
        parsed=read(question,noun)
        if parsed['present']:return kind,parsed['value'] or 0
    return None


def demonstrative_request(question):
    """Typed references outside quoted titles; a bare 'này' is not a reference."""
    from app.chat.conversation_request import unquoted_matches
    text=unicodedata.normalize('NFC',question)
    matches=unquoted_matches(r'\b(?:(?:hai|cả hai|2)\s+)?(?:bệnh|mũi(?: tiêm)?|chỉ số)\s+(?:này|đó|ấy)\b',text)
    if not matches:return None
    return {'plural':any(re.match(r'(?:hai|cả hai|2)\s',m[0],re.I) for m in matches),
            'dose':any(re.search(r'\bmũi\b',m[0],re.I) for m in matches),'multiple_pointers':len(matches)>1}


def demonstrative(question,pack):
    """Bind a typed follow-up to an unambiguous, visible original request.

    Never choose a disease from symptoms, a stale active topic, a hidden turn,
    assistant prose, or the order of entity mentions. A reference-only chain may
    reach its explicit anchor, but a new subject/greeting breaks that chain.
    """
    request=demonstrative_request(question)
    out={'kind':'demonstrative','requested':bool(request),'entities':[],
         'turn_aliases':[],'certain':False,'conditions':[]}
    if not request:return out
    from app.chat.conversation_request import clauses,explanation_followup
    if named(question):return {**out,'requested':False}
    if not set(pack.reference_map.values())<=set(pack.source_turn_ids):
        from app.errors import ApiError
        raise ApiError(403,'route_reference_forbidden','Alias ngoài nguồn được phép.')
    if request['multiple_pointers']:return out
    # Deduplicate summary/hot views without changing original turn order.
    vs=list({v.get('turn'):v for v in views(pack)}.values())
    expected=None
    for view in reversed(vs):
        alias=view.get('turn')
        if alias not in pack.reference_map:return out
        if expected is not None and alias!=f'T{expected}':return out
        if view.get('superseded_by') or view.get('truncated'):return out
        original=view.get('question','')
        names=list({norm(n):n for n in named(original)}.values())
        if not names:
            if demonstrative_request(original) or explanation_followup(original):
                if clauses(original,qualifiers_only=True)[1]:return out
                if not re.fullmatch(r'T\d+',alias):return out
                expected=int(alias[1:])-1
                continue
            return out
        if len(names)!=(2 if request['plural'] else 1):return out
        # A compound span is not proof of a single entity. Do not bind a
        # singular pointer to "Alpha và Beta" merely because parsing kept one
        # span; an explicit comparison already yields distinct names above.
        if any(re.search(r'\b(?:và|hoặc)\b',n,re.I) or len(n)>200 for n in names):return out
        # 'mũi này' requires a dose descriptor, not just a vaccine family name.
        if request['dose'] and not all(re.search(r'\bmũi\s+\S',n,re.I) for n in names):return out
        # A different condition supplied now needs explicit reconciliation; do
        # not silently overwrite a previous population/exception.
        inherited=clauses(original,qualifiers_only=True)[1]
        current=clauses(question,qualifiers_only=True)[1]
        if current and inherited and list(map(norm,current))!=list(map(norm,inherited)):return out
        return {**out,'entities':names,'turn_aliases':[alias],'certain':True,
                'conditions':inherited if not current else []}
    return out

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


def current_reference(question,pack):
    if not re.fullmatch(r'(?:chủ đề|bệnh|đối tượng)\s+(?:hiện tại|vừa rồi)',norm(question)):return None
    active=pack.data.get('prior_active_topic') or pack.data.get('active_topic')
    if not active:return {'certain':False,'entities':[],'turn_aliases':[],'kind':'current_topic'}
    aliases=[v['turn'] for v in views(pack) if v['turn'] in pack.reference_map and norm(active['title']) in norm(v.get('question',''))]
    return {'certain':bool(aliases),'entities':[active['title']] if aliases else [],'turn_aliases':aliases[-1:],'kind':'current_topic'}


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
    noun=re.match(r'(chủ đề|câu hỏi|bệnh|đối tượng)\b',parts[0],re.I)
    if noun:parts=[noun[1]+' '+x if re.match(r'^thứ\b',x,re.I) else x for x in parts]
    if len(parts)<2 or not any(ordinal_request(x) or current_reference(x,pack) for x in parts):return None
    names=[];aliases=[];certain=True
    for part in parts:
        current=current_reference(part,pack)
        if ordinal_request(part) or current:
            r=current or resolve(part,pack);certain=certain and r['certain'];aliases+=r['turn_aliases']
            ns=r['entities'] or [n for a in r['turn_aliases'] for v in views(pack) if v.get('turn')==a for n in named(v.get('question',''))]
            names+=ns
        else:
            ns=named('Giải thích '+part+'.');names+=ns;certain=certain and bool(ns)
    return {'certain':certain,'entities':list(dict.fromkeys(names)),'turn_aliases':list(dict.fromkeys(aliases)),'kind':'mixed_comparison'}
