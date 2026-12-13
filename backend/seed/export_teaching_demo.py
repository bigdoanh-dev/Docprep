"""Rebuild synthetic demo profiles from DGNL evidence, never from real learner records.

Run from the repository root with PYTHONPATH=backend: python -m seed.export_teaching_demo.
The five added topics reuse response patterns from the original three-topic mock.
These are fabricated test results, not an assessment of domain knowledge.
"""
import json
from pathlib import Path

from app.chat.teaching import normalize_profiles

ROOT = Path(__file__).resolve().parents[2]
EXTRA_TOPICS = [
    ("tiem-chung", "Tiêm chủng", "sang-loc"),
    ("sot-xuat-huyet", "Sốt xuất huyết", "dich-te"),
    ("ngo-doc", "Ngộ độc", "moi-truong"),
    ("tang-huyet-ap", "Tăng huyết áp", "sang-loc"),
    ("dai-thao-duong", "Đái tháo đường", "moi-truong"),
]


def demo_input():
    original = (ROOT / "dgnl/mock/hai-ho-so-bloom-ro-rang.json").read_text(encoding="utf-8")
    payload = json.loads(original)
    for tid, label, template in EXTRA_TOPICS:
        clone = json.loads(original.replace(template, tid))
        questions = [q for q in clone["bank"]["questions"] if q["topicId"] == tid]
        ids = {q["id"] for q in questions}
        payload["bank"]["topics"].append({"id": tid})
        payload["bank"]["questions"].extend(questions)
        payload["bank"]["knowledgeComponents"].extend(
            k for k in clone["bank"]["knowledgeComponents"] if k["topicId"] == tid)
        payload["presentation"]["topics"].append({"id": tid, "label": label})
        # Exam activities span all original topics. Give each clone its own run
        # and keep only references/responses for the newly added topic.
        for activity in clone["activities"]:
            refs = [r for r in activity["questionRefs"] if r["id"] in ids]
            if not refs:
                continue
            activity["id"] = f"{tid}-{activity['id']}"
            activity["runId"] = f"{tid}-{activity['runId']}"
            activity["questionRefs"] = refs
            payload["activities"].append(activity)
        for response in clone["responses"]:
            if response["questionId"] in ids:
                response["activityId"] = f"{tid}-{response['activityId']}"
                payload["responses"].append(response)
    return payload


def build_profiles():
    from dgnl import assess_profiles
    return normalize_profiles(assess_profiles(demo_input()))


if __name__ == "__main__":
    output = Path(__file__).with_name("teaching-profile-demo.json")
    output.write_text(json.dumps(build_profiles(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Updated {output.name}: eight synthetic topics in each profile")
