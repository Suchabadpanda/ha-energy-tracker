"""Each day's figures for the heat pump and the rooms, for setting one stretch of days against
another ("Did that change help?" and the drift watch).
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from .heating import BASE_C

RUNNING_KW = 0.3  # the heat pump draws less than this when its compressor is off
CHARGING_KW = 0.5  # with the car charging on the same circuit, the heat pump cannot be seen
BUCKET = 300  # seconds between the power readings used
DAY_COVER = 0.8  # a day needs this much of its readings
NIGHT = (0, 6)  # local hours the always-on load is looked for in


def _date(value) -> date:
    return value if isinstance(value, date) else date.fromisoformat(value)


def circuit_known(
    circuit: list[tuple[datetime, float]], ev: list[tuple[datetime, float]], shared: bool
) -> list[tuple[datetime, float | None]]:
    """The heat pump's power: its circuit's, less the car's where they share it. None while
    the car is charging, as a small difference between two large readings says nothing."""
    if not shared:
        return list(circuit)
    car = dict(ev)
    out: list[tuple[datetime, float | None]] = []
    for when, value in circuit:
        charging = car.get(when, 0.0)
        out.append((when, None if charging > CHARGING_KW else max(0.0, value - charging)))
    return out


def starts(power: list[tuple[datetime, float | None]], zone: ZoneInfo) -> dict[date, int]:
    """How many times the heat pump started on each day with enough readings."""
    count: dict[date, int] = {}
    seen: dict[date, int] = {}
    running: bool | None = None
    previous: datetime | None = None
    for when, value in power:
        if previous and when - previous > timedelta(seconds=BUCKET * 3):
            running = None  # a gap: it may have started or stopped in it
        previous = when
        day = when.astimezone(zone).date()
        seen[day] = seen.get(day, 0) + 1
        if value is None:
            continue
        on = value > RUNNING_KW
        if on and running is False:
            count[day] = count.get(day, 0) + 1
        running = on
    need = DAY_COVER * 86400 / BUCKET
    return {day: count.get(day, 0) for day, n in seen.items() if n >= need}


def always_on(
    load: list[tuple[datetime, float]], circuit: list, ev: list, shared: bool, zone: ZoneInfo
) -> dict[date, float]:
    """The house's always-on load each night, in kW: what it settles to with the heat pump and
    the car taken off (the lowest tenth of the night's readings, so one kettle, or a dip as two
    sensors update a moment apart, does not set it)."""
    heat, car = dict(circuit), dict(ev)
    nights: dict[date, list[float]] = {}
    for when, value in load:
        local = when.astimezone(zone)
        if not NIGHT[0] <= local.hour < NIGHT[1] or (circuit and when not in heat):
            continue
        rest = value - heat.get(when, 0.0) - (0.0 if shared and circuit else car.get(when, 0.0))
        nights.setdefault(local.date(), []).append(max(0.0, rest))
    need = DAY_COVER * (NIGHT[1] - NIGHT[0]) * 3600 / BUCKET
    return {
        day: sorted(values)[len(values) // 10]
        for day, values in nights.items()
        if len(values) >= need
    }


def gather(
    heating: dict,
    comfort: dict,
    device_days: dict[date, dict],
    more: dict[str, dict[date, float]],
) -> dict[date, dict]:
    """One row of figures a day, from what the app has already worked out.

    `heating` is Heat pump and the weather, `comfort` Room comfort over all day, and `more`
    any other figures by name. COPs keep whether a heat meter measured them (`metered`).
    """
    days: dict[date, dict] = {}
    for point in heating.get("points", []):
        temperature = point["temperature"]
        days[_date(point["day"])] = {
            "temperature": temperature,
            "degree_days": max(0.0, BASE_C - temperature),
            "heat_pump_kwh": point["kwh"],
        }
    for item in (heating.get("efficiency") or {}).get("daily", []):
        row = days.get(_date(item["day"]))
        if row is None or item["source"] == "estimated":
            continue  # its split into heating and hot water is a guess
        row["heating_kwh"], row["hot_water_kwh"] = item["heating_kwh"], item["hot_water_kwh"]
        row["metered"] = item["source"] == "metered"
        if item["heating_kwh"] >= 1:
            row["heating_cop"] = item["heating_heat_kwh"] / item["heating_kwh"]
        if item["hot_water_kwh"] >= 0.3:
            row["hot_water_cop"] = item["hot_water_heat_kwh"] / item["hot_water_kwh"]
    for item in comfort.get("days", []):
        row = days.get(_date(item["name"]))
        if row is None:
            continue
        row["house_c"], row["spread_c"] = item["house_average"], item["spread"]
        for key, room in item["rooms"].items():
            if room:
                row[f"room:{key}"] = room["average"]
    for day, item in device_days.items():
        if day in days and "heat_pump_gbp" in item:
            days[day]["heat_pump_gbp"] = item["heat_pump_gbp"]
    for name, values in more.items():
        for day, value in values.items():
            if day in days:
                days[day][name] = value
    return days


def pairs(rows: list[dict], key: str) -> list[tuple[float, float]]:
    return [(row["degree_days"], row[key]) for row in rows if row.get(key) is not None]


def cop_pairs(before: list[dict], after: list[dict], key: str) -> tuple[list, list, bool]:
    """COPs worth comparing. A measured one cannot be set against a modelled one: where a heat
    meter covers any of the days, only its days are used. The last value says it was."""
    metered = any(row.get("metered") for row in [*before, *after])
    if metered:
        before, after = ([r for r in g if r.get("metered")] for g in (before, after))
    return pairs(before, key), pairs(after, key), metered


def daily_highest(series: list[tuple[datetime, float]], zone: ZoneInfo) -> dict[date, float]:
    """Each day's highest hourly average. For the water pressure: it reads lower while the
    pump runs, so a day's highest is the system at rest."""
    found: dict[date, float] = {}
    for when, value in series:
        day = when.astimezone(zone).date()
        found[day] = max(found.get(day, value), value)
    return found
