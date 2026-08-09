# Concord — working agreement

**Status: PROVISIONAL — pending replacement with the owner-authored block.**

Concord is a transactional memory gate for AI agents. The thesis: agent memory
is a concurrency problem, not a storage problem. Full spec in `concord-prd.md`.
Deadline: **Tue Aug 18, 2026, 12:00pm EDT.**

## The seam

`docs/CONTRACT.md` is the only coordination point between the two owners.
A builds behind it. B builds against it. Neither waits on the other.

- The contract is frozen. Changing it requires both owners, in the same sitting.
- `tests/contract/test_contract.py` asserts the contract and is frozen with it.
  It must pass identically against the real gate and against `harness/fake/`.
- Behaviour not written in the contract is an implementation detail. B must not
  rely on it; A must be free to change it.
- B is never blocked by A: run `harness/fake/` and keep moving.

## Ownership

| Area | Owner |
|---|---|
| `concord/`, `concord/schema.sql`, transaction path, retry logic | **A** |
| `infra/`, `demo/`, MCP wrapper, outbox/Lambda, Fargate box | **A** |
| `hermes_backend/`, `embeddings/` | **B** |
| `harness/`, `results/` | **B** |
| `tests/a/`, `scripts/a/` | **A** |
| `tests/b/`, `scripts/b/` | **B** |
| `docs/CONTRACT.md`, `tests/contract/` | **Both — never unilaterally** |

Do not edit across the ownership line. Open a conversation instead.

`.gitignore` ends with `# --- B APPENDS BELOW THIS LINE ---`. B appends below
that line only; A edits above it only. This keeps the file merge-clean.

## Non-negotiables

- **One embedding model everywhere.** Same dimensionality is not the same vector
  space. Mixing a bulk-loaded corpus with live probes returns noise and fails
  **silently** — no error, just a worthless benchmark. `/healthz` publishes
  `model_id` and `dimension`; assert them at startup on both sides. Dimension is
  **256**, chosen deliberately and reported as a finding.
- **Never cut:** the race demo (two writers, one row, visible 40001), the Hermes
  A-vs-C comparison, the node kill. Those three are the submission.
- **Report the costs.** Retry rate, bucket-boundary leak rate, and p99 under
  contention get measured and published. A submission that names its own costs
  is stronger than one that claims perfection.
- **Measure, don't assert.** No number goes in the README or the video unless
  the harness produced it.

## Conventions

- Python. `ruff check .` must exit 0 before any commit.
- Two dependency sets: `requirements-gate.txt` (A), `requirements-harness.txt` (B).
- Secrets live in `env/a.env` / `env/b.env`, never committed. Examples are.
- No CI, no Dockerfile, no `setup.py` until something needs them.
- Main is protected after the scaffold commit. Branch and PR from there.

## Scope cuts, pre-decided

Cut in this order, without renegotiating at 2am: Arm B (Postgres+pgvector) →
bitemporal supersession → 10M rows down to 1M → 200 writers down to 50 →
Hamming-neighbour bucket locking. The LLM adjudicator goes last, if at all — it
is the only in-loop reasoning component.
