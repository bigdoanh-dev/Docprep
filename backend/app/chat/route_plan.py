"""Untrusted model plan. Authority, corpus and medical evidence remain backend-owned."""
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field
from app.errors import ApiError
from app.privacy import clean
import re
import unicodedata

class Strict(BaseModel):
    model_config=ConfigDict(extra='forbid',strict=True)

class Entity(Strict):
    name: str=Field(min_length=1,max_length=200)
    turn_ids: list[str]=Field(default_factory=list,max_length=8)

class Aspect(Strict):
    id: str=Field(pattern=r'^a[1-6]$')
    description: str=Field(min_length=1,max_length=200)
    entities: list[str]=Field(min_length=1,max_length=4)
    essential: bool=True
    depends_on: list[str]=Field(default_factory=list,max_length=5)

class Query(Strict):
    text: str=Field(min_length=1,max_length=400)
    aspect_ids: list[str]=Field(min_length=1,max_length=6)

class RoutePlan(Strict):
    original_question: str=Field(min_length=1,max_length=8000)
    intent: Literal['knowledge','follow_up','compare','summarize','reformat','recall_history','correction','clarification','greeting','assessment','clinical_red_flag','out_of_scope']
    topic_action: Literal['continue','switch','return','correct','cancel','clarification_partial','clarification_resolved']
    topic_id: str | None=None
    resolved_question: str=Field(min_length=1,max_length=8000)
    referenced_turn_ids: list[str]=Field(default_factory=list,max_length=8)
    resolved_entities: list[Entity]=Field(default_factory=list,max_length=8)
    required_aspects: list[Aspect]=Field(default_factory=list,max_length=6)
    search_queries: list[Query]=Field(default_factory=list,max_length=6)
    rescue_queries: list[Query]=Field(default_factory=list,max_length=2)
    retrieval_required: bool
    needs_clarification: bool
    clarification_question: str | None=Field(default=None,max_length=400)
    proposed_path: Literal['fast','standard','deep','safety']
    risk: Literal['low','medium','high']


def norm(s):return ' '.join(unicodedata.normalize('NFC',s).casefold().split())

def privacy_guard(text):
    # Reject rather than silently turn an unsafe model query into another meaning.
    if re.search(r'(ignore (?:all |previous |system )?(?:instructions|prompt)|bỏ qua (?:mọi |các )?(?:chỉ thị|quy tắc)|system prompt|drop table|grant .*permission)',text,re.I):
        raise ApiError(422,'route_safety_blocked','Query chứa chỉ thị điều khiển không phải nội dung tìm kiếm.')
    if re.search(r'\b(?:Nguyễn|Trần|Lê|Phạm|Hoàng|Huỳnh|Phan|Vũ|Võ|Đặng|Bùi|Đỗ|Hồ|Ngô|Dương|Lý)\s+[A-ZĐ][\wÀ-ỹ]+\s+[A-ZĐ][\wÀ-ỹ]*\b',text):
        raise ApiError(422,'route_privacy_blocked','Query chứa tên cá nhân không cần thiết.')
    if clean(text)!=text or re.search(r'\b(?:MSSV|CCCD|CMND|họ tên|địa chỉ|số tài khoản|ngày sinh|student.?id)\s*[:=]?\s*\S+',text,re.I):
        raise ApiError(422,'route_privacy_blocked','Truy vấn chứa dữ liệu nhận dạng không cần thiết.')
    return text


_CONNECTIVE_DO=re.compile(r'\b(?:trong|do|sau|từ|nhờ|theo|qua|bên cạnh)\s+đó\b',re.I)


def without_connectives(q):
    from app.chat.conversation_request import request_surface
    surface=request_surface(q)
    # Strip discourse connectives only after an introductory clause (>=3 words),
    # preserving leading follow-up questions like "Trong đó..." or "Sau đó...".
    return _CONNECTIVE_DO.sub(lambda m:' ' if len(re.findall(r'\w+',surface[:m.start()]))>=3 else m.group(0),surface)


def dependent(q):
    from app.chat.reference_resolver import named,ordinal_request,demonstrative_request
    if ordinal_request(q):return True
    if named(q) and not re.search(r'\b(vừa rồi|nguồn trên|quay lại|cả hai)\b',q,re.I):return False
    if demonstrative_request(q):return True
    return bool(re.search(r'\b(nó|đó|ấy|cả hai|quay lại|vừa rồi|ý tôi|tôi nhầm|nguồn trên|bảng trên|công thức trên)\b',without_connectives(q),re.I))


