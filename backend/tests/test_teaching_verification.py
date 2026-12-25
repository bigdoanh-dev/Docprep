"""Regressions from Qwen's actual malformed check / wrong-reference failures."""
import copy
import dataclasses
import json
import re

import pytest
from app.chat import teaching, teaching_check, teaching_content, teaching_repair, teaching_render as tr
from app.chat.pipeline import _ask_model
from app.chat.retrieval import Passage
from app.errors import ApiError
from app.gateway import FakeGateway
from tests.test_adaptive_teaching import fixture, PASSAGE, CLAIMS


def yes(user):
    return {'verdicts': {str(i): 'yes' for i in range(teaching_check.count(user))}}


def test_source_and_teaching_verdicts_have_separate_contexts_and_cannot_override_each_other():
    calls=[];trace=[]
    review={'question':'Giải thích A.', 'response':'A là nội dung đang được giải thích.',
            'question_requirements':[{'id':'q0','text':'Giải thích A.'}], 'teaching_requirements':'Giải nghĩa bằng lời.'}
    def ask(task,system,user):
        calls.append((system,user));result=yes(user)
        if 'Cited passages:' in user:
            assert 'Check type:' not in user and system==tr.CHECK_SYSTEM
            result['verdicts']['0']='no'
        else:
            assert system==tr.REVIEW_SYSTEM and 'NOT a source-entailment task' in system
            assert 'Check type: question_requirement' in user
        return result
    got=tr._entailed(ask,[('A','Nguồn chưa hỗ trợ A.')],review,trace)
    assert got==[False,True,True] and len(calls)==2
    assert [d['kind'] for d in trace]==['source','teaching']


@pytest.mark.parametrize('recover',[True,False])
def test_a_malformed_teaching_grader_retries_without_rechecking_the_source(recover):
    calls=[]
    def ask(task,system,user):
        kind='source' if 'Cited passages:' in user else 'teaching';calls.append(kind)
        if kind=='source' or recover and calls.count('teaching')==2:return yes(user)
        return {'i':0,'verdict':'yes'}
    review={'question':'A là gì?', 'response':'A.', 'teaching_requirements':'Giải nghĩa.'}
    if recover:
        assert tr._entailed(ask,[('A','A')],review)==[True,True]
    else:
        with pytest.raises(teaching_check.CheckFormatError):tr._entailed(ask,[('A','A')],review)
    assert calls==['source','teaching','teaching']


def test_internal_parenthesized_citations_are_not_numeric_facts_and_do_not_mask_real_numbers():
    refs={'r1':{'passage_id':'v','quote':'Mũi này được thực hiện trong vòng 24 giờ.'}}
    value={'section':'explain','text':'Thực hiện trong vòng 24 giờ (theo r1).','evidence':[{'reference':'r1'}]}
    tr._proof(value,refs,None)
    assert value['text']=='Thực hiện trong vòng 24 giờ.'
    for text,missing in [('Thực hiện trong vòng 48 giờ (theo r1).','48'),
                         ('Thực hiện trong vòng 24 giờ (theo r99).','99')]:
        with pytest.raises(ValueError,match=missing):tr._proof({**value,'text':text},refs,None)


def test_source_audit_commentary_is_rejected_as_a_reference_leak_without_hiding_real_numbers():
    refs={'r1':{'passage_id':'v','quote':'Mũi này được thực hiện trong vòng 24 giờ.'}}
    value={'section':'explain','text':'Trích đoạn r1 nói thực hiện trong vòng 24 giờ.', 'evidence':[{'reference':'r1'}]}
    with pytest.raises(ValueError) as error:tr._proof(value,refs,None)
    assert 'mã tham chiếu nội bộ' in str(error.value) and 'dùng số' not in str(error.value)
    with pytest.raises(ValueError) as error:tr._proof({**value,'text':value['text'].replace('24','48')},refs,None)
    assert 'mã tham chiếu nội bộ' in str(error.value) and 'số 48' in str(error.value)


