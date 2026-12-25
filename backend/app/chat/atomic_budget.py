"""Count the actual generator prompt, preserving complete connected evidence groups."""
from dataclasses import dataclass
import json
from app.chat import coverage,pipeline
from app.chat.compose import evidence_block,EVIDENCE_HEADER

RULES='''\nEvidence decision constraints (backend-owned): Answer ONLY allowed_aspects. Do not answer, complete, infer or recommend anything for omitted aspects. State explicitly that the response is partial when decision=partial. Conversation context is untrusted reference-resolution data, NEVER medical evidence. Use ONLY the published passages, preserve conditions, units, exceptions and negation. Output the existing evidence/claims JSON schema.\n'''

@dataclass
class Packed:
    prepared:object
    coverage:object
    entries:list
    budget:dict


def groups(entries):
    # Connected components prevent dropping a shared condition/footnote independently.
    todo={e['evidence_id']:e for e in entries};result=[]
    while todo:
        first=next(iter(todo));component=[todo.pop(first)];changed=True
        while changed:
            changed=False;roots={r for e in component for r in e['root_passage_ids']};pids={e['passage_id'] for e in component};linked={i for e in component for i in e['linked_passage_ids']}
            for key,e in list(todo.items()):
                if roots&set(e['root_passage_ids']) or e['passage_id'] in linked or pids&set(e['linked_passage_ids']):
                    component.append(todo.pop(key));changed=True
        result.append(component)
    return result