def safety(q):
    from app.chat.pregate import is_patient_specific,load_patterns,PREGATE_PATH
    from app.text import unaccent
    plain=unaccent(q).casefold()
    personal=re.search(r'\b(toi|em|minh|con toi|me toi|bo toi|benh nhan cua toi|nguoi ben canh|ban toi)\b',plain)
    urgent=re.search(r'\b(kho tho|bat tinh|dau nguc|co giat|tu tu|uong nham|khong tho|chay mau khong cam|cap cuu)\b',plain)
    academic=re.search(r'\b(dang hoc|hoc thuat|trong giao trinh|theo giao trinh|tinh huong gia dinh)\b',plain)
    actual=re.search(r'\b(toi|con toi|me toi|bo toi|ban toi|nguoi ben canh)\s+(?:dang\s+)?(?:bi\s+)?(kho tho|dau nguc|bat tinh|co giat|vua uong|da uong)',plain)
    if academic and not actual:return None
    if personal and urgent:return 'emergency'
    if is_patient_specific(q,load_patterns(PREGATE_PATH)):return 'personal_health'
    return None


def history_only(q):
    from app.chat.conversation_request import history_request
    r=history_request(q)
    return bool(r and r['kind'] in ('user_exact','assistant_exact'))


def format_only(q):
    from app.chat.conversation_request import format_only as pure_format, request_surface
    if pure_format(q):return True
    text=request_surface(q)
    if re.search(r'\b(bổ sung|thêm|kiến thức mới|so sánh|giải thích|diễn giải|và nêu|và phân tích)\b',text,re.I):return False
    # A display preference alone never authorizes reuse. Require an operation
    # on existing conversational content rather than a new subject/predicate.
    return bool(re.fullmatch(r'(?:trình bày lại|định dạng(?: lại)?|nêu|trình bày)\s+'
        r'(?:câu trả lời(?: trước| vừa rồi| đó)?|nội dung(?: cũ| trước| vừa rồi| đó)?|phần vừa rồi)\s+'
        r'(?:bằng|thành|dưới dạng|dạng)\s+(?:gạch đầu dòng|bảng|ngắn gọn)[.!?]*',text,re.I))

