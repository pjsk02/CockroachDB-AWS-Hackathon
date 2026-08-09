# Concord — Product Requirements Document

**A transactional memory gate for AI agents.**

| | |
|---|---|
| **Event** | CockroachDB × AWS Hackathon — "Build with Agentic Memory" |
| **Deadline** | Tue **Aug 18, 2026, 5:00pm EDT** (submit by 12:00pm) |
| **Judging** | Aug 19 – Sep 15, 2026 · Winners ~Sep 21 |
| **Team** | 2 people (Owner A, Owner B) |
| **License** | MIT (matches Hermes Agent; avoids downstream friction) |
| **Status** | Finalized — build starts Aug 9 |

---

## 1. Thesis

> **Agent memory is a concurrency problem, not a storage problem.**

Every interesting failure in agent memory is a race: duplicate facts written by parallel agents, contradictory beliefs with no supersession, double-executed tool calls after a retry, embeddings drifting out of sync with the rows they describe.

A vector store bolted onto a database cannot fix these, because the check and the write live in different systems. CockroachDB can, because serializable isolation covers both the vector index and the row — the index is stored as ordinary table data, not a separate system.

**One-liner for the submission form:** *Concord is a transactional memory gate that replaces the SQLite memory layer in Hermes Agent with CockroachDB, so that concurrent agents converge on one correct set of beliefs instead of racing each other into duplicates.*

---

## 2. Product definition

**What we ship:**

1. **Concord gate** — an HTTP + MCP service implementing `remember()` and `act()` with a two-phase, serializable write path.
2. **Hermes memory backend** — Concord wired in as an external memory backend for Nous Research's Hermes Agent, replacing its stock SQLite/FTS5 store.
3. **Falsification harness** — a three-arm benchmark with ground-truth labels that measures what Concord buys and what it costs.
4. **Live demo** — a public URL where a judge can submit facts and watch the gate adjudicate in real time.

**Who it's for:** anyone running more than one agent against shared memory. Today that's Hermes multi-profile deployments; tomorrow it's every agent swarm.

---

## 3. Goals and non-goals

**Goals**
- Prove the thesis with measured numbers, not assertion.
- Make CockroachDB structurally non-swappable — the demo must be impossible on a generic database.
- Score on all five judging criteria, especially Production Readiness and Creativity, where most submissions are weak.
- Ship something a real Hermes user could install.

**Non-goals (explicitly out of scope)**
- Upstreaming to Hermes. No PRs, no RFC. Out-of-tree backend only.
- A general-purpose memory SaaS. This is a gate, not a platform.
- Beating single-node Postgres on p50 write latency. We will lose that and say so.
- Graph memory, summarization, reflection loops, or any memory feature beyond dedup / supersession / idempotency.

---

## 4. Hackathon requirements — compliance matrix

### CockroachDB tools (need ≥ 2, using 4)

| Tool | How we use it | Where it shows in the video |
|---|---|---|
| **Distributed Vector Indexing** | Core of the gate. `VECTOR INDEX (tenant_id, namespace, embedding)` — prefix columns partition the index so search cost tracks vectors per tenant, not total corpus | Probe + in-transaction recheck; scale curve |
| **Managed MCP Server** | Agent read path and natural-language inspection of memory state; read-only mode + audit logging | Judge-facing query: "what does the swarm believe about X?" |
| **ccloud CLI** | Cluster provisioning, audit-log pull, scripted teardown | Provisioning in README; audit log on screen |
| **Agent Skills Repo** | Used during the build for schema/perf review; cited in the feedback field | Mentioned in writeup, not video |

### AWS services (need ≥ 1, using 3)

| Service | Use |
|---|---|
| **Fargate/ECS** | Concord gate + demo UI — the always-on public demo URL |
| **Lambda** | Outbox publisher (CDC or poll-driven) |
| **S3** | Corpora, run artifacts, charts, video assets |

*Bedrock is optional (Claude for borderline merge adjudication). If used, it is a 4th AWS service. It is **not** used for embeddings — see §7.*

### Submission artifacts

- [ ] Public repo, **MIT license detectable in the GitHub About sidebar**
- [ ] README: what it is, setup, run instructions, `.env.example`, architecture diagram
- [ ] Functional demo URL, free to use, **live through Sep 15**
- [ ] Demo video **< 3:00**, public on YouTube, shows the CockroachDB memory layer at work
- [ ] Written explanation of which CockroachDB tools and AWS services were used and how
- [ ] Optional: feedback on CockroachDB AI tooling (free credibility — fill it in)
- [ ] Project built new within the submission window; team ≤ 5; all members 18+

