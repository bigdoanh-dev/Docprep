"""B1–B5 teaching from separate Business snapshots, never inferred from chat/Elo.

Rules are exported from the tested demo with export-teaching-rules.mjs. This
module only chooses presentation; it never writes an assessment or a grade.
"""
import json
import re
from collections import Counter
from dataclasses import dataclass, field, replace
from functools import lru_cache
from pathlib import Path

from app.text import unaccent

KEYS = {"learning": "learningProfile", "mock_exam": "mockExamProfile"}
STRATEGIES = ["foundation", "understanding", "application", "analysis", "evaluation"]
STALE = {"stale", "pending", "needs_reassessment"}

# Lead decision K1 (22/12/2026): the shared topic list is the issue list a passage is labelled with, the
# 54 QĐ 51 issues CI-01…CI-54 plus internal NB-55…NB-64. The demo's keyword scopes map onto those codes;
# "environment" has no issue and is dropped (K3), so it never matches a labelled passage.
ISSUE_CODE = re.compile(r"(CI|NB)-\d{2}")
SCOPE_CODES = {
    "screening": {"NB-58"},
    "epidemiology": {"NB-55", "NB-56", "NB-57"},
    "vaccination": {"CI-04"},
    "dengue": {"CI-22"},
    "poisoning": {"CI-06", "CI-17", "CI-25"},
    "hypertension": {"CI-39"},
    "diabetes": {"CI-38"},
}
MAJORITY = 0.6  # share of the passages that must carry one issue before it counts as the turn's topic


@lru_cache
def rules():
    return json.loads((Path(__file__).resolve().parents[2] / "config/adaptive-teaching.json").read_text(encoding="utf-8"))


def folded(value):
    return re.sub(r"[^a-z0-9]+", " ", unaccent(str(value)).lower()).strip()


def normalize_profiles(raw):
    if not isinstance(raw, dict):
        raise ValueError("Hồ sơ phải là object JSON.")
    source = raw.get("profiles", raw)
    if not isinstance(source, dict):
        raise ValueError("Khối profiles không hợp lệ.")
    out, total = {"schemaVersion": "demo-profile-view-v1"}, 0
    for kind, key in KEYS.items():
        profile = source.get(key, source if source.get("profileKind") == kind else None)
        if profile is None:
            continue
        if not isinstance(profile, dict) or not isinstance(profile.get("topics"), list) or len(profile["topics"]) > 100:
            raise ValueError("Mỗi hồ sơ cần danh sách topics, tối đa 100 chủ đề.")
        topics, seen = [], set()
        for topic in profile["topics"]:
            if not isinstance(topic, dict):
                raise ValueError("Chủ đề không hợp lệ.")
            tid = topic.get("topicId")
            if not isinstance(tid, str) or not tid.strip() or len(tid) > 160 or tid == "auto" or tid in seen:
                raise ValueError("topicId phải hợp lệ, khác auto và không trùng.")
            seen.add(tid)
            estimate = topic.get("bloomEstimate", topic)
            if not isinstance(estimate, dict):
                raise ValueError("bloomEstimate không hợp lệ.")
            bloom = estimate.get("estimatedBloomLevel")
            if bloom is not None and bloom not in [f"B{i}" for i in range(1, 6)]:
                raise ValueError("Chỉ nhận B1–B5; không tự quy đổi B6 hoặc dải Bloom cũ.")
            raw_conflicts = estimate.get("conflicts")
            if raw_conflicts is None:
                raw_conflicts = estimate.get("underThresholdLevels", [])
            topics.append({"topicId": tid, "topicLabel": str(topic.get("topicLabel") or tid)[:160],
                           "estimatedBloomLevel": bloom, "status": str(estimate.get("status", ""))[:80],
                           "currentValidity": str(estimate.get("currentValidity", ""))[:80],
                           "conflicts": [v for c in raw_conflicts if
                                         (v := c.get("level") if isinstance(c, dict) else c) in ["B1", "B2", "B3", "B4", "B5"]]
                           if isinstance(raw_conflicts, list) else []})
        total += len(topics)
        out[key] = {"profileKind": kind, "asOf": str(profile.get("asOf", ""))[:160],
                    "profileVersion": str(profile.get("profileVersion", ""))[:160], "topics": topics}
    if not total:
        raise ValueError("Không thấy hồ sơ có chủ đề. Nạp profiles.json hoặc kết quả có khối profiles.")
    return out


