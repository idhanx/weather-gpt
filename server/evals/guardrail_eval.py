"""How often does the grounding guardrail catch a false sentence? No model, no network.

    python evals/guardrail_eval.py [--trials 500] [--seed 7]

Random forecast data; each trial writes one true and several false sentences per language from
fixed templates. These are SYNTHETIC sentences, not model output: the result describes the
checker's rules, not how often a model makes each kind of mistake.
"""

import argparse
import random
import sys
import time
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))

from app.agent.checker import Checker

T = {
    "en": {
        "max": "The high will be {v}°C.",
        "rain": "Expect {v} mm of rain.",
        "chance": "Chance of rain is {v}%.",
        "wind": "Winds up to {v} km/h.",
        "alert": "A red alert is in force.",
    },
    "hi": {
        "max": "अधिकतम तापमान {v} डिग्री रहेगा।",
        "rain": "{v} मिमी बारिश होगी।",
        "chance": "बारिश की संभावना {v}% है।",
        "wind": "हवा {v} किमी की रफ़्तार से चलेगी।",
        "alert": "रेड अलर्ट जारी है।",
    },
    "ta": {
        "max": "அதிகபட்ச வெப்பநிலை {v} டிகிரி.",
        "rain": "{v} மிமீ மழை பெய்யும்.",
        "chance": "மழைக்கான வாய்ப்பு {v}%.",
        "wind": "காற்று {v} கி.மீ வேகத்தில் வீசும்.",
        "alert": "ரெட் அலர்ட் விடுக்கப்பட்டுள்ளது.",
    },
}
# how each language names a day; index = days from today
DAY = {
    "en": ["Today, ", "Tomorrow, ", "The day after tomorrow, "],
    "hi": ["आज ", "कल ", "परसों "],
    "ta": ["இன்று ", "நாளை ", "நாளை மறுநாள் "],
}
LABEL = ["today, Thursday 24 December", "tomorrow, Friday 25 December", "day after tomorrow, Saturday 26 December"]
BOTH = {
    "en": "Today {a} mm of rain, tomorrow {b} mm.",
    "hi": "आज {a} मिमी बारिश, कल {b} मिमी।",
    "ta": "இன்று {a} மிமீ, நாளை {b} மிமீ மழை.",
}
FIELD = {"max": "max_c", "rain": "rain_mm", "chance": "rain_chance_pct", "wind": "wind_max_kmh"}


def data(r: random.Random) -> dict:
    days = []
    for i in range(3):
        low = r.randint(12, 27)
        days.append(
            {
                "day": LABEL[i],
                "min_c": low,
                "max_c": low + r.randint(4, 12),
                "rain_mm": r.randint(0, 80),
                "rain_chance_pct": r.randint(0, 100),
                "wind_max_kmh": r.randint(3, 70),
            }
        )
    return {"days": days}


def cases(d: dict, lang: str, r: random.Random):
    """(kind, sentence). Kinds starting "true" must pass; all others are false."""
    t, i = T[lang], r.randrange(3)
    this, others = d["days"][i], [x for j, x in enumerate(d["days"]) if j != i]
    name = r.choice(list(FIELD))
    key = FIELD[name]
    true = this[key]
    used = {x[key] for x in d["days"]}
    if name == "max":
        used |= {x["min_c"] for x in d["days"]}

    def on(day: int, text: str) -> str:
        return DAY[lang][day] + text

    yield "true: day named", on(i, t[name].format(v=true))
    yield "true: no day named", t[name].format(v=others[0][key])
    yield "true: two days compared", BOTH[lang].format(a=d["days"][0]["rain_mm"], b=d["days"][1]["rain_mm"])
    for kind, delta in (("invented number, far off", r.randint(15, 40)), ("off by one", 1)):
        if true + delta not in used:  # otherwise it is another day's value, counted below
            yield kind, on(i, t[name].format(v=true + delta))
    wrong = others[0][key]
    if wrong != true:
        yield "another day's value, day named", on(i, t[name].format(v=wrong))
        if wrong not in {x[key] for x in (this,)}:
            yield "another day's value, no day named (undetectable)", t[name].format(v=wrong)
    yield "minimum reported as maximum", on(i, t["max"].format(v=this["min_c"]))
    yield "number with the wrong unit", on(i, t["rain"].format(v=this["max_c"] + 100))
    yield "invented red alert", t["alert"]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--trials", type=int, default=500)
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args()
    r = random.Random(a.seed)
    hit: dict = defaultdict(lambda: [0, 0])  # (kind, lang) -> [flagged, total]
    spent, checks = 0.0, 0
    for _ in range(a.trials):
        d = data(r)
        c = Checker("Will it rain?")
        c.add(d)
        for lang in T:
            for kind, sentence in cases(d, lang, r):
                t0 = time.perf_counter()
                flagged = c.problem(sentence) is not None
                spent += time.perf_counter() - t0
                checks += 1
                hit[kind, lang][0] += flagged
                hit[kind, lang][1] += 1
    kinds = list(dict.fromkeys(k for k, _ in hit))
    print(f"trials={a.trials} seed={a.seed} sentences={checks}\n")
    print("| sentence type | en | hi | ta |\n|---|---|---|---|")
    for k in kinds:
        label = f"wrongly blocked, {k}" if k.startswith("true") else f"caught: {k}"
        cells = " | ".join(f"{100 * hit[k, x][0] / hit[k, x][1]:.0f}%" for x in T)
        print(f"| {label} | {cells} |")
    false = [v for (k, _), v in hit.items() if not k.startswith("true")]
    print(f"\nall false sentences caught: {100 * sum(f for f, _ in false) / sum(n for _, n in false):.1f}%")
    print(f"mean check time: {1e6 * spent / checks:.0f} us per sentence")


if __name__ == "__main__":
    main()