### Judging criteria — where each point comes from

| Criterion (equally weighted) | Our evidence |
|---|---|
| **Agentic Memory Design** | CockroachDB *is* the belief store for a real agent framework; bitemporal supersession; provenance |
| **Technical Implementation** | Two-phase write gate, serializable recheck, explicit bucket guard, exactly-once outbox |
| **Real-World Impact** | Drop-in backend for Hermes, an agent framework in real production use |
| **Production Readiness** | Node-kill survivability, retry accounting, reversible merges, audit logging, tenant isolation |
| **Creativity & Originality** | Reframes memory as a concurrency problem; falsification harness instead of a feature demo |

---

## 5. Architecture

```
┌──────────────────────────── AICR cluster (B200s, Slurm) ────────────────────┐
│                                                                             │
│   Hermes Agent — N profiles (independent agents, shared memory namespace)    │
│              │                                                              │
│              │  external memory backend  →  remember() / recall() / act()   │
│              ▼                                                              │
│   Local LLM + embedding model (vLLM) ── ONE model, live + bulk paths         │
│                                                                             │
└──────────────────────────────────┬──────────────────────────────────────────┘
                                   │  HTTPS
                     ┌─────────────▼──────────────┐
                     │   CONCORD GATE             │
                     │   probe → adjudicate →     │
                     │   lock → recheck → commit  │
                     │   HTTP + MCP interface     │
                     │   (Fargate — always on)    │
                     └──────┬──────────────┬──────┘
                            │              │
              ┌─────────────▼───┐   ┌──────▼──────────┐
              │ CockroachDB     │   │ Bedrock         │
              │  memories       │   │  (optional)     │
              │  observations   │   │  Claude — merge │
              │  merge_log      │   │  adjudication   │
              │  tool_invocations│  └─────────────────┘
              │  outbox         │
              │  dedup_buckets  │
              └──────┬──────────┘
                     │ CHANGEFEED / poll
              ┌──────▼──────────┐
              │ outbox publisher│
              │ (Lambda)        │
              └─────────────────┘
```

**Benchmark arms run the identical Hermes workload against three memory backends. See §10.**

---

## 6. Schema

> Verify exact syntax against the cluster version on Day 0. Vector indexing landed in v25.2; the prefix-column requirement is strict.

```sql
CREATE TABLE memories (
  tenant_id         UUID        NOT NULL,
  namespace         STRING      NOT NULL,     -- 'facts' | 'tasks' | 'failures'
  id                UUID        NOT NULL DEFAULT gen_random_uuid(),
  canonical_text    STRING      NOT NULL,
  embedding         VECTOR(256) NOT NULL,     -- 256, not 1024. See §7.
  confidence        FLOAT       NOT NULL DEFAULT 0.5,
  observation_count INT         NOT NULL DEFAULT 1,
  valid_from        TIMESTAMPTZ NOT NULL DEFAULT now(),
  valid_to          TIMESTAMPTZ,              -- NULL = currently believed
  superseded_by     UUID,
  updated_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (tenant_id, namespace, id),
  VECTOR INDEX mem_embed_idx (tenant_id, namespace, embedding),
  INDEX (tenant_id, namespace, valid_to)
);

-- Append-only provenance. Never updated, never deleted.
CREATE TABLE observations (
  id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id   UUID   NOT NULL,
  namespace   STRING NOT NULL,
  memory_id   UUID   NOT NULL,
  raw_text    STRING NOT NULL,
  agent_id    STRING NOT NULL,            -- Hermes profile name
  similarity  FLOAT,                      -- distance to canonical at decision time
  decision    STRING NOT NULL,            -- 'insert' | 'merge' | 'supersede'
  decided_by  STRING NOT NULL,            -- 'threshold' | 'llm' | 'exact'
  observed_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  INDEX (tenant_id, memory_id, observed_at)
);

-- Makes merges reversible. A wrong merge must not be a data-loss event.
CREATE TABLE merge_log (
  id             UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id      UUID  NOT NULL,
  winner_id      UUID  NOT NULL,
  loser_snapshot JSONB NOT NULL,
  reason         STRING,
  merged_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
  reverted_at    TIMESTAMPTZ
);

-- Exactly-once side effects.
CREATE TABLE tool_invocations (
  idempotency_key STRING PRIMARY KEY,     -- hash(agent, tool, args, task)
  tenant_id       UUID   NOT NULL,
  tool_name       STRING NOT NULL,
  state           STRING NOT NULL,        -- 'pending' | 'committed' | 'failed'
  result          JSONB,
  memory_id       UUID,
  created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE outbox (
  id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  idempotency_key STRING NOT NULL,
  payload         JSONB  NOT NULL,
  published_at    TIMESTAMPTZ,
  created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Explicit concurrency guard. See §9.
CREATE TABLE dedup_buckets (
  tenant_id UUID   NOT NULL,
  namespace STRING NOT NULL,
  bucket    INT8   NOT NULL,
  guard     INT    NOT NULL DEFAULT 0,
  PRIMARY KEY (tenant_id, namespace, bucket)
);
```

