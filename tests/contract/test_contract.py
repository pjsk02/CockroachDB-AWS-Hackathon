"""Conformance suite for docs/CONTRACT.md.

Frozen with the contract. Runs identically against the real gate and against
harness/fake/. Makes no assumption about storage, latency, or internals: it
asserts only what the contract promises.

    CONCORD_URL=http://localhost:8080 pytest tests/contract/ -m contract
"""

import os
import uuid

import httpx
import pytest

pytestmark = pytest.mark.contract

BASE_URL = os.environ.get("CONCORD_URL", "http://localhost:8080").rstrip("/")
TIMEOUT = float(os.environ.get("CONCORD_TIMEOUT", "30"))

NAMESPACES = ("facts", "tasks", "failures")
DECISIONS = {"insert", "merge", "supersede"}
DECIDED_BY = {"threshold", "llm", "exact"}
ACT_STATES = {"pending", "committed", "failed"}
EXPECTED_DIMENSION = 256


@pytest.fixture(scope="session")
def client():
    with httpx.Client(base_url=BASE_URL, timeout=TIMEOUT) as c:
        yield c


@pytest.fixture
def tenant():
    return str(uuid.uuid4())


def assert_uuid(value, field):
    assert isinstance(value, str), f"{field} must be a string, got {type(value).__name__}"
    uuid.UUID(value)


def assert_error_shape(response):
    """Every 4xx/5xx carries {error: str, message: str}."""
    body = response.json()
    assert isinstance(body, dict), "error body must be a JSON object"
    assert isinstance(body.get("error"), str), "error must be a string"
    assert isinstance(body.get("message"), str), "message must be a string"


def remember_payload(tenant, text="the offsite is booked for the 14th"):
    return {
        "tenant_id": tenant,
        "namespace": "facts",
        "text": text,
        "agent_id": "contract-suite",
    }


class TestHealthz:
    """GET /healthz"""

    def test_returns_200(self, client):
        assert client.get("/healthz").status_code == 200

    def test_status_is_ok(self, client):
        assert client.get("/healthz").json()["status"] == "ok"

    def test_model_id_is_nonempty_string(self, client):
        model_id = client.get("/healthz").json()["model_id"]
        assert isinstance(model_id, str), "model_id must be a string"
        assert model_id.strip(), "model_id must be non-empty"

    def test_dimension_is_256(self, client):
        """Mixing embedding spaces fails silently. This is the guard."""
        dimension = client.get("/healthz").json()["dimension"]
        assert isinstance(dimension, int) and not isinstance(dimension, bool), (
            "dimension must be an integer"
        )
        assert dimension == EXPECTED_DIMENSION


class TestRemember:
    """POST /remember"""

    def test_accepts_valid_observation(self, client, tenant):
        assert client.post("/remember", json=remember_payload(tenant)).status_code == 200

    def test_response_field_types(self, client, tenant):
        body = client.post("/remember", json=remember_payload(tenant)).json()
        assert_uuid(body["memory_id"], "memory_id")
        assert body["decision"] in DECISIONS
        assert body["decided_by"] in DECIDED_BY
        assert isinstance(body["canonical_text"], str)
        assert isinstance(body["confidence"], (int, float)) and not isinstance(
            body["confidence"], bool
        )
        assert 0.0 <= body["confidence"] <= 1.0
        assert isinstance(body["observation_count"], int) and not isinstance(
            body["observation_count"], bool
        )
        assert body["observation_count"] >= 1
        assert isinstance(body["retries"], int) and not isinstance(body["retries"], bool)
        assert body["retries"] >= 0

    @pytest.mark.parametrize("namespace", NAMESPACES)
    def test_accepts_every_namespace(self, client, tenant, namespace):
        payload = remember_payload(tenant) | {"namespace": namespace}
        assert client.post("/remember", json=payload).status_code == 200

    @pytest.mark.parametrize("missing", ["tenant_id", "namespace", "text", "agent_id"])
    def test_missing_required_field_is_400(self, client, tenant, missing):
        payload = remember_payload(tenant)
        del payload[missing]
        response = client.post("/remember", json=payload)
        assert response.status_code == 400
        assert_error_shape(response)

    def test_unknown_namespace_is_400(self, client, tenant):
        payload = remember_payload(tenant) | {"namespace": "not-a-namespace"}
        response = client.post("/remember", json=payload)
        assert response.status_code == 400
        assert_error_shape(response)

    def test_empty_text_is_400(self, client, tenant):
        payload = remember_payload(tenant) | {"text": ""}
        response = client.post("/remember", json=payload)
        assert response.status_code == 400
        assert_error_shape(response)

    def test_malformed_tenant_id_is_400(self, client):
        payload = remember_payload("not-a-uuid")
        response = client.post("/remember", json=payload)
        assert response.status_code == 400
        assert_error_shape(response)


