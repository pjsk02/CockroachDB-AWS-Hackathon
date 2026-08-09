# Day 0-B — Hermes Agent external memory backend seam validation

# VERDICT: GO

Hermes Agent exposes a **real, first-class external memory backend plugin seam**: an ABC, a
loader/registry, two accepted entry-point shapes, a config key that selects the implementation, and a
user-installable plugin directory outside the repo. It is **not** "a different SQLite path" — the
built-in store is markdown files (`MEMORY.md` / `USER.md`), and the external provider contract passes
no path, DSN, or storage handle at all. It passes lifecycle calls.

Verified by reading the code **and** by executing the real Hermes modules against a throwaway no-op
provider. Log lines below.

---

## 1. Pinned commit

| Field | Value |
| --- | --- |
| Remote | `https://github.com/NousResearch/hermes-agent.git` |
| Path | `D:\Projects\CockroachDB-AWS-Hackathon\vendor\hermes-agent` |
| **Commit SHA** | **`497c90f317f7bf55fad0daa7791253f85654adda`** |
| Commit date | 2026-08-09 15:02:27 -0700 |
| Subject | `chore: map contributor email for hillimited` |
| Working tree | clean (validation wrote nothing into the vendor tree) |

---

## 2a. Is there a real plugin seam?

**Yes — all four things asked about exist independently.** Evidence below is code, not README claims.

### (i) An ABC

`D:\Projects\CockroachDB-AWS-Hackathon\vendor\hermes-agent\agent\memory_provider.py`

| Line(s) | What |
| --- | --- |
| `81` | `class MemoryProvider(ABC)` |
| `84-87` | `@property @abstractmethod name` |
| `91-97` | `@abstractmethod is_available()` |
| `99-121` | `@abstractmethod initialize(session_id, **kwargs)` |
| `172-180` | `@abstractmethod get_tool_schemas()` |
| `123-190` | Non-abstract core lifecycle: `system_prompt_block`, `prefetch`, `queue_prefetch`, `sync_turn`, `handle_tool_call`, `shutdown` |
| `195-357` | Optional opt-in hooks: `on_turn_start`, `on_session_end`, `on_session_switch`, `on_pre_compress`, `on_delegation`, `get_config_schema`, `save_config`, `on_memory_write`, `backup_paths` |

Only **four** abstract members must be implemented. Everything else has a working default.

### (ii) A registry

`D:\Projects\CockroachDB-AWS-Hackathon\vendor\hermes-agent\agent\memory_manager.py`

| Line(s) | What |
| --- | --- |
| `364` | `class MemoryManager` — the single orchestration point |
| `404-470` | `add_provider(provider)` — the registration entry |
| `413-426` | One-external-provider limit; a second non-`builtin` provider is rejected with a warning |
| `437-454` | Tool names that shadow `_HERMES_CORE_TOOLS` are rejected at registration |
| `455-456` | `self._tool_to_provider[tool_name] = provider` — the dispatch routing table |
| `466-470` | `logger.info("Memory provider '%s' registered (%d tools)", ...)` — the activation log line |

### (iii) An entry point (discovery + load)

`D:\Projects\CockroachDB-AWS-Hackathon\vendor\hermes-agent\plugins\memory\__init__.py`