**Prefix columns are load-bearing twice over:** the vector index is only used when `tenant_id` and `namespace` are constrained to specific values, and the index is partitioned by prefix so search cost tracks vectors per tenant rather than total corpus size. Say this out loud in the video — but verify the exact partitioning claim against current docs before asserting implementation internals on camera.

---

## 7. Embedding policy (single most important consistency rule)

**One model, everywhere.** The local embedding model served by vLLM on the AICR B200s is used for both the live `remember()` path and any bulk load.

Rationale: same dimensionality is *not* the same vector space. Mixing a Bedrock-embedded corpus with locally-embedded probes returns noise and **fails silently** — no error, just meaningless nearest-neighbour results and a worthless benchmark. This is the highest-severity failure mode in the project.

**Dimension: 256.** Chosen deliberately, and reported as a finding:
- ~4× less storage than 1024 (10M rows ≈ 10GB vs ≈ 40GB) — keeps us inside a sane cost envelope
- Faster inserts and faster index search
- Accuracy cost is small; we measure it and publish the tradeoff

Bedrock is reserved for **Claude-based borderline merge adjudication only**, if we keep it.

---

## 8. The write gate

Expensive, side-effect-free work happens outside the transaction. The transaction is short and re-validates everything.

```
remember(tenant, ns, raw_text, agent_id):

  # ---- Phase 0: outside any transaction ----
  emb    = embed(raw_text)                  # local model, ~10-30ms
  bucket = simhash_bucket(emb)              # 16-bit random hyperplane projection

  probe = SELECT id, canonical_text, embedding, confidence
          FROM memories
          WHERE tenant_id = $t AND namespace = $ns AND valid_to IS NULL
          ORDER BY embedding <-> $emb
          LIMIT 5

  decision = classify(probe)
  if decision == ESCALATE:
      decision = adjudicate(raw_text, probe)              # Claude, ~800ms
      cache[hash(raw_text), ids(probe)] = decision        # reusable on retry

  # ---- Phase 1: the transaction ----
  retry_on_40001(max=5, backoff=exponential):
    BEGIN                                   # SERIALIZABLE, the default

      INSERT INTO dedup_buckets (tenant_id, namespace, bucket, guard)
        VALUES ($t, $ns, $bucket, 0)
        ON CONFLICT (tenant_id, namespace, bucket) DO NOTHING;

      UPDATE dedup_buckets SET guard = guard + 1
        WHERE tenant_id=$t AND namespace=$ns AND bucket=$bucket;
      -- ^ deterministic write-write conflict between concurrent writers
      --   in the same semantic bucket. One wins, the other takes 40001.

      recheck = <same NN query, constrained, LIMIT 3>

      if recheck differs materially from probe:
          reuse cached adjudication if the neighbour set matches;
          otherwise re-adjudicate rather than silently downgrading
          to the threshold rule

      match decision:
        INSERT    -> INSERT INTO memories (...) RETURNING id
        MERGE     -> UPDATE memories
                     SET observation_count = observation_count + 1,
                         confidence = LEAST(0.99, confidence + (1-confidence)*0.3),
                         updated_at = now()
                     WHERE tenant_id=$t AND namespace=$ns AND id=$best;
                     INSERT INTO merge_log (...)
        SUPERSEDE -> UPDATE memories SET valid_to = now(), superseded_by = $new
                     WHERE tenant_id=$t AND namespace=$ns AND id=$best;
                     INSERT INTO memories (...)

      INSERT INTO observations (...)        -- always, whatever the decision
    COMMIT
```

**Thresholds.** L2 distance on normalised vectors. Merge below `MERGE_HI`, insert above `MERGE_LO`, escalate between. Tune on labelled data (§10). Do not pick by intuition; do not present as tuned if they aren't.

