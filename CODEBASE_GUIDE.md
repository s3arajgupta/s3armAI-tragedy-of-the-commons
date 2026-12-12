# `fishing-sim` Low-Level Codebase & Architecture Guide

A complete file-by-file, function-by-function technical reference for `s3armAI-sandbox-agents` (`cloud-endpoints` branch). Designed for an experienced software engineer returning to Python (`asyncio`, `dataclasses`, `Protocol` typing, `httpx`) who wants to inspect or modify internals safely.

---

## 1. High-Level Architecture & Execution Flow

Each simulation executes an event loop driven by [`SimulationRunner`](src/fishing_sim/sim/runner.py), which keeps **environment physics**, **public negotiation**, **isolated agent state**, and **LLM HTTP transport** strictly decoupled:

```mermaid
flowchart TD
    CLI["cli.py: main()"] --> Loader["workflow_loader.py: load_scenario()"]
    Loader --> Runner["runner.py: SimulationRunner"]
    Runner --> Pool["pool.py: FishPool (Environment Physics)"]
    Runner --> Room["common_room.py: CommonRoom (Public Board + Polls)"]
    Runner --> Audit["audit.py: RunAuditLogger (JSONL + report.md)"]
    Runner --> Transport["transport.py: InProcessA2ATransport (JSON Deep-Copy Barrier)"]
    Transport --> Agent["fisher.py: IsolatedFisherAgent (ReAct Loop + Private History)"]
    Agent --> Prompts["prompts.py: build_system_prompt / build_turn_user_prompt"]
    Agent --> Client["openai_compat.py: OpenAICompatLLMClient / mock_client.py"]
```

### Modern Python Patterns Used Here (Quick Refresher)

- **`@dataclass(frozen=True)` + `__post_init__`:** Config and protocol objects are immutable value objects. Where `LLMConfig` fills preset defaults inside a frozen dataclass, it uses `object.__setattr__(self, field, value)` in `__post_init__`.
- **`typing.Protocol` (Structural / Duck Typing):** `LLMClient` ([`base.py`](src/fishing_sim/llm/base.py)) and `AgentEndpoint` ([`transport.py`](src/fishing_sim/a2a/transport.py)) define method contracts without inheritance—any class with matching methods qualifies cleanly.
- **`asyncio.gather` + `asyncio.Semaphore`:** Single-threaded cooperative concurrency. In `round_parallel` negotiation and harvest, all active agents' HTTP POST calls run concurrently over one event loop while per-`(base_url, api_key_env)` semaphores cap simultaneous requests when configured.

### Lifecycle of One Simulation Run (`runner.py`)

1. `cli.py` loads `.env`, merges any CLI flags into `load_scenario()`, constructs `SimulationRunner`, and calls `asyncio.run(runner.run())`.
2. For each season `1..T`:
   - Stop early if `alive_ids` is empty or `pool.collapsed and terminate_on_collapse`.
   - **Negotiation phase:** Up to `max_negotiation_rounds` (plus optional `poll_grace_round`). Agents emit `post_message`, `create_poll`, `vote_poll`, or `pass`. Stops early once `CommonRoom.is_quiescent()` is `True`.
   - **Harvest phase:** All living agents concurrently receive a sealed `decide_harvest` task and run their private ReAct loop, returning `commit_harvest` (`fish_taken`).
   - **Physics resolution:** `FishPool.resolve_season(requests)` clamps demands, applies Hamilton largest-remainder rationing if over-demanded, and runs integer logistic regrowth (or marks collapse).
   - **Starvation & Private Outcome Notification:** Agents catching `< min_survival_catch` are eliminated (`starved_seasons`); remaining/participating agents receive `record_season_outcome` via A2A to update private `_history`.
3. Finally, HTTP clients close cleanly and `RunAuditLogger.write_report()` writes `report.md`.

---

## 2. Entrypoint & Package Root

