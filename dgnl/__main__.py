"""Run from repository root: python -m dgnl [--input ... --output ... --audit ...]."""
import argparse
import json
from pathlib import Path
import sys

from .engine import assess_profiles
from .errors import InputError
from .policy import MAX_INPUT_BYTES


def main() -> int:
    root = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description="Đánh giá DGNL với ngưỡng cố định")
    parser.add_argument("--input", type=Path, default=root / "mock/hai-ho-so-bloom-ro-rang.json")
    parser.add_argument("--output", type=Path, default=root / "output/profiles.json")
    parser.add_argument("--audit", type=Path, default=root / "output/audit.json")
    args = parser.parse_args()
    try:
        paths = [p.resolve() for p in (args.input, args.output, args.audit)]
        if len(set(paths)) != 3:
            raise ValueError("Input, output và audit phải là ba file khác nhau")
        if args.input.stat().st_size > MAX_INPUT_BYTES:
            raise ValueError("Input vượt giới hạn 2 MiB")
        result = assess_profiles(json.loads(args.input.read_text(encoding="utf-8-sig")))
        for target, value in ((args.output, result["profiles"]), (args.audit, result)):
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        topics = [{"topic": a["topicLabel"], "learningBloom": a["bloomEstimate"]["displayLabel"], "testBloom": b["bloomEstimate"]["displayLabel"]}
                  for a, b in zip(result["profiles"]["learningProfile"]["topics"], result["profiles"]["mockExamProfile"]["topics"])]
        print(json.dumps({"profiles": str(args.output.resolve()), "audit": str(args.audit.resolve()), "topics": topics}, ensure_ascii=False, indent=2))
        return 0
    except (InputError, ValueError, OSError) as error:
        print(json.dumps({"message": str(error), "issues": getattr(error, "issues", [])}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
