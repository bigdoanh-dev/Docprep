import json
from pathlib import Path

from dgnl import assess_profiles

root = Path(__file__).resolve().parents[1]
payload = json.loads((root / "mock/hai-ho-so-bloom-ro-rang.json").read_text(encoding="utf-8"))
result = assess_profiles(payload)
print(json.dumps(result["profiles"], ensure_ascii=False, indent=2))
