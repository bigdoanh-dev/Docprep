"""Business writes assessment snapshots. Chat SELECTs only; no recalculation in chat."""
from psycopg.types.json import Jsonb


def get(conn, learner_id):
    return conn.execute("select profiles,source,updated_at from learner_teaching_profile where learner_id=%s",
                        (learner_id,)).fetchone()


def put(conn, learner_id, profiles, now, *, source):
    conn.execute("""insert into learner_teaching_profile(learner_id,profiles,source,updated_at) values (%s,%s,%s,%s)
                    on conflict(learner_id) do update set profiles=excluded.profiles,
                      source=excluded.source,updated_at=excluded.updated_at""", (learner_id, Jsonb(profiles), source, now))


def delete_imported(conn, learner_id):
    conn.execute("delete from learner_teaching_profile where learner_id=%s and source='imported_demo'", (learner_id,))
