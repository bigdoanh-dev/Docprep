"""Snapshot the exact checked-in seed passages for explicitly opted-in local trials.

This is not the reviewed Content publishing path. It preserves seed passage IDs,
labels the snapshot unreviewed, and cannot be used outside dev/test.
Run in the Compose seed service with the local fixture flags and --apply.
"""
import argparse
import hashlib
import json
import os
from uuid import NAMESPACE_URL, uuid5

from psycopg.types.json import Jsonb
from app.config import app_env, settings
from app.content.publication import activate
from app.db import connect
from seed.content import load_content


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    if app_env() not in ('dev', 'test'):
        raise SystemExit('Local demo snapshots require APP_ENV=dev/test.')
    version = settings()['corpus_version']
    seed = load_content()['documents']
    expected = {p['id']: (d, p) for d in seed for p in d.get('passages', [])}
    with connect() as conn:
        conn.execute('select pg_advisory_xact_lock(7419004)')
        rows = conn.execute('''select p.id,p.document_id,p.text,p.context,p.chapter,p.section,p.article,
            p.page_start,p.page_end,p.competency_code,p.corpus_version,p.release_id,d.title,d.demo_label
            from passage p join document d on d.id=p.document_id
            where p.id=any(%s) and not d.is_synthetic order by p.id for update of p,d''', (list(expected),)).fetchall()
        document_ids = {r['document_id'] for r in rows}
        available = {pid for pid, (d, _) in expected.items() if d['id'] in document_ids}
        if not rows or {r['id'] for r in rows} != available:
            raise SystemExit('Seed passages are incomplete; no source changed.')
        chunks = []
        for row in rows:
            document, passage = expected[row['id']]
            context = ' '.join(x for x in (document['title'], passage.get('chapter'), passage.get('section')) if x)
            wanted = {'document_id': document['id'], 'text': passage['text'].strip(), 'context': context,
                'chapter': passage.get('chapter'), 'section': passage.get('section'), 'article': passage.get('article'),
                'page_start': passage.get('page'), 'page_end': passage.get('page_end', passage.get('page')),
                'competency_code': passage['competency_code'], 'corpus_version': version,
                'title': document['title'], 'demo_label': document['demo_label']}
            if any(row[k] != v for k, v in wanted.items()):
                raise SystemExit('Existing sources differ from checked-in demo seed; no source changed.')
            chunks.append({'passage_id': row['id'], **wanted})
        manifest = {'schema': 'unreviewed.demo-seed.v1', 'version': version, 'trust': 'local_dev',
            'reviewed': False, 'expert_approval': False, 'source': 'checked_in_seed', 'passages': chunks}
        sha = digest(manifest)
        old = conn.execute('select * from corpus_release where version=%s', (version,)).fetchone()
        if old:
            if old['manifest_sha256'] != sha or old['status'] != 'ready':
                raise SystemExit('An incompatible or inactive release already uses this version; no source changed.')
            if any(str(r['release_id']) != str(old['id']) for r in rows):
                raise SystemExit('Existing demo snapshot has inconsistent passage links.')
            print(json.dumps({'reused': True, 'version': version, 'passages': len(rows), 'reviewed': False}))
            return
        if any(r['release_id'] is not None for r in rows):
            raise SystemExit('A seed source already belongs to another immutable release.')
        if not args.apply:
            print(json.dumps({'apply': False, 'version': version, 'documents': len(document_ids),
                'passages': len(rows), 'manifest_sha256': sha, 'reviewed': False}))
            return
        if os.environ.get('PHASE_ALLOW_UNVERIFIED_CORPUS') != '1' or os.environ.get('PHASE_RELEASE_GATE_REQUIRED') != '0':
            raise SystemExit('Explicit unreviewed local-fixture flags required; no source changed.')
        rid = uuid5(NAMESPACE_URL, 'docprep:unreviewed-demo:' + sha)
        conn.execute('''insert into corpus_release(id,version,manifest,manifest_sha256,trust,status)
            values(%s,%s,%s,%s,'local_dev','candidate')''', (rid, version, Jsonb(manifest), sha))
        for chunk in chunks:
            pid = chunk['passage_id']
            source_hash = digest(chunk)
            conn.execute('update passage set release_id=%s where id=%s and release_id is null', (rid, pid))
            conn.execute('''insert into corpus_release_member
                (release_id,passage_id,source_chunk_ref,source_revision_ref,source_hash,classification_snapshot,approval_snapshot)
                values(%s,%s,%s,%s,%s,%s,%s)''',
                (rid, pid, pid, 'demo-seed:' + source_hash, source_hash,
                 Jsonb({'competency_code': chunk['competency_code'], 'source': 'unreviewed_demo_seed'}),
                 Jsonb([])))
        activate(conn, version, 'local-demo-bootstrap',
            'User selected existing unreviewed seed data for local chatbot trials; no expert approval or signed release.')
        print(json.dumps({'applied': True, 'version': version, 'documents': len(document_ids),
            'passages': len(rows), 'reviewed': False, 'release_id': str(rid)}))


if __name__ == '__main__':
    main()