def profile_topics(profiles):
    return list({t["topicId"]: {"id": t["topicId"], "label": t["topicLabel"]}
                 for key in KEYS.values() for t in (profiles or {}).get(key, {}).get("topics", [])}.values())


def topic_scope(topic):
    # IDs take precedence over labels; FND alone cannot distinguish screening.
    for text in [topic["id"], topic["label"]]:
        value = folded(text)
        for scope, pattern in [("screening", r"sang loc|screen|nb 58"), ("epidemiology", r"dich te|epidemi|nb 55|nb 56|nb 57"),
                               ("vaccination", r"tiem chung|vac xin|vaccine|ci 04"), ("dengue", r"sot xuat huyet|dengue|ci 22"),
                               ("poisoning", r"ngo doc|ci 06|ci 17|ci 25"), ("hypertension", r"tang huyet ap|ci 39"),
                               ("diabetes", r"dai thao duong|ci 38")]:
            if re.search(pattern, value):
                return scope
    return "epidemiology" if folded(topic["id"]) == "fnd" else None


def choices(rule, profiles):
    mapped = [t for t in profile_topics(profiles) if topic_scope(t) == rule["scope"]]
    return [{**t, "scope": rule["scope"]} for t in mapped] if mapped else [
        {k: rule[k] for k in ("id", "label", "scope")}]


def topics(profiles=None):
    out = [t for rule in rules()["topics"] for t in choices(rule, profiles)]
    return out + [t for t in profile_topics(profiles) if t["id"] not in {v["id"] for v in out}]


def matches(question):
    text, out = f" {folded(question)} ", []
    for rule in rules()["topics"]:
        terms = [t for t in rule["terms"] if f" {folded(t)} " in text]
        terms += [t for t in rule.get("abbreviations", []) if re.search(rf"(?<!\w){re.escape(t)}(?!\w)", question)]
        if terms:
            out.append({**rule, "matchedTerms": terms})
    return out


def is_followup(question):
    return bool(re.fullmatch(r"(giai thich them|noi ro hon|chi tiet hon|ngan gon hon|tai sao|vi sao|cho vi du|minh hoa)( (duoc khong|giup toi|nhe))?", folded(question))
                or re.search(r"^(giai thich|noi ro|vi sao|tai sao|vay|the|con)\b.*\b(dieu nay|dieu do|chi so nay|chi so do|vi du nay|vi du do|ket qua nay|ket qua do)\b", folded(question)))


def route(question, profiles=None, manual=None, previous=None):
    found = matches(question)
    common = {"version": rules()["topicVersion"], "matchedTerms": [t for r in found for t in r["matchedTerms"]]}
    if manual and manual != "auto":
        got = next((t for t in topics(profiles) if t["id"] == manual), None)
        if got is None:
            return {**common, "state": "needs_clarification", "method": "unmatched", "candidates": topics(profiles)}
        return {**common, **got, "method": "manual", "state": "resolved"}
    candidates = [t for r in found for t in choices(r, profiles)]
    if len(candidates) == 1:
        return {**common, **candidates[0], "method": "keywords", "state": "resolved"}
    if not found and is_followup(question) and previous and previous.get("id"):
        return {**common, **{k: previous[k] for k in ("id", "label", "scope") if k in previous},
                "method": "followup", "state": "resolved"}
    return {**common, "state": "needs_clarification", "method": "ambiguous" if found else "unmatched",
            "candidates": candidates or topics(profiles)}


