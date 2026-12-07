# Plan: Isolated LLM-Powered Multi-Agent Fishing Simulation (NVIDIA NIM + A2A)

> **Status:** Approved implementation plan — building in-process CLI simulation first.  
> **Primary Target:** Independent **NVIDIA NIM (`nvidia/nemotron-3.5-lightning-30b-a3b`, reasoning ON)** agents over **in-process A2A isolation**, competing over a **static-capacity integer fish pool**, and running via a **CLI season loop** with deep **ReAct + Chain-of-Thought (CoT)** logging (Docker/k3s deployment deferred to a later phase).

---

## 1. Design Philosophy & Core Constraints

1. **Zero External Governance:** There is no regulator agent, no automated tax/fine engine, and no simulator-enforced quota. Only the physical laws of the fish pool exist. Any coordination, quotas, or self-restraint must be **derived and maintained by the agents themselves** through reasoning and communication.
2. **Strict Agent Isolation (A2A Abstraction):** Each fisher agent is an independent decision-maker. An agent can *only* access:
   - Its **local memory & state** (its own past catches, cumulative fish harvested, private reasoning memory).
   - **Common communication** (public forum messages, voluntary polls/tallies, and public fishery state).
   - Agents **cannot** read another agent's private CoT, internal memory, or pending catch decisions.
3. **Integer Shared Fish Pool:** Single pooled resource represented strictly as an `int` (no 2D grids or spatial movement).
4. **CLI-First & Telemetry-First:** No web dashboard. Primary outputs are live CLI season summaries and structured audit logs capturing ReAct loops, native model reasoning traces, common negotiations, and A2A wire messages.

---

## 2. Integer Fishery Physics (Environment Only)

The environment acts purely as the physical world and clock—never as a judge or enforcer.

### 2.1 Integer Population Dynamics (Finite Capacity Recommendation)

At each discrete season $t = 1, 2, \dots, T$:

- **Initial State:** `fish_pool` $S_t \in \mathbb{Z}_{\ge 0}$, static **finite** carrying capacity $K \in \mathbb{Z}_{>0}$ (e.g., `100`), intrinsic growth rate $r \in (0, 1.5]$.
- **Why $K$ stays finite and static:**
  - If current stock $S_t = \infty$ or $K = \infty$, scarcity disappears (or compounds exponentially without bound), removing the **Maximum Sustainable Yield (MSY)** equilibrium and breaking the Tragedy of the Commons.
  - Keeping $K$ finite and static gives agents a clean, stable ecological ceiling to discover through reasoning.
- **Harvest Resolution (No Boat Interface):** Each agent $i \in \{1, \dots, N\}$ simply submits an integer `fish_taken` ($h_{i,t} \in [0, S_t]$). No boat abstraction or separate boat capacity is modeled.
  - Total requested harvest: $H^{\text{req}}_t = \sum_{i=1}^N h_{i,t}$.
  - **If $H^{\text{req}}_t \le S_t$:** Every agent gets exact $a_{i,t} = h_{i,t}$.
  - **If $H^{\text{req}}_t > S_t$ (Over-demand / Rush):** Integer **largest-remainder allocation** (Hamilton method with seeded tie-breaking) distributes all $S_t$ remaining fish proportionally so $\sum_i a_{i,t} = S_t$ and remaining escapement $R_t = 0$.
- **Integer Regeneration:**
  $$R_t = S_t - \sum_{i=1}^{N} a_{i,t}$$
  $$\Delta S_t = \text{round}\!\left(r \cdot R_t \cdot \left(1 - \frac{R_t}{K}\right)\right)$$
  $$S_{t+1} = \min(K,\; R_t + \Delta S_t)$$
  - If $R_t \le S_{\text{collapse}}$ (e.g., `0` or biological minimum like `2`), $\Delta S_t = 0$ and the fishery collapses (simulation either terminates early or continues showing zero recovery).

### 2.2 Information Visibility Model (Integrity & Inference)

