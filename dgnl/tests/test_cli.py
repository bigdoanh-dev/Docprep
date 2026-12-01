import json
import subprocess
import sys

from .helpers import ROOT, load


def run(*args):
    return subprocess.run([sys.executable, "-m", "dgnl", *map(str, args)], cwd=ROOT.parent,
                          capture_output=True, text=True, encoding="utf-8")


def test_cli_writes_two_profiles_and_audit(tmp_path):
    profiles, audit = tmp_path / "profiles.json", tmp_path / "audit.json"
    r = run("--output", profiles, "--audit", audit)
    assert r.returncode == 0, r.stderr
    p = json.loads(profiles.read_text(encoding="utf-8"))
    a = json.loads(audit.read_text(encoding="utf-8"))
    assert p == a["profiles"]
    assert p["learningProfile"]["topics"][0]["bloomEstimate"]["estimatedBloomLevel"] == "B4"
    assert len(json.loads(r.stdout)["topics"]) == 3


def test_cli_rejects_overwrite_policy_and_malformed_json(tmp_path):
    source = tmp_path / "source.json"
    source.write_text("{}", encoding="utf-8")
    before = source.read_bytes()
    r = run("--input", source, "--output", source, "--audit", tmp_path / "a.json")
    assert r.returncode == 1
    assert source.read_bytes() == before
    source.write_text("{", encoding="utf-8")
    assert run("--input", source).returncode == 1
    payload = load()
    payload["policy"] = {}
    source.write_text(json.dumps(payload), encoding="utf-8")
    assert run("--input", source).returncode == 1
    assert run("--threshold", "0.1").returncode == 2
