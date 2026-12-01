"""Frozen numerical/selection oracle from Node commit 1dd8c8f. No Node runtime."""
import json

import pytest

from dgnl import assess_profiles
from .helpers import ROOT, load

REFERENCE = json.loads((ROOT / "tests/fixtures/node-reference.json").read_text(encoding="utf-8"))


def scrub(value):
    if isinstance(value, list):
        return [scrub(v) for v in value]
    if isinstance(value, dict):
        return {k: scrub(v) for k, v in value.items() if k not in REFERENCE["excludedKeys"]}
    return value


@pytest.mark.parametrize("filename", REFERENCE["cases"])
def test_python_matches_previous_node_numerical_results(filename):
    r = assess_profiles(load(filename))
    actual = scrub({key: r[key] for key in ("profiles", "diagnostics", "evidence", "activityReports", "comparisons")})
    assert actual == REFERENCE["cases"][filename]
