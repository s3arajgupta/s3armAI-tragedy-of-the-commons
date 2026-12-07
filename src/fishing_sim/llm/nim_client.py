"""OpenAI-compatible client for NVIDIA NIM and local 14B servers (Ollama / llama.cpp)."""

from __future__ import annotations

import asyncio
import ipaddress
import time
from typing import Any
from urllib.parse import urlparse

import httpx

from fishing_sim.config.workflow_loader import LLMConfig
from fishing_sim.llm.base import LLMMessage, LLMResponse, extract_json_object, split_think_tags


def _is_local_url(url: str) -> bool:
    """Return True for loopback or RFC1918 private hosts so local Ollama bypasses HTTP_PROXY."""
    host = (urlparse(url).hostname or "").strip().lower()
    if host in {"localhost", "127.0.0.1", "::1"}:
        return True
    try:
        ip = ipaddress.ip_address(host)
        return ip.is_loopback or ip.is_private
    except ValueError:
        return False


class NvidiaNIMError(RuntimeError):
    """Raised when an NIM or OpenAI-compatible chat completion request fails."""


class NvidiaNIMClient:
    """Async OpenAI-compatible chat client supporting NIM reasoning controls and local servers."""

    def __init__(
        self,
        config: LLMConfig,
        client: httpx.AsyncClient | None = None,
        semaphore: asyncio.Semaphore | None = None,
    ) -> None:
        self.config = config
        self._owns_client = client is None
        resolved_url = config.resolve_base_url()
        self._http = client or httpx.AsyncClient(
            timeout=config.timeout_seconds,
            trust_env=not _is_local_url(resolved_url),
        )
        self._semaphore = semaphore

    async def close(self) -> None:
        if self._owns_client:
            await self._http.aclose()

    async def complete(
        self,
        messages: list[LLMMessage],
        *,
        enable_thinking_override: bool | None = None,
        reasoning_budget_override: int | None = None,
        max_tokens_override: int | None = None,
    ) -> LLMResponse:
        """Send chat completion request and separate native CoT (<think> / reasoning_content) from JSON."""
        base_url = self.config.resolve_base_url()
        api_key = self.config.resolve_api_key()
        is_cloud_nim = self.config.provider == "nvidia_nim" and "integrate.api.nvidia.com" in base_url
        if is_cloud_nim and not api_key:
            raise NvidiaNIMError(
                f"Missing NVIDIA NIM API key: set {self.config.api_key_env} (or NVIDIA_API_KEY) in environment or .env"
            )

        url = f"{base_url.rstrip('/')}/chat/completions"
        headers: dict[str, str] = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"

        max_tokens = self.config.max_tokens if max_tokens_override is None else max_tokens_override
        payload: dict[str, Any] = {
            "model": self.config.model,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "temperature": self.config.temperature,
            "top_p": self.config.top_p,
            "max_tokens": max_tokens,
        }

        if self.config.provider == "nvidia_nim":
            use_thinking = self.config.enable_thinking if enable_thinking_override is None else enable_thinking_override
            reasoning_budget = (
                self.config.reasoning_budget if reasoning_budget_override is None else reasoning_budget_override
            )
            if use_thinking and reasoning_budget >= max_tokens:
                reasoning_budget = max(256, max_tokens // 2)

            if use_thinking:
                # Top-level NIM chat template fields (equivalent to OpenAI SDK extra_body).
                payload["chat_template_kwargs"] = {"enable_thinking": True}
                payload["reasoning_budget"] = reasoning_budget
            else:
                payload["chat_template_kwargs"] = {"enable_thinking": False}

        start = time.perf_counter()
        if self._semaphore is not None:
            async with self._semaphore:
                data = await self._post_with_retries(url, headers, payload)
        else:
            data = await self._post_with_retries(url, headers, payload)
        latency_ms = round((time.perf_counter() - start) * 1000.0, 2)

        choices = data.get("choices") or []
        if not choices:
            raise NvidiaNIMError(f"Model endpoint returned no choices for {self.config.model!r}: {data}")

        choice = choices[0]
        message = choice.get("message") or {}
        raw_content = str(message.get("content") or "")
        explicit_reasoning = message.get("reasoning_content") or message.get("reasoning")
        if explicit_reasoning is not None:
            explicit_reasoning = str(explicit_reasoning)

        cleaned_content, raw_thinking = split_think_tags(raw_content, explicit_reasoning)
        parsed = extract_json_object(cleaned_content)

        usage = data.get("usage") or {}
        comp_details = usage.get("completion_tokens_details") or {}
        return LLMResponse(
            content=cleaned_content,
            raw_thinking=raw_thinking,
            parsed_json=parsed,
            model=str(data.get("model") or self.config.model),
            finish_reason=str(choice.get("finish_reason") or ""),
            prompt_tokens=int(usage.get("prompt_tokens") or 0),
            completion_tokens=int(usage.get("completion_tokens") or 0),
            reasoning_tokens=int(comp_details.get("reasoning_tokens") or 0),
            latency_ms=latency_ms,
        )

    async def _post_with_retries(
        self,
        url: str,
        headers: dict[str, str],
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        last_error: Exception | None = None
        for attempt in range(self.config.max_retries + 1):
            try:
                resp = await self._http.post(url, headers=headers, json=payload)
            except httpx.HTTPError as exc:
                last_error = exc
                if attempt >= self.config.max_retries:
                    break
                await asyncio.sleep(min(20.0, 1.5 * (2**attempt)))
                continue

            if resp.status_code == 200:
                return dict(resp.json())

            retryable = resp.status_code in {429, 500, 502, 503, 504}
            if not retryable or attempt >= self.config.max_retries:
                raise NvidiaNIMError(f"HTTP {resp.status_code} from {url}: {resp.text[:500]}")

            retry_after = resp.headers.get("Retry-After")
            delay = float(retry_after) if retry_after and retry_after.isdigit() else min(30.0, 2.0 * (2**attempt))
            await asyncio.sleep(delay)

        raise NvidiaNIMError(f"Request to {url} failed after retries: {last_error}")
