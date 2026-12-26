import asyncio
import json
import logging
import time
from collections.abc import AsyncIterator
from datetime import datetime

from app.agent import tools
from app.agent.checker import Checker, split_sentences
from app.agent.prompts import LANG, SYSTEM, Rejected, fallback
from app.config import get_settings
from app.db.session import sessions
from app.providers.llm import LLMError, ToolCall, ToolResult, start_session
from app.services import alerts

log = logging.getLogger(__name__)


async def answer(
    question: str, history: list[dict], lang: str, here: tools.Location | None
) -> AsyncIterator[tuple[str, dict]]:
    """Yield (event, data) pairs for one user turn."""
    t0 = time.monotonic()
    ctx = tools.Context(lang=lang, now=datetime.now(tools.IST))
    check = Checker(question)
    alert_text = ""
    if here:
        ctx.locations["here"] = here
        async with sessions()() as db:
            r = await alerts.alerts_at(db, here.lat, here.lon, lang)
        # Sent whatever the model does, and whether or not the user asked.
        yield "alert", {"place": here.name, **r}
        sent_alerts = {a["id"] for a in r["alerts"]}
        summary = tools.alert_summary(here.name, r)
        check.add(summary)
        alert_text = "Alert data for the user's location: " + json.dumps(summary, ensure_ascii=False)
    else:
        sent_alerts = set()

    system = SYSTEM.format(
        lang=LANG.get(lang, "English"),
        now=f"{ctx.now:%A %d %B %Y, %H:%M} IST",
        place=here.name if here else "unknown (ask for a place)",
        alerts=alert_text,
    )
    session = start_session(system, [*history, {"role": "user", "content": question}], tools.SPECS)
    said, sent_cards, outcome = "", 0, "ok"
    results: list[ToolResult] | None = None
    try:
        async with asyncio.timeout(get_settings().llm_timeout_s):
            for _ in range(get_settings().max_tool_rounds + 1):
                buffer, calls = "", []
                async for part in session.step(results):
                    if isinstance(part, ToolCall):
                        calls.append(part)
                        continue
                    ready, buffer = split_sentences(buffer + part)
                    for s in ready:
                        if why := check.problem(s):
                            raise Rejected(why)
                        said += s
                        yield "token", {"text": s}
                if buffer.strip():
                    if why := check.problem(buffer):
                        raise Rejected(why)
                    tail = buffer + ("\n" if calls else "")
                    said += tail
                    yield "token", {"text": tail}
                if not calls:
                    break
                yield "status", {"tools": [c.name for c in calls]}
                done = await asyncio.gather(*(tools.run(ctx, c.name, c.args) for c in calls))
                results = [ToolResult(c, text, err) for c, (text, err) in zip(calls, done, strict=True)]
                for _, data in ctx.results:
                    check.add(data)
                for card in ctx.cards[sent_cards:]:
                    yield "card", card
                sent_cards = len(ctx.cards)
                extra = [a for i, a in ctx.alerts.items() if i not in sent_alerts]
                if extra:
                    yield "alert", {"alerts": extra}
                    sent_alerts |= {a["id"] for a in extra}
            else:
                raise LLMError("too many tool rounds")
        if not said.strip():
            raise LLMError("empty answer")
    except Rejected as e:
        outcome = f"rejected: {e}"
    except (LLMError, TimeoutError) as e:
        outcome = f"llm: {str(e) or 'timeout'}"
    if outcome != "ok":
        log.warning("chat fallback (%s)", outcome)
        said = fallback(ctx)
        if here and not ctx.cards:
            # The model failed before fetching anything: still give the forecast for the user's own place.
            await tools.run(ctx, "get_forecast", {"location_id": "here", "days": 2})
            if ctx.cards:
                said += "\n" + fallback(ctx)
                yield "card", ctx.cards[-1]
        # "replace" tells the app to discard anything already shown for this turn.
        yield "replace", {"text": said}
    yield "sources", {"items": list(ctx.sources.values())}
    log.info(
        "chat lang=%s outcome=%s tools=%s ms=%d",
        lang,
        outcome,
        [n for n, _ in ctx.results],
        (time.monotonic() - t0) * 1000,
    )
    yield "done", {"text": said, "fallback": outcome != "ok"}