**Why the recheck matters.** Between probe and commit, another agent may have inserted the very neighbour you were about to duplicate. The recheck inside the transaction turns an optimistic guess into a correct decision, and serializable isolation is what makes the recheck trustworthy.

**Keep the recheck cheap.** It runs while holding the bucket guard. Constrain hard, `LIMIT 3`. This is the main contention multiplier and will dominate p99.

---

## 9. The concurrency guard (the crux)

Two Hermes profiles emit "book the offsite venue" and "reserve space for team offsite" simultaneously. Both probe, both find nothing, both intend to INSERT. Without a guard this is a textbook phantom-insert race and you get two rows.

Do **not** rely on the vector index scan alone to produce the read-write conflict — whether an ANN scan over a partitioned tree conflicts with an insert depends on index internals we should not build a thesis on. Use the explicit `dedup_buckets` conflict instead:

1. SimHash the embedding into a 16-bit bucket via random hyperplane projection.
2. `UPDATE ... SET guard = guard + 1` on that bucket row inside the transaction.
3. One writer commits; the other takes a 40001, retries, re-reads, sees the neighbour, and merges.

Lock scope is per-bucket, so throughput stays high — we serialize only writers whose content is already semantically close.

**Named limitation.** Near-duplicates can straddle a bucket boundary and escape the guard. **We measure the leak rate and report it.** A measured 0.3% leak is a far stronger submission than an unmeasured claim of perfection. Stretch goal: also lock Hamming-distance-1 neighbour buckets in sorted order to avoid deadlock.

---

## 10. Exactly-once tool calls

1. `INSERT INTO tool_invocations` with the idempotency key. PK conflict means this action already ran — return the stored result.
2. Write the intended side effect to `outbox` **in the same transaction**.
3. Commit.
4. Lambda publishes unpublished outbox rows and stamps `published_at` (changefeed-driven if available on our tier, otherwise polling).

Crash between commit and publish: the publisher retries, the external API dedupes on the same key. The memory write and the side effect are atomic with respect to each other — the thing you cannot do with two systems.

---

## 11. Retrieval — deliberately boring

```sql
SELECT canonical_text, confidence, observation_count
FROM memories
WHERE tenant_id = $1 AND namespace = $2 AND valid_to IS NULL
ORDER BY embedding <-> $3
LIMIT 10;
```

Plus one free superpower worth fifteen seconds of video:

```sql
SELECT canonical_text FROM memories
AS OF SYSTEM TIME '-1h'
WHERE tenant_id = $1 AND namespace = 'facts' AND valid_to IS NULL;
```

*"What did the swarm believe an hour ago?"* — zero extra code, zero extra schema. A bolted-on vector store cannot answer it at all.

**Use `-1h`, not `-3d`.** Default GC TTL is hours, not days; `-3d` throws *batch timestamp must be after replica GC threshold* unless the zone config is changed, and zone-config changes are restricted on serverless tiers. The point lands identically at one hour.

---

## 12. Hermes integration

**Baseline is real, not synthetic.** Hermes Agent ships fact-based persistent memory backed by SQLite with FTS5 full-text search, one store per profile. That is single-writer, no vector index, no transactional check-then-write. It is a genuine, widely-deployed opponent — not a straw man we built to lose.

**Integration path:** Concord as an out-of-tree external memory backend. Hermes advertises support for external memory backends and MCP servers, so we plug in rather than fork.

**Concurrency comes free.** Hermes profiles are independent agents with their own gateways. N profiles against a shared namespace *are* our concurrent writers — no Slurm swarm harness, no synthetic load generator.

**Two hard Day-0 checks:**
- What "external memory backend" actually means in the code — a documented plugin seam, or just a different SQLite path? **This is the project's go/no-go.**
- Pin a Hermes commit. The project moved ~864 commits and ~588 merged PRs in its first three months; unpinned, the ground shifts mid-build.

---

## 13. The falsification harness

Do not assert the thesis. Measure it.

### Three arms, identical Hermes workload

| Arm | Backend | Purpose |
|---|---|---|
| **A — Stock** | Hermes native SQLite + FTS5 | The real-world status quo |
| **B — Strong** | Postgres + pgvector, single SERIALIZABLE txn | Answers "why not just Postgres?" |
| **C — Concord** | CockroachDB via the gate | Us |

Arm B beating us on p50 latency at small scale is **not a loss** — it is the setup. Correctness is cheap on one node. Correctness that survives a node dying and keeps working at 10M rows across ranges is the product. That is what the node-kill segment proves.

### Corpus

