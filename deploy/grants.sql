-- Run only as the migration owner. Repeat after every migration. No runtime role owns tables.
revoke create on schema public from public;
revoke all on all tables in schema public from phase_business, phase_chat;
revoke all on all sequences in schema public from phase_business, phase_chat;
grant usage on schema public to phase_business, phase_chat;
grant select, insert, update, delete on all tables in schema public to phase_business;
revoke all on ai_model_call from phase_business;
grant usage, select on all sequences in schema public to phase_business;
grant select on alembic_version, learner, auth_token, consent_record, exam_attempt,
  module, unit, unit_item, unit_session, practice_set, item_response, mastery,
  competency_node, document, passage, glossary_term, question, status_transition,
  session_addition, chat_session, chat_message, suggestion, ai_turn, ai_outbox,
  ai_model_call, ai_purge, question_bloom_label, learner_teaching_profile to phase_chat;
grant select (id,role,active) on staff_user to phase_chat;
grant insert,update,delete on chat_session, chat_message, suggestion, ai_turn, ai_outbox, ai_model_call, ai_purge to phase_chat;
grant insert on activity_event to phase_chat;
grant usage,select on all sequences in schema public to phase_chat;
revoke all on learner_identity from phase_chat;
revoke all on learner_credential from phase_chat;
-- Prevent runtime schema rewrites and table ownership escalation.
revoke all on alembic_version from phase_business;
grant select on alembic_version to phase_business;

-- Derived indexes belong to Chat; approved passage/document content stays read-only.
grant select,insert,update,delete on dialogue_state,conversation_summary,learner_context_memory to phase_chat;
revoke all on dialogue_state,conversation_summary,learner_context_memory from phase_business;
revoke all on embedding_index,passage_embedding from phase_business;
grant select,insert,update,delete on embedding_index,passage_embedding to phase_chat;

-- Publication snapshots are managed by the dedicated operator, never Business/Chat.
revoke insert,update,delete on document,passage,corpus_release,corpus_release_member,corpus_activation,corpus_activation_event from phase_business;
grant select on corpus_release,corpus_release_member,corpus_activation to phase_chat;
do $$ begin
 if exists(select 1 from pg_roles where rolname='phase_publisher') then
  grant usage on schema public to phase_publisher;
  grant select on document,passage,core_issue,competency_node,exam_competency_component,
    corpus_release,corpus_release_member,corpus_activation,corpus_activation_event to phase_publisher;
  grant insert on document,passage,corpus_release,corpus_release_member,corpus_activation,corpus_activation_event to phase_publisher;
  grant update(status) on corpus_release to phase_publisher;
  grant update on corpus_activation to phase_publisher;
 end if;
end $$;

-- Ordered delivery log: terminal entries are written by the transaction trigger.
grant select,insert on ai_turn_event to phase_chat;
grant execute on function corpus_release_guard(text) to phase_chat;
grant select,insert,update,delete on ai_memory_job to phase_chat;

-- Stage9 metadata remains private; gateway/service accounts have purpose-specific access.
grant select,insert,delete on ai_stage_span to phase_chat;
grant select,insert,update,delete on ai_circuit,data_lifecycle_job to phase_chat;
grant select on consent_audit to phase_business;
revoke insert,update,delete on consent_audit from phase_business,phase_chat;
grant select on corpus_evaluation to phase_chat;
do $$ begin
 if exists(select 1 from pg_roles where rolname='phase_publisher') then
  grant select,insert,update on corpus_evaluation to phase_publisher;
 end if;
end $$;
grant select,insert,update,delete on learner_topic_profile,learner_profile_job to phase_chat;

-- Retired Memory is never exposed to Business. Chat only receives the columns
-- required for consent-driven erasure, not permission to serve legacy content.
revoke all on dialogue_state_legacy_v1,session_summary,learner_memory_state,
  learner_memory,memory_index,memory_suppression,memory_outbox from phase_business,phase_chat;
grant delete,select(learner_id) on learner_memory to phase_chat;
grant delete,select(session_id) on session_summary,dialogue_state_legacy_v1 to phase_chat;
grant select(learner_id,status),update(status,lease_token,last_error) on memory_outbox to phase_chat;

-- Explicit learner control is owned by Chat; operation ledger has metadata only.
revoke all on learner_memory_operation,learner_memory_suppression from phase_business;
grant select,insert,update,delete on learner_memory_operation,learner_memory_suppression to phase_chat;
grant update(memory_revision) on learner to phase_chat;