@pytest.mark.parametrize('bloom',['B1','B2','B3','B4','B5'])
def test_each_explicitly_requested_term_has_a_named_required_slot_at_every_bloom(bloom):
    question='So sánh hai chỉ số? Giải thích cả bỏ sót và dương tính giả.'
    def ask(task,system,user):
        if task=='check':return yes(user)
        request=json.loads(user);root='lesson' if bloom in ('B1','B2') else 'sentences'
        assert request['teaching_contract']['terms']=={'q1':'bỏ sót','q2':'dương tính giả'}
        fields=tr.output_schema(request)['properties'][root]['properties']
        assert set(fields['terms']['required'])=={'q1','q2'}
        return fixture(bloom,question)
    result=tr.render(ask,question,CLAIMS,[PASSAGE],teaching.TeachingPolicy('sang-loc','Sàng lọc',bloom,'learning',''))
    assert result.claims and any('bỏ sót:' in c.text for c in result.claims)
    assert any('dương tính giả:' in c.text for c in result.claims)


@pytest.mark.parametrize('invalid',['missing','unknown','duplicate'])
def test_missing_or_unrequested_term_ids_cannot_pass_even_when_grader_would_say_yes(invalid):
    question='Giải thích cả bỏ sót và dương tính giả.'
    def ask(task,system,user):
        assert task=='render'  # Wrong mandatory shape is rejected before grading.
        value=fixture('B2',question)
        if invalid=='missing':del value['lesson']['terms']['q0']
        elif invalid=='unknown':value['lesson']['terms']['forged']=value['lesson']['terms']['q0']
        else:value['lesson']['terms']['q1']=copy.deepcopy(value['lesson']['terms']['q0'])
        return value
    result=tr.render(ask,question,CLAIMS,[PASSAGE],teaching.TeachingPolicy('sang-loc','Sàng lọc','B2','learning',''))
    assert result.claims is None and 'terms' in result.failure


def test_term_repair_keeps_the_other_explanation_and_binds_meaning_to_the_requested_term():
    question='Giải thích cả bỏ sót và dương tính giả.'
    original=fixture('B2',question)
    targets={'terms.q1':{}}
    new={'text':'Người không có bệnh nhưng phép kiểm tra báo có bệnh.', 'evidence':[{'reference':'r4'}]}
    patched=teaching_repair.merge(original,{'patches':{'terms.q1':new}},targets,True)
    assert patched['lesson']['terms']['q0']==original['lesson']['terms']['q0']
    assert original['lesson']['terms']['q1'] is not patched['lesson']['terms']['q1']
    required,foundation,beginner=tr.contract(teaching.TeachingPolicy('sang-loc','Sàng lọc','B2','learning',''),question)
    units=tr._units(patched,required,foundation,beginner,None,{'q0':'bỏ sót','q1':'dương tính giả'})
    term=next(u for u in units if u['_id']=='terms.q1')
    assert term['text'].startswith('dương tính giả:')
    assert term['text'].endswith(new['text'])  # Source verification sees label AND explanation.


@pytest.mark.parametrize('raw', [None, {}, {'i': 0, 'verdict': 'yes'}, {'verdicts': {'0': 'yes'}},
    {'verdicts': [{'i': 0, 'verdict': 'yes'}, {'i': 0, 'verdict': 'yes'}]},
    {'verdicts': [{'i': True, 'verdict': 'yes'}, {'i': 1, 'verdict': 'yes'}]},
    {'verdicts': [{'i': '0', 'verdict': 'yes'}, {'i': 1, 'verdict': 'yes'}]},
    {'verdicts': {'0': 'YES', '1': 'yes'}}, {'verdicts': {'0': 'yes', '1': True}},
    {'verdicts': {'0': 'yes', '1': 'yes', '2': 'yes'}},
    {'verdicts': {'0': 'yes', '1': 'yes'}, 'extra': 'not allowed'}])
def test_checker_never_interprets_invalid_shape_as_a_content_verdict(raw):
    with pytest.raises(teaching_check.CheckFormatError):teaching_check.decode(raw, 2)


@pytest.mark.parametrize('meta', ['[]','null','{"version":"other","count":2}',
    '{"version":"teaching-check-v2","count":true}', '{"version":"teaching-check-v2","count":0}'])
def test_schema_is_not_enabled_by_an_invalid_contract(meta):
    assert teaching_check.schema(teaching_check.PREFIX+meta+'\n') is None
    assert teaching_check.schema('ordinary check without teaching envelope') is None


