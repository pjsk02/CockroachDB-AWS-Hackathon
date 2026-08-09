-- Concord schema. Owner: A.
-- Verify VECTOR INDEX syntax against the cluster version before applying; vector
-- indexing landed in v25.2 and the prefix-column requirement is strict.

CREATE TABLE IF NOT EXISTS memories (
  tenant_id         UUID        NOT NULL,
  namespace         STRING      NOT NULL,
  id                UUID        NOT NULL DEFAULT gen_random_uuid(),
  canonical_text    STRING      NOT NULL,
  embedding         VECTOR(256) NOT NULL,
  confidence        FLOAT       NOT NULL DEFAULT 0.5,
  observation_count INT         NOT NULL DEFAULT 1,
  valid_from        TIMESTAMPTZ NOT NULL DEFAULT now(),
  valid_to          TIMESTAMPTZ,
  superseded_by     UUID,
  updated_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (tenant_id, namespace, id),
  VECTOR INDEX mem_embed_idx (tenant_id, namespace, embedding),
  INDEX mem_valid_idx (tenant_id, namespace, valid_to)
);

-- Append-only provenance. Never updated, never deleted.
CREATE TABLE IF NOT EXISTS observations (
  id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id   UUID   NOT NULL,
  namespace   STRING NOT NULL,
  memory_id   UUID   NOT NULL,
  raw_text    STRING NOT NULL,
  agent_id    STRING NOT NULL,
  similarity  FLOAT,
  decision    STRING NOT NULL,
  decided_by  STRING NOT NULL,
  observed_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  INDEX obs_mem_idx (tenant_id, memory_id, observed_at)
);

-- Makes merges reversible. A wrong merge must not be a data-loss event.
CREATE TABLE IF NOT EXISTS merge_log (
  id             UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id      UUID  NOT NULL,
  winner_id      UUID  NOT NULL,
  loser_snapshot JSONB NOT NULL,
  reason         STRING,
  merged_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
  reverted_at    TIMESTAMPTZ
);

-- Exactly-once side effects.
CREATE TABLE IF NOT EXISTS tool_invocations (
  idempotency_key STRING PRIMARY KEY,
  tenant_id       UUID   NOT NULL,
  tool_name       STRING NOT NULL,
  state           STRING NOT NULL,
  result          JSONB,
  memory_id       UUID,
  created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS outbox (
  id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  idempotency_key STRING NOT NULL,
  payload         JSONB  NOT NULL,
  published_at    TIMESTAMPTZ,
  created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Explicit concurrency guard. Deterministic write-write conflict between
-- concurrent writers landing in the same semantic bucket.
CREATE TABLE IF NOT EXISTS dedup_buckets (
  tenant_id UUID   NOT NULL,
  namespace STRING NOT NULL,
  bucket    INT8   NOT NULL,
  guard     INT    NOT NULL DEFAULT 0,
  PRIMARY KEY (tenant_id, namespace, bucket)
);