| Line(s) | What |
| --- | --- |
| `90-121` | `_iter_provider_dirs()` — scans two roots |
| `99-107` | Root 1: bundled `plugins/memory/<name>/` |
| `109-119` | Root 2: **user-installed `$HERMES_HOME/plugins/<name>/`** (bundled wins on name collision) |
| `64-71` | `_get_user_plugins_dir()` → `get_hermes_home() / "plugins"` |
| `74-87` | `_is_memory_provider_dir()` — cheap text scan; `__init__.py` must contain `register_memory_provider` or `MemoryProvider` |
| `124-139` | `find_provider_dir(name)` |
| `194-216` | `load_memory_provider(name) -> Optional[MemoryProvider]` — public API |
| `219-327` | `_load_provider_from_dir()` — importlib load by file location |
| `306-314` | **Entry point shape A:** module-level `register(ctx)`, called with a collector |
| `330-337` | `_ProviderCollector.register_memory_provider(provider)` captures the instance |
| `316-325` | **Entry point shape B (fallback):** any top-level `MemoryProvider` subclass is instantiated |
| `39`, `42-57`, `230` | User plugins load under the synthetic `_hermes_user_memory.<name>` namespace so relative imports work and they cannot collide with bundled names |
| `166-176` | `plugin.yaml` is read **only** for the description — it is optional, not required to load |

An out-of-tree backend therefore needs **zero changes to the Hermes repo**: drop a directory into
`$HERMES_HOME/plugins/`.

### (iv) A config key that selects the implementation

The key is **`memory.provider`** in `config.yaml`.

| File | Line(s) | What |
| --- | --- | --- |
| `plugins\memory\__init__.py` | `350-362` | `_get_active_memory_provider()` → `cfg_get(config, "memory", "provider")` |
| `agent\agent_init.py` | `1731` | `_mem_provider_name = mem_config.get("provider", "")` |
| `agent\agent_init.py` | `1734-1736` | imports `MemoryManager`, `load_memory_provider`; constructs the manager |
| `agent\agent_init.py` | `1737-1738` | `_mp = _load_mem(_mem_provider_name)` then `_mp.is_available()` gate |
| `agent\agent_init.py` | `1739` | `agent._memory_manager.add_provider(_mp)` |
| `agent\agent_init.py` | `1741-1784` | init kwargs assembled (`session_id`, `platform`, `hermes_home`, `agent_context`, `user_id`, `chat_id`, `agent_identity`, …) |
| `agent\agent_init.py` | `1785` | `agent._memory_manager.initialize_all(**_init_kwargs)` |
| `agent\agent_init.py` | `1786` | `logger.info("Memory provider '%s' activated", _mem_provider_name)` |
| `agent\agent_init.py` | `1794-1795` | `inject_memory_provider_tools(agent)` merges provider tools into the model's tool surface |

Writers of that key (so the backend is selectable through normal UX, not hand-edited YAML):
`hermes_cli\memory_setup.py:277`, `hermes_cli\memory_setup.py:404`, `hermes_cli\plugins_cmd.py:1359`,
`hermes_cli\web_server.py:12942`. Dashboard schema/options:
`hermes_cli\web_server.py:862` and `hermes_cli\web_server.py:1309`. Cleared (revert to built-in):
`hermes_cli\memory_setup.py:312`, `hermes_cli\main.py:11043`.

---

## 2b. Is "external backend" just a different SQLite path?

**No.** Three independent disproofs.

**1. The built-in store is not SQLite — it is two markdown files.**

| File | Line(s) | What |
| --- | --- | --- |
| `tools\memory_tool.py` | `6-8` | Module docstring: `MEMORY.md` (agent notes) and `USER.md` (user profile) |
| `tools\memory_tool.py` | `148` | `class MemoryStore` |
| `tools\memory_tool.py` | `203-234` | `load_from_disk()` |
| `tools\memory_tool.py` | `223-224` | `self._read_file(mem_dir / "MEMORY.md")`, `self._read_file(mem_dir / "USER.md")` |
| `tools\memory_tool.py` | `319-320` | Target → path selection returns `mem_dir / "USER.md"` or `mem_dir / "MEMORY.md"` |
| `tools\memory_tool.py` | `363` | `save_to_disk(target)` |
| `agent\agent_init.py` | `1694` | Comment: `Persistent memory (MEMORY.md + USER.md) -- loaded from disk` |
| `agent\agent_init.py` | `1714-1720` | Built-in `MemoryStore` construction (independent of the external provider block at `1726+`) |

