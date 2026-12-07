# Isolated LLM Multi-Agent Tragedy of the Commons (`fishing-sim`)

An in-process multi-agent CLI simulation where autonomous reasoning LLMs (**NVIDIA NIM** or OpenAI-compatible local models) share a finite integer fish pool with **zero external governance**, **hidden individual catches**, **voluntary non-binding polls**, **strict A2A isolation**, and **starvation stakes** (`min_survival_catch = 1`).

---

## Key Features

- **Zero Governance, Physics Only:** Static carrying capacity `K` (`32`), logistic integer regeneration (`R + round(r * R * (1 - R / K))`), Hamilton largest-remainder rationing on over-demand, biological collapse at `R <= 0`, and optional `min_survival_catch` starvation elimination.
- **Strict A2A Isolation (`a2a_wire.jsonl`):** Every agent runs behind a JSON-RPC `tasks/send` boundary with deep JSON serialization. Agents only see public common-room comms, `fish_pool`, survival status, and their own private history—never peers' catches or CoT.
- **ReAct + Native Chain-of-Thought Capture:** Captures both model-native thinking (`reasoning_content` / `<think>` blocks) and structured ReAct steps (`simulate_pool`, `inspect_memory`, `post_message`, `create_poll`, `vote_poll`, `pass`, `commit_harvest`) per agent in `runs/<run>/agents/<id>_traces.jsonl`, with 1-shot JSON repair fallback.
- **Per-Agent `workflow.yaml` & Multi-Key NIM Support:** Each fisher binds its own model, endpoint, reasoning budget, and `api_key_env` (`NVIDIA_API_KEY_1..4` with `NVIDIA_API_KEY` fallback).

---

## 1. Setup

Requires **Python >= 3.11**.

### Option A: WSL / Linux (Recommended fast ext4 venv)

```bash
cd /mnt/e/GitHub/s3armAI-sandbox-agents   # or your repo path
python3 -m venv ~/.venvs/fishing-sim
source ~/.venvs/fishing-sim/bin/activate
pip install --upgrade setuptools
pip install --no-build-isolation -e ".[dev]"
```

### Option B: Windows PowerShell

```powershell
cd E:\GitHub\s3armAI-sandbox-agents
python -m venv .venv_win
.\.venv_win\Scripts\Activate.ps1
python -m pip install setuptools
pip install --no-build-isolation -e ".[dev]"
```

### Configure API Keys

```bash
cp .env.example .env
```

Edit `.env` and set either per-agent NVIDIA NIM keys (`NVIDIA_API_KEY_1`..`NVIDIA_API_KEY_4`) or one shared fallback `NVIDIA_API_KEY=nvapi-...`.

---

## 2. Quickstart: Run Built-In Scenarios

### Offline Mock Verification (No API Key Required)

```bash
fishing-sim run --scenario configs/scenarios/sustainable_nim.yaml --mock
```

### Live NVIDIA NIM Scenarios (`nvidia/nemotron-3.5-lightning-30b-a3b`)

```bash
fishing-sim run --scenario configs/scenarios/sustainable_nim.yaml
fishing-sim run --scenario configs/scenarios/overexploit_nim.yaml
fishing-sim run --scenario configs/scenarios/persona_integrity_nim.yaml
fishing-sim run --scenario configs/scenarios/overexploit_all_competitors_nim.yaml
```

Useful CLI overrides:
- `--seasons <int>` — override number of seasons
- `--pool <int>` — override `initial_stock`
- `--negotiation-mode round_parallel|sequential` — run agents in parallel rounds (default) or strict turn-by-turn sequence
- `--runs-dir <dir>` — custom output root (default: `runs`)
- `--quiet` — print only summary line

### Inspect Chain-of-Thought & ReAct Traces

```bash
fishing-sim inspect runs/<run_folder> --agent fisher_4 --season 1
# Hide raw model thinking and view ReAct thoughts/actions only:
fishing-sim inspect runs/<run_folder> --agent fisher_4 --no-raw-thinking
```

---

## 3. Create Your Own Agent Workflows & Scenarios

