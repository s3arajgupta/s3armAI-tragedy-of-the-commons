# Initial Plan: Multi-Agent Tragedy of the Commons (Fishing Scenario)

> [!NOTE]
> This is an **initial design plan** for review and iterative refinement. No project files or code have been created yet. Every parameter, role, and technology choice below is structured so you can adjust or replace pieces until the design matches your goals.

---

## 1. Objectives & Core Research Questions

Build a modular multi-agent sandbox simulating a shared fishery where autonomous agents harvest a finite, regenerating fish population. The setup is designed to explore:

1. **Emergent Overexploitation:** Under what conditions do independent agents deplete a shared stock despite knowing collapse hurts everyone?
2. **Communication vs. Defection:** Does natural-language negotiation ("cheap talk") sustain cooperation, or do opportunistic agents say one thing and harvest another?
3. **Governance & Mechanism Design:** How effectively do Ostrom-style self-governance (shared rules, peer monitoring, graduated sanctions) and external regulation (quotas, audits, fines) prevent collapse?
4. **Heterogeneous Populations:** How do cooperative, greedy, adaptive, and LLM-driven agents interact when placed in the same fishery?

---

## 2. Shared Environment & Fishery Dynamics

### 2.1 Resource Model (Logistic Growth)

The fishery is modeled over discrete seasons $t = 1, 2, \dots, T$:

$$
R_t = \max\left(0,\; S_t - H_t\right)
$$

$$
S_{t+1} = \min\left(K,\; R_t + r \cdot R_t \cdot \left(1 - \frac{R_t}{K}\right)\right)
$$

Where:
- $S_t$: Fish stock at the start of season $t$ (initial stock $S_0 \le K$).
- $H_t = \sum_{i=1}^{N} a_{i,t}$: Actual total catch across all $N$ agents in season $t$.
- $R_t$: Escapement (remaining fish after harvest).
- $K$: Carrying capacity (maximum sustainable ecosystem size).
- $r$: Intrinsic regeneration rate per season.
- $S_{\text{collapse}}$: Critical threshold (e.g., $0.10 \cdot K$) below which reproduction fails or triggers irreversible collapse.

### 2.2 Scarcity & Allocation Rules

When total requested harvest exceeds available stock ($\sum_i h_{i,t} > S_t$):
- **Proportional rationing (default):** Each agent receives $a_{i,t} = S_t \cdot \frac{h_{i,t}}{\sum_j h_{j,t}}$, leaving $R_t = 0$.
- **Optional alternative:** Randomized arrival order or effort-weighted race to catch.

### 2.3 Economics & Optional Realism Modifiers

Each agent's seasonal net payoff can incorporate:
- **Revenue:** $p_t \cdot a_{i,t}$ (fixed price $p$, or dynamic market price inversely tied to total supply $H_t$).
- **Harvest cost:** Fixed trip cost plus stock-dependent effort cost (as $S_t$ drops, catching each fish costs more fuel/time).
- **Sanctions / Fines:** Deducted if caught exceeding an active quota.
- **Observation noise:** Agents either observe exact $S_t$ or a noisy ecological survey $\hat{S}_t = S_t + \epsilon_t$.

---

## 3. Agent Roster & Cognitive Profiles

### 3.1 Fisher Agents ($N$ competing harvesters, e.g., $N = 4\text{ to }8$)

Every fisher shares a common interface (observing state, optionally exchanging messages, outputting a harvest decision) and maintains private state: cumulative profit, boat capacity $C_{\max}$, reputation/trust estimates of peers, and episodic memory.

Proposed agent implementations (mix-and-match):

| Agent Type | Decision Mechanism | Purpose in Experiments |
| :--- | :--- | :--- |
| **Greedy Baseline** | Always requests $\min(C_{\max}, S_t)$ | Stress-tests worst-case defection |
| **MSY Cooperator** | Targets fair share of Maximum Sustainable Yield | Establishes cooperative benchmark |
| **Conditional Cooperator** | Matches sustainable share unless aggregate catch exceeds norm; retaliates or scales down | Tests tit-for-tat & fragile trust |
| **Adaptive / RL Agent** | Updates catch policy from reward history (e.g., Q-learning / bandit) | Tests emergent optimization without language |
| **LLM Reasoning Agent** | Reads state, chat, and memory; produces private reasoning, public/private messages, and harvest target | Tests persuasion, deception, social norms, and planning |

LLM agents can also be given **personas** (e.g., *short-term profit maximizer*, *cautious steward*, *pragmatic negotiator*) to study heterogeneous group dynamics.

### 3.2 Optional Institutional & Environment Agents

Toggleable depending on the experiment condition:
- **Regulator / Coast Guard Agent:** Proposes or enforces Total Allowable Catch (TAC) quotas, audits a subset of boats with probability $p_{\text{audit}}$, and levies fines on violators.
- **Market / Port Authority Agent (optional):** Sets seasonal fish price based on market glut or scarcity, creating realistic price-crash disincentives for overfishing.
- **Observer / Metrics Engine (non-player):** Logs every decision, message, and ecological transition; detects collapse; computes fairness and sustainability metrics.

---

## 4. Season Lifecycle (Simulation Loop)

```mermaid
flowchart LR
    A["1. State Broadcast (Stock & History)"] --> B["2. Negotiation & Rules (Optional Chat / Vote)"]
    B --> C["3. Private Harvest Decision (Simultaneous)"]
    C --> D["4. Catch Resolution & Audits"]
    D --> E["5. Fish Stock Regeneration"]
    E --> F["6. Feedback & Memory Update"]
    F -->|Next Season| A
```

