# Day0-B Network Validation — Outbound TLS to CockroachDB Cloud

**Date:** 2026-08-09  
**Validator host:** Windows laptop `cj_laptop` / `CJ_LAPTOP` (user `cj_laptop\shish`)  
**AICR compute node?** **No** — local Windows + WSL2 (`cjlaptop`), not an AICR node. `AICR` env unset.

## Network VERDICT: **BLOCKED**

**Reason:** `BLOCKED: no host configured` — no CockroachDB Cloud SQL hostname found in workspace, agent transcripts, or environment. Could not run a meaningful `openssl s_client` / `psql` probe to `:26257`.

## Host / environment identity

```text
=== HOST IDENTITY ===
cj_laptop
COMPUTERNAME=CJ_LAPTOP
cj_laptop\shish
AICR env set? False

=== WSL ===
cjlaptop
Linux cjlaptop 6.18.33.1-microsoft-standard-WSL2 #1 SMP PREEMPT_DYNAMIC Fri Jun  5 01:12:21 UTC 2026 x86_64 GNU/Linux
```

## Host discovery (search evidence)

Searched:

| Source | Result |
|--------|--------|
| Workspace `D:\Projects\CockroachDB-AWS-Hackathon` (excl. unrelated vendor noise) | No `*.cockroachlabs.cloud`, no `DATABASE_URL` / `CRDB_*` / `:26257` connection target |
| `docs/` | Empty / no prior day0 network host |
| Agent transcripts under `...\agent-transcripts` | No CockroachDB Cloud hostname; only this day0-b validation task |
| Process env (`COCKROACH*`, `CRDB*`, `DATABASE_URL`, `PGHOST`, `AICR`) | Unset on Windows and WSL |

```text
=== HOST SEARCH ===
Workspace grep for cockroachlabs.cloud / 26257 / DATABASE_URL (excl. vendor): NONE
Agent transcripts: no CockroachDB Cloud hostname
Env COCKROACH*/CRDB*/DATABASE_URL/PGHOST: unset
BLOCKED: no host configured
```

## Tool availability

```text
=== TOOLS (Windows) ===
openssl: NOT FOUND on PATH
psql: NOT FOUND on PATH

=== TOOLS (WSL) ===
/usr/bin/openssl
OpenSSL 3.5.5 27 Jan 2026 (Library: OpenSSL 3.5.5 27 Jan 2026)
psql=NOT_FOUND
```

## openssl s_client output

**Not executed** — no `<host>:26257` target available.

```text
# Intended command (not run — host missing):
# wsl -e openssl s_client -connect <cockroach-cloud-host>:26257 -brief </dev/null

BLOCKED: no host configured
```

## psql connect attempt

**Not executed** — no host; `psql` also absent on Windows PATH and in WSL.

```text
# Intended command (not run — host missing + psql missing):
# psql "postgresql://<user>@<host>:26257/<db>?sslmode=verify-full"

BLOCKED: no host configured
psql=NOT_FOUND
```

## Fallback

Outbound TLS to **CockroachDB Cloud cannot be validated from this environment** until a cluster SQL hostname is configured (e.g. `*.cockroachlabs.cloud` connection string).

**Fallback if Cloud remains unreachable / unconfigured:** self-host CockroachDB **in-cluster** (same AICR/K8s environment as the compute workload) so SQL traffic stays on the cluster network and does not depend on laptop→Cloud egress or an unset Cloud host.
