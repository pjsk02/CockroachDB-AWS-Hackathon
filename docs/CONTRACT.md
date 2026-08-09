# Concord HTTP Contract

**Status: PROVISIONAL — derived from `concord-prd.md`, pending owner replacement.**

This document is the seam between owner A (gate internals) and owner B (Hermes
backend, harness). It is the *only* coordination point. A builds behind it, B
builds against it, neither blocks the other.

Rules:

- This file is the source of truth. `tests/contract/test_contract.py` asserts it.
- Changing this file requires both owners to agree, in the same sitting.
- Any behaviour not written here is an implementation detail and B must not rely on it.
- B may run against `harness/fake/` instead of the real gate. Both must pass the
  identical conformance suite.

Base URL comes from the environment variable `CONCORD_URL` (no trailing slash).
All request and response bodies are `application/json`.

---

## Common error shape

Every 4xx and 5xx response carries this body:

| Field | Type | Notes |
|---|---|---|
| `error` | string | Stable machine-readable code, e.g. `invalid_request` |
| `message` | string | Human-readable detail |

---

## `GET /healthz`

Liveness plus the embedding-space assertion. Mixing embedding spaces fails
silently and is the highest-severity failure mode in the project (PRD §7, §19),
so the gate publishes its model identity and B must verify it matches.

**Request:** no body, no required headers.

**200 response:**

| Field | Type | Notes |
|---|---|---|
| `status` | string | Literal `"ok"` |
| `model_id` | string | Embedding model identity. Non-empty. |
| `dimension` | integer | Embedding width. Must equal `256`. |

No other status code is contractual for this endpoint.

---

## `POST /remember`

Submit an observation. The gate probes, adjudicates, guards, rechecks and
commits (PRD §8). The caller does not learn which of those happened beyond the
`decision` field.

**Request:**

| Field | Type | Required | Notes |
|---|---|---|---|
| `tenant_id` | string (UUID) | yes | |
| `namespace` | string | yes | `facts` \| `tasks` \| `failures` |
| `text` | string | yes | Raw observation. Non-empty. |
| `agent_id` | string | yes | Hermes profile name |

**200 response:**

| Field | Type | Notes |
|---|---|---|
| `memory_id` | string (UUID) | The surviving memory row |
| `decision` | string | `insert` \| `merge` \| `supersede` |
| `decided_by` | string | `threshold` \| `llm` \| `exact` |
| `canonical_text` | string | Canonical text after the decision |
| `confidence` | number | `0.0`–`1.0` inclusive |
| `observation_count` | integer | `>= 1` |
| `retries` | integer | `>= 0`. Count of 40001 retries taken. The honest metric (PRD §13). |

**Status codes:**

| Code | When |
|---|---|
| `200` | Observation accepted and committed |
| `400` | Missing or malformed field; unknown namespace; empty text |
| `500` | Gate could not commit after exhausting retries |

---

## `POST /recall`

Deliberately boring vector retrieval (PRD §11).

**Request:**

| Field | Type | Required | Notes |
|---|---|---|---|
| `tenant_id` | string (UUID) | yes | |
| `namespace` | string | yes | |
| `query` | string | yes | Non-empty |
| `limit` | integer | no | Default `10`, `1`–`100` |
| `as_of` | string | no | e.g. `-1h`. Historical read. Use `-1h`, not `-3d` (PRD §11). |

**200 response:**

| Field | Type | Notes |
|---|---|---|
| `results` | array | Ordered nearest-first. May be empty. |

Each element of `results`:

| Field | Type | Notes |
|---|---|---|
| `memory_id` | string (UUID) | |
| `canonical_text` | string | |
| `confidence` | number | `0.0`–`1.0` |
| `observation_count` | integer | `>= 1` |
| `distance` | number | L2 on normalised vectors. `>= 0`. |

**Status codes:**

| Code | When |
|---|---|
| `200` | Query served, including the empty-result case |
| `400` | Missing or malformed field; `limit` out of range |

---

## `POST /act`

Exactly-once tool invocation (PRD §10). A replay with the same
`idempotency_key` returns the original stored result and does not re-execute.

**Request:**

| Field | Type | Required | Notes |
|---|---|---|---|
| `tenant_id` | string (UUID) | yes | |
| `idempotency_key` | string | yes | `hash(agent, tool, args, task)`. Non-empty. |
| `tool_name` | string | yes | |
| `args` | object | yes | Tool arguments. May be empty. |

**200 response:**

| Field | Type | Notes |
|---|---|---|
| `idempotency_key` | string | Echoes the request |
| `state` | string | `pending` \| `committed` \| `failed` |
| `replayed` | boolean | `true` if this key had already been claimed |
| `result` | object or null | Stored result, `null` while `pending` |

**Status codes:**

| Code | When |
|---|---|
| `200` | Claimed, or replayed from an existing claim |
| `400` | Missing or malformed field |

---

## Endpoint index

The conformance suite covers exactly these, one test class each:

- `GET /healthz`
- `POST /remember`
- `POST /recall`
- `POST /act`