@pytest.mark.parametrize('recover', [True, False])
def test_malformed_checker_retries_only_the_checker_and_keeps_the_same_draft(recover):
    calls=[]
    def ask(task, system, user):
        calls.append(task)
        if task=='render':return fixture('B2')
        if recover and calls.count('check')>=2:return yes(user)
        return {'i':0, 'verdict':'yes'}  # Captured Qwen response: valid JSON, wrong contract.
    result=tr.render(ask,'So sánh độ nhạy và độ đặc hiệu?',CLAIMS,[PASSAGE],
        teaching.TeachingPolicy('sang-loc','Sàng lọc','B2','learning',''))
    assert calls==(['render','check','check','check'] if recover else ['render','check','check'])
    assert (result.claims is not None)==recover
    assert result.failure==(None if recover else 'checker_format')
    assert any(d['code']=='checker_format' for d in result.diagnostics)
    assert not any('text' in d or 'question' in d or 'source' in d for d in result.diagnostics)


def test_duplicate_json_keys_are_not_lost_before_the_checker_can_retry():
    user=teaching_check.envelope(1)+'Claim 0: text\nCited passages:\ntext'
    gateway=FakeGateway(['{"verdicts":{"0":"yes","0":"no"}}','{"verdicts":{"0":"yes"}}'])
    first,_=_ask_model(gateway,'check','system',user)
    assert first is None and len(gateway.calls)==1
    second,_=_ask_model(gateway,'check','system',user)
    assert teaching_check.decode(second,1)==['yes']


def test_numeric_reference_repair_cannot_rewrite_an_already_valid_answer():
    passage=dataclasses.replace(PASSAGE,text=PASSAGE.text+' Kết quả ghi nhận là 24%.')
    ref=next(k for k,r in tr.references([passage]).items() if '24%' in r['quote'])
    original=fixture('B2');original['lesson']['explain'][0]['text']+=' Kết quả ghi nhận là 24%.'
    calls=[]
    def ask(task,system,user):
        calls.append(task)
        if task=='check':return yes(user)
        request=json.loads(user)
        if 'repair_units' not in request:return copy.deepcopy(original)
        assert set(request['repair_units'])=={'explain.0'}
        changed=copy.deepcopy(original['lesson']['explain'][0]);changed['evidence'].append({'reference':ref})
        return {'patches':{'explain.0':changed}}
    result=tr.render(ask,'So sánh độ nhạy và độ đặc hiệu?',CLAIMS,[passage],
        teaching.TeachingPolicy('sang-loc','Sàng lọc','B2','learning',''))
    assert result.claims and calls==['render','check','check','render','check','check']
    assert all(any(c.text in out.text for out in result.claims) for c in CLAIMS)
    assert original['lesson']['explain'][0]['evidence']==[{'reference':'r1'}]


def test_unit_patch_rejects_unrequested_or_missing_units():
    original=fixture('B2');targets={'explain.0':{}}
    with pytest.raises(ValueError,match='targets'):
        teaching_repair.merge(original,{'patches':{'answer.0':original['lesson']['answer'][0]}},targets,True)
    with pytest.raises(ValueError,match='targets'):
        teaching_repair.merge(original,{'patches':{}},targets,True)