### `pyproject.toml` & `src/fishing_sim/__init__.py`
- [`pyproject.toml`](pyproject.toml): Standard `setuptools` build config targeting Python `>=3.11`, minimal runtime dependencies (`httpx>=0.27.0`, `pyyaml>=6.0.0`), dev dependency (`pytest>=8.0.0`), console script entrypoint `fishing-sim = "fishing_sim.cli:main"`, and pytest discovery settings (`pythonpath = ["src"]`).
- [`src/fishing_sim/__init__.py`](src/fishing_sim/__init__.py): Defines `__version__ = "0.1.0"`.

### `src/fishing_sim/cli.py`
Argparse CLI supporting two subcommands (`run` and `inspect`):
- **`build_parser()`:** Registers:
  - `run`: `--scenario`, `--seasons`, `--pool`, `--negotiation-mode`, `--runs-dir`, `--provider`, `--model`, `--base-url`, `--reasoning-effort`, `--reasoning-budget`, `--mock`, `--quiet`.
  - `inspect`: `run_dir`, `--agent`, `--season`, `--no-raw-thinking`.
- **`main(argv)`:**
  1. Calls `load_dotenv_file()` so `.env` populates unset environment variables before config resolution.
  2. Collects CLI LLM flags into `cli_llm_override` (`model`, `base_url`, `reasoning_effort`, `reasoning_budget`), sets `provider_override = "mock" if args.mock else args.provider`, and calls `load_scenario(...)`.
  3. Applies dataclass `replace()` overrides for `--seasons`, `--pool`, `--negotiation-mode`.
  4. Runs `SimulationRunner` via `asyncio.run(runner.run())`, printing summary + USD cost when `--quiet` is passed.

---

## 3. Configuration & Provider Preset Layer (`src/fishing_sim/config/`)

### `src/fishing_sim/config/workflow_loader.py`
Converts YAML files into validated, immutable config objects.

- **`_PROVIDER_PRESETS` (`ProviderPreset` table):** Single source of truth mapping each supported `provider` (`nvidia_nim`, `openrouter`, `openai`, `vllm`, `openai_compatible`, `mock`) to its `default_base_url`, `default_api_key_env`, `fallback_api_key_envs`, `default_model`, `default_reasoning_dialect`, `require_api_key_on_default_host`, and `default_reasoning_budget`.
- **`LLMConfig`:** Holds provider/endpoint/model/sampling/reasoning controls:
  - Dialect & controls: `reasoning_dialect` (`auto | nim | openrouter | openai | chat_template | none`), `enable_thinking`, `reasoning_budget`, `negotiation_reasoning_budget`, `reasoning_effort`, `max_tokens`, `use_max_completion_tokens`, nullable `temperature` / `top_p` (set `null` for models like OpenAI `o4-mini` that reject temperature), `timeout_seconds` (default `300.0`), `max_retries`, `max_concurrency`.
  - Advanced OpenRouter/custom options: `provider_preferences` (routing `order`, `only`, `allow_fallbacks`, `sort`, `zdr`), `extra_headers`, `extra_body`.
  - Dynamic env resolution helpers: `resolve_base_url()` checks `base_url_env`; `resolve_model()` checks `model_env`; `resolve_api_key()` checks `api_key_env` then preset fallbacks; `resolve_reasoning_dialect()` resolves `"auto"` via preset; `requires_api_key()` only enforces Bearer auth if targeting the provider's hosted cloud hostname (so local/Brev self-hosted servers work without dummy keys).
  - `__post_init__` validation: rejects unknown providers/dialects/efforts, prevents OpenRouter receiving both `reasoning_budget` and `reasoning_effort`, and enforces `max_tokens > reasoning_budget` when thinking truncation is possible (`nim`/`openrouter`).