There is no SQLite memory path to "point elsewhere". (Hermes does use SQLite for the *session
transcript* DB, which is a separate concern from the memory subsystem and is not part of this seam.)

**2. The provider contract passes no storage location.**
`MemoryManager.initialize_all` (`agent\memory_manager.py:1224-1241`) injects `hermes_home` purely as a
convenience for providers that *choose* local storage; nothing requires its use. Every other hook
(`prefetch`, `sync_turn`, `on_memory_write`, …) passes text and session identifiers only. A provider is
free to be a network service.

**3. The bundled providers already prove backend heterogeneity.**
`plugins\memory\` contains `honcho`, `hindsight`, `mem0`, `supermemory`, `retaindb`, `byterover`,
`openviking`, `holographic` — cloud HTTP APIs, a local daemon, and an in-process vector store. Example:
`plugins\memory\retaindb\plugin.yaml:3-7` declares a cloud API with `requests` and `RETAINDB_API_KEY`;
its provider class is `plugins\memory\retaindb\__init__.py:478` and it registers at
`plugins\memory\retaindb\__init__.py:802-804`. No shared storage assumption exists anywhere.

---

## 3. Every place memory is read and written (your CockroachDB fan-out surface)

These are the concrete call sites a registered provider receives. Non-test, production paths only.

### Reads (recall into the model)

| File | Line | Call |
| --- | --- | --- |
| `agent\turn_context.py` | `1252` | `_memory_manager.on_turn_start(...)` (fires before prefetch) |
| `agent\turn_context.py` | `1265` | `_memory_manager.prefetch_all(_query)` — gated by `is_trivial_prompt` at `1264` |
| `agent\system_prompt.py` | `537` | `_memory_manager.build_system_prompt()` |
| `agent\tool_executor.py` | `1977` | `_memory_manager.has_tool(function_name)` |
| `agent\tool_executor.py` | `1991` | `_memory_manager.handle_tool_call(...)` |
| `agent\agent_runtime_helpers.py` | `2966`, `2968` | `has_tool` / `handle_tool_call` (second dispatch path) |

Prefetched text is wrapped by `build_memory_context_block` (`agent\memory_manager.py:347-361`) and
injected into the API copy of the user message (`agent\turn_context.py:1269-1294`).

### Writes (persist out of the agent)

| File | Line | Call |
| --- | --- | --- |
| `run_agent.py` | `4222` | `_memory_manager.sync_all(user_text, response_text, session_id=..., messages=...)` — per-turn write |
| `run_agent.py` | `4232` | `_memory_manager.queue_prefetch_all(...)` — warms next turn |
| `agent\tool_executor.py` | `1797` | `_memory_manager.notify_memory_tool_write(...)` — mirrors built-in `MEMORY.md`/`USER.md` writes |
| `agent\agent_runtime_helpers.py` | `2957` | `notify_memory_tool_write(...)` (second dispatch path) |
| `run_agent.py` | `4131`, `4155` | `_memory_manager.on_session_end(messages)` |
| `run_agent.py` | `4135` | `_memory_manager.shutdown_all()` |
| `agent\conversation_compression.py` | `2832` | `_memory_manager.on_pre_compress(messages)` |
| `agent\conversation_compression.py` | `1280`, `3568` | `_memory_manager.on_session_switch(...)` |
| `tools\delegate_tool.py` | `2960` | `parent_agent._memory_manager.on_delegation(...)` |

### Manager-side implementations (`agent\memory_manager.py`)

`add_provider:404` · `build_system_prompt:486` · `prefetch_all:525` · `_prefetch_provider:547` (8s
external timeout, `_EXTERNAL_PREFETCH_TIMEOUT_S:47`) · `queue_prefetch_all:597` · `sync_all:638` ·
`_submit_background:698` · `flush_pending:759` · `get_all_tool_schemas:784` · `handle_tool_call:829` ·
`on_turn_start:851` · `on_session_end:865` · `commit_session_boundary_async:877` ·
`on_session_switch:926` · `on_pre_compress:974` · `on_memory_write:1019` ·
`notify_memory_tool_write:1073` · `on_delegation:1130` · `shutdown_all:1144` (5s bounded drain,
`_SYNC_DRAIN_TIMEOUT_S:46`) · `initialize_all:1224`.

**Operational properties worth knowing before building on this:**
- Writes are async on a single serialized worker (`sync_all:638-694`) — turn N lands before N+1, and a
  slow backend never stalls the turn.
- Every hook is individually try/except'd — a broken backend degrades, it does not crash the agent.
- External prefetch is hard-capped at 8s and skipped if a prior prefetch is still running
  (`_prefetch_provider:547-595`).
- Shutdown drains for at most 5s, then explicitly reports abandoned writes (`_drain_sync_executor:1169`).
  **A CockroachDB backend must treat `sync_turn` as fire-and-forget and be crash-safe.**

---

## 4. Smallest no-op backend that registers and gets called

No repo changes. One file, out of tree:

```
$HERMES_HOME/plugins/noopmem/__init__.py
```

```python
from agent.memory_provider import MemoryProvider


