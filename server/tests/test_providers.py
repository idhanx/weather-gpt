"""Wire-format tests for the LLM providers, using recorded-shape streams instead of a live model."""

import json

import anthropic
import httpx
import httpx2  # the Anthropic SDK's HTTP client
import pytest

from app.agent.tools import SPECS
from app.providers import llm


async def collect(session, results=None):
    return [p async for p in session.step(results)]


async def test_ollama_tool_round_trip():
    bodies = []

    def handler(req):
        bodies.append(json.loads(req.content))
        if len(bodies) == 1:
            call = {"function": {"name": "get_forecast", "arguments": {"location_id": "here"}}}
            lines = [
                {"message": {"content": "", "tool_calls": [call]}},
                {"message": {}, "done": True},
            ]
        else:
            lines = [{"message": {"content": "Yes."}}, {"message": {}, "done": True, "done_reason": "stop"}]
        return httpx.Response(200, text="\n".join(map(json.dumps, lines)))

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    s = llm.OllamaSession(client, "sys", [{"role": "user", "content": "rain?"}], SPECS)
    (call,) = await collect(s)
    assert (call.name, call.args) == ("get_forecast", {"location_id": "here"})
    assert await collect(s, [llm.ToolResult(call, "{}")]) == ["Yes."]
    assert [m["role"] for m in bodies[1]["messages"]] == ["system", "user", "assistant", "tool"]


async def test_ollama_truncation_and_outage():
    def cut(_):
        return httpx.Response(
            200, text=json.dumps({"message": {"content": "Ra"}, "done": True, "done_reason": "length"})
        )

    for h in (cut, lambda _: httpx.Response(500, text="x")):
        with pytest.raises(llm.LLMError):
            await collect(llm.OllamaSession(httpx.AsyncClient(transport=httpx.MockTransport(h)), "", [], SPECS))


def sse(*events):
    return "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events)


def claude_stream(block, delta, stop):
    msg = {"id": "msg_1", "type": "message", "role": "assistant", "model": "m", "content": [], "stop_reason": None,
           "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1}}  # fmt: skip
    return sse(
        {"type": "message_start", "message": msg},
        {"type": "content_block_start", "index": 0, "content_block": block},
        {"type": "content_block_delta", "index": 0, "delta": delta},
        {"type": "content_block_stop", "index": 0},
        {"type": "message_delta", "delta": {"stop_reason": stop, "stop_sequence": None}, "usage": {"output_tokens": 5}},
        {"type": "message_stop"},
    )


async def test_claude_request_and_tool_round_trip():
    tool = {"type": "tool_use", "id": "tu_1", "name": "get_forecast", "input": {}}
    text = {"type": "text", "text": ""}
    replies = [
        claude_stream(tool, {"type": "input_json_delta", "partial_json": '{"location_id": "here"}'}, "tool_use"),
        claude_stream(text, {"type": "text_delta", "text": "Yes."}, "end_turn"),
        claude_stream(text, {"type": "text_delta", "text": "No"}, "refusal"),
    ]
    seen = []

    def handler(req):
        seen.append((dict(req.headers), json.loads(req.content)))
        return httpx2.Response(200, text=replies[len(seen) - 1], headers={"content-type": "text/event-stream"})

    client = anthropic.AsyncAnthropic(
        api_key="test", max_retries=0, http_client=httpx2.AsyncClient(transport=httpx2.MockTransport(handler))
    )
    s = llm.AnthropicSession(client, "sys", [{"role": "user", "content": "rain?"}], SPECS)
    (call,) = await collect(s)
    assert (call.id, call.args) == ("tu_1", {"location_id": "here"})
    assert await collect(s, [llm.ToolResult(call, "{}")]) == ["Yes."]
    headers, body = seen[1]
    assert body["fallbacks"] == "default" and "server-side-fallback-2026-07-01" in headers["anthropic-beta"]
    assert body["output_config"] == {"effort": "low"} and "temperature" not in body
    assert body["messages"][-1]["content"][0]["tool_use_id"] == "tu_1"
    with pytest.raises(llm.LLMError):  # a refusal must fall back to data, not pass as an answer
        await collect(s)