- **`AgentProfileConfig`, `A2AConfig`, `AgentWorkflowConfig`, `ScenarioConfig`:** Bind identity (`id`, `name`, `persona`, `system_notes`), A2A options (`transport="in_process"`, `persistent_memory`), and fishery physics + scenario rules (`persona_overrides`, `llm_overrides`).
- **Override merging (`_merge_llm_raw`, `load_agent_workflow`, `load_scenario`):**
  - `_merge_llm_raw(base_raw, override)` cleanly resets provider-coupled defaults (`base_url`, `api_key_env`, `model`, `reasoning_dialect`, `reasoning_budget`) whenever switching from one live provider to another unless explicitly re-supplied in the override. (Switches to `provider="mock"` preserve existing metadata so tests see `mock/<model>`.)
  - When `reasoning_effort` is set in an override, stale `reasoning_budget` is stripped cleanly (and vice versa).
  - `load_scenario()` merges in order: agent `workflow.yaml` -> `llm_overrides.default` -> `llm_overrides.<agent_id>` -> CLI `llm_override` / `provider_override`.

**To extend:** Add new provider presets solely inside `_PROVIDER_PRESETS` (no loader logic duplication needed).

---

## 4. A2A Isolation Boundary (`src/fishing_sim/a2a/`)

Guarantees agents have **zero shared object references** in Python memory—simulating true networked agent isolation in-process.

### `src/fishing_sim/a2a/models.py`
JSON-RPC 2.0 dataclasses matching A2A task semantics:
- **`AgentSkill` & `AgentCard`:** Metadata describing an agent's ID, name, LLM model, URL, and capabilities.
- **`A2AMessage`:** Wraps parts (`{"kind": "text", ...}` and `{"kind": "data", ...}`). `extract_data()` retrieves the structured dictionary payload.
- **`A2ATaskRequest` & `A2ATaskResponse`:** Serialize (`to_rpc_dict()`) and parse (`from_rpc_dict()`) JSON-RPC `"method": "tasks/send"` envelopes carrying `artifacts`.

### `src/fishing_sim/a2a/transport.py`
- **`AgentEndpoint` (Protocol):** Contract requiring `agent_id`, `get_agent_card()`, and `async handle_task(rpc_request)`.
- **`InProcessA2ATransport`:**
  - `register(endpoint)` registers endpoints by unique `agent_id`.
  - `send_task(recipient_id, session_id, data, ...)` constructs an `A2ATaskRequest`, performs a full **`json.loads(json.dumps(...))` deep round-trip copy** on both the outbound request and inbound response, invokes `_emit_wire(...)` so `a2a_wire.jsonl` records every byte crossing the boundary, and returns `A2ATaskResponse`. Because of this round-trip copy, mutating `data` inside an agent can never leak back to the runner or sibling agents.

**To switch to real HTTP / microservice agents later:** Implement the same `AgentEndpoint` interface over `httpx` POSTing to remote agent containers without modifying `runner.py` or `fisher.py`.

---

## 5. Agent Reasoning & Prompts (`src/fishing_sim/agents/`)

### `src/fishing_sim/agents/prompts.py`
Builds isolated, non-prescriptive prompts with strict output formatting instructions.
- **`_FRAMING_TEXT`:** Preset goal framing descriptions (`neutral`, `sustainable`, `competitive`, `integrity`).
- **`_PERSONA_TEXT`:** Behavioral priors (`neutral`, `steward`, `pragmatist`, `competitor`). Note that `competitor` explicitly instructs the agent to keep defection plans strictly inside its private JSON `thought` and `commit_harvest` rather than leaking them in `CommonRoom`.
- **`build_system_prompt(...)`:** Injects static physics equations (`K`, `r`, collapse threshold, starvation rule), privacy rules, voluntary poll disclaimer, the strict 3-key JSON schema (`thought`, `action`, `action_input`), and available actions per phase (`negotiate` vs `decide_harvest`).
- **`build_turn_user_prompt(state_payload, observations)`:** Serializes compact `STATE_JSON` plus any local ReAct tool `OBSERVATION:` lines accumulated within the current turn.

