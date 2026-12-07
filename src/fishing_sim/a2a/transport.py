"""In-process A2A transport enforcing serialized boundary isolation and wire logging."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from typing import Any, Callable, Protocol
import uuid

from fishing_sim.a2a.models import A2AMessage, A2ATaskRequest, A2ATaskResponse, AgentCard


class AgentEndpoint(Protocol):
    """Protocol implemented by isolated A2A fisher agents."""

    @property
    def agent_id(self) -> str: ...

    def get_agent_card(self) -> AgentCard: ...

    async def handle_task(self, rpc_request: dict[str, Any]) -> dict[str, Any]: ...


WireObserver = Callable[[dict[str, Any]], None]


class InProcessA2ATransport:
    """A2A message transport that isolates agents behind JSON-serialized RPC boundaries."""

    def __init__(self, wire_observer: WireObserver | None = None) -> None:
        self._endpoints: dict[str, AgentEndpoint] = {}
        self._wire_observer = wire_observer

    def register(self, endpoint: AgentEndpoint) -> None:
        if endpoint.agent_id in self._endpoints:
            raise ValueError(f"Agent {endpoint.agent_id!r} is already registered")
        self._endpoints[endpoint.agent_id] = endpoint

    def list_agent_cards(self) -> dict[str, AgentCard]:
        return {agent_id: ep.get_agent_card() for agent_id, ep in self._endpoints.items()}

    async def send_task(
        self,
        recipient_id: str,
        session_id: str,
        data: dict[str, Any],
        text: str | None = None,
        task_id: str | None = None,
    ) -> A2ATaskResponse:
        """Send an isolated A2A `tasks/send` envelope and return the parsed response."""
        endpoint = self._endpoints.get(recipient_id)
        if endpoint is None:
            raise KeyError(f"No A2A endpoint registered for {recipient_id!r}")

        request = A2ATaskRequest(
            task_id=task_id or f"task_{uuid.uuid4().hex[:10]}",
            session_id=session_id,
            message=A2AMessage.with_data(role="user", data=data, text=text),
        )
        # Round-trip JSON serialization guarantees zero shared mutable object references.
        serialized_req = json.loads(json.dumps(request.to_rpc_dict()))
        self._emit_wire("request", recipient_id, serialized_req)

        raw_response = await endpoint.handle_task(serialized_req)
        serialized_resp = json.loads(json.dumps(raw_response))
        self._emit_wire("response", recipient_id, serialized_resp)

        return A2ATaskResponse.from_rpc_dict(serialized_resp)

    def _emit_wire(self, direction: str, agent_id: str, envelope: dict[str, Any]) -> None:
        if self._wire_observer is None:
            return
        self._wire_observer(
            {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "direction": direction,
                "agent_id": agent_id,
                "envelope": envelope,
            }
        )