def usable(topic):
    return topic and topic.get("status") == "estimated_demo" and topic.get("currentValidity") not in STALE and topic.get("estimatedBloomLevel") in ["B1", "B2", "B3", "B4", "B5"]


@dataclass(frozen=True)
class TeachingPolicy:
    topic_id: str | None
    topic_label: str | None
    bloom: str | None
    profile_kind: str | None
    reason: str
    source: str | None = None
    preference: str = "auto"
    conflicts: tuple = ()
    bridge: tuple = ()
    snapshot_as_of: str | None = None
    profile_version: str | None = None
    memory_hints: tuple = ()
    # Kept to re-select once the sources name the topic; never part of the stored metadata.
    profiles: dict | None = field(default=None, repr=False, compare=False)
    requested_kind: str = field(default="lower", repr=False, compare=False)

    @property
    def strategy(self):
        return STRATEGIES[int(self.bloom[1]) - 1] if self.bloom else "neutral"

    def metadata(self):
        return {"version": rules()["version"], "topic_id": self.topic_id, "topic_label": self.topic_label,
                "bloom": self.bloom, "profile_kind": self.profile_kind, "reason": self.reason,
                "source": self.source, "preference": self.preference,
                "snapshot_as_of": self.snapshot_as_of, "profile_version": self.profile_version,
                "memory_preferences": list(self.memory_hints)}

    def instruction(self):
        from app.chat.memory_teaching import HINTS
        standard = rules()["standards"]["foundation" if self.preference == "basic" else self.strategy]
        return "\n".join(["Quy tắc giảng, không phải nguồn kiến thức:",
                          f"Khung cách giảng: {'B1' if self.preference == 'basic' else self.bloom or 'trung tính'}; không gán nhãn người học trong câu trả lời.", standard["goal"],
                          *standard["sequence"], *standard["avoid"], *standard["success"],
                          "Giữ đủ yêu cầu câu hỏi và mọi ý nền. Giải nghĩa chữ viết tắt lần đầu; giữ đúng nhóm, đơn vị, điều kiện.",
                          "Chỉ dùng nguồn; không tạo ví dụ, số liệu, tiêu chí hay ngưỡng mới để lấp bố cục.",
                          "Không nhận xét năng lực, không suy trí thông minh hoặc sửa hồ sơ qua câu chat.",
                          "Nhắc nền tảng liên quan nếu có mâu thuẫn; không hạ toàn bộ câu trả lời xuống nhập môn." if self.conflicts else "",
                          "Diễn đạt gọn, vẫn giữ đủ ý." if self.preference == "concise" else "",
                          *[HINTS[h] for h in self.memory_hints if h in HINTS]])


def select_policy(profiles, topic_id, topic_label=None, kind="lower", source=None, preference="auto"):
    if kind not in ("lower", "learning", "mock_exam"):
        raise ValueError("Loại hồ sơ không hợp lệ.")
    got = {k: next((t for t in (profiles or {}).get(key, {}).get("topics", []) if t["topicId"] == topic_id), None)
           for k, key in KEYS.items()}
    valid = {k: t["estimatedBloomLevel"] for k, t in got.items() if usable(t)}
    chosen = min(valid, key=lambda k: (int(valid[k][1]), k != "learning")) if valid and kind == "lower" else (kind if kind in valid else None)
    bloom = valid.get(chosen)
    if kind != "lower":
        reason = f"Dùng hồ sơ {'Ôn tập' if kind == 'learning' else 'Test'} {bloom}." if bloom else "Hồ sơ được chọn chưa có mức dùng được; giải thích trung tính."
    elif len(valid) == 2:
        reason = (f"Ưu tiên hồ sơ {'Ôn tập' if chosen == 'learning' else 'Test'} {bloom} vì thấp hơn trong chủ đề này."
                  if len(set(valid.values())) == 2 else f"Hai hồ sơ cùng {bloom}; dùng Ôn tập.")
    elif bloom:
        reason = f"Chỉ {'Ôn tập' if chosen == 'learning' else 'Test'} có mức dùng được ({bloom}); chưa đủ căn cứ so sánh hai hồ sơ."
    else:
        reason = "Chưa có mức Bloom dùng được của chủ đề này; giải thích trung tính, không coi thiếu dữ liệu là B1."
    profile = (profiles or {}).get(KEYS[chosen], {}) if chosen else {}
    return TeachingPolicy(topic_id, topic_label, bloom, chosen, reason, source, preference,
                          tuple(got[chosen].get("conflicts", [])) if chosen else (),
                          snapshot_as_of=profile.get('asOf'), profile_version=profile.get('profileVersion'),
                          profiles=profiles, requested_kind=kind)