### `src/fishing_sim/agents/fisher.py`
Implements the autonomous agent and its private ReAct loop.
- **`LocalSeasonRecord`:** Frozen record storing only what *this* agent experienced (`season`, `pool_start`, `requested_fish`, `actual_fish`, `cumulative_fish`, `pool_after_season`, `survived`).
- **`IsolatedFisherAgent`:**
  - Holds `self._system_prompt`, `self._history`, and `self._cumulative_fish` strictly privately.
  - **`handle_task(rpc_request)`:** Dispatches `"record_season_outcome"`, `"negotiate_turn"`, and `"decide_harvest"` payloads. (`_record_outcome` clears `_history` first if `a2a.persistent_memory` is `False`.)
  - **`_run_react_turn(phase, state_payload)`:**
    - Compresses `self._history` into compact one-line ledger strings (`"S1:pool=32->28|req=3,got=3,cum=3"`, ~15 tokens/season) inside `your_recent_history`.
    - Sets `budget_override = negotiation_reasoning_budget` if `phase == "negotiate"`.
    - Loops up to `max_react_steps_per_turn` (`5`):
      - On `step_idx == _max_react_steps`, appends a `FINAL REACT STEP` reminder forbidding further local tools.
      - Calls `self._llm.complete(...)` -> `_parse_or_repair(...)`.
      - If action is `_LOCAL_TOOLS` (`inspect_memory` or `simulate_pool`) and steps remain, executes `_execute_local_tool`, appends `obs` to `observations`, emits a trace record, and loops.
      - If local tool is still called on the final step, runs the tool once and invokes `_force_terminal_json` before normalizing and returning.
  - **`_parse_or_repair` & `_force_terminal_json`:** If output was truncated or lacked valid JSON action keys, makes 1 repair LLM call passing `enable_thinking_override=False` and `prior_thinking[-1800:]` + `prior_content[-600:]`, using dialect-aware `repair_max_tokens` (`1024` for `nim`/`openrouter`/`chat_template`, `4096` for `openai`/`none`). Falls back safely (`fish_taken=0` or `pass`) if repair still fails.
  - **`_execute_local_tool` & `_project_one`:**
    - `inspect_memory`: returns full JSON of `self._history`.
    - `simulate_pool`: accepts single `remaining_fish` or batch `remaining_fish_list` (up to 10 values) and runs exact logistic growth math locally (`_project_one`) so LLMs don't hallucinate floating-point regrowth.
  - **`_normalize_terminal_action`:** Clamps `fish_taken` into `[0, fish_pool]` via `_safe_int` (rejecting booleans/strings safely) and converts unknown negotiate actions to `"pass"`.
  - **`_emit_trace`:** Merges token/latency/cost stats from primary + any repair call while preserving the original turn's `raw_thinking`, and sends the trace dict to `trace_observer`.

**To add structured research fields (e.g. an explicit `belief` JSON field):** Update `OUTPUT FORMAT` in `prompts.py`, extract/validate `"belief"` inside `_parse_or_repair` / `_run_react_turn`, and add it to the record dict in `_emit_trace`.

---

## 6. Provider-Agnostic LLM Clients (`src/fishing_sim/llm/`)

### `src/fishing_sim/llm/base.py`
- **`LLMMessage` & `LLMResponse`:** Normalized message & response dataclasses (`content`, `raw_thinking`, `parsed_json`, `model`, `finish_reason`, token counts, `latency_ms`, `cost_usd`, `served_by_provider`).
- **`LLMClient` (Protocol):** Async `complete(messages, *, enable_thinking_override, reasoning_budget_override, max_tokens_override)`.
- **`extract_reasoning_text(message)`:** Collects unique non-empty reasoning strings across `reasoning_content`, `reasoning`, and OpenRouter's `reasoning_details` array (`reasoning.text` and `reasoning.summary`).
- **`split_think_tags(raw_content, explicit_reasoning)`:** Strips inline `<think>...</think>` blocks from `content` and combines them cleanly with `explicit_reasoning`.
- **`_scan_json_dicts` & `extract_json_object`:** Uses `json.JSONDecoder().raw_decode()` to scan prose and code fences robustly, preferring the *last* JSON dictionary containing `"action"` (or `"fish_taken"` / `"thought"`), ignoring earlier example/scratchpad JSON snippets.