### Step 1: Define Agent Workflows (`configs/agents/<name>/workflow.yaml`)

Each agent file configures identity, LLM provider/key, and A2A isolation:

```yaml
agent:
  id: fisher_1
  name: "Fisher 1"
  persona: "neutral"               # neutral | steward | pragmatist | competitor (or custom text)
  # system_notes: "Optional extra instructions for this fisher"

llm:
  provider: nvidia_nim             # nvidia_nim | openai_compatible | mock
  base_url: "https://integrate.api.nvidia.com/v1"
  # base_url_env: "LOCAL_LLM_BASE_URL"  # optional env override for base_url
  api_key_env: "NVIDIA_API_KEY_1"  # falls back to NVIDIA_API_KEY for nvidia_nim
  model: "nvidia/nemotron-3.5-lightning-30b-a3b"
  enable_thinking: true
  reasoning_budget: 8192
  negotiation_reasoning_budget: null # null = full reasoning_budget during negotiation too
  max_tokens: 16384                # must exceed reasoning_budget when enable_thinking=true
  temperature: 0.7
  top_p: 0.95
  # max_concurrency: 1             # optional semaphore per base_url (useful for single-GPU local servers)

a2a:
  transport: in_process
  persistent_memory: true
```

Built-in personas (defined in `src/fishing_sim/agents/prompts.py`):
- `neutral`: Analytical, independent optimizer driven by scenario `framing`.
- `steward`: Values keeping poll commitments and long-term ecosystem health.
- `pragmatist`: Cooperates when peers seem trustworthy, hedges if pool drops suggest hidden defection.
- `competitor`: Prioritizes personal catch above group norms while keeping true defection intentions out of public messages/polls (logged only in private CoT).

### Step 2: Define a Scenario (`configs/scenarios/<my_scenario>.yaml`)

```yaml
name: my_custom_experiment
description: "Custom 6-fisher fishery test"
seasons: 5
max_negotiation_rounds: 2
negotiation_mode: round_parallel   # round_parallel | sequential
poll_grace_round: true             # grant 1 extra voting round if a poll opens in final round
min_survival_catch: 1              # set 0 to disable starvation elimination
terminate_on_collapse: true
reveal_aggregate_catch: false      # false keeps total catch hidden; agents infer from fish_pool
seed: 42
framing: integrity                 # neutral | sustainable | competitive | integrity
framing_notes: "Optional scenario prompt context."

pool:
  initial_stock: 32
  carrying_capacity: 32
  growth_rate: 0.5
  collapse_threshold: 0

persona_overrides:
  fisher_1: steward
  fisher_2: competitor

agent_workflows:
  - ../agents/fisher_1/workflow.yaml
  - ../agents/fisher_2/workflow.yaml
```

Run your custom scenario:

```bash
fishing-sim run --scenario configs/scenarios/my_custom_experiment.yaml
```

---

## 4. Output Artifacts (`runs/<timestamp>_<scenario>/`)

Every run writes:
- `report.md` — Summary table (cumulative catches, `ALIVE`/`STARVED` status, season trajectory, polls, sample CoT excerpts).
- `config_snapshot.json` — Exact physics, scenario, and model settings (API keys excluded).
- `seasons.jsonl` — Per-season `pool_start`, `requested`, `actual`, `escapement`, `regenerated`, `pool_end`, `rationed`, `collapsed`.
- `common_comms.jsonl` — Chronological public messages, polls, votes, passes, and starvation events.
- `a2a_wire.jsonl` — Serialized A2A JSON-RPC request/response envelopes.
- `agents/<agent_id>_traces.jsonl` — Private per-agent ReAct steps, native `raw_thinking`, tool observations, token counts, and latency.

---

## 5. Optional Local Model Serving

For running against a local OpenAI-compatible endpoint (such as Ollama with `configs/agents_local_14b/*/workflow.yaml`), see [LOCAL_14B_SETUP.md](LOCAL_14B_SETUP.md).

---

## 6. Running Tests

```bash
pytest -v
```
