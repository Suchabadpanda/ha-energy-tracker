"""Drift watch: slow changes that nothing else would point out.

The last 7 whole days are set against the 28 before them, allowing for the weather (see
effect.py). A check trips only when the change is both large enough to matter and more than
chance would give, at the stricter 99% level: there are a dozen checks, looked at every day.
"""

from __future__ import annotations

from datetime import date, timedelta

from . import effect
from .heatdays import cop_pairs, pairs

RECENT_DAYS = 7
USUAL_DAYS = 28
MIN_RECENT = 5
MIN_USUAL = 10
HEATING_KWH = 1.0  # kWh a day: below this there is too little heating to judge
BATTERY_POINTS = 4.0
BATTERY_KWH = 30.0  # charged over the 7 days: less says little about its losses

# key, name, unit, digits, the direction that is a problem, least share (%) and amount of
# change that matters, allow for the weather, what it may mean
CHECKS = (
    (
        "heating_kwh",
        "Heating electricity",
        "kWh a day",
        1,
        "up",
        15,
        1.0,
        True,
        "A higher room or flow temperature, a dirty filter or outdoor coil, or a door or "
        "window left open more.",
    ),
    (
        "heating_cop",
        "Heating COP",
        "",
        2,
        "down",
        10,
        0.2,
        True,
        "A higher flow temperature, a lower flow rate, more short cycles, or a dirty outdoor coil.",
    ),
    (
        "hot_water_cop",
        "Hot water COP",
        "",
        2,
        "down",
        12,
        0.25,
        True,
        "A higher tank temperature, reheats that start from a warmer tank, the booster heater "
        "coming on, or scale on the coil.",
    ),
    (
        "hot_water_kwh",
        "Hot water electricity",
        "kWh a day",
        1,
        "up",
        25,
        0.5,
        False,
        "More hot water used, a higher tank temperature, or the booster heater coming on.",
    ),
    (
        "always_on_kw",
        "Always-on load",
        "W",
        0,
        "up",
        25,
        0.04,
        False,
        "Something new is plugged in, or something no longer switches off at night.",
    ),
    (
        "pressure_bar",
        "Water pressure",
        "bar",
        2,
        "down",
        5,
        0.12,
        False,
        "A slow leak, or air let out of the radiators. Top it up, and look for damp at the "
        "joints if it falls again.",
    ),
)
ROOM_C = 0.7  # °C colder than the weather explains


def _result(key, name, unit, digits, found: effect.Effect, tripped, bad, means, scale=1.0) -> dict:
    return {
        "key": key,
        "name": name,
        "unit": unit,
        "digits": digits,
        "usual": round(found.expected * scale, digits + 1),
        "now": round(found.after * scale, digits + 1),
        "change": round(found.change * scale, digits + 1),
        "percent": round(found.percent) if found.percent is not None else None,
        "direction": "up" if found.change > 0 else "down",
        "problem": bad,
        "tripped": tripped,
        "means": means if tripped else "",
    }


def check(
    days: dict[date, dict],
    today: date,
    rooms: list[tuple[str, str]],
    battery: tuple[float, float, float] | None = None,
) -> dict:
    """Every check there is enough to go on for, those that tripped first.

    `rooms` are (key, name); `battery` is (usual efficiency %, the last 7 days', kWh charged
    in them).
    """
    split = today - timedelta(days=RECENT_DAYS)
    recent = [row for day, row in days.items() if split <= day < today]
    usual = [row for day, row in days.items() if split - timedelta(days=USUAL_DAYS) <= day < split]
    found: list[dict] = []
    waiting: list[str] = []

    def enough(first: list, second: list) -> bool:
        return len(first) >= MIN_USUAL and len(second) >= MIN_RECENT

    for key, name, unit, digits, bad, percent, amount, weather, means in CHECKS:
        if key.endswith("_cop"):
            first, second, _ = cop_pairs(usual, recent, key)
        else:
            first, second = pairs(usual, key), pairs(recent, key)
        if not first and not second:
            continue  # not something this home has readings for
        if not enough(first, second):
            waiting.append(name)
            continue
        if key == "heating_kwh" and min(sum(y for _, y in g) / len(g) for g in (first, second)) < (
            HEATING_KWH
        ):
            continue
        change = effect.compare(first, second, strict=True, weather=weather)
        worse = change.change > 0 if bad == "up" else change.change < 0
        tripped = (
            worse
            and change.sure
            and abs(change.change) >= amount
            and change.percent is not None
            and abs(change.percent) >= percent
        )
        scale = 1000.0 if unit == "W" else 1.0
        found.append(_result(key, name, unit, digits, change, tripped, bad, means, scale))
    for key, name in rooms:
        first, second = pairs(usual, f"room:{key}"), pairs(recent, f"room:{key}")
        if not first and not second:
            continue
        if not enough(first, second):
            waiting.append(name)
            continue
        change = effect.compare(first, second, strict=True)
        found.append(
            _result(
                f"room:{key}",
                f"{name} temperature",
                "°C",
                1,
                change,
                change.sure and change.change <= -ROOM_C,
                "down",
                "Its radiator is getting less heat (air in it, or a valve turned down), a door or "
                "window is open more, or its sensor has moved.",
            )
        )
    if battery and battery[2] >= BATTERY_KWH:
        usual_percent, now_percent, _ = battery
        change = now_percent - usual_percent
        found.append(
            {
                "key": "battery",
                "name": "Battery efficiency",
                "unit": "%",
                "digits": 0,
                "usual": round(usual_percent, 1),
                "now": round(now_percent, 1),
                "change": round(change, 1),
                "percent": None,
                "direction": "up" if change > 0 else "down",
                "problem": "down",
                "tripped": change <= -BATTERY_POINTS,
                "means": "More is being lost charging and discharging: a colder battery, or more "
                "small charges and discharges. Worth asking the installer about if it lasts."
                if change <= -BATTERY_POINTS
                else "",
            }
        )
    found.sort(key=lambda item: not item["tripped"])
    return {
        "has_data": bool(found),
        "first_day": split,
        "last_day": today - timedelta(days=1),
        "usual_from": split - timedelta(days=USUAL_DAYS),
        "checks": found,
        "tripped": sum(item["tripped"] for item in found),
        "waiting": waiting,
    }