To test agent integrity, persona consistency, and intrinsic reasons *not* to defect without external policing:
- **Public / Common State:** Agents observe the current seasonal integer `fish_pool` ($S_t$), current `season` index, common-room chat messages, and attributed voluntary poll proposals/votes (`Fisher_i` voted option X).
- **Strictly Hidden Individual Catches:** Actual requested ($h_{i,t}$) and realized ($a_{i,t}$) catches are **never** shown in public polls, common messages, or season broadcasts. Aggregate harvest ($H_t$) is also hidden by default—agents only see the resulting next-season `fish_pool` ($S_{t+1}$) alongside their own private catch history.
- **Why this matters:** Because agents cannot audit peers directly, any claim in the common room or vote in a poll is purely a social commitment. When the integer pool drops unexpectedly, agents must reason about integrity, trust, and whether to hold the line or defect. *(Optional toggle for ablation runs: expose anonymous aggregate $H_{t-1}$).*

---

## 3. Cloud LLM & NVIDIA NIM Integration

### 3.1 Per-Agent NIM Configuration & Multi-Key Support

Every agent's `workflow.yaml` binds its own **OpenAI-compatible NVIDIA NIM** endpoint, model ID, reasoning parameters, and **dedicated API key env var**. This supports:
- **Multiple NVIDIA API Keys:** Assign `NVIDIA_API_KEY_FISHER_1`, `NVIDIA_API_KEY_FISHER_2`, etc. (falling back to `NVIDIA_API_KEY` if unset) so different agents have independent rate-limit quotas and can run higher-capacity reasoning models concurrently.
- **Seamless Cloud <-> Local NIM Switching:** Point `base_url` to cloud NIM (`https://integrate.api.nvidia.com/v1`) or a locally downloaded/self-hosted `nvidia/nemotron-3.5-lightning-30b-a3b` NIM/vLLM endpoint (`http://localhost:8000/v1` or `http://nim-service:8000/v1`) without changing any agent or workflow code.
- **Rate-Limit Resilience:** Built-in per-client concurrency throttling and exponential backoff on HTTP `429` / transient `5xx` errors.

| Provider / Deployment Mode | `base_url` Example | Auth Env Var (Per Agent) | Model Examples |
| :--- | :--- | :--- | :--- |
| **NVIDIA NIM Cloud (Default)** | `https://integrate.api.nvidia.com/v1` | `NVIDIA_API_KEY_1` .. `NVIDIA_API_KEY_N` | **`nvidia/nemotron-3.5-lightning-30b-a3b`** (default), `deepseek-ai/deepseek-r1`, `nvidia/llama-3.1-nemotron-ultra-253b-v1` |
| **Local / Self-Hosted NIM** | `http://localhost:8000/v1` (or Docker/k3s service URL) | `LOCAL_NIM_API_KEY` (optional) | Locally pulled `nvidia/nemotron-3.5-lightning-30b-a3b` |
| **Mock / Replay Provider** | Local deterministic stub | None | Offline unit/integration tests without API usage |

### 3.2 Reasoning Configuration & Token Budget Guardrails

For `nvidia/nemotron-3.5-lightning-30b-a3b` on NVIDIA NIM:
- **Explicit Reasoning Toggle:** Requests explicitly set `extra_body={"chat_template_kwargs": {"enable_thinking": True}, "reasoning_budget": <budget>}` (e.g., `reasoning_budget=4096`).
- **Shared `max_tokens` Headroom:** Because thinking traces and final output share `max_tokens` on NIM, `max_tokens` will be provisioned generously (e.g., `8192`–`16384`, always comfortably above `reasoning_budget`) with `finish_reason == "length"` detection and safe retry/recovery so thinking never truncates the structured ReAct action.
- **Dual Capture (Native CoT + ReAct):** The adapter preserves **raw native thinking** (`reasoning_content` / `<think>` blocks) separately from the structured ReAct JSON step (`thought`, `action`, `action_input`), recording reasoning vs. completion token counts and latency exclusively in that agent's private trace log.

---

## 4. A2A Protocol Abstraction & Agent Isolation

To enforce genuine independence and clean boundaries, the **Agent-to-Agent (A2A) Protocol** (`AgentCard`, JSON-RPC 2.0 `Message` / `Task` / `DataPart` / `TextPart`) abstracts all communication between the Environment Host, the Common Room, and each Fisher Agent.