class TestRecall:
    """POST /recall"""

    def test_returns_200(self, client, tenant):
        payload = {"tenant_id": tenant, "namespace": "facts", "query": "offsite"}
        assert client.post("/recall", json=payload).status_code == 200

    def test_empty_result_set_is_200(self, client, tenant):
        """A fresh tenant has no memories. That is a 200 with an empty list."""
        payload = {"tenant_id": tenant, "namespace": "facts", "query": "nothing here"}
        response = client.post("/recall", json=payload)
        assert response.status_code == 200
        assert response.json()["results"] == []

    def test_results_is_a_list(self, client, tenant):
        payload = {"tenant_id": tenant, "namespace": "facts", "query": "offsite"}
        assert isinstance(client.post("/recall", json=payload).json()["results"], list)

    def test_result_element_field_types(self, client, tenant):
        client.post("/remember", json=remember_payload(tenant))
        payload = {"tenant_id": tenant, "namespace": "facts", "query": "offsite"}
        results = client.post("/recall", json=payload).json()["results"]
        assert results, "expected at least one result after a successful remember"
        for item in results:
            assert_uuid(item["memory_id"], "memory_id")
            assert isinstance(item["canonical_text"], str)
            assert isinstance(item["confidence"], (int, float)) and not isinstance(
                item["confidence"], bool
            )
            assert 0.0 <= item["confidence"] <= 1.0
            assert isinstance(item["observation_count"], int) and not isinstance(
                item["observation_count"], bool
            )
            assert item["observation_count"] >= 1
            assert isinstance(item["distance"], (int, float)) and not isinstance(
                item["distance"], bool
            )
            assert item["distance"] >= 0

    def test_results_are_ordered_nearest_first(self, client, tenant):
        client.post("/remember", json=remember_payload(tenant))
        client.post("/remember", json=remember_payload(tenant, "the quarterly budget is frozen"))
        payload = {"tenant_id": tenant, "namespace": "facts", "query": "offsite"}
        distances = [r["distance"] for r in client.post("/recall", json=payload).json()["results"]]
        assert distances == sorted(distances), "results must be ordered nearest-first"

    def test_limit_is_respected(self, client, tenant):
        for i in range(3):
            client.post("/remember", json=remember_payload(tenant, f"distinct fact number {i}"))
        payload = {"tenant_id": tenant, "namespace": "facts", "query": "fact", "limit": 2}
        assert len(client.post("/recall", json=payload).json()["results"]) <= 2

    def test_limit_is_optional(self, client, tenant):
        payload = {"tenant_id": tenant, "namespace": "facts", "query": "offsite"}
        assert client.post("/recall", json=payload).status_code == 200

    def test_as_of_is_accepted(self, client, tenant):
        payload = {
            "tenant_id": tenant,
            "namespace": "facts",
            "query": "offsite",
            "as_of": "-1h",
        }
        assert client.post("/recall", json=payload).status_code == 200

    @pytest.mark.parametrize("missing", ["tenant_id", "namespace", "query"])
    def test_missing_required_field_is_400(self, client, tenant, missing):
        payload = {"tenant_id": tenant, "namespace": "facts", "query": "offsite"}
        del payload[missing]
        response = client.post("/recall", json=payload)
        assert response.status_code == 400
        assert_error_shape(response)

    @pytest.mark.parametrize("limit", [0, 101])
    def test_limit_out_of_range_is_400(self, client, tenant, limit):
        payload = {
            "tenant_id": tenant,
            "namespace": "facts",
            "query": "offsite",
            "limit": limit,
        }
        response = client.post("/recall", json=payload)
        assert response.status_code == 400
        assert_error_shape(response)


class TestAct:
    """POST /act"""

    @staticmethod
    def payload(tenant, key=None):
        return {
            "tenant_id": tenant,
            "idempotency_key": key or f"contract-{uuid.uuid4()}",
            "tool_name": "send_email",
            "args": {"to": "someone@example.com"},
        }

    def test_returns_200(self, client, tenant):
        assert client.post("/act", json=self.payload(tenant)).status_code == 200

    def test_response_field_types(self, client, tenant):
        payload = self.payload(tenant)
        body = client.post("/act", json=payload).json()
        assert body["idempotency_key"] == payload["idempotency_key"]
        assert body["state"] in ACT_STATES
        assert isinstance(body["replayed"], bool)
        assert body["result"] is None or isinstance(body["result"], dict)

    def test_first_claim_is_not_replayed(self, client, tenant):
        assert client.post("/act", json=self.payload(tenant)).json()["replayed"] is False

    def test_same_key_replays(self, client, tenant):
        """Exactly-once: a repeated key must not re-execute."""
        payload = self.payload(tenant)
        client.post("/act", json=payload)
        second = client.post("/act", json=payload)
        assert second.status_code == 200
        assert second.json()["replayed"] is True

    def test_replay_returns_the_stored_result(self, client, tenant):
        payload = self.payload(tenant)
        first = client.post("/act", json=payload).json()
        second = client.post("/act", json=payload).json()
        assert second["result"] == first["result"]
        assert second["idempotency_key"] == first["idempotency_key"]

    def test_distinct_keys_are_independent(self, client, tenant):
        client.post("/act", json=self.payload(tenant))
        other = client.post("/act", json=self.payload(tenant))
        assert other.json()["replayed"] is False

    def test_empty_args_is_accepted(self, client, tenant):
        payload = self.payload(tenant) | {"args": {}}
        assert client.post("/act", json=payload).status_code == 200

    @pytest.mark.parametrize(
        "missing", ["tenant_id", "idempotency_key", "tool_name", "args"]
    )
    def test_missing_required_field_is_400(self, client, tenant, missing):
        payload = self.payload(tenant)
        del payload[missing]
        response = client.post("/act", json=payload)
        assert response.status_code == 400
        assert_error_shape(response)

    def test_empty_idempotency_key_is_400(self, client, tenant):
        payload = self.payload(tenant) | {"idempotency_key": ""}
        response = client.post("/act", json=payload)
        assert response.status_code == 400
        assert_error_shape(response)
