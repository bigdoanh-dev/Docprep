"""Background estimates from scored assessment events, never chat question complexity."""
from uuid import uuid4
from psycopg.types.json import Jsonb
from app.repo import consent,turns
from app.errors import ApiError

VERSION='assessment-profile-v1'


def aggregate(conn,learner_id):
    turns.lock_learner(conn,learner_id)
    auth=consent.snapshot(conn,learner_id)
    if not auth['grants']['personalization']['granted']:return False
    grant=consent.active(conn,learner_id,'personalization')
    owner=conn.execute('select context_epoch from learner where id=%s and active',(learner_id,)).fetchone()
    if not owner:return False
    rows=conn.execute("""with observed as (select * from item_response where learner_id=%s and created_at>=%s order by id desc limit 10000)
        select q.competency_code,
        coalesce(q.bloom_level_6,l.level,case q.bloom_level when 1 then 2 when 2 then 3 else 4 end) lvl,
        count(*) total,count(*) filter(where r.assistance='no_platform_hint') independent,
        count(*) filter(where r.assistance='no_platform_hint' and r.correct) correct,
        count(*) filter(where r.assistance='assisted') assisted,
        count(*) filter(where r.assistance='unknown') unknown,count(distinct q.id) coverage,
        count(*) filter(where q.bloom_level_6 is not null) reviewed_labels,max(r.id) source_id,max(r.created_at) assessed_at
        from observed r join question q on q.id=r.question_id and q.version=r.question_version
        left join question_bloom_label l on l.question_id=q.id and l.question_version=q.version
        group by q.competency_code,2""",(learner_id,grant['given_at'])).fetchall()
    topics={};source=0
    for row in rows:
        source=max(source,row['source_id'])
        topic=topics.setdefault(row['competency_code'],{'rungs':{},'evidence_count':0,'assisted_count':0,'unknown_count':0,'coverage_items_by_level':{},'quality':'observational-not-clinically-qualified'})
        topic['rungs'][str(row['lvl'])]=[row['independent'],row['correct']]
        topic['evidence_count']+=row['independent'];topic['assisted_count']+=row['assisted'];topic['unknown_count']+=row['unknown']
        topic['coverage_items_by_level'][str(row['lvl'])]=row['coverage'];topic['assessed_at']=max(topic.get('assessed_at',''),str(row['assessed_at']))
        topic['content_bloom_label_reviewed_count']=topic.get('content_bloom_label_reviewed_count',0)+row['reviewed_labels']
    from app.chat.personalize import profile,cfg
    for topic in topics.values():
        got=profile({int(k):tuple(v) for k,v in topic['rungs'].items()},cfg())
        topic['estimated_bloom_observed']={'secure':got[0],'frontier':got[1]} if got else None
    data={'window':'last-10000-assessments-after-current-grant','topics':topics,'qualification':'estimated-from-observed-assessments','assistance_limit':'no_platform_hint does not prove absence of external help'}
    conn.execute('''insert into learner_topic_profile(learner_id,source_id,permission_epoch,schema_version,data)
        values(%s,%s,%s,%s,%s) on conflict(learner_id) do update set source_id=excluded.source_id,
        permission_epoch=excluded.permission_epoch,schema_version=excluded.schema_version,data=excluded.data,updated_at=clock_timestamp()
        where learner_topic_profile.source_id<=excluded.source_id or learner_topic_profile.permission_epoch<>excluded.permission_epoch''',
        (learner_id,source,owner['context_epoch'],VERSION,Jsonb(data)))
    return True


def rungs(conn,learner_id,codes):
    # Current version/permission check occurs on every read, not just at job creation.
    turns.lock_learner(conn,learner_id);auth=consent.snapshot(conn,learner_id)
    if not auth['grants']['personalization']['granted']:return {}
    row=conn.execute('''select p.* from learner_topic_profile p join learner l on l.id=p.learner_id
        where p.learner_id=%s and l.active and p.permission_epoch=l.context_epoch and p.schema_version=%s''',(learner_id,VERSION)).fetchone()
    if not row:return {}
    result={}
    for code in codes[:12]:
        for level,counts in row['data']['topics'].get(code,{}).get('rungs',{}).items():
            old=result.get(int(level),(0,0));result[int(level)]=(old[0]+counts[0],old[1]+counts[1])
    return result


def once(connect):
    token=uuid4()
    with connect() as conn:
        conn.execute("update learner_profile_job set status='failed',error_code='profile_retry_exhausted' where status='running' and attempts>=3 and lease_until<now()")
        job=conn.execute("""update learner_profile_job set status='running',lease_token=%s,lease_until=now()+interval '30 seconds',
            attempts=attempts+1 where learner_id=(select learner_id from learner_profile_job
            where attempts<3 and next_attempt_at<=now() and (status='pending' or (status='running' and lease_until<now()))
            order by source_id for update skip locked limit 1) returning *""",(token,)).fetchone()
    if not job:return False
    try:
        with connect() as conn:
            conn.execute("set local statement_timeout='5s'")
            conn.execute("set local lock_timeout='3s'")
            turns.lock_learner(conn,job['learner_id'])
            current=conn.execute('select *,lease_until>clock_timestamp() live from learner_profile_job where learner_id=%s for update',(job['learner_id'],)).fetchone()
            if not current or current['lease_token']!=token or not current['live'] or current['source_id']!=job['source_id']:return False
            ok=aggregate(conn,job['learner_id'])
            conn.execute("update learner_profile_job set status=%s,lease_until=null,error_code=null where learner_id=%s and lease_token=%s",
                         ('done' if ok else 'skipped',job['learner_id'],token))
        return True
    except Exception as exc:
        permanent=isinstance(exc,ApiError) and exc.status in (403,404,409)
        with connect() as conn:
            conn.execute("""update learner_profile_job set status=%s,lease_until=null,error_code='profile_unavailable',
                next_attempt_at=now()+make_interval(secs=>power(2,attempts)::int) where learner_id=%s and lease_token=%s and status='running'""",
                ('skipped' if permanent else 'failed' if job['attempts']>=3 else 'pending',job['learner_id'],token))
        return True
