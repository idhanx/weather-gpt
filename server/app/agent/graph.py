"""The LangGraph agent.

    prepare -> model <-> tools
                 |  \\
                 |   fallback (failed check, model error, timeout, too many rounds)
                 |  /
               finish

Nodes push events to the client through the custom stream. Only finished turns are saved: working messages and
tool data are dropped in `finish`, so an old forecast can never be reused as a fact in a later turn.
"""

import asyncio
import json
import logging
from collections.abc import AsyncIterator
from contextlib import aclosing
from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import lru_cache
from typing import Any, Literal, TypedDict

from langchain_core.messages import AIMessage, AnyMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.messages.ai import AIMessageChunk
from langchain_core.messages.utils import message_chunk_to_message
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime

from app.agent import tools
from app.agent.checker import Checker, split_sentences
from app.agent.prompts import LANG, SYSTEM, Rejected, fallback
from app.config import get_settings
from app.db.session import sessions
from app.providers.chat_models import build_model
from app.services import alerts

log = logging.getLogger(__name__)
KEEP_TURNS = 20  # saved per conversation
PROMPT_TURNS = 5  # shown to the model
EARLIER = (
    "\n\nEarlier turns of this conversation follow, each with the time it was asked. Weather and alerts have changed "
    "since then: use them only to understand what the user means, and call tools again for every fact."
)
GOOD_STOPS = {"stop", "end_turn", "tool_use"}


class State(TypedDict, total=False):
    turns: list[dict]  # saved: question, answer, at, fallback
    question: str
    history: list[dict]  # sent by clients that have no saved conversation
    messages: list[AnyMessage]
    rounds: int
    said: str
    failure: str | None


@dataclass
class Turn:
    """Live objects for one turn. Passed as graph context, so they are never saved."""

    tools: tools.Context
    check: Checker
    here: tools.Location | None
    deadline: float
    started: float
    sent_alerts: set[str] = field(default_factory=set)
    sent_cards: int = 0


async def prepare(state: State, runtime: Runtime[Turn]) -> State:
    t, emit = runtime.context, runtime.stream_writer
    alert_text = ""
    if t.here:
        async with sessions()() as db:
            r = await alerts.alerts_at(db, t.here.lat, t.here.lon, t.tools.lang)
        # Sent whatever the model does, and whether or not the user asked.
        emit(("alert", {"place": t.here.name, **r}))
        t.sent_alerts |= {a["id"] for a in r["alerts"]}
        summary = tools.alert_summary(t.here.name, r)
        t.check.add(summary)
        alert_text = "Alert data for the user's location: " + json.dumps(summary, ensure_ascii=False)
    system = SYSTEM.format(
        lang=LANG.get(t.tools.lang, "English"),
        now=f"{t.tools.now:%A %d %B %Y, %H:%M} IST",
        place=t.here.name if t.here else "unknown (ask for a place)",
        alerts=alert_text,
    )
    earlier: list[AnyMessage] = []
    for x in state.get("turns", [])[-PROMPT_TURNS:]:
        asked = datetime.fromisoformat(x["at"]).astimezone(tools.IST)
        earlier += [HumanMessage(f"[{asked:%d %b %Y, %H:%M}] {x['question']}"), AIMessage(x["answer"])]
    if earlier:
        system += EARLIER
    else:
        kinds = {"user": HumanMessage, "assistant": AIMessage}
        earlier = [kinds[h["role"]](h["content"]) for h in state["history"]]
    return {"messages": [SystemMessage(system), *earlier, HumanMessage(state["question"])]}


def _problem(m: AIMessageChunk | None) -> str | None:
    """Why a finished model message cannot be used, if it cannot."""
    if m is None:
        return "no response"
    stop = m.response_metadata.get("done_reason") or m.response_metadata.get("stop_reason")
    if stop and stop not in GOOD_STOPS:
        return f"stopped: {stop}"
    return "unparseable tool input" if m.invalid_tool_calls else None


async def call_model(state: State, runtime: Runtime[Turn]) -> State:
    t, emit = runtime.context, runtime.stream_writer
    said, buffer, whole = state["said"], "", None

    def say(s: str) -> None:
        nonlocal said
        if why := t.check.problem(s):
            raise Rejected(why)
        said += s
        emit(("token", {"text": s}))

    try:
        async with asyncio.timeout_at(t.deadline), aclosing(build_model().astream(state["messages"])) as chunks:
            async for chunk in chunks:
                whole = chunk if whole is None else whole + chunk
                ready, buffer = split_sentences(buffer + chunk.text)
                for s in ready:
                    say(s)
        if why := _problem(whole):
            return {"said": said, "failure": f"llm: {why}"}
        if buffer.strip():
            say(buffer + ("\n" if whole.tool_calls else ""))
    except Rejected as e:
        return {"said": said, "failure": f"rejected: {e}"}
    except TimeoutError:
        return {"said": said, "failure": "llm: timeout"}
    except Exception as e:  # each connector raises its own types; all of them mean "answer from the data"
        log.warning("model call failed: %s: %s", type(e).__name__, str(e)[:300])
        return {"said": said, "failure": f"llm: {type(e).__name__}"}

    failure = None
    if whole.tool_calls and state["rounds"] >= get_settings().max_tool_rounds:
        failure = "llm: too many tool rounds"
    elif not whole.tool_calls and not said.strip():
        failure = "llm: empty answer"
    return {"messages": [*state["messages"], message_chunk_to_message(whole)], "said": said, "failure": failure}


