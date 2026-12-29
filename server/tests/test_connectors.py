"""What the LangChain connectors really send and accept, checked against a local HTTP server."""

import asyncio
import json
from contextlib import asynccontextmanager

import pytest
from langchain_core.messages import AIMessageChunk, HumanMessage, SystemMessage, ToolMessage
from pydantic import SecretStr

from app.agent.graph import _problem
from app.config import get_settings
from app.providers.chat_models import build_model
from tests.test_providers import claude_stream


@asynccontextmanager
async def server(content_type, *replies):
    seen, left = [], iter(replies)

    async def handle(reader, writer):
        head = (await reader.readuntil(b"\r\n\r\n")).decode().lower()
        size = int(head.split("content-length: ")[1].split("\r\n")[0])
        seen.append((head, json.loads(await reader.readexactly(size))))
        status, body = next(left)
        writer.write(
            f"HTTP/1.1 {status} X\r\nContent-Type: {content_type}\r\nContent-Length: {len(body.encode())}\r\n"
            f"Connection: close\r\n\r\n{body}".encode()
        )
        await writer.drain()
        writer.close()

    s = await asyncio.start_server(handle, "127.0.0.1", 0)
    try:
        yield f"http://127.0.0.1:{s.sockets[0].getsockname()[1]}", seen
    finally:
        s.close()


@pytest.fixture(autouse=True)
def fresh():
    build_model.cache_clear()
    yield
    build_model.cache_clear()


async def run(messages) -> AIMessageChunk:
    whole = None
    async for c in build_model().astream(messages):
        whole = c if whole is None else whole + c
    return whole


ASK = [SystemMessage("sys"), HumanMessage("rain?")]


async def test_ollama(monkeypatch):
    call = {"function": {"name": "get_forecast", "arguments": {"location_id": "here"}}}

    def lines(*x):
        return "\n".join(json.dumps({"model": "m", "created_at": "2026-12-24T00:00:00Z", **d}) for d in x)

    replies = [
        (200, lines({"message": {"role": "assistant", "content": "", "thinking": "hmm", "tool_calls": [call]}},
                    {"message": {"role": "assistant", "content": ""}, "done": True, "done_reason": "stop"})),
        (200, lines({"message": {"role": "assistant", "content": "Yes."}},
                    {"message": {"role": "assistant", "content": ""}, "done": True, "done_reason": "length"})),
        (500, '{"error": "x"}'),
    ]  # fmt: skip
    async with server("application/x-ndjson", *replies) as (url, seen):
        monkeypatch.setattr(get_settings(), "ollama_url", url)
        first = await run(ASK)
        assert first.text == "" and _problem(first) is None  # reasoning is not part of the answer
        (c,) = first.tool_calls
        assert (c["name"], c["args"]) == ("get_forecast", {"location_id": "here"})
        second = await run([*ASK, first, ToolMessage("{}", tool_call_id=c["id"], name=c["name"])])
        assert second.text == "Yes." and _problem(second) == "stopped: length"
        with pytest.raises(Exception, match="x"):
            await run(ASK)
    body = seen[1][1]
    assert [m["role"] for m in body["messages"]] == ["system", "user", "assistant", "tool"]
    assert body["think"] is True and body["options"]["num_predict"] == 2000 and len(body["tools"]) == 9


async def test_claude(monkeypatch):
    s = get_settings()
    tool = {"type": "tool_use", "id": "tu_1", "name": "get_forecast", "input": {}}
    words = {"type": "text", "text": ""}
    replies = [
        (200, claude_stream(tool, {"type": "input_json_delta", "partial_json": '{"location_id": "here"}'}, "tool_use")),
        (200, claude_stream(words, {"type": "text_delta", "text": "Yes."}, "end_turn")),
        (200, claude_stream(words, {"type": "text_delta", "text": "No"}, "refusal")),
    ]
    async with server("text/event-stream", *replies) as (url, seen):
        monkeypatch.setenv("ANTHROPIC_BASE_URL", url)
        monkeypatch.setattr(s, "llm_provider", "anthropic")
        monkeypatch.setattr(s, "anthropic_api_key", SecretStr("test"))
        first = await run(ASK)
        (c,) = first.tool_calls
        assert (c["id"], c["args"]) == ("tu_1", {"location_id": "here"}) and _problem(first) is None
        second = await run([*ASK, first, ToolMessage("{}", tool_call_id="tu_1")])
        assert second.text == "Yes." and _problem(second) is None
        assert _problem(await run(ASK)) == "stopped: refusal"
    head, body = seen[1]
    assert body["model"] == "claude-opus-5-6" and body["max_tokens"] == 16000
    assert body["fallbacks"] == "default" and "server-side-fallback-2026-07-01" in head
    assert body["output_config"] == {"effort": "low"} and not {"temperature", "tool_choice"} & body.keys()
    assert body["messages"][-1]["content"][0]["tool_use_id"] == "tu_1"
    assert len(body["tools"]) == 9 and body["tools"][0]["eager_input_streaming"] is True
