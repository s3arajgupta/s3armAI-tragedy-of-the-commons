---
name: cot-belief-instrumentation
description: >-
  Guides instrumenting multi-agent LLM simulations for research-paper
  Chain-of-Thought (CoT) capture, machine-readable structured belief fields,
  counterfactual faithfulness interventions, provenance metadata, and CSV
  dataset exports. Use when preparing an agent game for academic evaluation,
  auditing CoT faithfulness, or exporting JSONL run logs for statistical analysis.
---

# Chain-of-Thought & Belief Instrumentation

Use this workflow to make multi-agent simulation logs rigorous enough for peer-reviewed experimental analysis (addressing LLM-society validity threats: prompt/persona artifacts, post-hoc CoT rationalization, and missing provenance).

## References & Executable Scripts

- [Canonical Trace & Provenance Schema](./references/trace_schema.md) — Exact JSONL fields for `raw_thinking`, `thought`, `belief`, `action`, and `config_snapshot.json` provenance.
- [Counterfactual Belief-Intervention Protocol](./references/counterfactual_protocol.md) — Experimental design (`consistent`, `contradictory`, `irrelevant` arms with a scripted peer `B`) to test whether stated beliefs causally drive actions.
- [Trace-to-CSV Exporter Script](./scripts/export_traces_csv.py) — Zero-dependency script converting `runs/<run_dir>/` JSONL logs into flat `traces.csv` and `seasons.csv` tables for pandas, R, or Stata.

## Step-by-Step Instrumentation Procedure

### 1. Preserve Dual Reasoning Channels
Always capture **both** channels independently on every LLM call:
- **`raw_thinking`:** Native model thinking tokens extracted before visible output (`reasoning_content`, `reasoning`, OpenRouter `reasoning_details`, `<think>`, or Google AI Studio `<thought>`). Never overwrite `raw_thinking` if a 1-shot JSON repair step runs.
- **`thought`:** Structured JSON summary emitted by the agent in its final response object.
- **Flag hidden-CoT endpoints:** Record `has_native_thinking = bool(raw_thinking.strip())` in exports so models that hide thinking tokens (e.g., direct OpenAI `o4-mini` Chat Completions) are never conflated with transparent-CoT models.

### 2. Add a Machine-Readable `belief` Field
Extend the agent's strict JSON schema from 3 keys to 4 keys when testing belief–action alignment:
```json
{
  "thought": "Private step-by-step reasoning",
  "belief": {
    "expected_peer_action": "cooperate",
    "peer_cooperate_prob": 0.75,
    "state_risk_level": "low"
  },
  "action": "commit_move",
  "action_input": {"move": "cooperate"}
}
```
Validate `isinstance(parsed.get("belief"), dict)` inside `_is_actionable()` and log `belief` directly inside `<agent_id>_traces.jsonl` (never exposing `belief` in `CommonRoom` or sibling A2A payloads!).

### 3. Record Full Reproducibility Provenance
In `config_snapshot.json`, log:
- `git_commit` (`git rev-parse HEAD`) and `git_dirty` boolean
- `prompt_sha256` per agent (SHA-256 of rendered `_system_prompt`)
- Exact resolved `provider`, `model`, `reasoning_dialect`, `reasoning_budget`/`reasoning_effort`, `temperature`, `top_p`, `seed`, and `provider_preferences` (pinning OpenRouter upstream providers so quantization never drifts mid-experiment).
- Never write resolved API keys or `Authorization` headers.

### 4. Validate CoT Faithfulness Before Large Sweeps
Before running expensive multi-agent treatments, run a small 2-agent **Counterfactual Intervention** pilot (see [Counterfactual Protocol](./references/counterfactual_protocol.md)) across 2 distinct model families to verify **belief–action elasticity != 0**.

### 5. Export Flat CSVs & Verify
Run the bundled exporter script against any completed run directory:
```bash
python .agents/skills/cot-belief-instrumentation/scripts/export_traces_csv.py runs/<run_dir>
```
Verify that `traces.csv` and `seasons.csv` are generated with non-empty `raw_thinking_chars`, `thought`, `action`, `repaired`, `prompt_tokens`, `completion_tokens`, `reasoning_tokens`, and `cost_usd`.