async def run_tools(state: State, runtime: Runtime[Turn]) -> State:
    t, emit = runtime.context, runtime.stream_writer
    calls = state["messages"][-1].tool_calls
    emit(("status", {"tools": [c["name"] for c in calls]}))
    try:
        async with asyncio.timeout_at(t.deadline):
            done = await asyncio.gather(*(tools.run(t.tools, c["name"], c["args"]) for c in calls))
    except TimeoutError:
        return {"failure": "tools: timeout"}
    for _, data in t.tools.results:
        t.check.add(data)
    for card in t.tools.cards[t.sent_cards :]:
        emit(("card", card))
    t.sent_cards = len(t.tools.cards)
    # Alerts for any place the answer is about reach the user even if the model leaves them out.
    extra = [a for i, a in t.tools.alerts.items() if i not in t.sent_alerts]
    if extra:
        emit(("alert", {"alerts": extra}))
        t.sent_alerts |= {a["id"] for a in extra}
    replies = [
        ToolMessage(content=text, tool_call_id=c["id"], name=c["name"], status="error" if err else "success")
        for c, (text, err) in zip(calls, done, strict=True)
    ]
    return {"messages": [*state["messages"], *replies], "rounds": state["rounds"] + 1}


async def answer_from_data(state: State, runtime: Runtime[Turn]) -> State:
    t, emit = runtime.context, runtime.stream_writer
    log.warning("chat fallback (%s)", state["failure"])
    said = fallback(t.tools)
    if t.here and not t.tools.cards:
        # The model failed before fetching anything: still give the forecast for the user's own place.
        await tools.run(t.tools, "get_forecast", {"location_id": "here", "days": 2})
        if t.tools.cards:
            said += "\n" + fallback(t.tools)
            emit(("card", t.tools.cards[-1]))
    # "replace" tells the app to discard anything already shown for this turn.
    emit(("replace", {"text": said}))
    return {"said": said}


async def finish(state: State, runtime: Runtime[Turn]) -> State:
    t, emit = runtime.context, runtime.stream_writer
    failed = state["failure"] is not None
    emit(("sources", {"items": list(t.tools.sources.values())}))
    log.info(
        "chat engine=graph lang=%s outcome=%s tools=%s ms=%d",
        t.tools.lang,
        state["failure"] or "ok",
        [n for n, _ in t.tools.results],
        (asyncio.get_running_loop().time() - t.started) * 1000,
    )
    emit(("done", {"text": state["said"], "fallback": failed}))
    turn = {
        "question": state["question"],
        "answer": state["said"],
        "at": datetime.now(UTC).isoformat(timespec="seconds"),
        "fallback": failed,
    }
    return {
        "turns": [*state.get("turns", []), turn][-KEEP_TURNS:],
        "question": "", "history": [], "messages": [], "said": "", "failure": None, "rounds": 0,
    }  # fmt: skip


def after_model(state: State) -> Literal["tools", "fallback", "finish"]:
    if state["failure"]:
        return "fallback"
    return "tools" if state["messages"][-1].tool_calls else "finish"


def after_tools(state: State) -> Literal["model", "fallback"]:
    return "fallback" if state["failure"] else "model"


@lru_cache(maxsize=4)
def build(saver: BaseCheckpointSaver | None = None):
    g = StateGraph(State, context_schema=Turn)
    g.add_node("prepare", prepare)
    g.add_node("model", call_model)
    g.add_node("tools", run_tools)
    g.add_node("fallback", answer_from_data)
    g.add_node("finish", finish)
    g.add_edge(START, "prepare")
    g.add_edge("prepare", "model")
    g.add_conditional_edges("model", after_model)
    g.add_conditional_edges("tools", after_tools)
    g.add_edge("fallback", "finish")
    g.add_edge("finish", END)
    return g.compile(checkpointer=saver)


async def answer(
    question: str,
    history: list[dict],
    lang: str,
    here: tools.Location | None,
    thread: str | None = None,
    saver: BaseCheckpointSaver | None = None,
) -> AsyncIterator[tuple[str, Any]]:
    """Yield (event, data) pairs for one user turn, saving it when a thread and saver are given."""
    s, now = get_settings(), asyncio.get_running_loop().time()
    ctx = tools.Context(lang=lang, now=datetime.now(tools.IST))
    if here:
        ctx.locations["here"] = here
    turn = Turn(ctx, Checker(question), here, deadline=now + s.llm_timeout_s, started=now)
    config: dict = {"recursion_limit": 2 * s.max_tool_rounds + 10}
    save: dict = {}
    if thread and saver:
        config["configurable"] = {"thread_id": thread}
        save["durability"] = "exit"  # one write per finished turn; an aborted turn saves no answer
    start: State = {
        "question": question, "history": history, "messages": [], "rounds": 0, "said": "", "failure": None,
    }  # fmt: skip
    graph, finished = build(saver if save else None), False
    try:
        async with aclosing(graph.astream(start, config, context=turn, stream_mode="custom", **save)) as events:
            async for name, data in events:
                finished = finished or name == "done"
                yield name, data
    except Exception:
        if not finished:
            raise
        log.exception("answer sent but the conversation was not saved")


async def saved_turns(thread: str, saver: BaseCheckpointSaver) -> list[dict]:
    snap = await build(saver).aget_state({"configurable": {"thread_id": thread}})
    return snap.values.get("turns", [])
