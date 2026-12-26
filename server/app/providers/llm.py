"""LLM providers. A session owns its native transcript for one user turn and only appends to it."""

import json
import logging
from collections.abc import AsyncIterator
from dataclasses import dataclass
from functools import lru_cache
from typing import Protocol

import httpx

from app.config import get_settings

log = logging.getLogger(__name__)


class LLMError(Exception):
    pass


@dataclass
class ToolCall:
    id: str
    name: str
    args: dict


@dataclass
class ToolResult:
    call: ToolCall
    content: str
    is_error: bool = False


class Session(Protocol):
    def step(self, results: list[ToolResult] | None = None) -> AsyncIterator[str | ToolCall]:
        """Run one model call. Yields text as it streams, then any tool calls."""
        ...


class AnthropicSession:
    def __init__(self, client, system: str, history: list[dict], tools: list[dict]):
        self.client, self.system = client, system
        self.messages: list[dict] = list(history)
        self.tools = [
            {
                "name": t["name"],
                "description": t["description"],
                "input_schema": t["schema"],
                "eager_input_streaming": True,  # inputs are validated in tools.run()
            }
            for t in tools
        ]

    async def step(self, results: list[ToolResult] | None = None) -> AsyncIterator[str | ToolCall]:
        import anthropic

        if results:
            self.messages.append(
                {
                    "role": "user",
                    "content": [
                        {"type": "tool_result", "tool_use_id": r.call.id, "content": r.content, "is_error": r.is_error}
                        for r in results
                    ],
                }
            )
        s = get_settings()
        try:
            async with self.client.beta.messages.stream(
                model=s.anthropic_model,
                max_tokens=16000,
                system=self.system,
                messages=self.messages,
                tools=self.tools,
                output_config={"effort": s.anthropic_effort},
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
            ) as stream:
                async for text in stream.text_stream:
                    yield text
                final = await stream.get_final_message()
        except anthropic.RateLimitError as e:
            raise LLMError("rate limited") from e
        except anthropic.APIStatusError as e:
            raise LLMError(f"HTTP {e.status_code}") from e
        except anthropic.APIConnectionError as e:
            raise LLMError("connection failed") from e
        except ValueError as e:
            raise LLMError("unparseable tool input") from e
        self.messages.append({"role": "assistant", "content": final.content})
        if final.stop_reason == "tool_use":
            for b in final.content:
                if b.type == "tool_use":
                    yield ToolCall(b.id, b.name, b.input if isinstance(b.input, dict) else {})
        elif final.stop_reason != "end_turn":
            raise LLMError(f"stopped: {final.stop_reason}")


class OllamaSession:
    def __init__(self, client: httpx.AsyncClient, system: str, history: list[dict], tools: list[dict]):
        self.client = client
        self.messages: list[dict] = [{"role": "system", "content": system}, *history]
        self.tools = [
            {
                "type": "function",
                "function": {"name": t["name"], "description": t["description"], "parameters": t["schema"]},
            }
            for t in tools
        ]

    async def step(self, results: list[ToolResult] | None = None) -> AsyncIterator[str | ToolCall]:
        s = get_settings()
        for r in results or []:
            self.messages.append({"role": "tool", "tool_name": r.call.name, "content": r.content})
        body = {
            "model": s.ollama_model,
            "messages": self.messages,
            "tools": self.tools,
            "stream": True,
            "think": s.ollama_think,
            "options": {"temperature": 0, "num_ctx": 8192, "num_predict": 2000},
        }
        text, calls, done = "", [], {}
        try:
            async with self.client.stream("POST", f"{s.ollama_url}/api/chat", json=body) as r:
                if r.status_code != 200:
                    raise LLMError(f"ollama HTTP {r.status_code}: {(await r.aread())[:200]!r}")
                async for line in r.aiter_lines():
                    if not line:
                        continue
                    d = json.loads(line)
                    if d.get("error"):
                        raise LLMError(f"ollama: {d['error']}")
                    m = d.get("message", {})
                    calls += m.get("tool_calls") or []
                    if m.get("content"):
                        text += m["content"]
                        yield m["content"]
                    if d.get("done"):
                        done = d
        except (httpx.HTTPError, json.JSONDecodeError) as e:
            raise LLMError(f"ollama: {type(e).__name__}") from e
        if done.get("done_reason") == "length":
            raise LLMError("ollama: answer truncated")
        self.messages.append({"role": "assistant", "content": text} | ({"tool_calls": calls} if calls else {}))
        for i, c in enumerate(calls):
            args = c["function"].get("arguments")
            yield ToolCall(
                f"call_{len(self.messages)}_{i}", c["function"]["name"], args if isinstance(args, dict) else {}
            )


@lru_cache
def _anthropic():
    import anthropic

    s = get_settings()
    key = s.anthropic_api_key.get_secret_value() if s.anthropic_api_key else None
    return anthropic.AsyncAnthropic(api_key=key or None, timeout=s.llm_timeout_s, max_retries=1)


@lru_cache
def _ollama() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=httpx.Timeout(get_settings().llm_timeout_s, connect=5))


def start_session(system: str, history: list[dict], tools: list[dict]) -> Session:
    if get_settings().llm_provider == "anthropic":
        return AnthropicSession(_anthropic(), system, history, tools)
    return OllamaSession(_ollama(), system, history, tools)
