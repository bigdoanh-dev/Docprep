import hashlib
import json
from datetime import datetime


def stamp(value: str) -> float:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()


def ref(identifier: str, version: int) -> str:
    return f"{identifier}@{version}"


def _numbers(value):
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, dict):
        return {k: _numbers(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_numbers(v) for v in value]
    return value


def canonical(value) -> str:
    return json.dumps(_numbers(value), ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def fingerprint(value, length=12) -> str:
    return hashlib.sha256(canonical(value).encode("utf-8")).hexdigest()[:length]


def ratio(m, n):
    return m / n if n else None


def percent(value) -> str:
    return f"{value * 100:.1f}".rstrip("0").rstrip(".").replace(".", ",") + "%"