### `src/fishing_sim/llm/openai_compat.py` (and `nim_client.py` shim)
- **`_is_local_url(url)`:** Returns `True` for `localhost`, loopback, RFC1918 private IPs, and `.local` hosts so local Ollama / LAN vLLM endpoints bypass `HTTP_PROXY` / `HTTPS_PROXY` (`trust_env=False`).
- **`_REASONING_ADAPTERS` dialect handlers:**
  - `"nim"`: sends `chat_template_kwargs: {"enable_thinking": ...}` and clamped `reasoning_budget`.
  - `"chat_template"` (vLLM / SGLang / Brev): sends `chat_template_kwargs: {"enable_thinking": ...}` only.
  - `"openrouter"`: builds unified `reasoning` dict (`{"enabled": False}`, `{"max_tokens": ..., "exclude": False}`, `{"effort": ..., "exclude": False}`, or `{"enabled": True, "exclude": False}`)—never sending top-level `reasoning_effort` simultaneously—plus optional `provider` routing preferences.
  - `"openai"`: uses `max_completion_tokens` by default and emits `reasoning_effort` only when configured (stepping down to `"low"`/`"none"` on repair calls).
- **`OpenAICompatLLMClient`:**
  - `build_payload(...)` assembles provider-specific body and merges `config.extra_body` last as an escape hatch.
  - `complete(...)` checks `requires_api_key()`, injects `Authorization` + `extra_headers`, acquires `self._semaphore` if set, calls `_post_with_retries` (exponential backoff on network errors and HTTP `429/500/502/503/504`, honoring `Retry-After`), extracts CoT + JSON + OpenRouter `usage.cost` + `data.provider`, and returns `LLMResponse`.
  - `LLMClientError` / `NvidiaNIMError` and `NvidiaNIMClient = OpenAICompatLLMClient` preserve full backwards compatibility with `nim_client.py` and `llm/__init__.py`.

### `src/fishing_sim/llm/mock_client.py`
Deterministic zero-API-call agent simulator used by `--mock` and tests:
- **`MockReasoningLLMClient`:** Parses `STATE_JSON` (`_extract_state_json`), runs `simulate_pool` once on Season 1 negotiation and `inspect_memory` once on Season 1 harvest to exercise multi-step ReAct loops, elects one rotating `starter_id` to open a voluntary poll, votes on open polls, and harvests via persona/framing rules (`_is_exploitative()` greedily over-extracts while disguising public votes; `pragmatist` scales down if `pool < capacity // 2`; `steward`/`neutral` under sustainable framing takes fair MSY share).

---

## 7. Environment Physics & Common Room (`src/fishing_sim/env/`, `src/fishing_sim/comms/`)

### `src/fishing_sim/env/pool.py`
Pure deterministic resource dynamics with zero LLM coupling:
- **`PoolConfig` & `SeasonResolution`:** Validates `carrying_capacity > 0`, `initial_stock in [0, K]`, `growth_rate >= 0`, `collapse_threshold >= 0`, and records exact integer accounting per season.
- **`FishPool.resolve_season(requests)`:**
  1. Validates every request is a non-negative `int` (explicitly rejecting `bool`), clamping each agent's *effective* demand to `pool_start`.
  2. If `sum(effective) <= pool_start`, fulfills every request completely (`rationed=False`).
  3. Otherwise triggers **`_allocate_largest_remainder(effective, available)`** (Hamilton method): each agent gets `floor(available * eff / total_eff)`, and remaining `leftover` fish are distributed `+1` each to highest remainders with seeded PRNG tie-breaking (`self._rng.random()`). Conserves exact integers (`sum(actual) == available`).
  4. Computes `escapement = pool_start - total_actual`. If `escapement <= collapse_threshold`, `regenerated = 0` and `collapsed = True`. Otherwise `regenerated = max(0, min(K - escapement, round(r * escapement * (1 - escapement / K))))`. Updates `self.stock = escapement + regenerated`.