def for_turn(conn, learner_id, question, *, session_id=None, topic_id=None, profile_kind="lower", preference="auto", scope_hint=None):
    """Read only from the authenticated learner; no snapshot or consent means neutral teaching.

    Topic routing of an unknown question is non-blocking: with no keyword topic the turn is
    "deferred" and resolve_topic() takes the topic from the issue labels of the retrieved passages.
    Only two keyword topics at once, with a snapshot, are asked back.
    """
    from app.config import app_env, settings
    from app.repo import consent, teaching_profiles
    personal = consent.active(conn, learner_id, "personalization") if learner_id is not None else None
    enabled = bool(personal and personal["version"] == settings()["consent"]["version"]
                   and personal.get('policy_version') == settings()['production_controls']['policy_version']
                   and settings()['personalization']['enabled'])
    row = teaching_profiles.get(conn, learner_id) if enabled else None
    if row and row["source"] == "imported_demo" and app_env() not in ("dev", "test"):
        row = None  # a test import cannot silently become production evidence
    profiles = row["profiles"] if row else None
    previous = None
    if session_id and learner_id:
        last = conn.execute("""select m.teaching,m.state,m.ai_turn_id from chat_message m join chat_session s on s.id=m.session_id
            join learner l on l.pseudonym_id=s.learner_pid
            where m.session_id=%s and l.id=%s and m.role='assistant'
            order by m.id desc limit 1""", (session_id, learner_id)).fetchone()
        previous = last['teaching'].get('routing') if last and last['state'] == 'answered' and last['teaching'] else None
        if previous:
            from app.repo import memory_control, turns
            from app.errors import ApiError
            source = last['ai_turn_id']
            if source:
                original = turns.get(conn, source)
                if not original or str(source) not in memory_control.visible_ids(conn, learner_id, [source]):
                    previous = None
                else:
                    try:
                        turns.authorize_result(conn, original)
                    except ApiError:
                        previous = None
            elif memory_control.revision(conn, learner_id):
                # Unlinked legacy anchors cannot prove that they survived Forget.
                previous = None
    source_rule = next((r for r in rules()['topics'] if r['scope'] == scope_hint), None)
    source_choices = choices(source_rule, profiles) if source_rule else []
    if len(source_choices) == 1:
        routing = {**source_choices[0], 'state': 'resolved', 'method': 'item_source', 'matchedTerms': []}
    else:
        routing = route(question, profiles, topic_id, previous)
    if routing["state"] == "needs_clarification" and topic_id in (None, 'auto') and (
            routing["method"] == "unmatched" or not profiles):
        routing = {"state": "deferred", "method": routing["method"], "matchedTerms": routing["matchedTerms"]}
    search_question = question
    if routing.get("method") == "followup" and previous and previous.get("context_question"):
        search_question = previous["context_question"] + " " + question
    # Keep one explicit anchor across successive short follow-ups, never another topic's text.
    routing["context_question"] = (previous.get("context_question", question)
                                   if routing.get("method") == "followup" else question)
    policy = select_policy(profiles, routing.get("id"), routing.get("label"), profile_kind,
                           row["source"] if row else None, preference) if enabled else None
    return routing, policy, search_question


