import json

import pytest
from fastapi.testclient import TestClient

from dgnl import assess_profiles
from dgnl.api import create_app
from dgnl.policy import MAX_INPUT_BYTES
from .helpers import load, sample


@pytest.fixture
def client():
    with TestClient(create_app()) as c:
        yield c


def test_health_policy_openapi_and_swagger(client):
    assert client.get("/health").json()["implementation"] == "python-fastapi"
    policy = client.get("/v1/dgnl/policy").json()
    assert policy["source"] == "hardcoded"
    assert policy["policy"]["bloomSummary"]["minCorrectRate"] == 0.8
    schema = client.get("/openapi.json").json()
    assert "/v1/dgnl/assess" in schema["paths"]
    assert client.get("/docs").status_code == 200


@pytest.mark.parametrize("scenario", load("scenarios.json"), ids=lambda s: s["file"])
def test_all_mock_inputs_work_over_http(client, scenario):
    payload = load(scenario["file"])
    response = client.post("/v1/dgnl/assess", json=payload)
    assert response.status_code == 200, response.text
    assert response.json() == assess_profiles(payload)


def test_catalog_allowlist_and_missing_mock(client):
    catalog = client.get("/v1/dgnl/scenarios").json()
    assert len(catalog) == 14
    assert client.get("/v1/dgnl/scenarios/" + catalog[0]["file"]).json() == load(catalog[0]["file"])
    assert client.get("/v1/dgnl/scenarios/requirements.txt").status_code == 404
    assert client.get("/v1/dgnl/scenarios/scenarios.json").status_code == 404


@pytest.mark.parametrize("payload", [None, [], {}, {"policy": {}}])
def test_bad_json_contract_returns_422(client, payload):
    # Explicit JSON null needs a body; httpx json=None means no body.
    r = client.post("/v1/dgnl/assess", content=json.dumps(payload), headers={"Content-Type": "application/json"})
    assert r.status_code == 422
    assert r.json()["issues"]


def test_business_validation_returns_422(client):
    x = sample()
    x["responses"][0]["questionVersion"] = 99
    r = client.post("/v1/dgnl/assess", json=x)
    assert r.status_code == 422
    assert r.json()["issues"]


def test_malformed_json_and_content_type(client):
    assert client.post("/v1/dgnl/assess", content="{", headers={"Content-Type": "application/json"}).status_code == 422
    assert client.post("/v1/dgnl/assess", content="{}").status_code == 415
    x = sample()
    x["policy"] = {"maxIndependentUnits": 40}
    assert client.post("/v1/dgnl/assess", json=x).status_code == 422


def test_byte_limit_and_chunked_body(client):
    r = client.post("/v1/dgnl/assess", content=b" " * (MAX_INPUT_BYTES + 1), headers={"Content-Type": "application/json"})
    assert r.status_code == 413
    encoded = json.dumps(sample()).encode()
    r = client.post("/v1/dgnl/assess", content=iter([encoded[:50], encoded[50:]]), headers={"Content-Type": "application/json"})
    assert r.status_code == 200


def test_router_can_be_included_without_backend_dependencies():
    from fastapi import FastAPI
    from dgnl.router import router

    host = FastAPI()
    host.include_router(router)
    with TestClient(host) as c:
        assert c.post("/v1/dgnl/assess", json=sample()).status_code == 200