def test_one_repair_receives_numeric_strength_and_independent_meaning_errors_together():
    passage=dataclasses.replace(PASSAGE,text=PASSAGE.text+' Kết quả ghi nhận là 24%.')
    ref=next(k for k,r in tr.references([passage]).items() if '24%' in r['quote'])
    original=fixture('B2');bad=copy.deepcopy(original)
    bad['lesson']['explain'][0]['text']+=' Kết quả 24% đảm bảo hiệu quả tối ưu.'
    bad['lesson']['takeaway'][0]['text']='Mũi tiêm này tạo ra hàng rào miễn dịch ngay lập tức cho mọi người.'
    checked=[];patched=[]
    def ask(task,system,user):
        if task=='check':
            checked.append(user);result=yes(user)
            for i,text in re.findall(r'^Claim (\d+): (.*)',user,re.M):
                if text==bad['lesson']['takeaway'][0]['text']:result['verdicts'][i]='no'
            return result
        request=json.loads(user)
        if 'repair_units' not in request:return copy.deepcopy(bad)
        targets=request['repair_units'];patched.append(targets)
        assert set(targets)=={'explain.0','takeaway.0'}
        assert bad['lesson']['explain'][0]['text'] not in user
        assert bad['lesson']['takeaway'][0]['text'] not in user
        assert request['repair']['accepted_units']['answer.0']['text']==original['lesson']['answer'][0]['text']
        reason=targets['explain.0']['validation_error']
        assert 'số 24' in reason and 'khẳng định' in reason and 'tối ưu' in reason
        fixed=copy.deepcopy(original['lesson']['explain'][0])
        fixed['text']+=' Kết quả ghi nhận là 24%.';fixed['evidence'].append({'reference':ref})
        return {'patches':{'explain.0':fixed,'takeaway.0':original['lesson']['takeaway'][0]}}
    result=tr.render(ask,'So sánh hai chỉ số?',CLAIMS,[passage],teaching.TeachingPolicy('sang-loc','Sàng lọc','B2','learning',''))
    assert result.claims and len(patched)==1 and len(checked)==4
    assert teaching_check.count(checked[2])<teaching_check.count(checked[0])+1
    assert {d['code'] for d in result.diagnostics}>={'source_number','assertion_strength','unit_not_entailed'}


def test_repair_names_the_missing_term_instead_of_only_saying_answer_incomplete():
    question='So sánh hai chỉ số? Giải thích cả bỏ sót và dương tính giả.'
    checked=[];repaired=[]
    def ask(task,system,user):
        if task=='check':
            checked.append(user);result=yes(user)
            if 'Check type: question_requirement' in user and sum('Check type: question_requirement' in u for u in checked)==1:
                indices=re.findall(r'^Claim (\d+): Check type: question_requirement',user,re.M)
                result['verdicts'][indices[-1]]='no'
            return result
        request=json.loads(user)
        if 'repair_units' not in request:return fixture('B2', question)
        missing=request['repair']['unanswered_requirements'];repaired.append(missing)
        assert len(missing)==1 and missing[0]['focus']=='dương tính giả'
        assert missing[0]['text']=='Giải thích cả bỏ sót và dương tính giả.'
        assert not any(key.startswith('answer.') for key in request['repair_units'])
        original=fixture('B2', question)['lesson']
        assert set(request['repair_units'])=={'terms.q2'}
        return {'patches':{'terms.q2':original['terms']['q2']}}
    result=tr.render(ask,question,CLAIMS,[PASSAGE],teaching.TeachingPolicy('sang-loc','Sàng lọc','B2','learning',''))
    assert result.claims and len(repaired)==1 and len(checked)==4


def test_good_units_are_not_rewritten_or_rejudged_after_one_bad_explanation():
    seen=[];patched='Trong nhóm người thực sự có bệnh, ta xét khả năng phép kiểm tra nhận ra những người có bệnh.'
    def ask(task,system,user):
        if task=='render':
            if 'repair_units' in json.loads(user):
                assert set(json.loads(user)['repair_units'])=={'explain.0'}
                return {'patches':{'explain.0':{'text':patched,'evidence':[{'reference':'r1'}]}}}
            return fixture('B2')
        seen.append(user);result=yes(user)
        if len(seen)==1:result['verdicts']['2']='no'
        return result
    result=tr.render(ask,'So sánh độ nhạy và độ đặc hiệu?',CLAIMS,[PASSAGE],
        teaching.TeachingPolicy('sang-loc','Sàng lọc','B2','learning',''))
    assert result.claims and len(seen)==4
    assert teaching_check.count(seen[2])<teaching_check.count(seen[0])
    assert seen[2].split('Claim 0: ',1)[1].startswith(patched)


