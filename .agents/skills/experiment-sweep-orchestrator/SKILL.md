---
name: experiment-sweep-orchestrator
description: >-
  Guides designing and running factorial multi-seed, multi-model experiment
  sweeps (e.g., 50 to 360+ simulation runs for academic papers) using parallel
  asyncio workers, RPM/TPM rate limiting, crash-resumable manifests, and hard
  USD budget caps. Use when scaling an A2A agent game from single interactive
  runs to full empirical paper sweeps.
---

# Experiment Sweep Orchestrator

Use this workflow when scaling from 1 interactive run to full factorial research sweeps (`arms × models × seeds`, such as Exp 1–3 of a Global Public Goods study or multi-seed Prisoner's Dilemma benchmarks).

## References & Blueprints

- [Sweep Architecture & Concurrency Math](./references/sweep_architecture.md) — Why offline `/v1/batches` breaks sequential games, how scenario-level concurrency works safely, and how to compute API quota & USD budgets.
- [Reference Sweep Runner Blueprint](./examples/sweep_runner_blueprint.py) — Standalone async orchestrator showing `asyncio.Semaphore` worker bounding, resumable JSONL manifest tracking, and hard USD cost stop-loss wrapping `SimulationRunner`.

## Step-by-Step Sweep Procedure

### 1. Define a Deterministic Factorial Matrix
Enumerate every experimental cell explicitly before spending API credits:
- `cell_id = f"{arm}__{model_slug}__seed{seed}"`
- Never share random seeds casually across arms—assign reproducible seed lists (e.g., `seeds = [101..112]`) so every model runs on identical RNG tie-breaking schedules.
- Always run a **2-cell `--mock` dry run** first to confirm manifest keys, output paths, and zero exceptions.

### 2. Parallelize Across Runs (Not Offline Batch APIs)
- Inside each run, keep `round_parallel` simultaneous agent HTTP calls (preserving strict context isolation).
- Across runs, dispatch `K` independent `SimulationRunner` instances concurrently via `asyncio.gather` + `asyncio.Semaphore(max_parallel_runs)`.
- Calculate total concurrent HTTP calls as `max_parallel_runs × num_agents` (capped by `max_concurrency`) and stay below ~70% of your provider's RPM/TPM tier limit.

### 3. Enforce Resumability & Hard Cost Caps
- Write one completion line per finished `cell_id` into `<sweep_dir>/manifest.jsonl`. On restart after a crash or network outage, load completed `cell_id`s and skip them automatically.
- Track cumulative `summary.total_cost_usd` after each completed cell; cancel remaining pending tasks cleanly once `cumulative_cost >= max_budget_usd`.

### 4. Aggregate All Runs Into One Paper Dataset
After the sweep completes, run the exporter from `.agents/skills/cot-belief-instrumentation/scripts/export_traces_csv.py` across each run directory in `manifest.jsonl` and concatenate into one master analysis table (`master_traces.csv` / `master_outcomes.csv`).

## Validation Checklist
- [ ] `--mock` dry run completes all planned cells and writes a valid `manifest.jsonl`.
- [ ] Re-running the sweep skips already-completed `cell_id`s cleanly (idempotent resume).
- [ ] Exceeding `--max-budget-usd` halts new cells cleanly without corrupting completed logs.