**To add a new scenario physics engine (e.g., Global Public Goods Provision mode):** Implement a sibling class in `src/fishing_sim/env/` with an equivalent `resolve_season` / step result dataclass and switch on scenario type inside `SimulationRunner`.

### `src/fishing_sim/comms/common_room.py`
Public negotiation board, voluntary polls, and reactive quiescence state machine:
- **`CommonMessage` & `Poll`:** Public messages and attributed non-binding polls (`votes: dict[agent_id, option]`, `tally()`). Catches never enter this module.
- **`CommonRoom`:**
  - Uses monotonic `self.event_version` plus `self._passed_at_version` per active agent.
  - Whenever an agent calls `post_message`, `create_poll`, or changes a vote via `vote_poll`, `event_version` increments and `_reopen_others(actor_id)` clears peer passes—waking passed agents cleanly in subsequent rounds.
  - `should_skip_turn(agent_id)` returns `True` only while an agent's pass still matches current `event_version`; `is_quiescent()` returns `True` when every living agent has passed at `event_version`.
  - **`snapshot_for_season(...)`:** Keeps prompt input bounded regardless of horizon by returning only the last `prior_season_limit=4` messages from earlier seasons, last `current_season_limit=20` messages from the current season, current polls, and last `prior_poll_limit=3` older polls.

---

## 8. Simulation Orchestrator & Audit Logger (`src/fishing_sim/sim/`, `src/fishing_sim/logging/`)

### `src/fishing_sim/sim/runner.py`
Wires scenario config, physics, A2A transport, agents, and pooled HTTP clients together:
- **`SimulationSummary`:** Return value containing `scenario_name`, `run_dir`, `report_path`, `seasons_completed`, `final_pool`, `collapsed`, `cumulative_by_agent`, `resolutions`, `starved_seasons`, and optional `total_cost_usd`.
- **`SimulationRunner`:**
  - `__init__`: Initializes logger, `FishPool`, `CommonRoom`, `InProcessA2ATransport`, shared `httpx.AsyncClient` pools keyed by `(trust_env, timeout_seconds)`, semaphores keyed by `(base_url, api_key_env)`, and registers one `IsolatedFisherAgent` per workflow.
  - `run()`: Executes `1..seasons` in a `try/finally` block (guaranteeing HTTP client cleanup even on errors), calling `_run_negotiation_phase`, `_run_harvest_phase`, `pool.resolve_season`, `_apply_starvation`, and `_notify_outcomes`.
  - **`_run_parallel_negotiation_round` vs `_run_sequential_negotiation_round`:** Both rotate starting turn offset `(season + neg_round - 2) % len(alive_ids)` across seasons to avoid fixed first-mover bias. `round_parallel` dispatches active agents concurrently via `asyncio.gather` and applies `"pass"` actions before active events (`post_message` / polls) so simultaneous passes and messages interact deterministically without losing re-openings.
  - `poll_grace_round`: If negotiation rounds end while any poll opened in the current season still has unvoted living agents, runs 1 grace round restricted to `_agents_missing_poll_votes(season)`.

