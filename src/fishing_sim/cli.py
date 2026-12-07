"""CLI entrypoint for running multi-agent fishing simulations and inspecting CoT traces."""

from __future__ import annotations

import argparse
import asyncio
from dataclasses import replace
from pathlib import Path
import sys
from typing import Sequence

from fishing_sim.config.workflow_loader import load_dotenv_file, load_scenario
from fishing_sim.logging.audit import format_trace_inspection
from fishing_sim.sim.runner import SimulationRunner


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="fishing-sim",
        description="Isolated LLM-powered Tragedy of the Commons fishing CLI over A2A",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    run_cmd = sub.add_parser("run", help="Run a seasonal simulation from a scenario YAML")
    run_cmd.add_argument("--scenario", required=True, help="Path to scenario YAML file")
    run_cmd.add_argument("--seasons", type=int, default=None, help="Override total seasons")
    run_cmd.add_argument("--pool", type=int, default=None, help="Override initial integer fish pool")
    run_cmd.add_argument(
        "--negotiation-mode",
        choices=["round_parallel", "sequential"],
        default=None,
        help="Negotiation scheduling mode (default: from scenario YAML, 'round_parallel')",
    )
    run_cmd.add_argument("--runs-dir", default="runs", help="Directory where run logs are stored")
    run_cmd.add_argument(
        "--mock",
        action="store_true",
        help="Use deterministic offline mock reasoning LLM instead of live NVIDIA NIM calls",
    )
    run_cmd.add_argument("--quiet", action="store_true", help="Suppress per-turn stdout logs")

    inspect_cmd = sub.add_parser("inspect", help="Inspect ReAct & CoT traces from a saved run")
    inspect_cmd.add_argument("run_dir", help="Path to runs/<timestamp>_<scenario> directory")
    inspect_cmd.add_argument("--agent", default=None, help="Filter by agent_id (e.g. fisher_1)")
    inspect_cmd.add_argument("--season", type=int, default=None, help="Filter by season number")
    inspect_cmd.add_argument(
        "--no-raw-thinking",
        action="store_true",
        help="Hide model raw_thinking and display structured ReAct thoughts only",
    )

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    load_dotenv_file()
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)

    if args.command == "run":
        provider_override = "mock" if args.mock else None
        scenario = load_scenario(args.scenario, provider_override=provider_override)
        if args.seasons is not None:
            scenario = replace(scenario, seasons=args.seasons)
        if args.pool is not None:
            scenario = replace(scenario, pool=replace(scenario.pool, initial_stock=args.pool))
        if args.negotiation_mode is not None:
            scenario = replace(scenario, negotiation_mode=args.negotiation_mode)

        printer = (lambda _: None) if args.quiet else print
        runner = SimulationRunner(
            scenario=scenario,
            runs_dir=Path(args.runs_dir),
            use_mock_llm=args.mock,
            printer=printer,
        )
        summary = asyncio.run(runner.run())
        if args.quiet:
            print(f"{summary.run_dir} | seasons={summary.seasons_completed} | final_pool={summary.final_pool}")
        return 0

    if args.command == "inspect":
        output = format_trace_inspection(
            run_dir=Path(args.run_dir),
            agent_id=args.agent,
            season=args.season,
            show_raw_thinking=not args.no_raw_thinking,
        )
        print(output)
        return 0

    parser.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
