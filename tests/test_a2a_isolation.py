"""Tests verifying strict A2A boundary isolation and zero shared-state leakage."""

from __future__ import annotations

import asyncio
from typing import Any

from fishing_sim.a2a.models import AgentCard
from fishing_sim.a2a.transport import InProcessA2ATransport


class _DummyIsolatedAgent:
    def __init__(self, aid: str) -> None:
        self.aid = aid
        self.received_payloads: list[dict[str, Any]] = []

    @property
    def agent_id(self) -> str:
        return self.aid

    def get_agent_card(self) -> AgentCard:
        return AgentCard(agent_id=self.aid, name=self.aid, description="test", url=f"a2a://inprocess/{self.aid}")

    async def handle_task(self, rpc_request: dict[str, Any]) -> dict[str, Any]:
        params = rpc_request["params"]
        data = params["message"]["parts"][-1]["data"]
        # Mutate the received dict in place to confirm sender's dict is completely isolated.
        data["nested"]["mutated_by_agent"] = True
        self.received_payloads.append(data)
        return {
            "jsonrpc": "2.0",
            "id": rpc_request["id"],
            "result": {
                "id": params["id"],
                "status": {"state": "completed"},
                "artifacts": [{"parts": [{"kind": "data", "data": {"ok": True, "echo": self.aid}}]}],
            },
        }


def test_in_process_a2a_deep_serialization_and_wire_logging() -> None:
    wire: list[dict[str, Any]] = []
    transport = InProcessA2ATransport(wire_observer=wire.append)
    a1 = _DummyIsolatedAgent("fisher_1")
    transport.register(a1)

    outbound = {"season": 1, "nested": {"fish_pool": 100}}
    resp = asyncio.run(transport.send_task("fisher_1", "sess_1", outbound))

    # Agent's in-place mutation must not affect the caller's outbound dict.
    assert "mutated_by_agent" not in outbound["nested"]
    assert a1.received_payloads[0]["nested"]["mutated_by_agent"] is True
    assert resp.artifact_data == {"ok": True, "echo": "fisher_1"}
    assert [entry["direction"] for entry in wire] == ["request", "response"]
