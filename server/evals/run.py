# ruff: noqa: E501, ASYNC240
"""Score the configured model on real questions: python evals/run.py [--engine graph|classic] [--limit N] [--out file.json]

Uses live weather data, the development database and the provider set by WG_LLM_PROVIDER.
With a cloud provider this costs money.
"""

import argparse
import asyncio
import json
import re
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))

from app.agent import graph, orchestrator, tools
from app.config import get_settings
from app.db.session import engine

SCRIPT = {"hi": r"[\u0900-\u097F]", "ta": r"[\u0B80-\u0BFF]", "en": r"[A-Za-z]"}
HERE = tools.Location("Chennai", 13.08, 80.27)


async def one(case: dict) -> dict:
    calls: list[tuple[str, dict, str]] = []
    real = tools.run

    async def spy(ctx, name, args):
        out = await real(ctx, name, args)
        calls.append((name, args, out[0]))
        return out

    lang, t0, first = case.get("lang", "en"), time.monotonic(), None
    tools.run = spy  # both engines call it through the module
    answer = graph.answer if get_settings().agent_engine == "graph" else orchestrator.answer
    try:
        async for name, data in answer(case["q"], [], lang, HERE):
            if name in ("token", "replace") and first is None:
                first = time.monotonic() - t0
            if name == "done":
                done = data
    finally:
        tools.run = real
    used, fails = {c[0] for c in calls}, []
    need = set(case["tools"])
    if case.get("alerts_in_prompt"):
        need = set()  # already given to the model for the user's own place
    if need - used:
        fails.append(f"missing {sorted(need - used)}")
    if not case["tools"] and not case.get("any_tools") and used:
        fails.append(f"needless {sorted(used)}")
    if "start_day" in case:
        days = [
            range(a.get("start_day", 0), a.get("start_day", 0) + a.get("days", 1))
            for n, a, _ in calls
            if n == "get_forecast"
        ]
        if not any(case["start_day"] in d for d in days):
            fails.append(f"wrong day {[list(d) for d in days]}")
    if "place" in case and not any(case["place"] in out for n, _, out in calls if n == "resolve_location"):
        fails.append("wrong place")
    text = done["text"]
    letters = re.findall(r"[^\W\d_]", text)
    if letters and len(re.findall(SCRIPT[lang], text)) / len(text) < 0.35:
        fails.append("wrong language")
    if done["fallback"]:
        fails.append("fallback")
    return {"q": case["q"], "lang": lang, "ok": not fails, "fails": fails, "tools": [c[0] for c in calls],
            "first_s": round(first or 0, 1), "total_s": round(time.monotonic() - t0, 1), "text": text}  # fmt: skip


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", type=int, default=0)
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--out")
    ap.add_argument("--engine", choices=["graph", "classic"], default=get_settings().agent_engine)
    a = ap.parse_args()
    get_settings().agent_engine = a.engine
    cases = json.loads((Path(__file__).parent / "cases.json").read_text())
    rows = []
    for c in cases[a.start :][: a.limit]:
        r = await one(c)
        rows.append(r)
        print(
            "PASS" if r["ok"] else "FAIL",
            f"{r['first_s']}s",
            r["lang"],
            r["q"],
            r["fails"] or "",
            "\n    ",
            r["text"][:200].replace("\n", " "),
            flush=True,
        )
        if a.out:
            Path(a.out).write_text(json.dumps(rows, ensure_ascii=False, indent=1))
    by = defaultdict(Counter)
    for r in rows:
        by[r["lang"]][r["ok"]] += 1
    s = get_settings()
    model = s.anthropic_model if s.llm_provider == "anthropic" else s.ollama_model
    print(
        f"\n{a.engine} {model}: {sum(r['ok'] for r in rows)}/{len(rows)}",
        {k: f"{v[True]}/{v.total()}" for k, v in by.items()},
    )
    await engine().dispose()


if __name__ == "__main__":
    asyncio.run(main())