~5,000 intent clusters × 5–20 paraphrases, with ground-truth cluster labels, generated locally on AICR and stored on S3. Labels give real precision/recall on dedup instead of eyeballed examples. **Volume is not the point — labels are.**

### Scale run

Target **10M rows** (stretch, not requirement). Stream inserts rather than batching — large batch inserts into vector columns degrade performance. Concurrency target: **~200 concurrent writers**, not 5,000. The contention argument is identical and it runs without a day of Slurm yak-shaving.

### Metrics — all three arms, identical workload

| Metric | A (SQLite) | B (PG+pgvector) | C (Concord) |
|---|---|---|---|
| Duplicate rate vs. ground truth | | | |
| Lost updates under concurrency | | | |
| Dedup precision / recall | | | |
| Bucket-boundary leak rate | n/a | n/a | |
| p50 / p99 write latency | | | |
| 40001 retry rate | n/a | | |
| Retrieval p99 @ 1M / 10M | | | |
| Survives node kill | | | |

**The retry-rate row is the honest one.** CockroachDB costs retries and buys correctness. Show the tradeoff. Judges trust a submission that names its own costs far more than one that doesn't.

---

## 14. Deployment topology

| Component | Where | Why |
|---|---|---|
| Hermes profiles, local LLM, embeddings, bulk load, race + scale runs | **AICR cluster** | This is what the B200s are for. This is where we *record*. |
| Concord gate + demo UI | **AWS Fargate (small, always-on)** | Judges need a public URL live through **Sep 15**. HPC clusters have no public ingress and Slurm jobs have walltime limits — AICR **cannot** host the demo. |
| CockroachDB | **CockroachDB Cloud** | Primary. |
| Node-kill demo | **Local 3-node cluster** (docker-compose / `cockroach start`) | Serverless tiers don't expose nodes to kill. State on camera that it's a local cluster — the transparency reads as competence and the point still lands. |

**Cost envelope:** one small Fargate task + CockroachDB storage for ~10M × 256-dim vectors ≈ 10GB. Budget for the demo box running through Sep 15.

---

## 15. Day-0 verification gate (Aug 9–10)

**Nothing else matters until these clear.** Each is a question that kills or reshapes the plan.

| # | Check | If it fails |
|---|---|---|
| 1 | Hermes external-memory-backend seam exists and is usable | **Project go/no-go.** Fall back to a thin shim in front of Hermes' memory calls |
| 2 | Outbound TLS from AICR compute nodes → CockroachDB Cloud | Self-host CockroachDB in-cluster for scale runs; Cloud for the demo box |
| 3 | `VECTOR INDEX` syntax + cluster version (v25.2+) | Adjust DDL; confirm before writing the gate |
| 4 | `AS OF SYSTEM TIME` window available on our tier | Drop to `-1h` or cut the segment |
| 5 | Changefeeds available on our tier | Use the polling Lambda; already the documented fallback |
| 6 | Node-kill target cluster stood up locally | Cut nothing — this is a "never cut" item, find a way |
| 7 | Hermes commit pinned | Pin it |
| 8 | Storage/cost projection at 10M × 256 dims | Reduce row target |
| 9 | Gate implementation language locked (Python or Rust) | **Decide once. Do not revisit.** |

---

## 16. Nine-day plan

| Date | Focus | Milestone |
|---|---|---|
| **Sun Aug 9** | Day-0 gate items 1–3, 7, 9. Provision cluster via `ccloud`. Repo + MIT license live. | Checks 1 and 2 answered |
| **Mon Aug 10** | Day-0 gate items 4–6, 8. Schema applied. Embedding service up on B200s. | All 9 checks green |
| **Tue Aug 11** | Gate: two-phase write path, retry loop, bucket guard | — |
| **Wed Aug 12** | **The de-risking test:** two concurrent writers, paraphrased input, **one row**, one having taken a 40001 and merged on retry | **When this goes green the project is de-risked.** Everything after is packaging and evidence. |
| **Thu Aug 13** | Hermes backend integration. N profiles writing through Concord. MCP wrapper. Idempotency + outbox + publisher. | Real agents, real memory |
| **Fri Aug 14** | Arms A and B behind the identical interface. Corpus generation. **First submittable version exists from today.** | Three-arm harness runs |
| **Sat Aug 15** | Bulk embed + load. Latency curves. 200-writer race. Split-screen dashboard. | Numbers exist |
| **Sun Aug 16** | Chaos run: node kill mid-fanout, writes uninterrupted. **Freeze all charts.** Rough-cut the video with whatever exists. | Charts frozen, rough cut exists |
| **Mon Aug 17** | Re-record segments. Final cut. README, diagram, setup instructions, demo URL verified from a clean machine. | Submission-ready |
| **Tue Aug 18** | **Buffer only. Submit by 12:00pm EDT.** Schedule nothing essential. | Submitted |

