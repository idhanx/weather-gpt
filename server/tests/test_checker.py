import pytest

from app.agent.checker import Checker, split_sentences

DATA = {
    "place": "Chennai",
    "days": [
        {"day": "tomorrow", "max_c": 29.4, "min_c": 23.6, "rain_mm": 12.5, "rain_chance_pct": 80, "wind_max_kmh": 18.7}
    ],
}


def checker(q="Will it rain?"):
    c = Checker(q)
    c.add(DATA)
    return c


@pytest.mark.parametrize(
    "s",
    [
        "Rain of 12.5 mm is likely, with an 80% chance.",
        "It will be 24 to 29 °C.",
        "Between 23.6°C and 29.4°C with wind up to 19 km/h.",
        "कल 12.5 मिमी बारिश, संभावना 80%।",
        "कल तापमान २४ से २९ डिग्री रहेगा।",
        "நாளை 12.5 மிமீ மழை, வெப்பநிலை 24 முதல் 29 °C.",
        "There is no red alert.",
        "Come back in 3 days.",
    ],
)
def test_grounded(s):
    assert checker().problem(s) is None


@pytest.mark.parametrize(
    "s",
    [
        "Rain of 45 mm is likely.",
        "It will reach 35°C.",
        "24 to 33 °C tomorrow.",
        "80 mm of rain is expected.",  # right number, wrong unit
        "कल ४५ मिमी बारिश होगी।",
        "நாளை 45 மிமீ மழை.",
        "A red alert has been issued.",
        "रेड अलर्ट जारी है।",
    ],
)
def test_ungrounded(s):
    assert checker().problem(s)


def test_numbers_in_the_question_and_alert_text_are_allowed():
    c = checker("Will it go above 35°C?")
    assert c.problem("No, it will not go above 35°C.") is None
    c.add({"official_alerts": [{"headline": "Orange warning: winds 60 kmph", "event": "Cyclone"}]})
    assert c.problem("An orange warning is in force with winds of 60 km/h.") is None
    assert c.problem("A red alert is in force.")


def test_split_keeps_decimals():
    assert split_sentences("Rain 12.5 mm. Wind is") == (["Rain 12.5 mm. "], "Wind is")
    assert split_sentences("Rain 12.") == ([], "Rain 12.")
    assert split_sentences("बारिश होगी। हवा") == (["बारिश होगी। "], "हवा")


WEEK = {
    "days": [
        {"day": "today, Thursday 24 December", "time": "2026-12-24", "max_c": 31.0, "min_c": 24.0, "rain_mm": 2.0},
        {"day": "tomorrow, Friday 25 December", "time": "2026-12-25", "max_c": 29.0, "min_c": 22.0, "rain_mm": 40.0},
        {
            "day": "day after tomorrow, Saturday 26 December",
            "time": "2026-12-26",
            "max_c": 27.0,
            "min_c": 21.0,
            "rain_mm": 9.0,
        },
    ],
    "period_total": {"rain_mm": 51.0},
    "hours": [{"time": "Fri 25 Dec 14:00", "temp_c": 28.0}],
}


def week() -> Checker:
    c = Checker("how is the week?")
    c.add(WEEK)
    return c


@pytest.mark.parametrize(
    "sentence",
    [
        "Tomorrow expect 40 mm of rain.",
        "Friday reaches 29°C.",
        "Tomorrow at 2pm it will be 28°C.",
        "Today 2 mm, tomorrow 40 mm.",
        "Tomorrow and the day after bring 51 mm in all.",
        "Tomorrow: 22 to a high of 29°C.",
        "The day after tomorrow has a low of 21°C.",
        "A high chance of rain tomorrow, with 22°C at night.",
        "Rain of 40 mm is expected.",
        "कल 40 मिमी बारिश होगी।",
        "परसों अधिकतम तापमान 27°C रहेगा।",
        "நாளை மறுநாள் 9 மிமீ மழை.",
    ],
)
def test_right_day(sentence):
    assert week().problem(sentence) is None


@pytest.mark.parametrize(
    "sentence",
    [
        "Tomorrow expect 2 mm of rain.",
        "Today expect 40 mm of rain.",
        "Friday reaches 31°C.",
        "Today at 2pm it will be 28°C.",
        "The high tomorrow is 22°C.",
        "The low will be 31°C.",
        "कल 9 मिमी बारिश होगी।",
        "आज न्यूनतम तापमान 31°C रहेगा।",
        "நாளை 9 மிமீ மழை.",
        "நாளை மறுநாள் 40 மிமீ மழை.",
    ],
)
def test_wrong_day_or_extreme(sentence):
    assert "different day" in week().problem(sentence)