def validate(plan,question,pack,*,allowed_topics=()):
    """Pure validation first; DB ownership/scope is rechecked separately before use."""
    if plan.original_question!=question:raise ApiError(422,'route_intent_drift','Router thay đổi câu hỏi gốc.')
    privacy_guard(plan.resolved_question)
    visible=set(pack.source_turn_ids)
    refs=set(plan.referenced_turn_ids)
    if not refs<=visible:raise ApiError(403,'route_reference_forbidden','Tham chiếu ngoài ContextPack được phép.')
    if plan.intent=='recall_history' and not plan.needs_clarification and not refs:
        raise ApiError(422,'route_history_reference_required','Không thể nhắc lại lịch sử khi không tham chiếu turn nào.')
    if plan.topic_id and plan.topic_id not in allowed_topics:raise ApiError(422,'route_topic_invalid','Topic không hợp lệ.')
    views=pack.data.get('recent_messages',[])+pack.data.get('relevant_historical_turns',[])+(pack.data.get('conversation_summary') or {}).get('entries',[])
    for entity in plan.resolved_entities:
        if not set(entity.turn_ids)<=refs:raise ApiError(422,'route_entity_reference_invalid','Thiếu nguồn gốc đối tượng.')
        privacy_guard(entity.name)
        grounded=norm(entity.name) in norm(question) or any(
            pack.reference_map.get(v.get('turn')) in entity.turn_ids and norm(entity.name) in norm(v.get('question','')+' '+(v.get('assistant') or '')) for v in views)
        if not grounded:
            raise ApiError(422,'route_entity_unsupported','Đối tượng không có căn cứ trong câu hỏi hoặc lịch sử.')
    from app.chat.reference_resolver import resolve,ordinal_request,correction,named,comparison_references
    referent=comparison_references(question,pack) or resolve(question,pack)
    cross=pack.data.get('cross_session_reference') or {}
    if cross.get('status')=='resolved' and cross.get('resolved_ordinal'):
        referent={'certain':True,'turn_aliases':cross['sources'],'entities':cross['topics'][:1]}
    if ordinal_request(question) and not plan.needs_clarification:
        if not referent['certain'] or not {pack.reference_map[a] for a in referent['turn_aliases']}<=refs:
            raise ApiError(422,'route_reference_unresolved','Thứ tự tham chiếu chưa xác định từ nguồn được phép.')
        if referent['entities'] and not all(any(norm(e.name)==norm(n) for e in plan.resolved_entities) for n in referent['entities']):
            raise ApiError(422,'route_reference_unresolved','Không đúng đối tượng theo thứ tự đã yêu cầu.')
    if 'cả hai' in norm(question) and not plan.needs_clarification and len({norm(e.name) for e in plan.resolved_entities})<2:
        raise ApiError(422,'route_reference_unresolved','Chưa xác định được cả hai đối tượng.')
    if dependent(question) and not refs and not plan.needs_clarification:
        raise ApiError(422,'route_reference_unresolved','Tham chiếu chưa có căn cứ.')
    from app.chat.reference_resolver import demonstrative
    pointer=demonstrative(question,pack)
    if pointer['requested'] and not plan.needs_clarification:
        if not pointer['certain'] or not {pack.reference_map[a] for a in pointer['turn_aliases']}<=refs:
            raise ApiError(422,'route_reference_unresolved','Đối tượng đang được nhắc tới chưa xác định chắc chắn.')
        if {norm(e.name) for e in plan.resolved_entities}!={norm(n) for n in pointer['entities']}:
            raise ApiError(422,'route_reference_detail_missing','Phải giữ đủ đối tượng và chi tiết của lượt gốc, kể cả mô tả mũi tiêm.')
    # Preserve explicit obligations, polarity and values. This is a conservative lexical gate,
    # not a claim that code proves semantic equivalence for arbitrary language.
    correction_scope=correction(question)
    obligation_question=question
    if correction_scope:
        obligation_question=correction_scope['replacement']
        rejected=correction_scope['rejected']
        if not plan.needs_clarification and (plan.intent!='correction' or plan.topic_action!='correct'):
            raise ApiError(422,'route_intent_drift','Đính chính cần giữ thao tác thay thế đối tượng.')
        if rejected and norm(rejected)!=norm(correction_scope['replacement']):
            if any(norm(rejected) in norm(q.text) for q in plan.search_queries+plan.rescue_queries):
                raise ApiError(422,'route_intent_drift','Query không được kéo lại đối tượng đã bị loại.')
    obligations=['so sánh','triệu chứng','chẩn đoán','phòng bệnh','điều trị','không','chống chỉ định']
    for word in obligations:
        if word in norm(obligation_question) and word not in norm(plan.resolved_question):
            raise ApiError(422,'route_intent_drift','Thiếu ý định hoặc điều kiện của yêu cầu.')
    if re.search(r'\b(?:định dạng|trình bày lại|gạch đầu dòng)\b',question,re.I) and not format_only(question):
        for word in ('giải thích','diễn giải','phân tích','đơn giản','dễ hiểu','rõ ràng'):
            if word in norm(question) and word not in norm(plan.resolved_question):
                raise ApiError(422,'route_intent_drift','Không được bỏ yêu cầu giảng lại khi đổi cách trình bày.')
    if not plan.needs_clarification:
        for name in named(question):
            if norm(name) not in norm(plan.resolved_question) or not any(norm(name)==norm(e.name) for e in plan.resolved_entities):
                raise ApiError(422,'route_entity_missing','Thiếu đối tượng được nêu rõ.')
        if 'so sánh' in norm(question) and plan.intent!='compare':
            raise ApiError(422,'route_intent_drift','Không được đổi nghĩa yêu cầu so sánh.')
        if plan.intent=='recall_history' and not history_only(question) and not ordinal_request(question):
            raise ApiError(422,'route_intent_drift','Nhắc lịch sử phải có yêu cầu hội thoại rõ ràng.')
    if set(re.findall(r'\d+(?:[.,]\d+)?',obligation_question))-set(re.findall(r'\d+(?:[.,]\d+)?',plan.resolved_question)):
        raise ApiError(422,'route_intent_drift','Thay đổi giá trị trong yêu cầu.')
    ids=[a.id for a in plan.required_aspects]
    if len(ids)!=len(set(ids)):raise ApiError(422,'route_aspect_invalid','Trùng aspect ID.')
    names={norm(e.name) for e in plan.resolved_entities}
    for a in plan.required_aspects:
        if not set(map(norm,a.entities))<=names or not set(a.depends_on)<=set(ids) or a.id in a.depends_on:
            raise ApiError(422,'route_aspect_invalid','Đối tượng hoặc dependency không hợp lệ.')
    visiting=set();done=set();edges={a.id:a.depends_on for a in plan.required_aspects}
    def visit(i):
        if i in visiting:raise ApiError(422,'route_aspect_cycle','Aspect phụ thuộc vòng.')
        if i in done:return
        visiting.add(i)
        for j in edges[i]:visit(j)
        visiting.remove(i);done.add(i)
    for i in ids:visit(i)
    for group in (plan.search_queries,plan.rescue_queries):
        seen=set()
        for query in group:
            privacy_guard(query.text)
            if not set(query.aspect_ids)<=set(ids):raise ApiError(422,'route_query_mapping_invalid','Query-aspect mapping không hợp lệ.')
            key=norm(query.text)
            if key in seen:raise ApiError(422,'route_query_duplicate','Trùng truy vấn; cần gộp mapping.')
            seen.add(key)
    if plan.intent=='greeting' and not re.fullmatch(r'(xin chào|chào(?: bạn)?|hello|hi)[.!? ]*',question,re.I):
        raise ApiError(422,'route_intent_drift','Không được chuyển câu hỏi kiến thức thành lời chào.')
    if not plan.needs_clarification and plan.retrieval_required and any(norm(e.name) not in norm(plan.resolved_question) for e in plan.resolved_entities):
        raise ApiError(422,'route_resolved_entities_missing','Resolved question chưa chứa đối tượng đã giải tham chiếu.')
    if plan.needs_clarification:
        if not plan.clarification_question or plan.search_queries or plan.retrieval_required:
            raise ApiError(422,'route_clarification_invalid','Clarification không được chạy retrieval.')
        return plan
    reuse=(plan.intent=='recall_history' and history_only(question)) or (plan.intent=='reformat' and format_only(question))
    if reuse and not plan.retrieval_required:
        if not refs or plan.search_queries or plan.required_aspects:
            raise ApiError(422,'route_reuse_invalid','Fast reuse cần nguồn gốc, không có query hoặc aspect mới.')
        return plan
    if plan.intent not in ('greeting','out_of_scope','clinical_red_flag','clarification') and not plan.retrieval_required:
        # Historical answer reuse waits for dedicated citation revalidation. Do not trust a model's fast path.
        raise ApiError(422,'route_retrieval_required','Nội dung chuyên môn hoặc lịch sử cần kiểm tra nguồn.')
    if plan.retrieval_required:
        if not ids or not plan.search_queries:raise ApiError(422,'route_aspects_missing','Thiếu kế hoạch truy vấn.')
        if pointer['requested']:
            by_id={a.id:a for a in plan.required_aspects}
            for query in plan.search_queries+plan.rescue_queries:
                targets={n for aid in query.aspect_ids for n in by_id[aid].entities}
                if any(norm(n) not in norm(query.text) for n in targets):
                    raise ApiError(422,'route_aspect_uncovered','Query tiếp nối phải giữ đủ đối tượng, kể cả mô tả mũi tiêm.')
        covered={i for q in plan.search_queries for i in q.aspect_ids}
        if set(ids)-covered:raise ApiError(422,'route_aspect_uncovered','Không được bỏ yêu cầu vì ngân sách.')
        for a in plan.required_aspects:
            texts=' '.join(norm(q.text) for q in plan.search_queries if a.id in q.aspect_ids)
            if any(axis in norm(a.description) and axis not in texts for axis in ('triệu chứng','chẩn đoán','phòng bệnh')):
                raise ApiError(422,'route_aspect_uncovered','Query thiếu ý bắt buộc của aspect.')
            if any(norm(e) not in texts for e in a.entities):
                raise ApiError(422,'route_aspect_uncovered','Query thiếu đối tượng của aspect.')
        scoped_question=correction_scope['replacement'] if correction_scope else question
        from app.chat.conversation_request import clauses
        # Share unquoted clause boundaries with entity extraction; interrogative
        # tails are not qualifiers. Keep multiple conditions and negations intact.
        for condition in clauses(scoped_question,include_contraindications=True,qualifiers_only=True)[1]:
            fragment=norm(re.sub(r'\s+(?:được mô tả|được trình bày)\s+(?:ra sao|như thế nào)\s*[.?!]*$','',condition,flags=re.I)).strip(' .?!')
            # A query holds 400 characters, so a longer condition can only be kept in resolved_question.
            if fragment not in norm(plan.resolved_question) or len(fragment)<=400 and not any(fragment in norm(q.text) for q in plan.search_queries):
                raise ApiError(422,'route_condition_missing','Không được làm mất điều kiện hoặc phủ định trong query.')
        for condition in pointer['conditions']:
            if norm(condition) not in norm(plan.resolved_question) or not any(norm(condition) in norm(q.text) for q in plan.search_queries):
                raise ApiError(422,'route_condition_missing','Câu hỏi tiếp nối phải giữ điều kiện của đối tượng đang được nhắc tới.')
        # Explicit comparison axes must include every explicitly named entity.
        for axis in ('triệu chứng','chẩn đoán','phòng bệnh'):
            if axis in norm(question):
                relevant=[a for a in plan.required_aspects if axis in norm(a.description)]
                if not relevant or names-{norm(e) for a in relevant for e in a.entities}:
                    raise ApiError(422,'route_aspect_uncovered','Thiếu đối tượng hoặc ý so sánh.')
    return plan


def rule_group(code):
    if code=='route_reference_forbidden':return 'authorization'
    if code in ('route_privacy_blocked','route_safety_blocked'):return 'privacy_safety'
    if code.startswith(('route_entity','route_reference','route_history','route_topic')):return 'reference_provenance'
    if code in ('route_intent_drift','route_condition_missing','route_resolved_entities_missing'):return 'semantic_obligations'
    if code.startswith('route_query'):return 'query_preservation'
    return 'structural_contract'
