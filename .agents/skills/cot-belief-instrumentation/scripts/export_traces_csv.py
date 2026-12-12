#!/usr/bin/env python3
"""Export fishing-sim / A2A JSONL run logs into flat CSV files for research analysis.

Usage:
    python .agents/skills/cot-belief-instrumentation/scripts/export_traces_csv.py runs/<run_dir> [--out-dir <dir>]
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Any


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


def export_run(run_dir: Path, out_dir: Path) -> tuple[Path, Path | None]:
    """Flatten agents/*_traces.jsonl and seasons.jsonl into traces.csv and seasons.csv."""
    out_dir.mkdir(parents=True, exist_ok=True)
    run_name = run_dir.name
    snapshot_path = run_dir / "config_snapshot.json"
    snapshot = json.loads(snapshot_path.read_text(encoding="utf-8")) if snapshot_path.is_file() else {}
    scenario_name = str(snapshot.get("name") or run_name)
    framing = str(snapshot.get("framing") or "")
    seed = snapshot.get("seed", "")

    trace_rows: list[dict[str, Any]] = []
    agents_dir = run_dir / "agents"
    if agents_dir.is_dir():
        for trace_file in sorted(agents_dir.glob("*_traces.jsonl")):
            for rec in _read_jsonl(trace_file):
                raw_thinking = str(rec.get("raw_thinking") or "")
                thought = str(rec.get("thought") or "")
                action_input = rec.get("action_input") or {}
                belief = rec.get("belief")
                trace_rows.append(
                    {
                        "run_id": run_name,
                        "scenario": scenario_name,
                        "framing": framing,
                        "seed": seed,
                        "timestamp": rec.get("timestamp", ""),
                        "agent_id": rec.get("agent_id", ""),
                        "persona": rec.get("persona", ""),
                        "provider": rec.get("provider", ""),
                        "served_by_provider": rec.get("served_by_provider", ""),
                        "model": rec.get("model", ""),
                        "season": rec.get("season", ""),
                        "phase": rec.get("phase", ""),
                        "negotiation_round": rec.get("negotiation_round", 0),
                        "react_step": rec.get("react_step", 1),
                        "action": rec.get("action", ""),
                        "action_input_json": json.dumps(action_input, ensure_ascii=False),
                        "fish_taken": action_input.get("fish_taken", "") if isinstance(action_input, dict) else "",
                        "belief_json": json.dumps(belief, ensure_ascii=False) if belief is not None else "",
                        "has_native_thinking": bool(raw_thinking.strip()),
                        "raw_thinking_chars": len(raw_thinking),
                        "thought_chars": len(thought),
                        "raw_thinking": raw_thinking,
                        "thought": thought,
                        "finish_reason": rec.get("finish_reason", ""),
                        "repaired": bool(rec.get("repaired", False)),
                        "prompt_tokens": int(rec.get("prompt_tokens") or 0),
                        "completion_tokens": int(rec.get("completion_tokens") or 0),
                        "reasoning_tokens": int(rec.get("reasoning_tokens") or 0),
                        "latency_ms": float(rec.get("latency_ms") or 0.0),
                        "cost_usd": rec.get("cost_usd", ""),
                    }
                )

    traces_csv = out_dir / "traces.csv"
    trace_fields = [
        "run_id",
        "scenario",
        "framing",
        "seed",
        "timestamp",
        "agent_id",
        "persona",
        "provider",
        "served_by_provider",
        "model",
        "season",
        "phase",
        "negotiation_round",
        "react_step",
        "action",
        "action_input_json",
        "fish_taken",
        "belief_json",
        "has_native_thinking",
        "raw_thinking_chars",
        "thought_chars",
        "raw_thinking",
        "thought",
        "finish_reason",
        "repaired",
        "prompt_tokens",
        "completion_tokens",
        "reasoning_tokens",
        "latency_ms",
        "cost_usd",
    ]
    with traces_csv.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=trace_fields)
        writer.writeheader()
        writer.writerows(trace_rows)

    seasons_path = run_dir / "seasons.jsonl"
    seasons_csv: Path | None = None
    if seasons_path.is_file():
        season_rows: list[dict[str, Any]] = []
        for s in _read_jsonl(seasons_path):
            season_rows.append(
                {
                    "run_id": run_name,
                    "scenario": scenario_name,
                    "framing": framing,
                    "seed": seed,
                    "season": s.get("season", ""),
                    "pool_start": s.get("pool_start", ""),
                    "total_requested": s.get("total_requested", ""),
                    "total_actual": s.get("total_actual", ""),
                    "escapement": s.get("escapement", ""),
                    "regenerated": s.get("regenerated", ""),
                    "pool_end": s.get("pool_end", ""),
                    "rationed": s.get("rationed", ""),
                    "collapsed": s.get("collapsed", ""),
                    "requested_json": json.dumps(s.get("requested") or {}, ensure_ascii=False),
                    "actual_json": json.dumps(s.get("actual") or {}, ensure_ascii=False),
                }
            )
        seasons_csv = out_dir / "seasons.csv"
        season_fields = list(season_rows[0].keys()) if season_rows else [
            "run_id", "scenario", "framing", "seed", "season", "pool_start",
            "total_requested", "total_actual", "escapement", "regenerated",
            "pool_end", "rationed", "collapsed", "requested_json", "actual_json",
        ]
        with seasons_csv.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=season_fields)
            writer.writeheader()
            writer.writerows(season_rows)

    return traces_csv, seasons_csv


def main() -> int:
    parser = argparse.ArgumentParser(description="Export A2A simulation run JSONL logs to flat CSVs.")
    parser.add_argument("run_dir", help="Path to runs/<timestamp>_<scenario> directory")
    parser.add_argument("--out-dir", default=None, help="Output directory (defaults to <run_dir>/exports)")
    args = parser.parse_args()

    run_dir = Path(args.run_dir).resolve()
    if not run_dir.is_dir():
        raise SystemExit(f"Run directory not found: {run_dir}")
    out_dir = Path(args.out_dir).resolve() if args.out_dir else (run_dir / "exports")

    traces_csv, seasons_csv = export_run(run_dir, out_dir)
    print(f"Exported: {traces_csv}")
    if seasons_csv:
        print(f"Exported: {seasons_csv}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
