"""python -m dgnl.scripts.verify_mock"""
import json
from pathlib import Path

from dgnl import assess_profiles


def main():
    directory = Path(__file__).resolve().parents[1] / "mock"
    catalog = json.loads((directory / "scenarios.json").read_text(encoding="utf-8"))
    assert len(catalog) == 14
    summaries = []
    for scenario in catalog:
        raw = json.loads((directory / scenario["file"]).read_text(encoding="utf-8"))
        result = assess_profiles(raw)
        summaries.append({"file": scenario["file"], "selected": result["diagnostics"]["selectedCount"],
                          "learning": [t["bloomEstimate"]["estimatedBloomLevel"] for t in result["profiles"]["learningProfile"]["topics"]],
                          "test": [t["bloomEstimate"]["estimatedBloomLevel"] for t in result["profiles"]["mockExamProfile"]["topics"]]})
    assert summaries[0]["learning"] == ["B4", "B3", "B5"]
    assert summaries[0]["test"] == ["B2", "B1", "B3"]
    print(json.dumps({"mockCount": len(summaries), "implementation": "python-fastapi", "results": summaries}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
