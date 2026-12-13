"""A separate synthetic login with DGNL-generated profiles; never overwrites user changes."""
import json
import hashlib
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path

from app.chat.teaching import normalize_profiles, select_policy
from app.config import require_dev_env, settings
from app.repo import consent, credentials, learners, teaching_profiles
from app.services.auth import set_learner_credentials

USERNAME = "bloom.demo"
PASSWORD = "BloomDemo2026!"
PSEUDONYM = "HV-BLOOM-DEMO-001"
PROFILE_FILE = Path(__file__).with_name("teaching-profile-demo.json")


def run(conn, now=None, *, add_missing_topics=False):
    require_dev_env("seed-teaching-demo")
    now = now or datetime.now(timezone.utc)
    profiles = normalize_profiles(json.loads(PROFILE_FILE.read_text(encoding="utf-8")))
    conn.execute("select pg_advisory_xact_lock(hashtext(%s))", ("seed-teaching-demo",))
    learner = learners.find_by_pseudonym(conn, PSEUDONYM)
    credential = credentials.by_username(conn, USERNAME)
    if credential and (not learner or credential["learner_id"] != learner["id"]):
        raise ValueError("bloom.demo already belongs to another learner; nothing was changed")
    if learner and (not learner["active"] or not learner["is_synthetic"]):
        raise ValueError("Demo learner is inactive or not synthetic; nothing was changed")
    created = learner is None
    if created:
        if learners.unknown_modules(conn, ["g1"]):
            raise ValueError("Load the blueprint first (seed-alpha or load-blueprint)")
        cfg = settings()
        lid = learners.create(conn, PSEUDONYM, None, "student", cfg["exam_date"], .9, "Học viên demo Bloom")
        conn.execute("update learner set is_synthetic=true where id=%s", (lid,))
        learners.update_settings(conn, lid, {"focus_module_ids": ["g1"], "diagnostic_prompt_dismissed": True})
        set_learner_credentials(conn, lid, USERNAME, PASSWORD)
        # This is an explicitly provisioned synthetic demo, not consent on behalf of a real learner.
        for kind in ("service", "personalization"):
            consent.give(conn, lid, kind, cfg["consent"]["version"], now)
        teaching_profiles.put(conn, lid, profiles, now, source="imported_demo")
    else:
        lid = learner["id"]
        if not credential or credentials.by_learner(conn, lid)["username"] != USERNAME:
            raise ValueError("Demo credentials were changed; nothing was overwritten")
    row = teaching_profiles.get(conn, lid)
    added = 0
    if not created and add_missing_topics:
        if row and row["source"] != "imported_demo":
            raise ValueError("Refusing to extend a Business-owned profile with demo results")
        merged = deepcopy(row["profiles"]) if row else {"schemaVersion": profiles["schemaVersion"]}
        for key in ("learningProfile", "mockExamProfile"):
            if key not in merged:
                merged[key] = deepcopy(profiles[key])
                added += len(profiles[key]["topics"])
                continue
            target = merged[key]
            seen = {t["topicId"] for t in target["topics"]}
            missing = [deepcopy(t) for t in profiles[key]["topics"] if t["topicId"] not in seen]
            if missing:
                target["topics"].extend(missing)
                version_data = {k: v for k, v in target.items() if k != "profileVersion"}
                target["profileVersion"] = hashlib.sha256(
                    json.dumps(version_data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:12]
                added += len(missing)
        if not row or added:
            teaching_profiles.put(conn, lid, merged, now, source="imported_demo")
            row = teaching_profiles.get(conn, lid)
    attached = row["profiles"] if row else None
    topics = (attached or {}).get("learningProfile", {}).get("topics", [])
    return {"username": USERNAME, "created": created, "profile_attached": bool(row), "added_topic_entries": added,
            "topics": [{"topic": t["topicLabel"], "chat_bloom": select_policy(attached, t["topicId"]).bloom}
                       for t in topics]}