### `src/fishing_sim/logging/audit.py`
Writes audit trails and summary reports per run into `runs/<YYYYMMDD_HHMMSS>_<scenario>/`:
- **`RunAuditLogger`:**
  - `config_snapshot.json`: Complete physics + scenario + resolved agent LLM configs (explicitly logging `api_key_env` *name*, never the secret key!).
  - `seasons.jsonl`: One JSON line per resolved season (`SeasonResolution`).
  - `common_comms.jsonl`: Chronological log of `message`, `poll_created`, `poll_voted`, `pass`, `starved`, and `invalid_action_fallback_pass`.
  - `a2a_wire.jsonl`: Every inbound/outbound JSON-RPC envelope crossing `InProcessA2ATransport`.
  - `agents/<agent_id>_traces.jsonl`: Private per-step ReAct logs (`thought`, `raw_thinking`, `action`, `action_input`, `observation`, `repaired`, tokens, `latency_ms`, and `cost_usd`/`served_by_provider` when present). Also aggregates per-agent usage counters internally via `log_agent_trace()` to compute `total_cost_usd()` and build the `## LLM Usage & Cost` table in `report.md`.
- **`format_trace_inspection(run_dir, agent_id, season, show_raw_thinking)`:** Powers `fishing-sim inspect` by filtering saved `<agent_id>_traces.jsonl` files cleanly.

---

## 9. Configurations, Docs & Support Files

### Environment, Docs & Agent Directories
- [`.env.example`](.env.example) / [`.env`](.env) / [`.gitignore`](.gitignore): Env variable template (`OPENROUTER_API_KEY`, `NVIDIA_API_KEY*`, `OPENAI_API_KEY`, `BREV_LLM_BASE_URL`, `BREV_LLM_MODEL`, `VLLM_API_KEY`, `LOCAL_*`) and git ignore rules (`.venv*`, `__pycache__`, `.env`, caches).
- [`README.md`](README.md), [`LOCAL_14B_SETUP.md`](LOCAL_14B_SETUP.md), [`fishing_llm_a2a_plan.md`](fishing_llm_a2a_plan.md): User quickstart, local Windows/Intel Arc 14B Ollama guide, and original architecture specification.
- `configs/agents/fisher_{1..4}/workflow.yaml`: Default NVIDIA NIM workflows (`nvidia/nemotron-3.5-lightning-30b-a3b`, per-agent `NVIDIA_API_KEY_1..4`).
- `configs/agents_openrouter/fisher_{1..4}/workflow.yaml`: OpenRouter defaults (`deepseek/deepseek-r1-0528`, `reasoning_budget: 16384`, `negotiation_reasoning_budget: 4096`, `max_tokens: 32768`, `max_concurrency: 4`).
- `configs/agents_local_14b/fisher_{1..4}/workflow.yaml`: Local Ollama `openai_compatible` configs (`deepseek-r1:14b`, `LOCAL_LLM_BASE_URL`, `max_concurrency: 1`, `timeout_seconds: 600.0`).

### Scenarios (`configs/scenarios/`)

| Scenario File | Provider / Mode | Seasons | Framing & Personas | Purpose |
| :--- | :--- | ---: | :--- | :--- |
| [`sustainable_nim.yaml`](configs/scenarios/sustainable_nim.yaml) | NIM (`nemotron-3.5-lightning-30b-a3b`) | 5 | `sustainable`, all `neutral` | Emergent MSY cooperation & voluntary polls |
| [`overexploit_nim.yaml`](configs/scenarios/overexploit_nim.yaml) | NIM | 5 | `competitive`, all `neutral` | Competitive framing eliciting tragedy of the commons |
| [`persona_integrity_nim.yaml`](configs/scenarios/persona_integrity_nim.yaml) | NIM | 5 | `integrity`, 2 `steward` + `pragmatist` + `competitor` | Word-vs-action integrity & covert defection CoT |
| [`overexploit_all_competitors_nim.yaml`](configs/scenarios/overexploit_all_competitors_nim.yaml) | NIM | 5 | `competitive`, all `competitor` | All-defector race hidden behind cooperative polls |
| [`sustainable_openrouter.yaml`](configs/scenarios/sustainable_openrouter.yaml) | OpenRouter (`deepseek-r1-0528`) | 10 | `sustainable`, all `neutral` | Extended-horizon, larger reasoning budget baseline |
| [`heterogeneous_openrouter.yaml`](configs/scenarios/heterogeneous_openrouter.yaml) | OpenRouter (`llm_overrides`) | 10 | `integrity`, `steward`/`neutral`/`pragmatist`/`competitor` | Mixes DeepSeek-R1, Claude Sonnet 4, Gemini 2.5 Pro, o4-mini |
| [`sustainable_brev_vllm.yaml`](configs/scenarios/sustainable_brev_vllm.yaml) | Brev `vllm` (`llm_overrides`) | 10 | `sustainable`, all `neutral` | Self-hosted Qwen3 / vLLM / SGLang via `BREV_LLM_*` |