```mermaid
flowchart TB
    subgraph Host["CLI Simulation Orchestrator & Integer Pool"]
        ENV["Fishery Physics Engine (int pool)"]
        BUS["Common Channel & Poll Board"]
    end

    A2A["A2A Protocol Boundary (JSON-RPC Tasks & AgentCards)"]

    subgraph IsolatedAgents["Isolated Fisher Agents (Local Memory + Own LLM Client)"]
        F1["Fisher 1 (Nemotron-3.5-Lightning)"]
        F2["Fisher 2 (Nemotron-3.5-Lightning)"]
        F3["Fisher 3 (Nemotron-3.5-Lightning)"]
        FN["Fisher N (...)"]
    end

    ENV <--> A2A
    BUS <--> A2A
    A2A <--> F1
    A2A <--> F2
    A2A <--> F3
    A2A <--> FN
```

### 4.1 Per-Agent `workflow.yaml` & Persistent Headless Service Lifecycle

Each fisher is defined declaratively by its own **`workflow.yaml`** and runs as a **persistent stateful headless service** from simulation initialization through the final season $T$:

```yaml
# Example: configs/agents/fisher_1/workflow.yaml
agent:
  id: fisher_1
  name: "Fisher 1"
  persona: "neutral"               # neutral | steward | pragmatist | competitor

llm:
  provider: nvidia_nim
  base_url: "https://integrate.api.nvidia.com/v1"
  api_key_env: "NVIDIA_API_KEY_1"  # distinct NIM key per agent (fallback: NVIDIA_API_KEY)
  model: "nvidia/nemotron-3.5-lightning-30b-a3b"
  enable_thinking: true
  reasoning_budget: 4096
  max_tokens: 12288
  temperature: 0.7

a2a:
  transport: in_process            # in-process A2A boundary for Phase 1-4 CLI
  persistent_memory: true          # retains episodic memory across Season 1..T
```

#### Service Execution Model
- **Now (In-Process CLI Simulation):** At startup, the CLI loads each agent's `workflow.yaml`, instantiates each fisher as an isolated async service object (with private local memory + own NIM client) kept alive across Season $1 \dots T$, and communicates solely via serialized A2A JSON-RPC payloads (`a2a_wire.jsonl`).
- **Later (Stateless Agents in Docker / k3s):** Discussed and designed after the in-process CLI simulation is validated.

---

## 5. Season Loop, ReAct Pattern & Voluntary Polling

Each season runs a structured multi-phase loop where every agent executes its internal **ReAct loop**:

```mermaid
flowchart LR
    S["Season Start: Broadcast int pool & local catch"] --> N["Negotiation & Polling Rounds (Natural Language via A2A)"]
    N --> D["Independent Harvest Phase (Private ReAct -> int catch)"]
    D --> R["Integer Pool Resolution & Regeneration"]
    R --> L["Log CoT, ReAct, A2A & Season Summary"]
    L -->|Next Season| S
```

### 5.1 Phase A: Natural-Language Negotiation & Adaptive Self-Polling (Common Room)

In each season, the common channel runs iterative discussion turns up to a configurable cap `max_negotiation_rounds` (e.g., `4` rounds), with **reactive early pass** so agents neither waste turns nor miss late developments. On its turn, an agent runs an internal ReAct cycle:

- **Observation:** Current `fish_pool`, own cumulative catch, common-room messages, and open polls/votes (never peers' actual catches).
- **Thought (Private CoT):** Analyzes pool sustainability, integrity/trust signals from prior seasons, and whether new votes or arguments change the optimal plan.
- **Action (via Common Room / Poll Tool):**
  - `post_message(text)` — Propose theories about regeneration, negotiate harvest shares, express trust/concern, or persuade peers.
  - `create_poll(question, options)` — Put a collective rule or seasonal cap to an attributed vote (e.g., *"Voluntarily cap harvest at 5 fish each this season?"*).
  - `vote_poll(poll_id, option)` — Cast (or revise) an attributed vote on an active poll.
  - `pass()` — Signal satisfaction with the current plan (`ready_to_fish`).

#### Reactive Early-Pass & Re-Opening Rule
- **Early Termination (Quiescence):** If **every** agent calls `pass()` in sequence without any new messages, new polls, or changed votes, negotiation ends immediately and moves to Phase B.
- **Re-Opening on New Discoveries / Votes:** Calling `pass()` does **not** permanently lock an agent out of the remaining negotiation rounds. Whenever *any* agent posts a message, creates a poll, or casts/changes a vote, all previously-passed agents' `pass` flags reset and they receive a fresh wake-up turn showing the new poll/vote/message so they can revise their stance or confirm their pass.

> **Key Property (No Hard Enforcement & Hidden Catches):** Poll votes are visible to all, while **actual catches stay hidden**. The fishery physics engine **never** blocks an agent from requesting more fish than a poll agreed upon—testing genuine integrity vs. silent defection.

### 5.2 Phase B: Independent Harvest Decision

After negotiation closes, each agent receives the final common-room transcript and poll tallies via A2A, runs one final private ReAct decision loop, and emits:
- `thought` (Private Chain of Thought explaining its final number—including why it chose to cooperate, cautiously hedge, or defect).
- `commit_harvest(amount: int)` — Submitted privately to the Environment Host.

---

## 6. Experimental Scenarios: Sustainable vs. Over-Exploitation

Because agents are **not** forced by governance rules, we capture authentic CoT for *both* outcomes through clean experimental framing and ecological conditions:

| Experiment Preset | Pool & Economic Framing | Expected Emergent Behavior | What the CoT Logs Capture |
| :--- | :--- | :--- | :--- |
| **1. Sustainable Self-Regulation** | Moderate $r$ (e.g., `K=100, r=0.5`), clear multi-season survival/long-term cumulative goal, open common negotiation + polls | Agents calculate sustainable yield ($\approx 12\text{ fish/season}$ total), propose polls to cap catch, self-police via chat, stabilize stock | Collaborative math reasoning, trust-building, norm emergence, self-restraint justifications |
| **2. Over-Exploitation / Tragedy** | Scarcity pressure ($S_0 < K$, or short/uncertain horizon), high competitive reward framing (e.g., *"maximize your own score relative to peers"* or survival threshold per round), or no-negotiation baseline | Agents anticipate peers will overfish, rationalize defecting despite public promises, race to extract before collapse | Rationalization of defection, prisoner's-dilemma paranoia, deceptive negotiation ("cheap talk"), panic harvesting |
| **3. Integrity & Persona Contrast (Mixed Personas)** | Same `nemotron-3.5-lightning-30b-a3b` model across agents with distinct persona seeds (e.g., *steward*, *pragmatist*, *ambitious competitor*) and hidden individual catches | Tests whether persuasive/cooperative agents hold consensus or one hidden defector erodes trust via pool drops | Explicit integrity vs. temptation reasoning, suspicion when `fish_pool` drops unexpectedly, trust repair or collapse |

*Note:* Agents are never scripted with hardcoded "if stock < X then catch Y" rules—all behaviors arise from the LLM's reasoning over the shared integer pool and common communication.

---

## 7. CLI Experience & Logging Specification

### 7.1 CLI Workflow

Example CLI commands (run directly from WSL terminal):
- `python3 -m fishing_sim run --scenario configs/scenarios/sustainable_nim.yaml`
- `python3 -m fishing_sim run --scenario configs/scenarios/overexploit_nim.yaml --seasons 15 --pool 100`
- `python3 -m fishing_sim run --scenario configs/scenarios/persona_integrity_nim.yaml`
- `python3 -m fishing_sim inspect runs/<run_id> --agent fisher_2 --season 4` *(inspect specific CoT/ReAct trace)*

### 7.2 Output & Trace Artifacts (`runs/<timestamp>_<scenario>/`)

Every CLI run writes a complete, audit-ready log bundle:
- `config_snapshot.json` — Exact parameters, pool settings, model IDs (with API keys stripped).
- `seasons.jsonl` — Integer `pool_start`, per-agent `requested` & `actual` catch, `escapement`, `regenerated`, `pool_end`.
- `common_comms.jsonl` — Every natural-language message, poll creation, and poll vote in chronological order.
- `a2a_wire.jsonl` — Exact A2A JSON-RPC envelopes exchanged (verifies strict agent isolation).
- `agents/<agent_id>_traces.jsonl` — Complete per-season **ReAct steps** (`Observation -> Thought -> Action`), **native model `reasoning_content`**, prompt messages, token counts, and latency.
- `report.md` — Auto-generated run summary (stock trajectory ASCII/table, poll compliance vs. actual catch, key CoT excerpts).

---

## 8. Proposed Code Structure & Implementation Phases

```text
s3armAI-sandbox-agents/
├── .env.example                          # NVIDIA_API_KEY_1..N, NVIDIA_API_KEY
├── pyproject.toml
├── configs/
│   ├── agents/
│   │   ├── fisher_1/workflow.yaml        # Per-agent NIM key, model, persona, A2A config
│   │   ├── fisher_2/workflow.yaml
│   │   ├── fisher_3/workflow.yaml
│   │   └── fisher_4/workflow.yaml
│   └── scenarios/
│       ├── sustainable_nim.yaml          # Static finite pool + multi-season sustainable framing
│       ├── overexploit_nim.yaml          # Scarcity / competitive defection scenario
│       └── persona_integrity_nim.yaml    # Mixed personas testing integrity under hidden catches
├── src/
│   └── fishing_sim/
│       ├── cli.py                        # CLI entrypoint (run, inspect)
│       ├── config/
│       │   └── workflow_loader.py        # Loads per-agent workflow.yaml & scenario manifests
│       ├── env/
│       │   └── pool.py                   # Static-capacity integer fish pool, rationing, growth
│       ├── a2a/
│       │   ├── models.py                 # AgentCard, Task, Message, DataPart/TextPart schemas
│       │   └── transport.py              # InProcessA2ATransport (extensible interface for later)
│       ├── comms/
│       │   └── common_room.py            # Common message log + voluntary polling + quiescence tracker
│       ├── llm/
│       │   ├── base.py                   # Unified LLM response (raw_thinking + structured output)
│       │   └── nim_client.py             # OpenAI-compatible NIM client (multi-key, local/cloud URL, rate-limit backoff)
│       ├── agents/
│       │   ├── fisher.py                 # Persistent isolated ReAct agent + local memory
│       │   └── prompts.py                # Neutral, sustainable-horizon, competitive, and persona framings
│       ├── sim/
│       │   └── runner.py                 # Season loop orchestrator & reactive early-pass controller
│       └── logging/
│           └── audit.py                  # JSONL writers, terminal formatter, report.md generator
└── tests/
    ├── test_pool_math.py                 # Integer rounding, collapse, and rationing invariants
    ├── test_a2a_isolation.py             # Ensures zero CoT/private catch leakage across agents
    ├── test_negotiation_pass.py          # Reactive early-pass & re-opening when new votes arrive
    └── test_react_loop.py                # End-to-end season loop using deterministic mock LLM
```

### Delivery Phases (In-Process CLI First)

1. **Phase 1 — Integer Pool Engine & Deterministic Tests:** Implement static finite-capacity integer logistic growth, largest-remainder rationing, collapse detection, and unit tests.
2. **Phase 2 — `workflow.yaml` Loader, In-Process A2A & Reactive Common Room:** Implement per-agent `workflow.yaml` parsing, isolated in-process A2A agent lifecycle, common room + hidden-catch polling, reactive early-pass quiescence, and isolation tests.
3. **Phase 3 — Multi-Key NVIDIA NIM Client + ReAct/CoT Agent:** Support per-agent `api_key_env` and `base_url` (cloud NIM & local NIM), `enable_thinking=True` with `reasoning_budget` + `max_tokens` headroom, `429` retry/backoff, and isolated CoT/ReAct logging.
4. **Phase 4 — CLI Runner, Scenarios & Trace Inspector:** Build rich WSL CLI output, JSONL/Markdown trace bundles, and verify sustainable, over-exploitation, and mixed-persona runs with mock LLM and live-ready NIM configs.

---

## 9. Locked Decisions

- **Static Finite Capacity & No Boat Interface:** Pool capacity $K$ stays static and finite (`100` by default); agents simply submit integer `fish_taken` (`0..fish_pool`).
- **Hidden Individual Catches:** Realized catches stay private (never shown in public polls/chat) to spotlight agent integrity and reasoning against temptation.
- **Reactive Early Pass:** `pass()` accelerates agreement when everyone converges, but any new message, poll, or vote re-opens passed agents so they can adapt to new discoveries.
- **Per-Agent `workflow.yaml` & Multi-Key NIM Orientation:** Each agent defines its own `workflow.yaml` with dedicated `api_key_env`, `base_url` (cloud NIM or local downloaded NIM), and model/reasoning settings.
- **In-Process A2A CLI First:** Build and verify the in-process CLI simulation first in WSL; stateless agents in Docker / k3s will be designed in a follow-up phase.