def test_explicit_question_clauses_are_checked_individually():
    question='So sánh hai chỉ số? Giải thích cả bỏ sót và dương tính giả.'
    checks=[]
    def ask(task,system,user):
        if task=='render':return fixture('B2', question)
        checks.append(user);result=yes(user)
        if 'Check type: question_requirement' not in user:return result
        assert user.count('Check type: question_requirement\n')==3
        assert '"focus": "bỏ sót"' in user and '"focus": "dương tính giả"' in user
        # Comparison and first explanation are covered; the other is missing.
        indices=[int(i) for i in re.findall(r'^Claim (\d+): Check type: question_requirement',user,re.M)]
        result['verdicts'][str(indices[2])]='no';return result
    result=tr.render(ask,question,CLAIMS,[PASSAGE],teaching.TeachingPolicy('sang-loc','Sàng lọc','B2','learning',''))
    assert result.claims is None and any(d['code']=='question_coverage' for d in result.diagnostics)


def test_additional_explanation_sources_survive_even_when_not_cited_by_the_base():
    text='Cần đọc đúng đối tượng trong mỗi nhóm để phân biệt ý nghĩa của hai chỉ số.'
    support=dataclasses.replace(PASSAGE,id='support',text=text)
    unrelated=Passage('v','v','Tiêm chủng',None,None,None,None,'Không thuộc chủ đề đang hỏi.',1,'CI-04')
    def ask(task,system,user):
        if task=='check':return yes(user)
        request=json.loads(user);refs=request['references']
        assert {r['passage_id'] for r in refs.values()}=={'p1','support'}
        assert len(request['content_packet']['base_claims'])==2
        ref=next(k for k,v in refs.items() if v['passage_id']=='support')
        result=fixture('B2');result['lesson']['explain']=[{'text':text,'evidence':[{'reference':ref}]}]
        return result
    result=tr.render(ask,'So sánh hai chỉ số?',CLAIMS,[PASSAGE,support,unrelated],teaching.TeachingPolicy('sang-loc','Sàng lọc','B2','learning',''))
    assert result.claims and any(c.passage_ids==['support'] for c in result.claims)


@pytest.mark.parametrize('text,expected', [
    ('Không phải là lựa chọn tốt nhất cho mọi mục đích.',set()),
    ('Không thể coi test này là tốt nhất trong mọi tình huống.',set()),
    ('Không phải tốt nhất, nhưng đảm bảo hiệu quả tối ưu.',{'assurance','optimal'}),
    ('Không phải chỉ tốt nhất; đây còn là tối ưu.',{'best','optimal'}),
    ('Không phải là không tốt nhất.',{'best'}),
    ('Test không bỏ sót ai.',{'no_misses'}),
    ('Không đảm bảo test không bỏ sót ai.',set()),
    ('Không phải là tốt nhất. Xét nghiệm chắc chắn có hiệu quả.',{'assurance'}),
])
def test_negation_does_not_swallow_a_separate_positive_assertion(text,expected):
    assert tr._strengths(text)==expected


def test_grades_named_in_the_question_are_not_missing_figures_but_every_real_number_still_is():
    refs={'r2':{'passage_id':'v','quote':'Khuyến cáo thay đổi lối sống kết hợp dùng thuốc ngay trong mọi trường hợp.'}}
    question='So sánh tăng huyết áp độ 1 và độ 2 theo hướng dẫn.'
    def proof(text,q=question):
        tr._proof({'section':'comparison','text':text,'evidence':[{'reference':'r2'}]},refs,None,q)
    proof('Khác với độ 1, tăng huyết áp độ 2 cần dùng thuốc ngay.')
    for text,missing in [('Tăng huyết áp độ 2 từ 160 mmHg cần dùng thuốc ngay.','160'),   # invented threshold
                         ('Tăng huyết áp độ 3 cần dùng thuốc ngay.','3'),                 # grade nobody asked about
                         ('Độ 2 dùng 2 thuốc ngay.','2'),                                 # same digit used as a dose
                         ('Dùng thuốc nồng độ 2 mg ngay.','2'),('Pha ở nhiệt độ 2 rồi dùng ngay.','2'),
                         ('Dùng thuốc độ 2,5 ngay.','2.5'),('Dùng độ 2 mg ngay.','2'),('Độ 1–2 dùng thuốc ngay.','1, 2')]:
        with pytest.raises(ValueError,match='dùng số '+missing.replace('.','[.]')+' không'):proof(text)
    with pytest.raises(ValueError,match='dùng số 2'):proof('Độ 2 cần dùng thuốc ngay.','Khi nào dùng thuốc ngay?')
    with pytest.raises(ValueError,match='dùng số 2'):proof('Dùng thuốc nồng độ 2 ngay.','Dùng nồng độ 2 khi nào?')