class NoopMemoryProvider(MemoryProvider):
    @property
    def name(self):
        return "noopmem"

    def is_available(self):
        return True

    def initialize(self, session_id, **kwargs):
        pass

    def get_tool_schemas(self):
        return []


def register(ctx):
    ctx.register_memory_provider(NoopMemoryProvider())
```

Activate with `memory.provider: noopmem` in `config.yaml` (or `hermes memory setup`). Four abstract
members, one `register`. `plugin.yaml` is optional. Override `prefetch`/`sync_turn`/`on_memory_write` to
start reading and writing CockroachDB.

---

## 5. Log-line evidence (real execution, this machine)

The real Hermes modules were driven directly (`plugins.memory.load_memory_provider` →
`agent.memory_manager.MemoryManager`) with a throwaway provider installed into a temporary
`HERMES_HOME` outside the repo. **No `.py` file was written into the workspace**; the probe scripts were
piped to `python -` and the temp home was deleted afterwards.

### 5.1 Discovery, registration, init, system prompt, recall

```
DISCOVERED: [('noopmem', '', True)]
LOADED: _hermes_user_memory.noopmem NoopMemoryProvider
INFO agent.memory_manager: Memory provider 'noopmem' registered (0 tools)
NOOPMEM initialize session=seam-probe-0001 hermes_home=C:\Users\shish\AppData\Local\Temp\hermes_seam_probe_home
SYSPROMPT: NOOPMEM-SYSTEM-BLOCK
NOOPMEM prefetch query='what did we decide about cockroachdb?'
PREFETCH: <memory-context>
[System note: The following is recalled memory context, NOT new user input. Treat as authoritative reference data — this is the agent's persistent memory and should inform all responses.]

NOOPMEM-RECALL-TEXT
</memory-context>
```

The `INFO agent.memory_manager: Memory provider 'noopmem' registered (0 tools)` line is emitted by
`agent\memory_manager.py:466-470` — real registry code, a provider discovered from
`$HERMES_HOME/plugins/`, loaded through the `register(ctx)` entry point into the
`_hermes_user_memory` namespace.

### 5.2 Tool exposure, routing, and the write hooks

```
INFO agent.memory_manager: Memory provider 'noopmem' registered (1 tools)
NOOPMEM initialize session=seam-probe-0002 hermes_home=C:\Users\shish\AppData\Local\Temp\hermes_seam_probe_home2
TOOL SCHEMAS: [{'name': 'noopmem_recall', 'description': 'no-op recall', 'parameters': {'type': 'object', 'properties': {}}}]
HAS TOOL: True
NOOPMEM handle_tool_call name=noopmem_recall args={'q': 'x'}
ROUTED: {"success": true, "result": "noop"}
NOOPMEM on_turn_start turn=1
NOOPMEM on_memory_write action=add target=memory content='pinned fact' meta_keys=['session_id', 'write_origin']
NOOPMEM on_pre_compress n=1
PRECOMPRESS: NOOPMEM-PRECOMPRESS
NOOPMEM on_session_switch new=seam-probe-0003 reset=True
NOOPMEM on_session_end n=1
SYNC_ALL FAILED (py3.14.6): AttributeError: 'DaemonThreadPoolExecutor' object has no attribute '_initializer'
NOOPMEM shutdown
```

Note the `on_memory_write` line: that is the **built-in memory write bridge** — Hermes mirroring a
`MEMORY.md` write to the external backend through `notify_memory_tool_write`
(`agent\memory_manager.py:1073-1128`), with provenance metadata attached.

### 5.3 Async per-turn write path

```
INFO agent.memory_manager: Memory provider 'noopmem' registered (0 tools)
NOOPMEM sync_turn user='what is the cockroachdb dsn?' assistant='it is postgresql://...' session=seam-probe-0004 nmsgs=1
NOOPMEM queue_prefetch query='next turn query'
FLUSHED: True
NOOPMEM shutdown
```

### 5.4 Upstream's own seam tests

```
python -m pytest tests/agent/test_memory_provider.py tests/agent/test_memory_write_bridge.py -q
...
FAILED tests/agent/test_memory_provider.py::TestMemoryManager::test_queue_prefetch_all
FAILED tests/agent/test_memory_provider.py::TestMemoryManager::test_sync_failure_doesnt_block_others
2 failed, 62 passed in 2.47s
```

Both failures are the same interpreter bug described below — not seam defects.

---

## 6. Known environment blocker (not a seam defect) — fix before Day 1

`sync_all` initially failed on this machine. **Cause: unsupported Python version, not the seam.**

| File | Line(s) | Detail |
| --- | --- | --- |
| `tools\daemon_pool.py` | `40-64` | `DaemonThreadPoolExecutor._adjust_thread_count` |
| `tools\daemon_pool.py` | `41` | Comment: *"Mirrors CPython's implementation (3.8–3.13)"* |
| `tools\daemon_pool.py` | `58` | `self._initializer` — removed/renamed in CPython 3.14 |
| `pyproject.toml` | `15` | `requires-python = ">=3.11,<3.14"` |

This machine has **only Python 3.14.6**, outside Hermes's supported range, and `uv` is not installed.
Section 5.3 was produced by rebinding `tools.daemon_pool.DaemonThreadPoolExecutor` to the stdlib
`ThreadPoolExecutor` for the duration of the probe — a one-line interpreter shim that leaves the
`sync_all` → `_submit_background` → executor → `sync_turn` path fully intact. On a supported
interpreter no shim is needed.

**Action item: install Python 3.11–3.13 (3.12 recommended) for the hackathon environment.**

### What was *not* run

A full `hermes` CLI conversation turn was not executed: it needs a model provider credential and a
complete dependency install, neither of which was in scope for a read-only validation. The seam itself
was executed for real — discovery, load, registration, init, tool exposure, tool routing, and all
recall/write hooks — which is precisely the surface a CockroachDB backend plugs into. The agent-loop
call sites that drive those hooks are enumerated with line numbers in Section 3.

---

## 7. Appendix — contingency only (not required; verdict is GO)

If the plugin path were ever abandoned, the minimum wrap set would be, in priority order:
`agent\memory_manager.py:638` (`sync_all`, per-turn write), `agent\memory_manager.py:525`
(`prefetch_all`, recall), `agent\memory_manager.py:1073` (`notify_memory_tool_write`, built-in mirror),
and `tools\memory_tool.py:363` (`MemoryStore.save_to_disk`) with `tools\memory_tool.py:203`
(`load_from_disk`). This is recorded for completeness only — the supported seam makes it unnecessary.
