# Day0-B Embed — AICR B200 vLLM embedding model

**Status: UNKNOWN / BLOCKED** — cannot decide `CONTRACT.md` `DIMENSION` from available evidence.

| Field | Finding |
|---|---|
| `model_id` | **UNKNOWN** — not present in workspace, env, or AICR public demos as an *embedding* serve target |
| Native dimension | **UNKNOWN** (depends on `model_id`) |
| 256-dim | **UNKNOWN** (native vs truncate+renorm depends on `model_id` + serve flags) |
| Host checked | `cj_laptop` / `cj_laptop\shish` — **not** an AICR compute node |
| `CONTRACT.md` | **Absent** from workspace (no `DIMENSION` line to confirm) |

---

## Verdict for CONTRACT.md

**Do not pin `DIMENSION` yet.**

Missing inputs required to decide:

1. **Live inventory** from an AICR B200 node or cluster API: `GET /v1/models` (or equivalent) against the vLLM / Dynamo OpenAI-compatible endpoint that will serve embeddings.
2. **Exact HF / served `model_id`** for the embedding runner (not the chat demo model).
3. Confirmation whether the serve path is `--runner pooling` / `task=embed` (embedding) vs chat/completions only.
4. If the model is Matryoshka-capable: whether vLLM advertises `is_matryoshka` / accepts `dimensions: 256` (server-side truncate + renorm) vs client-side slice + L2 renorm only.
5. Optional but decisive: one successful `/v1/embeddings` response showing `len(data[0].embedding)`.

---

## Evidence searched

### 1. Workspace `D:\Projects\CockroachDB-AWS-Hackathon`

| Path / check | Result |
|---|---|
| Repo contents | Only `.git`, empty `docs/`, `vendor/` (Hermes Agent). No commits on `main`. |
| `CONTRACT.md` | **Not found** |
| Project configs / env files mentioning AICR, B200, vLLM embeddings | **None** outside vendored Hermes docs |
| Env vars (`AICR`, `VLLM*`, `EMBED*`, `B200`, `DIMENSION`) | Only unrelated `OLLAMA_MODELS=D:\ollama-models` |
| Hermes vendor | Mentions vLLM as a generic inference option; **no** AICR B200 embedding inventory or project `model_id` |

### 2. Agent transcripts

| Source | Result |
|---|---|
| [Hermes Agent external memory review](23e4883f-c4b8-420b-8c99-f88aba953cc5) | Parent prompt defines S3 goal (“Identify the exact vLLM embedding model available on the AICR B200s… decides CONTRACT.md's DIMENSION”) but **contains no prior answer** for `model_id` / dimension |
| Sibling subagents (`day0-b-seam`, `day0-b-network`) | Same session; no embedding inventory recorded |

### 3. Public NVIDIA AICR (`https://github.com/NVIDIA/aicr`)

AICR = NVIDIA AI Cloud Research tooling. Public vLLM demos/smoke tests pin a **chat** model, not an embedding model:

| Source | Served model | API exercised |
|---|---|---|
| [`demos/workloads/inference/vllm-agg.yaml`](https://github.com/NVIDIA/aicr/blob/main/demos/workloads/inference/vllm-agg.yaml) | `Qwen/Qwen3-0.6B` | chat / Dynamo vLLM worker |
| [`tests/manifests/dynamo-vllm-smoke-test.yaml`](https://github.com/NVIDIA/aicr/blob/main/tests/manifests/dynamo-vllm-smoke-test.yaml) | `Qwen/Qwen3-0.6B` | `/v1/chat/completions` |
| [`demos/cuj2-inference.md`](https://github.com/NVIDIA/aicr/blob/main/demos/cuj2-inference.md) | `Qwen/Qwen3-0.6B` | chat completions example |
| B200 support | Accelerator type exists ([commit adding B200](https://github.com/NVIDIA/aicr/commit/0866ef03830589f80fac02cd5f3817945e47fb09)); **no embedding model_id tied to B200** |

**Conclusion from public AICR:** no documented “embedding model available on AICR B200s.” Only documented vLLM workload model is **`Qwen/Qwen3-0.6B` (LLM / chat)**.

### 4. Related public facts (NOT AICR inventory — do not treat as decided)

If the project later chooses a Qwen3 embedding twin to match the AICR demo size class, the public HF card for **`Qwen/Qwen3-Embedding-0.6B`** states:

- Native / max embedding dimension: **1024**
- MRL: user-defined dims **32–1024** (includes 256)
- Official vLLM usage: `LLM(model="Qwen/Qwen3-Embedding-0.6B", task="embed")`  
  Source: [Hugging Face model card](https://huggingface.co/Qwen/Qwen3-Embedding-0.6B/raw/main/README.md), [Qwen3-Embedding repo](https://github.com/QwenLM/Qwen3-Embedding)

For MRL models, vLLM supports a `dimensions` request parameter that **truncates and (with activation/normalize path) renormalises** when `is_matryoshka` is recognized — this is **server-mediated truncate+renorm**, not a separately trained 256-dim head.  
Sources: [vLLM embedding docs](https://docs.vllm.ai/en/latest/models/pooling_models/embed/), [vLLM `PoolingParams.dimensions`](https://github.com/vllm-project/vllm/blob/main/vllm/pooling_params.py).

**This remains a candidate hypothesis only.** Public AICR does **not** serve `Qwen/Qwen3-Embedding-*`. Guessing it for `CONTRACT.md` would be incorrect validation.

---

## What would unblock

Run on (or against) the actual AICR B200 endpoint, then fill:

```text
model_id:        <from /v1/models or serve args>
native_dim:      <len(embedding) with dimensions unset>
256_dim_mode:    native API dimensions=256 | client truncate+L2-renorm | unsupported
evidence:        paste curl /v1/embeddings + serve command
```

Until then:

```text
CONTRACT.md DIMENSION = UNDECIDED
```
