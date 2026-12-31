"""Which rooms lose heat fastest.

At night, whenever the radiators get no heat for a while (the heat pump is heating the hot
water, or resting), every room starts to cool. How fast, for how much colder it is outside,
is how leaky the room is. One pause says little, as sensors report in steps of a tenth of a
degree or two, so weeks of them are added together.

Only nights count: no sun through the windows, and little going on in the rooms. The first
part of each pause is left out, while the radiators are still warm.

The second figure needs no pauses: how much further a room falls behind the rest of the house
for every 10 °C colder outside. A leaky room does, and so does one whose radiator is too
small for it.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from . import effect

BUCKET = 300
LOOK_BACK = timedelta(days=60)
NIGHT_FROM, NIGHT_TO = 22, 7  # local hours
SMALL_HOURS = (0, 6)
MIN_PAUSE = timedelta(minutes=45)
STILL_WARM = timedelta(minutes=15)
MAX_PAUSE = timedelta(hours=5)  # longer than this a room nears the others, and slows
MIN_DIFFERENCE_C = 5.0  # between the room and outside
MIN_HOURS = 8.0  # of pauses, before a room is ranked
MIN_PAUSES = 6
STANDARD_C = 20.0  # the figure is given for this much colder outside than in the room
MIN_NIGHTS = 14
MIN_RANGE_C = 5.0  # of outdoor temperature across the nights


def pauses(
    power: list[tuple[datetime, float | None]],
    hot_water: list[tuple[datetime, float]],
    running_kw: float,
    zone: ZoneInfo,
) -> list[tuple[datetime, datetime]]:
    """Stretches of the night in which the radiators got no heat."""
    water = dict(hot_water)
    step = timedelta(seconds=BUCKET)
    found: list[list[datetime]] = []
    last_water = 0.0
    for when, value in power:
        last_water = water.get(when, last_water)
        hour = when.astimezone(zone).hour
        night = hour >= NIGHT_FROM or hour < NIGHT_TO
        cold = last_water >= 0.5 or (value is not None and value < running_kw)
        if not (night and cold):
            continue
        if found and when - found[-1][1] <= step:
            found[-1][1] = when + step
        else:
            found.append([when, when + step])
    return [(a, min(b, a + MAX_PAUSE)) for a, b in found if b - a >= MIN_PAUSE]


def _slope(points: list[tuple[float, float]]) -> float | None:
    """°C an hour, by least squares through (hours, °C)."""
    if len(points) < 4:
        return None
    mx = sum(x for x, _ in points) / len(points)
    my = sum(y for _, y in points) / len(points)
    spread = sum((x - mx) ** 2 for x, _ in points)
    return sum((x - mx) * (y - my) for x, y in points) / spread if spread else None


def cooling(
    room: list[tuple[datetime, float]],
    outdoor: dict[datetime, float],
    stops: list[tuple[datetime, datetime]],
) -> dict | None:
    """How fast a room cools: the share of its difference from outside it loses in an hour,
    given as °C an hour at the standard difference, with its standard error."""
    stamps = [(t.timestamp(), v) for t, v in room]
    pieces: list[tuple[float, float]] = []  # (weight, share an hour)
    hours = 0.0
    index = 0
    for start, end in stops:
        begin, finish = (start + STILL_WARM).timestamp(), end.timestamp()
        while index < len(stamps) and stamps[index][0] < begin:
            index += 1
        inside = []
        at = index
        while at < len(stamps) and stamps[at][0] < finish:
            inside.append(((stamps[at][0] - begin) / 3600, stamps[at][1]))
            at += 1
        length = (finish - begin) / 3600
        if len(inside) < 0.7 * length * 3600 / BUCKET:
            continue
        hour = datetime.fromtimestamp((begin + finish) / 2, UTC).replace(
            minute=0, second=0, microsecond=0
        )
        outside = outdoor.get(hour)
        slope = _slope(inside)
        if outside is None or slope is None:
            continue
        difference = sum(v for _, v in inside) / len(inside) - outside
        if difference < MIN_DIFFERENCE_C:
            continue
        # A long pause pins its slope down far better than a short one
        pieces.append((length * difference, -slope / difference))
        hours += length
    if not pieces:
        return None
    total = sum(w for w, _ in pieces)
    share = sum(w * k for w, k in pieces) / total
    error = 0.0
    if len(pieces) > 1:
        scatter = sum((w * (k - share)) ** 2 for w, k in pieces)
        error = (scatter * len(pieces) / (len(pieces) - 1)) ** 0.5 / total
    return {
        "hours": round(hours, 1),
        "pauses": len(pieces),
        "ready": hours >= MIN_HOURS and len(pieces) >= MIN_PAUSES,
        "rate": share * STANDARD_C,
        "error": error * STANDARD_C,
    }


def falls_behind(nights: dict, outdoor: dict, key: str) -> dict | None:
    """°C the room falls against the rest of the house for each 10 °C colder outside.
    `nights` is each night's average by room, `outdoor` each night's outside."""
    points = []
    for night, rooms in nights.items():
        others = [v for k, v in rooms.items() if k != key]
        if key in rooms and others and night in outdoor:
            points.append((outdoor[night], rooms[key] - sum(others) / len(others)))
    if len(points) < MIN_NIGHTS:
        return None
    outside = [x for x, _ in points]
    if max(outside) - min(outside) < MIN_RANGE_C:
        return None
    n = len(points)
    mx, my = sum(outside) / n, sum(y for _, y in points) / n
    sxx = sum((x - mx) ** 2 for x in outside)
    slope = sum((x - mx) * (y - my) for x, y in points) / sxx
    left = sum((y - my - slope * (x - mx)) ** 2 for x, y in points)
    margin = effect.critical(n - 2) * (left / (n - 2) / sxx) ** 0.5
    return {"per_10": round(-slope * 10, 1), "sure": abs(slope) > margin, "nights": n}


def rank(
    rooms: list[tuple[str, str]],
    readings: dict[str, list[tuple[datetime, float]]],
    outdoor_hourly: list[tuple[datetime, float]],
    stops: list[tuple[datetime, datetime]],
    zone: ZoneInfo,
) -> dict:
    """The rooms, fastest to cool first. `rooms` are (key, name)."""
    outdoor = dict(outdoor_hourly)

    def by_night(series: list[tuple[datetime, float]]) -> dict:
        sums: dict = {}
        for when, value in series:
            local = when.astimezone(zone)
            if SMALL_HOURS[0] <= local.hour < SMALL_HOURS[1]:
                item = sums.setdefault(local.date(), [0.0, 0])
                item[0] += value
                item[1] += 1
        return {day: total / count for day, (total, count) in sums.items()}

    nights: dict = {}
    for key, _ in rooms:
        for night, value in by_night(readings.get(key, [])).items():
            nights.setdefault(night, {})[key] = value
    outside = by_night(outdoor_hourly)
    rows = []
    for key, name in rooms:
        found = cooling(readings.get(key, []), outdoor, stops)
        rows.append(
            {
                "key": key,
                "name": name,
                "ready": bool(found and found["ready"]),
                "hours": found["hours"] if found else 0.0,
                "pauses": found["pauses"] if found else 0,
                "_rate": found["rate"] if found else None,
                "_error": found["error"] if found else None,
                "behind": falls_behind(nights, outside, key),
            }
        )
    ready = [row for row in rows if row["ready"]]
    average = sum(row["_rate"] for row in ready) / len(ready) if ready else None
    for row in rows:
        rate, error = row.pop("_rate"), row.pop("_error")
        row["rate"] = round(max(0.0, rate), 2) if row["ready"] else None
        row["margin"] = round(2 * error, 2) if row["ready"] else None
        # Against the others' average, and whether that is more than chance
        row["times"] = (
            round(max(0.0, rate) / average, 1) if row["ready"] and average and average > 0 else None
        )
        row["stands_out"] = bool(
            row["ready"]
            and len(ready) >= 3
            and rate - average > 2 * error
            and rate >= 1.25 * average
        )
    rows.sort(key=lambda row: (row["rate"] is None, -(row["rate"] or 0.0)))
    return {
        "has_data": bool(ready),
        "rooms": rows,
        "average": round(average, 2) if average is not None else None,
        "standard_c": STANDARD_C,
        "needs_hours": MIN_HOURS,
        "needs_pauses": MIN_PAUSES,
        "pauses": len(stops),
        "days": LOOK_BACK.days,
    }