---

## 17. Pre-decided scope cuts

Decided now, while calm, so nobody negotiates with themselves at 2am. **Cut in this order:**

1. **Arm B (Postgres + pgvector)** → keep arms A and C only. Costs credibility on the "why not Postgres" question; saves half a day.
2. **Bitemporal supersession** → merge only.
3. **10M rows → 1M.** Clean methodology at 1M beats broken methodology at 10M.
4. **200 concurrent writers → 50.** The contention argument is unchanged.
5. **Hamming-neighbour bucket locking** → single bucket, report the higher leak rate.

**Moved off the cut list:** the **LLM adjudicator stays**. It is the only in-loop reasoning component and cutting it first would remove the most agentic part of the system. It goes last, if at all.

**Never cut:**
- The race demo (two writers, one row, visible 40001)
- The Hermes A-vs-C comparison
- The node kill

Those three *are* the submission. Everything else is decoration.

---

## 18. Video structure (< 3:00)

| Time | Content |
|---|---|
| **0:00–0:10** | The thesis sentence, on screen and spoken |
| **0:10–0:45** | Split screen. Same task stream into 5 Hermes profiles. Left: stock SQLite, accumulating duplicate and contradictory beliefs. Right: Concord, converging on one clean set. |
| **0:45–1:30** | Inside the transaction: probe → guard → recheck → merge. Show the 40001 and the retry. |
| **1:30–2:00** | Node kill via the local cluster. Writes continue. |
| **2:00–2:40** | Scale numbers, latency curve, precision/recall table, **and the retry-rate cost**. |
| **2:40–3:00** | Repo, license, live demo URL. |

**No architecture tour.** Judges reading thousands of submissions reward projects that state their claim in the first ten seconds.

---

## 19. Risk register

| Risk | Severity | Mitigation |
|---|---|---|
| Mixed embedding spaces between live and bulk paths | **Critical — fails silently** | One model everywhere. §7. Assert dimension + model ID at startup. |
| No usable Hermes memory seam | **Critical** | Day-0 check 1. Fallback: shim in front of memory calls |
| AICR blocks outbound TLS to CockroachDB Cloud | High | Day-0 check 2. Fallback: self-host in-cluster |
| Node kill impossible on chosen cluster | High | Local 3-node cluster, stated on camera |
| `AS OF SYSTEM TIME` fails on GC threshold | Medium | Use `-1h` |
| p99 write latency ugly under contention | Medium | **Expected.** Report it as the honest cost. Constrain the in-txn recheck. |
| Storage cost blowout | Medium | 256 dims; 10M is a stretch target, not a requirement |
| Video underbaked | Medium | Rough cut Aug 16, not Aug 17 |
| Demo URL down during judging | Medium | Small always-on Fargate task; verify weekly through Sep 15 |
| Hermes version churn | Low | Pin the commit Day 0 |

---

## 20. Ownership

| Area | Owner |
|---|---|
| Gate internals, schema, transaction path, retry logic | **A** |
| Hermes integration, profiles, local inference + embedding service | **B** |
| Benchmark harness, corpus, metrics, charts | **B** |
| MCP wrapper, outbox/Lambda, Fargate demo box | **A** |
| Video, README, diagram, submission form | **Both — Aug 16–17** |

**Standing rule:** if a Day-0 check is still unanswered by end of Aug 10, it gets escalated to a scope cut rather than a debugging session.

---

## 21. Definition of done

The submission ships when all of these are true:

- [ ] Two concurrent Hermes profiles emitting paraphrased facts produce **one** memory row, with a visible 40001 retry
- [ ] Arm A and Arm C metrics measured on identical workload, charts frozen
- [ ] Bucket-boundary leak rate measured and stated
- [ ] Node kill recorded, writes uninterrupted
- [ ] Public repo, MIT license visible in the About sidebar, README runs on a clean machine
- [ ] Demo URL live and usable by a stranger
- [ ] Video under 3:00, public, thesis in the first ten seconds
- [ ] Tool-usage writeup names all 4 CockroachDB tools and all AWS services with specifics
- [ ] Feedback field filled in
- [ ] Submitted by **12:00pm EDT, Aug 18**
