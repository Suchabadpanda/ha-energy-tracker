"""Did that change help? The days before a change to the heating against the days after it,
allowing for the weather (see effect.py).

The day of the change is left out: it was partly one and partly the other.
"""

from __future__ import annotations

from datetime import date, timedelta

from . import effect
from .heatdays import cop_pairs, pairs

LENGTHS = {"7": 7, "14": 14, "28": 28}

# key, name, unit, digits, which way is better, whether the weather is allowed for, and the
# least change worth mentioning, however sure
FIGURES = (
    ("heat_pump_kwh", "Heat pump electricity", "kWh a day", 1, "lower", True, 0.1),
    ("heating_kwh", "Heating electricity", "kWh a day", 1, "lower", True, 0.1),
    ("hot_water_kwh", "Hot water electricity", "kWh a day", 1, "lower", False, 0.1),
    ("heating_cop", "Heating COP", "", 2, "higher", True, 0.1),
    ("hot_water_cop", "Hot water COP", "", 2, "higher", True, 0.1),
    ("starts", "Compressor starts", "a day", 1, "lower", True, 1.0),
    ("house_c", "House temperature", "°C", 1, None, True, 0.2),
    ("spread_c", "Between warmest and coldest room", "°C", 1, "lower", True, 0.2),
    ("heat_pump_gbp", "Cost", "money a day", 2, "lower", True, 0.01),
)
COOLER_C = 0.3  # a house this much cooler saves electricity by itself


def _mean(rows: list[dict], key: str) -> float | None:
    values = [row[key] for row in rows if row.get(key) is not None]
    return sum(values) / len(values) if values else None


def _group(days: dict[date, dict]) -> dict | None:
    if not days:
        return None
    return {
        "first_day": min(days),
        "last_day": max(days),
        "days": len(days),
        "temperature": round(_mean(list(days.values()), "temperature"), 1),
    }


def compare(days: dict[date, dict], changed: date, today: date, length: int) -> dict:
    """Up to `length` days either side of `changed`; only days before `today` count."""
    before = {d: r for d, r in days.items() if changed - timedelta(days=length) <= d < changed}
    after = {
        d: r
        for d, r in days.items()
        if changed < d <= changed + timedelta(days=length) and d < today
    }
    b, a = list(before.values()), list(after.values())
    rows, measured_only = [], False
    for key, name, unit, digits, better, weather, least in FIGURES:
        if key.endswith("_cop"):
            first, second, metered = cop_pairs(b, a, key)
            measured_only |= metered and len(first) < effect.MIN_DAYS <= len(pairs(b, key))
        else:
            first, second = pairs(b, key), pairs(a, key)
        found = effect.compare(first, second, weather=weather)
        if found is None:
            continue
        verdict = "same"
        if found.sure and abs(found.change) >= least:
            down = found.change < 0
            verdict = (
                ("better" if down == (better == "lower") else "worse") if better else "changed"
            )
        rows.append(
            {
                "key": key,
                "name": name,
                "unit": unit,
                "digits": digits,
                "before": round(found.before, digits + 1),
                "expected": round(found.expected, digits + 1),
                "after": round(found.after, digits + 1),
                "change": round(found.change, digits + 1),
                "percent": round(found.percent, 1) if found.percent is not None else None,
                "margin": round(found.margin, digits + 1),
                "days": found.days,
                "verdict": verdict,
            }
        )
    temperatures = [row["temperature"] for row in b]
    apart = bool(b and a) and not (
        min(temperatures) - 1 <= _mean(a, "temperature") <= max(temperatures) + 1
    )
    return {
        "day": changed,
        "length": length,
        "before": _group(before),
        "after": _group(after),
        "rows": rows,
        "weather_apart": apart,
        "cop_not_measured_before": measured_only,
        "days_wanted": max(0, effect.MIN_DAYS - len(after)),
        "summary": summary(rows, apart) if rows else "",
    }


def _amount(row: dict) -> str:
    text = f"{abs(row['change']):.{row['digits']}f}"
    return f"{text} {row['unit']}".strip()


def summary(rows: list[dict], apart: bool) -> str:
    """The answer in a sentence or three."""
    by_key = {row["key"]: row for row in rows}
    main = by_key.get("heat_pump_kwh") or by_key.get("heating_kwh")
    said = []
    if main:
        percent = f"{abs(main['percent'] or 0):.0f}%"
        if main["verdict"] == "same":
            said.append(
                "Too close to call: once the weather is allowed for, the heat pump's use moved by "
                f"{_amount(main)}, and days like these differ by up to "
                f"{main['margin']:.1f} by chance."
            )
        else:
            word = "less" if main["change"] < 0 else "more"
            said.append(
                f"The heat pump used {percent} {word} ({_amount(main)}, give or take "
                f"{main['margin']:.1f}) than the days before "
                "would have in the same weather."
            )
    house = by_key.get("house_c")
    if house and house["verdict"] != "same":
        word = "cooler" if house["change"] < 0 else "warmer"
        effect_of = ""
        if main and main["verdict"] == "better" and house["change"] <= -COOLER_C:
            effect_of = ", which saves electricity by itself"
        elif main and main["verdict"] == "worse" and house["change"] >= COOLER_C:
            effect_of = ", which takes more electricity by itself"
        said.append(f"The house was {abs(house['change']):.1f} °C {word}{effect_of}.")
    others = [
        f"{row['name'][0].lower() + row['name'][1:]} "
        f"{'up' if row['change'] > 0 else 'down'} {_amount(row)}"
        for row in rows
        if row["verdict"] in ("better", "worse")
        and row is not main
        and row["key"] not in ("heat_pump_gbp", "house_c")
    ]
    if others:
        said.append("Also: " + ", ".join(others) + ".")
    if apart:
        said.append(
            "The weather after was outside anything before it, so this is a stretch: look again "
            "once there have been similar days."
        )
    return " ".join(said)