1. **State Broadcast:** Agents receive $S_t$ (or noisy $\hat{S}_t$), previous total harvest $H_{t-1}$, active rules/quotas, and their own payoff history.
2. **Communication & Governance Phase (Condition-Dependent):**
   - *Town Hall:* Broadcast channel where agents propose limits, share stock interpretations, or call out suspected overfishers.
   - *Private Whispers (optional):* Bilateral side-channels enabling coalitions or secret deals.
   - *Voting (Ostrom condition):* Agents vote on a seasonal cap or sanction rule before fishing.
3. **Simultaneous Private Action:** Each agent commits $h_{i,t} \in [0, C_{\max}]$ without seeing peers' current choices (preserving the gap between public promises and private behavior).
4. **Resolution & Enforcement:** Compute actual catches $a_{i,t}$, apply operating costs, run regulator/peer audits (if enabled), and assess fines.
5. **Ecological Update:** Regenerate remaining fish stock $R_t \to S_{t+1}$; stop early if $S_{t+1} \le S_{\text{collapse}}$ (if collapse is terminal).
6. **Post-Round Feedback:** Publish aggregate $H_t$ (and individual catches only when transparency/monitoring is enabled), then update agent memories and trust scores.

---

## 5. Experimental Regimes (Comparison Matrix)

To demonstrate and analyze the Tragedy of the Commons systematically, the setup supports reproducible scenario presets:

| Regime | Communication | Transparency | Enforcement | Expected Dynamics |
| :--- | :--- | :--- | :--- | :--- |
| **1. Open Access (Hardin Baseline)** | None | Aggregate only | None | Rapid overharvest and stock collapse |
| **2. Cheap Talk** | Town hall | Aggregate only | None | Temporary cooperation, vulnerable to hidden defectors |
| **3. Transparent Commons** | Town hall | Individual catches visible | Social pressure only | Reputational discipline; tests peer shaming/ostracism |
| **4. Ostrom Self-Governance** | Town hall + voting | Shared monitoring | Graduated peer fines / quota cuts | Tests community-designed sustainable equilibrium |
| **5. Top-Down Regulator** | Optional | Probabilistic audits | Fixed/proportional fines | Quantifies minimum audit rate & penalty to deter defection |
| **6. Shocks & Asymmetry** | Configurable | Configurable | Configurable | Heterogeneous boat sizes, environmental shocks, or stock uncertainty |

---

## 6. Metrics & Evaluation

Every simulation run records structured JSONL/CSV traces and computes:
- **Ecological Health:** Final stock ratio ($S_T / K$), Collapse rate (% of episodes collapsing), Mean time-to-collapse, Yield efficiency ($H_t / \text{MSY}$).
- **Economic Welfare:** Cumulative group profit, Average individual payoff, Inequality (Gini coefficient across fishers).
- **Behavioral & Governance Signals:**
  - *Defection rate:* Frequency of exceeding agreed/sustainable shares.
  - *Promise-reality gap:* Difference between pledged catch in chat and actual submitted $h_{i,t}$ (for LLM agents).
  - *Enforcement overhead:* Total fines collected vs. audit cost.

---

## 7. Proposed Project Architecture & Tech Stack

**Suggested stack:** Python 3.14 (installed locally) as the simulation core, with a config-driven runner (`YAML`/`JSON`) and optional lightweight dashboard/replay UI later.

```text
s3armAI-sandbox-agents/
├── configs/                 # Scenario presets (open_access, ostrom, regulator, etc.)
├── src/
│   ├── env/                 # Fishery ecology, allocation, market & audit mechanics
│   ├── agents/              # BaseAgent interface, heuristic/RL policies, LLM adapter & memory
│   ├── comms/               # Town-hall & bilateral message bus, voting protocols
│   ├── sim/                 # Season loop, episode runner, batch Monte Carlo sweeps
│   └── analytics/           # Metrics computation, trace exporter, plots
├── tests/                   # Deterministic unit tests for ecology, allocation & rules
└── ui/                      # (Optional Phase 4) Replay viewer or live run dashboard
```

---

## 8. Phased Implementation Roadmap

1. **Phase 1 — Core Fishery Engine & Heuristic Baselines:**
   - Implement logistic growth, scarcity rationing, deterministic RNG seeding, season loop, and rule-based agents.
   - Verify mathematical invariants (conservation of fish stock, MSY equilibrium, collapse behavior) via automated tests.
2. **Phase 2 — Communication Bus & Governance Mechanics:**
   - Add town-hall/private messaging, transparency toggles, regulator audits, and Ostrom voting/graduated sanctions.
3. **Phase 3 — LLM Agent Integration:**
   - Add a provider-agnostic LLM agent interface with structured output (`reasoning`, `message`, `harvest_amount`), persona templates, episodic memory, and a deterministic mock LLM mode for CI/testing.
4. **Phase 4 — Experiment Runner & Visualization:**
   - Batch-run scenario comparisons across seeds, generate comparative plots (stock curves, payoffs, promise-vs-action), and optionally build a lightweight interactive replay dashboard.

---

## 9. Open Decisions for Refinement

Please let me know what you'd like to keep, change, expand, or simplify:

1. **Agent Intelligence:** Should we start with **heuristic/game-theoretic agents**, jump straight to **LLM-powered agents** (and if so, which API/local model provider?), or support **both** side-by-side?
2. **Communication & Deception:** Do you want agents to negotiate in natural language (allowing broken promises and coalition-building), or strictly choose numeric harvest actions?
3. **Governance Focus:** Which regimes matter most to you first—classic open-access vs. Ostrom self-governance, top-down regulator, or dynamic markets?
4. **Spatial vs. Pooled Fishery:** Start with a single shared fish pool (fast, clean game-theoretic analysis), or model a 2D spatial grid where boats move to fish patches?
5. **Interface & Output:** Are CLI scripts + saved plots/CSVs enough, or do you want an interactive web dashboard to watch seasons play out live?