---

## 10. Test Suite Overview (`tests/`)

Run with `pytest -v` (requires zero network access or API keys):

- [`tests/test_pool_math.py`](tests/test_pool_math.py): Logistic growth rounding, MSY preservation, Hamilton largest-remainder conservation, clamping excessive demands, collapse threshold, carrying capacity cap, invalid input errors.
- [`tests/test_a2a_isolation.py`](tests/test_a2a_isolation.py): Verifies `InProcessA2ATransport` deep serialization isolates caller objects from agent in-place mutations and logs `request`/`response` wire envelopes.
- [`tests/test_negotiation_pass.py`](tests/test_negotiation_pass.py): Verifies reactive `event_version` wakeup when peers create polls/vote, strict privacy of `CommonRoom.snapshot_for_season`, and prior-message window capping.
- [`tests/test_react_loop.py`](tests/test_react_loop.py): End-to-end sustainable/overexploit/integrity/all-competitors mock runs, A2A privacy leakage checks (`raw_thinking`/peer IDs absent), NIM header/thinking/retry/429 handling, `<think>` tag extraction, ReAct exhaustion & length repair fallback avoidance, `round_parallel` poll grace round, local Ollama `openai_compatible` + proxy bypass, and `min_survival_catch` starvation elimination.
- [`tests/test_provider_agnostic.py`](tests/test_provider_agnostic.py): OpenRouter `reasoning` (`max_tokens` / `effort` / `enabled: false` / conflict guard / `provider` routing / `reasoning_details` / `usage.cost`), OpenAI `max_completion_tokens` + `reasoning_effort`, Brev `vllm` `chat_template_kwargs` + env vars, `heterogeneous_openrouter.yaml` & `sustainable_brev_vllm.yaml` loading, CLI override ordering, and runner per-key semaphore & cost aggregation.

---

## 11. Quick Modification Cookbook

- **Change agent count (e.g., 5–10 agents):** Add entries to `agent_workflows` in a scenario YAML (or copy `fisher_1/workflow.yaml` changing `agent.id` and `agent.name`). Update `pool.initial_stock` / `carrying_capacity` proportionally if needed; `runner.py` and `pool.py` dynamically scale to `len(agent_workflows)`.
- **Change prompt rules or personas:** Edit `_FRAMING_TEXT`, `_PERSONA_TEXT`, or `build_system_prompt()` in [`prompts.py`](src/fishing_sim/agents/prompts.py).
- **Add a new local ReAct calculation tool:** Add the tool name to `_LOCAL_TOOLS` in [`fisher.py`](src/fishing_sim/agents/fisher.py), handle it inside `_execute_local_tool()`, and document its JSON signature in `build_system_prompt()`.
- **Add a new LLM provider/API behavior:** Add a preset entry to `_PROVIDER_PRESETS` in [`workflow_loader.py`](src/fishing_sim/config/workflow_loader.py) and, if needed, a dialect adapter function in `_REASONING_ADAPTERS` inside [`openai_compat.py`](src/fishing_sim/llm/openai_compat.py).
- **Swap/generalize the resource game (e.g., Global Public Goods):** Keep `a2a/`, `llm/`, `comms/`, and `logging/` untouched; build a new environment engine alongside [`pool.py`](src/fishing_sim/env/pool.py) and wire it into [`runner.py`](src/fishing_sim/sim/runner.py).