B2=teaching.TeachingPolicy('sang-loc','Sàng lọc','B2','learning','')


@pytest.mark.parametrize('grade,shown',[('partial',True),('no',False)])
def test_only_a_partial_pedagogy_grade_is_shown_and_only_after_a_repair_that_may_edit_the_answer(grade,shown):
    repairs=[]
    def ask(task,system,user):
        if task=='render':
            request=json.loads(user)
            if 'repair_units' not in request:return fixture('B2')
            repairs.append(set(request['repair_units']));lesson=fixture('B2')['lesson']
            return {'patches':{k:lesson[k.split('.')[0]][int(k.split('.')[1])] for k in request['repair_units']}}
        result=yes(user)
        if 'Check type: teaching_requirements' in user:result['verdicts'][max(result['verdicts'],key=int)]=grade
        return result
    result=tr.render(ask,'So sánh hai chỉ số?',CLAIMS,[PASSAGE],B2)
    assert (result.claims is not None)==shown and len(repairs)==(1 if shown else 2)
    assert any(i.startswith('answer.') for i in repairs[0])
    assert not shown or result.diagnostics[-1]['teaching']=='partial'


def test_a_repair_that_breaks_a_verified_lesson_shows_that_lesson_not_the_broken_one():
    def ask(task,system,user):
        if task=='render':
            request=json.loads(user)
            if 'repair_units' not in request:return fixture('B2')
            unit=fixture('B2')['lesson']['answer'][0]
            return {'patches':{k:{**unit,'text':f'Ý bịa thêm ở phần {k} nói rằng cần đủ 95% số người bệnh trong mọi nhóm.'} for k in request['repair_units']}}
        result=yes(user)
        if 'Check type: teaching_requirements' in user:result['verdicts'][max(result['verdicts'],key=int)]='partial'
        return result
    result=tr.render(ask,'So sánh hai chỉ số?',CLAIMS,[PASSAGE],B2)
    assert result.failure is None and '95%' not in ' '.join(c.text for c in result.claims)
    assert '95' in result.diagnostics[-1]['repair_failure']


def test_a_partial_source_grade_is_never_shown():
    def ask(task,system,user):
        if task=='render':return fixture('B2')
        result=yes(user)
        if 'Check type:' not in user:result['verdicts']['0']='partial'
        return result
    assert tr.render(ask,'So sánh hai chỉ số?',CLAIMS,[PASSAGE],B2).claims is None


@pytest.mark.parametrize('text,expected',[
    ('Điểm khác nhau lớn nhất là cách xử trí.','Điểm khác nhau đáng chú ý là cách xử trí.'),
    ('Khác biệt quan trọng nhất là thuốc.','Khác biệt đáng chú ý là thuốc.'),
    ('Đây không phải điểm khác nhau lớn nhất.','Đây không phải điểm khác nhau lớn nhất.'),
    ('Nguy cơ cao nhất ở độ 2.','Nguy cơ cao nhất ở độ 2.'),       # a medical ranking still fails the check
])
def test_only_a_rhetorical_ranking_of_differences_is_softened(text,expected):
    assert tr._soften(text)==expected


def test_exhausted_turn_budget_or_time_falls_back_to_the_base_instead_of_losing_the_turn():
    def ask(code):
        def inner(task,system,user):
            if task=='render':return {}
            raise AssertionError
        def spent(*_):raise ApiError(409,code,'x')
        return spent if code else inner
    assert tr.render(ask('turn_budget_exhausted'),'So sánh?',CLAIMS,[PASSAGE],B2).failure=='turn_budget'
    with pytest.raises(ApiError):tr.render(ask('ai_cancelled'),'So sánh?',CLAIMS,[PASSAGE],B2)
    late=tr.render(ask(None),'So sánh?',CLAIMS,[PASSAGE],B2,remaining=lambda:-1)
    assert late.claims is None and late.diagnostics[-1]['code']=='repair_time'