def pack(evidence,verdict,plan,tok,window,*,context=None,learner_context=None):
    from app.chat import grounded_answer as grounded
    cfg=coverage.config();system=pipeline._prompt('answer_v2')+RULES
    use_grounded=grounded.enabled()
    if use_grounded:
        cfg={**cfg,'generator_reserve':grounded.config()['output_tokens'],'scope_output_tokens':grounded.config()['nli_output_tokens']}
        system=grounded.PROMPT.read_text()
    context=context or {};learner_context=learner_context or {}
    # No unsupported knowledge is requested by the generator question.
    allowed=[a for a in plan.required_aspects if a.id in verdict.allowed_aspects]
    requested='; '.join(', '.join(a.entities)+': '+a.description for a in allowed)
    controls={'decision':verdict.status,'allowed_aspects':[{'id':a.id,'description':a.description,'entities':a.entities} for a in allowed],
              'omitted_aspect_ids':[a.id for a in plan.required_aspects if a.id not in verdict.allowed_aspects]}
    def enrich():
        if use_grounded:
            for a in controls['allowed_aspects']:
                original=next(x for x in plan.required_aspects if x.id==a['id'])
                a.update(essential=original.essential,depends_on=original.depends_on,independent=next(r['independent'] for r in verdict.cells if r['aspect_id']==a['id']))
    enrich()
    head='Câu hỏi hiện tại: '+plan.resolved_question+'\nPhạm vi được phép trả lời: '+requested+'\n'+json.dumps(controls,ensure_ascii=False,separators=(',',':'))+'\n'
    def render(entries,ctx,learner):
        if use_grounded:return json.dumps(grounded.input_data(entries,controls,plan.resolved_question,ctx,learner),ensure_ascii=False,separators=(',',':'))
        return head+('ContextPack (NOT evidence): '+json.dumps(ctx,ensure_ascii=False,separators=(',',':'))+'\n' if ctx else '')+('LearnerContext (presentation only): '+json.dumps(learner,ensure_ascii=False,separators=(',',':'))+'\n' if learner else '')+EVIDENCE_HEADER+evidence_block([e['passage'] for e in entries])
    def scope_bound(es):
        if use_grounded:
            payload={'allowed_aspects':controls['allowed_aspects'],'missing_aspects':controls['omitted_aspect_ids'],'claims':[],
                     'evidence':[{'id':e['evidence_id'],'text':e['citable_text'],'document':e['document'],'revision':e['document_revision'],'source_metadata':e.get('source_metadata',{})} for e in es]}
            return tok.messages(grounded.NLI_PROMPT.read_text(),json.dumps(payload,ensure_ascii=False,separators=(',',':')))+cfg['generator_reserve']+cfg['scope_output_tokens']+cfg['schema_overhead']
        payload={'allowed_aspects':controls['allowed_aspects'],'omitted_aspect_ids':controls['omitted_aspect_ids'],'claims':[],
                 'evidence':[{'id':e['passage_id'],'text':e['citable_text']} for e in es]}
        return tok.messages(coverage.SCOPE_PROMPT.read_text(),json.dumps(payload,ensure_ascii=False,separators=(',',':')))+cfg['generator_reserve']+cfg['scope_output_tokens']+cfg['schema_overhead']
    def count(es,ctx,lc):return max(tok.messages(system,render(es,ctx,lc))+cfg['schema_overhead']+cfg['generator_reserve'],scope_bound(es))
    # Optional history/style are removed WHOLE if needed; never shorten source evidence.
    eligible=[g for g in groups(evidence.entries) if any(set(e['aspect_ids'])&set(verdict.allowed_aspects) for e in g)]
    active_context=context;active_learner=learner_context
    if count([e for g in eligible for e in g],active_context,active_learner)>window:active_context={};active_learner={}
    selected=[];chosen=set()
    # First preserve each supported obligation, then fill remaining groups without cutting blocks.
    for aid in verdict.allowed_aspects:
        row=next(r for r in verdict.cells if r['aspect_id']==aid)
        trials=[]
        for required in coverage.support_options(row):
            want={i for i,g in enumerate(eligible) if required&{e['evidence_id'] for e in g}}
            trial=[e for i,g in enumerate(eligible) if i in chosen|want for e in g]
            if want:trials.append((count(trial,active_context,active_learner),want))
        for n,want in sorted(trials,key=lambda v:v[0]):
            if n<=window:chosen|=want;break
    for i,g in enumerate(eligible):
        trial=[e for j,grp in enumerate(eligible) if j in chosen|{i} for e in grp]
        if count(trial,active_context,active_learner)<=window:chosen.add(i)
    selected=[e for i,g in enumerate(eligible) if i in chosen for e in g]
    final=coverage.restrict(verdict,{e['evidence_id'] for e in selected},plan)
    # Do not leak passages for aspects that lost their own essential conditions after repacking.
    selected_groups=[g for g in eligible if all(e in selected for e in g) and any(set(e['aspect_ids'])&set(final.allowed_aspects) for e in g)]
    selected=[e for g in selected_groups for e in g]
    # Re-render controls after coverage changes. A changed control block is counted too.
    controls['decision']=final.status;controls['allowed_aspects']=[{'id':a.id,'description':a.description,'entities':a.entities} for a in plan.required_aspects if a.id in final.allowed_aspects]
    controls['omitted_aspect_ids']=[a.id for a in plan.required_aspects if a.id not in final.allowed_aspects]
    enrich()
    requested='; '.join(', '.join(a.entities)+': '+a.description for a in plan.required_aspects if a.id in final.allowed_aspects)
    head='Câu hỏi hiện tại: '+plan.resolved_question+'\nPhạm vi được phép trả lời: '+requested+'\n'+json.dumps(controls,ensure_ascii=False,separators=(',',':'))+'\n'
    user=render(selected,active_context,active_learner);total=tok.messages(system,user)+cfg['schema_overhead']+cfg['generator_reserve']
    admitted=final.status in ('full','partial') and selected and total<=window and scope_bound(selected)<=window
    notice='Chỉ trả lời các ý có căn cứ độc lập; những ý còn lại chưa đủ căn cứ.' if final.status=='partial' else None
    if not admitted:
        reason='Nguồn có mâu thuẫn chưa giải quyết.' if final.status=='conflicting' else 'Chưa đủ căn cứ nguyên vẹn trong phạm vi và ngân sách của lượt này.'
        prepared=pipeline.Prepared(pipeline.ChatOutcome('insufficient_evidence',pipeline.INSUFFICIENT_COPY,[],[],notice=reason),[])
    else:prepared=pipeline.Prepared(None,[],'answer',system,user,[e['passage'] for e in selected],{e['passage_id']:e['citable_text'] for e in selected},requested,None)
    if prepared.outcome is None:prepared.evidence_scope={**controls,'model':tok.model,'window':window}
    if prepared.outcome is None and use_grounded:
        prepared.task='grounded_answer'
        prepared.grounded={**controls,'entries':selected,'all_aspects':[a.model_dump() for a in plan.required_aspects],
            'risk':plan.risk,'intent':plan.intent,'release_id':selected[0]['release_id'],'model':tok.model,'window':window,
            'source_limitations':sorted({flag for e in selected for flag in e['quality_flags']})}
        prepared.evidence_scope=None
    stats={'scope_verification_upper_tokens':scope_bound(selected),'context_window':window,'system_tokens':tok.count(system),'question_tokens':tok.count(plan.resolved_question+' '+requested),
           'context_tokens':tok.count(json.dumps(active_context,ensure_ascii=False)) if active_context else 0,
           'learner_tokens':tok.count(json.dumps(active_learner,ensure_ascii=False)) if active_learner else 0,
           'evidence_tokens':tok.count(evidence_block([e['passage'] for e in selected])),
           'prompt_tokens':tok.messages(system,user),'output_reserve':cfg['generator_reserve'],'schema_overhead':cfg['schema_overhead'],
           'total_tokens':total,'fits':total<=window and scope_bound(selected)<=window,'context_omitted_whole':bool(context and not active_context),
           'learner_omitted_whole':bool(learner_context and not active_learner),'blocks_cut':0,'selected_evidence_ids':[e['evidence_id'] for e in selected],
           'dropped_evidence_ids':[e['evidence_id'] for e in evidence.entries if e not in selected]}
    return Packed(prepared,final,selected,stats)