def passage_scope(passage):
    code = passage.competency_code
    if code in {"CI-04", "CI-39", "CI-38"}:
        return {"CI-04": "vaccination", "CI-39": "hypertension", "CI-38": "diabetes"}[code]
    label = folded(f"{passage.document_title} {passage.chapter or ''} {passage.section or ''}")
    if "sang loc" in label:
        return "screening"
    for scope, term in [("dengue", "sot xuat huyet"), ("poisoning", "ngo doc")]:
        if term in label:
            return scope
    if "moi truong" in label or "environmental health" in label:
        return "environment"
    return "epidemiology" if code == "FND" or "dich te" in label else None


def passage_code(passage):
    """The issue code a reviewed passage was published with (its primary vấn đề), if any."""
    code = passage.competency_code
    return code if code and ISSUE_CODE.fullmatch(code) else None


def topic_of(passages):
    """The issue most of the passages carry, or None when no issue has a clear majority."""
    codes = Counter(c for p in passages if (c := passage_code(p)))
    if not codes:
        return None
    code, n = codes.most_common(1)[0]
    return code if n / len(passages) >= MAJORITY else None


def routing_codes(routing):
    topic_id = (routing or {}).get("id") or ""
    if ISSUE_CODE.fullmatch(topic_id):
        return {topic_id}
    return SCOPE_CODES.get((routing or {}).get("scope"), set())


def on_topic(routing, passage):
    """A passage belongs to the routed topic: by its issue code, else (unlabelled demo sources) by title."""
    code = passage_code(passage)
    if code:
        return code in routing_codes(routing)
    return bool(routing.get("scope")) and passage_scope(passage) == routing["scope"]


def profile_topic_for(profiles, code):
    """The learner's profile topic for an issue code: the same code, else the one demo topic that maps to it."""
    known = profile_topics(profiles)
    exact = [t for t in known if folded(t["id"]) == folded(code)]
    if exact:
        return exact[0]
    scoped = [t for t in known if code in SCOPE_CODES.get(topic_scope(t), ())]
    return scoped[0] if len(scoped) == 1 else None


NEUTRAL = 'Nguồn trả lời chưa ánh xạ chắc chắn vào một chủ đề của hồ sơ; dùng cách giảng trung tính.'


def resolve_topic(policy, routing, passages):
    """Settle the turn's topic against the sources actually used. Returns (policy, routing).

    A deferred turn takes the majority issue of the passages and, with a profile, the Bloom level of the
    matching profile topic. A routed turn keeps its Bloom level only if most passages are on that topic.
    """
    routing = dict(routing or {})
    passages = list(passages)
    code = topic_of(passages)
    if code:
        routing["competency_code"] = code
    if routing.get("state") == "deferred":
        if not code:
            routing.update(state="unresolved", method="sources")
            return (replace(policy, bloom=None, profile_kind=None, reason=NEUTRAL) if policy and policy.bloom else policy), routing
        topic = profile_topic_for(policy.profiles if policy else None, code)
        routing.update(state="resolved", method="sources", id=topic["id"] if topic else code,
                       label=topic["label"] if topic else code, scope=topic_scope(topic) if topic else None)
        if policy:
            again = select_policy(policy.profiles, routing["id"], routing["label"], policy.requested_kind,
                                  policy.source, policy.preference)
            policy = replace(policy, topic_id=again.topic_id, topic_label=again.topic_label, bloom=again.bloom,
                             profile_kind=again.profile_kind, reason=again.reason, conflicts=again.conflicts,
                             snapshot_as_of=again.snapshot_as_of, profile_version=again.profile_version)
        return policy, routing
    if policy and policy.bloom:
        share = sum(on_topic(routing, p) for p in passages) / len(passages) if passages else 0
        if share < MAJORITY:
            policy = replace(policy, bloom=None, profile_kind=None, reason=NEUTRAL)
    return policy, routing


def align_policy(policy, routing, passages):
    """Retrieval metadata must agree before applying evidence from a learner topic."""
    if not policy or not policy.bloom:
        return policy
    return resolve_topic(policy, routing, passages)[0]
