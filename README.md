# Concord

A transactional memory gate for AI agents. Agent memory is a concurrency
problem, not a storage problem — Concord replaces the SQLite memory layer in
Hermes Agent with CockroachDB so concurrent agents converge on one correct set
of beliefs instead of racing each other into duplicates.

- **Contract:** [docs/CONTRACT.md](docs/CONTRACT.md) — the frozen HTTP seam between owners.
- **Conformance suite:** `CONCORD_URL=<base-url> pytest tests/contract/ -m contract`
- **Product spec:** [concord-prd.md](concord-prd.md)
- **License:** MIT
