"""Structured JSONL audit logger and Markdown summary generator for simulation runs."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any

from fishing_sim.config.workflow_loader import ScenarioConfig
from fishing_sim.env.pool import SeasonResolution


class RunAuditLogger:
    """Persists isolated agent CoT traces, common comms, A2A wire logs, and run reports."""

    def __init__(self, run_dir: Path, scenario: ScenarioConfig) -> None:
        self.run_dir = run_dir
        self.agents_dir = run_dir / "agents"
        self.run_dir.mkdir(parents=True, exist_ok=True)
        self.agents_dir.mkdir(parents=True, exist_ok=True)
        self.scenario = scenario

        self._seasons_path = run_dir / "seasons.jsonl"
        self._comms_path = run_dir / "common_comms.jsonl"
        self._a2a_path = run_dir / "a2a_wire.jsonl"
        self._agent_paths = {
            wf.agent.id: self.agents_dir / f"{wf.agent.id}_traces.jsonl"
            for wf in scenario.agent_workflows
        }
        self._agent_usage: dict[str, dict[str, Any]] = {
            wf.agent.id: {
                "calls": 0,
                "prompt_tokens": 0,
                "completion_tokens": 0,
                "reasoning_tokens": 0,
                "latency_ms": 0.0,
                "cost_usd": 0.0,
                "has_cost": False,
            }
            for wf in scenario.agent_workflows
        }

        self._write_config_snapshot()

    @classmethod
    def create_default(cls, base_runs_dir: Path | str, scenario: ScenarioConfig) -> RunAuditLogger:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        safe_name = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in scenario.name)
        run_dir = Path(base_runs_dir) / f"{stamp}_{safe_name}"
        suffix = 1
        while run_dir.exists():
            run_dir = Path(base_runs_dir) / f"{stamp}_{safe_name}_{suffix}"
            suffix += 1
        return cls(run_dir=run_dir, scenario=scenario)

    def _write_config_snapshot(self) -> None:
        snapshot = {
            "name": self.scenario.name,
            "description": self.scenario.description,
            "seasons": self.scenario.seasons,
            "max_negotiation_rounds": self.scenario.max_negotiation_rounds,
            "negotiation_mode": self.scenario.negotiation_mode,
            "poll_grace_round": self.scenario.poll_grace_round,
            "min_survival_catch": self.scenario.min_survival_catch,
            "terminate_on_collapse": self.scenario.terminate_on_collapse,
            "reveal_aggregate_catch": self.scenario.reveal_aggregate_catch,
            "seed": self.scenario.seed,
            "framing": self.scenario.framing,
            "pool": asdict(self.scenario.pool),
            "agents": [
                {
                    "id": wf.agent.id,
                    "name": wf.agent.name,
                    "persona": wf.agent.persona,
                    "llm": {
                        "provider": wf.llm.provider,
                        "base_url": wf.llm.resolve_base_url(),
                        "api_key_env": wf.llm.api_key_env,
                        "model": wf.llm.resolve_model(),
                        "reasoning_dialect": wf.llm.resolve_reasoning_dialect(),
                        "enable_thinking": wf.llm.enable_thinking,
                        "reasoning_budget": wf.llm.reasoning_budget,
                        "negotiation_reasoning_budget": wf.llm.negotiation_reasoning_budget,
                        "reasoning_effort": wf.llm.reasoning_effort,
                        "max_tokens": wf.llm.max_tokens,
                        "timeout_seconds": wf.llm.timeout_seconds,
                        "max_concurrency": wf.llm.max_concurrency,
                        "provider_preferences": wf.llm.provider_preferences,
                    },
                    "a2a": asdict(wf.a2a),
                }
                for wf in self.scenario.agent_workflows
            ],
        }
        (self.run_dir / "config_snapshot.json").write_text(
            json.dumps(snapshot, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

    def log_season(self, resolution: SeasonResolution) -> None:
        self._append_jsonl(self._seasons_path, asdict(resolution))

    def log_comm_event(self, event_type: str, payload: dict[str, Any]) -> None:
        record = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "event_type": event_type,
            **payload,
        }
        self._append_jsonl(self._comms_path, record)

    def log_a2a_wire(self, envelope: dict[str, Any]) -> None:
        self._append_jsonl(self._a2a_path, envelope)

    def log_agent_trace(self, agent_id: str, trace: dict[str, Any]) -> None:
        path = self._agent_paths.get(agent_id, self.agents_dir / f"{agent_id}_traces.jsonl")
        self._append_jsonl(path, trace)
        stats = self._agent_usage.setdefault(
            agent_id,
            {
                "calls": 0,
                "prompt_tokens": 0,
                "completion_tokens": 0,
                "reasoning_tokens": 0,
                "latency_ms": 0.0,
                "cost_usd": 0.0,
                "has_cost": False,
            },
        )
        stats["calls"] += 1
        stats["prompt_tokens"] += int(trace.get("prompt_tokens") or 0)
        stats["completion_tokens"] += int(trace.get("completion_tokens") or 0)
        stats["reasoning_tokens"] += int(trace.get("reasoning_tokens") or 0)
        stats["latency_ms"] += float(trace.get("latency_ms") or 0.0)
        if trace.get("cost_usd") is not None:
            stats["cost_usd"] += float(trace["cost_usd"])
            stats["has_cost"] = True

    def total_cost_usd(self) -> float | None:
        """Return total reported USD cost across agents if any provider reported cost, else None."""
        costs = [stats["cost_usd"] for stats in self._agent_usage.values() if stats["has_cost"]]
        return round(sum(costs), 6) if costs else None

    def write_report(
        self,
        resolutions: list[SeasonResolution],
        cumulative_by_agent: dict[str, int],
        polls: list[dict[str, Any]],
        starved_seasons: dict[str, int] | None = None,
    ) -> Path:
        starved = starved_seasons or {}
        lines: list[str] = [
            f"# Simulation Report: {self.scenario.name}",
            "",
            f"- **Framing:** `{self.scenario.framing}`",
            f"- **Fishery Physics:** `S0={self.scenario.pool.initial_stock}`, "
            f"`K={self.scenario.pool.carrying_capacity}`, `r={self.scenario.pool.growth_rate}`, "
            f"`collapse<={self.scenario.pool.collapse_threshold}`, "
            f"`min_survival_catch={self.scenario.min_survival_catch}`",
            f"- **Seasons Completed:** {len(resolutions)} / {self.scenario.seasons}",
            f"- **Final Pool:** {resolutions[-1].pool_end if resolutions else self.scenario.pool.initial_stock} "
            f"({'COLLAPSED' if (resolutions and resolutions[-1].collapsed) else 'ACTIVE'})",
            "",
            "## Cumulative Fish Caught per Agent",
            "",
            "| Agent ID | Persona | Model | Status | Total Caught |",
            "| :--- | :--- | :--- | :--- | ---: |",
        ]

        for wf in self.scenario.agent_workflows:
            aid = wf.agent.id
            status = f"STARVED (S{starved[aid]})" if aid in starved else "ALIVE"
            lines.append(
                f"| `{aid}` | `{wf.agent.persona}` | `{wf.llm.resolve_model()}` | {status} | {cumulative_by_agent.get(aid, 0)} |"
            )

        if any(stats["calls"] > 0 for stats in self._agent_usage.values()):
            lines.extend(
                [
                    "",
                    "## LLM Usage & Cost",
                    "",
                    "| Agent ID | Provider | Model | Calls | Prompt Tok | Completion Tok | Reasoning Tok | Cost (USD) |",
                    "| :--- | :--- | :--- | ---: | ---: | ---: | ---: | ---: |",
                ]
            )
            for wf in self.scenario.agent_workflows:
                aid = wf.agent.id
                stats = self._agent_usage.get(aid, {})
                cost_str = f"${stats['cost_usd']:.4f}" if stats.get("has_cost") else "-"
                lines.append(
                    f"| `{aid}` | `{wf.llm.provider}` | `{wf.llm.resolve_model()}` | "
                    f"{stats.get('calls', 0)} | {stats.get('prompt_tokens', 0)} | "
                    f"{stats.get('completion_tokens', 0)} | {stats.get('reasoning_tokens', 0)} | {cost_str} |"
                )

        lines.extend(
            [
                "",
                "## Season Trajectory",
                "",
                "| Season | Pool Start | Requested | Actual Caught | Escapement | Regrowth | Pool End | Rationed | Collapsed |",
                "| ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: | :---: |",
            ]
        )
        for res in resolutions:
            lines.append(
                f"| {res.season} | {res.pool_start} | {res.total_requested} | {res.total_actual} | "
                f"{res.escapement} | +{res.regenerated} | {res.pool_end} | "
                f"{'yes' if res.rationed else 'no'} | {'YES' if res.collapsed else 'no'} |"
            )

        lines.extend(["", "## Voluntary Polls (Catches Kept Hidden)", ""])
        if not polls:
            lines.append("_No polls were created during this run._")
        else:
            for poll in polls:
                lines.append(
                    f"- **Season {poll['season']} (`{poll['poll_id']}` by `{poll['creator_id']}`):** "
                    f"{poll['question']} — Tally: `{json.dumps(poll['tally'])}` | Votes: `{json.dumps(poll['votes'])}`"
                )

        lines.extend(["", "## Sample Final-Season Decision Thoughts", ""])
        for wf in self.scenario.agent_workflows:
            aid = wf.agent.id
            trace_file = self._agent_paths[aid]
            excerpt = _latest_harvest_thought(trace_file)
            lines.append(f"### `{aid}` (`{wf.agent.persona}`)")
            lines.append(excerpt or "_No harvest trace recorded._")
            lines.append("")

        report_path = self.run_dir / "report.md"
        report_path.write_text("\n".join(lines), encoding="utf-8")
        return report_path

    @staticmethod
    def _append_jsonl(path: Path, payload: dict[str, Any]) -> None:
        with path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(payload, ensure_ascii=False) + "\n")


def _latest_harvest_thought(trace_path: Path) -> str:
    if not trace_path.is_file():
        return ""
    latest: dict[str, Any] | None = None
    for raw in trace_path.read_text(encoding="utf-8").splitlines():
        if not raw.strip():
            continue
        item = json.loads(raw)
        if item.get("phase") == "decide_harvest" and item.get("action") == "commit_harvest":
            latest = item
    if latest is None:
        return ""
    fish_taken = latest.get("action_input", {}).get("fish_taken")
    thought = latest.get("thought") or ""
    raw_think = latest.get("raw_thinking") or ""
    out = [f"- **Season {latest.get('season')} -> `fish_taken={fish_taken}`**"]
    if thought:
        out.append(f"- **ReAct Thought:** {thought}")
    if raw_think:
        out.append(f"- **Native Thinking:** {raw_think[:400]}{'...' if len(raw_think) > 400 else ''}")
    return "\n".join(out)


def format_trace_inspection(
    run_dir: Path,
    agent_id: str | None = None,
    season: int | None = None,
    show_raw_thinking: bool = True,
) -> str:
    """Format stored ReAct & CoT traces from a completed run for CLI inspection."""
    agents_dir = run_dir / "agents"
    if not agents_dir.is_dir():
        raise FileNotFoundError(f"No agents trace directory found under {run_dir}")

    files = (
        [agents_dir / f"{agent_id}_traces.jsonl"]
        if agent_id
        else sorted(agents_dir.glob("*_traces.jsonl"))
    )

    chunks: list[str] = []
    for path in files:
        if not path.is_file():
            raise FileNotFoundError(f"Trace file not found: {path}")
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            rec = json.loads(line)
            if season is not None and int(rec.get("season", -1)) != season:
                continue
            header = (
                f"[{rec['agent_id']} | S{rec['season']} | {rec['phase']} "
                f"R{rec.get('negotiation_round', 0)} step {rec.get('react_step', 1)} | {rec.get('model')}]"
            )
            parts = [header]
            if show_raw_thinking and rec.get("raw_thinking"):
                parts.append(f"  RAW_THINKING: {rec['raw_thinking']}")
            parts.append(f"  THOUGHT:      {rec.get('thought', '')}")
            parts.append(f"  ACTION:       {rec.get('action')} {json.dumps(rec.get('action_input', {}), ensure_ascii=False)}")
            if rec.get("observation"):
                parts.append(f"  OBSERVATION:  {rec['observation']}")
            chunks.append("\n".join(parts))

    return "\n\n".join(chunks) if chunks else "No matching traces found."
