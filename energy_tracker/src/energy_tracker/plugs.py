"""Plugs and appliances: what each used and cost today, this week, month and year, and in
its lifetime.

Each is one energy counter in Home Assistant (a smart plug's, or an appliance's own), chosen
on the Devices page or sent across by the Panda Dashboard. Home Assistant's long-term
statistics say how much it moved in every hour, and have allowed for counters that go back to
zero each day or month. Those hours are kept in this app's database, so they stay even if the
sensor is later removed from Home Assistant.

Cost follows where the house's power came from in that hour, as on the Panda Dashboard: from
the grid at that hour's price, from the battery at the cheap rate it was charged at, and from
solar free. Hours from before the house's own readings are priced as if all from the grid.

Lifetime is the device's own counter where it has one that has seen more than Home Assistant
has. That earlier use has no dates, so it has no cost, unless it is known when the device was
first used: then it is an estimate, spread evenly and bought at the day rate.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from .devices import IMPORT, LOAD
from .tariff import Schedule
from .usage import Counter, half_hour_pieces

DISCHARGE = "battery_discharge_energy_total"
HOUSE = [LOAD, IMPORT, DISCHARGE]
SETTING = "plugs"  # the list
STATE = "plugs_state"  # how far each has been read, and what its counter last said
SENSOR = re.compile(r"^sensor\.[a-z0-9_]+$")
SINCE = re.compile(r"^(\d{4})-(0[1-9]|1[0-2])(?:-(0[1-9]|[12]\d|3[01]))?$")
MAX_DEVICES = 30
DEFAULT_MAX_KW = 3.5  # a plug can draw no more: an hour above it is a fault in the counter
EVERY = timedelta(minutes=5)  # how often Home Assistant is asked for the latest hours
HOUR = 3600

# What a kWh cost the average UK home, in pence with VAT, standing charge left out. DESNZ
# Quarterly Energy Prices, table 2.2.4 (Dec 2026). Only for years before the tariff rates
# entered here begin, when estimating use from before it was recorded.
AVERAGE_P = {
    2018: 15.36, 2019: 16.70, 2020: 16.86, 2021: 18.62, 2022: 28.15,
    2023: 30.28, 2024: 25.84, 2025: 25.51, 2026: 25.04,
}  # fmt: skip
REAL_RATES_FROM = date(2001, 1, 1)  # the starting rates are dated 2000: "before all others"


@dataclass(frozen=True)
class Device:
    entity: str  # the counter followed, and what its hours are stored under
    name: str
    lifetime: str = ""  # a counter that never goes back to zero, if it has one
    since: date | None = None  # when it was first used
    max_kw: float = DEFAULT_MAX_KW


# The devices being followed, kept in step with the saved list (see load).
following: list[Device] = []
# Energy counters seen at the last poll, to choose from.
seen: list[dict] = []
_asked: datetime | None = None  # when Home Assistant was last asked


def first_day(text: str | None) -> date | None:
    """'2018-10' or '2018-10-14' as a day."""
    match = SINCE.match(text or "")
    if not match:
        return None
    try:
        return date(int(match[1]), int(match[2]), int(match[3] or 1))
    except ValueError:  # 30 February
        return None


def parse(settings: dict) -> list[Device]:
    found: dict[str, Device] = {}
    for item in settings.get("devices", [])[:MAX_DEVICES]:
        entity = item.get("entity", "")
        if not SENSOR.match(entity):
            continue
        lifetime = item.get("lifetime") or ""
        found[entity] = Device(
            entity,
            (item.get("name") or entity).strip()[:40],
            lifetime if SENSOR.match(lifetime) else "",
            first_day(item.get("since")),
            float(item.get("max_kw") or DEFAULT_MAX_KW),
        )
    return list(found.values())


def load(db) -> list[Device]:
    """Read the list from the saved settings, and have the next poll ask for its hours."""
    global following, _asked
    try:
        following = parse(json.loads(db.get_setting(SETTING) or "{}"))
    except ValueError:
        following = []
    _asked = None
    return following


def state(db) -> dict[str, dict]:
    try:
        return json.loads(db.get_setting(STATE) or "{}")
    except ValueError:
        return {}


def note_sensors(states: dict[str, dict]) -> None:
    """Keep the energy counters Home Assistant has, for the list to choose from."""
    global seen
    found = []
    for entity, item in states.items():
        attributes = item.get("attributes", {})
        if not SENSOR.match(entity) or attributes.get("unit_of_measurement") not in (
            "kWh",
            "Wh",
            "MWh",
        ):
            continue
        if attributes.get("state_class") not in ("total", "total_increasing"):
            continue  # Home Assistant keeps no statistics of it
        found.append({"entity": entity, "name": attributes.get("friendly_name") or entity})
    seen = sorted(found, key=lambda s: s["name"].lower())


# --- Reading Home Assistant's statistics -------------------------------------------------------


def ask(url: str, token: str, questions: list[dict]) -> list[dict]:
    """Home Assistant's answers to several statistics questions, over one connection."""
    from websockets.sync.client import connect

    with connect(url, max_size=None, open_timeout=15) as ws:
        json.loads(ws.recv(timeout=15))  # "auth_required"
        ws.send(json.dumps({"type": "auth", "access_token": token}))
        if json.loads(ws.recv(timeout=15)).get("type") != "auth_ok":
            raise RuntimeError("Home Assistant rejected the access token")
        answers = []
        for number, question in enumerate(questions, 1):
            ws.send(
                json.dumps(
                    {
                        "id": number,
                        "type": "recorder/statistics_during_period",
                        "types": ["change", "state"],
                        "units": {"energy": "kWh"},
                        **question,
                    }
                )
            )
            while True:
                reply = json.loads(ws.recv(timeout=120))
                if reply.get("id") == number and reply.get("type") == "result":
                    break
            if not reply.get("success"):
                raise RuntimeError(f"Home Assistant returned an error: {reply.get('error')}")
            answers.append(reply.get("result") or {})
    return answers


def _stamp(when: float | str) -> int:
    if isinstance(when, int | float):
        return int(when // 1000)
    return int(datetime.fromisoformat(when).timestamp())


def by_hour(hourly: list[dict], five_minutes: list[dict]) -> dict[int, float]:
    """kWh in each hour (by its start). The hour under way, and any Home Assistant has not
    summed up yet, come from its five-minute figures."""
    hours = {_stamp(row["start"]): max(0.0, row.get("change") or 0.0) for row in hourly}
    after = max(hours, default=0)
    recent: dict[int, float] = {}
    for row in five_minutes:
        hour = _stamp(row["start"]) // HOUR * HOUR
        if hour > after:
            recent[hour] = recent.get(hour, 0.0) + max(0.0, row.get("change") or 0.0)
    return {**hours, **recent}


def collect(db, url: str, token: str, now: datetime, asking=ask) -> bool:
    """Bring in the hours since each device was last read: all there are, the first time.
    Returns whether a device's history came in for the first time."""
    global _asked
    devices = following
    if not devices or not url or (_asked and now - _asked < EVERY):
        return False
    _asked = now  # a failure is tried again in five minutes, not at every poll
    known = state(db)
    this_hour = int(now.timestamp()) // HOUR * HOUR
    new = [d for d in devices if d.entity not in known]
    old = [d for d in devices if d.entity in known]
    counters = sorted({d.lifetime for d in devices if d.lifetime and d.lifetime != d.entity})
    everything = sorted({*(d.entity for d in devices), *counters})

    def since(stamp: int) -> str:
        return datetime.fromtimestamp(stamp, UTC).isoformat()

    questions = [
        {"statistic_ids": everything, "period": "5minute", "start_time": since(this_hour - HOUR)}
    ]
    if new:
        questions.append(
            {"statistic_ids": [d.entity for d in new], "period": "hour",
             "start_time": "2000-01-01T00:00:00+00:00"}
        )  # fmt: skip
    # Two hours again, as the last was not over when it was read. Counters read for their
    # lifetime alone are often off (an appliance at the wall): their last reading is found by
    # looking back a month.
    if old:
        back = min(known[d.entity]["to"] for d in old) - 2 * HOUR
        questions.append(
            {"statistic_ids": [d.entity for d in old], "period": "hour", "start_time": since(back)}
        )
    if counters:
        questions.append(
            {"statistic_ids": counters, "period": "hour",
             "start_time": since(this_hour - 31 * 24 * HOUR)}
        )  # fmt: skip
    five, *rest = asking(url, token, questions)
    hourly = {entity: rows for answer in rest for entity, rows in answer.items()}
    for device in devices:
        hours = by_hour(hourly.get(device.entity, []), five.get(device.entity, []))
        db.save_plug_hours(device.entity, hours)
    for entity in everything:
        rows = [*hourly.get(entity, []), *five.get(entity, [])]
        last = [row["state"] for row in rows if row.get("state") is not None]
        entry = known.setdefault(entity, {"reading": None})
        entry["to"] = this_hour
        if last:
            entry["reading"] = last[-1]
    db.set_setting(STATE, json.dumps(known))
    return bool(new)


# --- Working the figures out ------------------------------------------------------------------


def hour_price(
    counters: dict[str, Counter], schedule: Schedule, zone: ZoneInfo
) -> Callable[[int], float]:
    """£ for a kWh used in the house in the hour starting at a moment given in seconds."""
    load, bought, battery = (counters.get(name) for name in HOUSE)
    begun = (
        max(load.stamps[0], bought.stamps[0]) if load and bought else None
    )  # no house readings before this
    known: dict[int, float] = {}

    def price(start: int) -> float:
        if start in known:
            return known[start]
        begins = datetime.fromtimestamp(start, UTC)
        rates, kwh = [], []
        for piece, _, a, b in half_hour_pieces(begins, begins + timedelta(hours=1)):
            local = piece.astimezone(zone)
            rates.append(schedule.on(local.date()).import_price(local) / 100)
            kwh.append(bought.kwh(a, b) if bought else 0.0)
        # The hour's import, at the price of the half hour it was bought in.
        total = sum(kwh)
        if total > 0.001:
            grid = sum(k * r for k, r in zip(kwh, rates, strict=True)) / total
        else:
            grid = sum(rates) / len(rates)
        found = grid
        if begun is not None and start >= begun:
            used = load.kwh(start, start + HOUR)
            if used > 0.001:
                local = begins.astimezone(zone)
                cheap = schedule.on(local.date()).cheap_rate(local) / 100
                given = battery.kwh(start, start + HOUR) if battery else 0.0
                from_battery = min(1.0, given / used)
                from_grid = min(1.0 - from_battery, total / used)
                found = from_grid * grid + from_battery * cheap
        known[start] = found
        return found

    return price


def daily(
    hours: Iterable[tuple[int, float]],
    first: date,
    last: date,
    price: Callable[[int], float],
    max_kw: float,
    zone: ZoneInfo,
) -> dict[date, dict]:
    """kWh and £ for each local day from `first` to `last`, days it used nothing included."""
    days = {
        first + timedelta(days=n): {"kwh": 0.0, "gbp": 0.0} for n in range((last - first).days + 1)
    }
    for start, kwh in hours:
        row = days.get(datetime.fromtimestamp(start, UTC).astimezone(zone).date())
        if row is None or not 0 < kwh <= max_kw:
            continue
        row["kwh"] += kwh
        row["gbp"] += kwh * price(start)
    return days


def added(
    days: dict[date, dict], since: date | None = None, until: date | None = None
) -> dict | None:
    """The days from `since` on (and before `until`), added together; None if there are none."""
    rows = [
        row
        for day, row in days.items()
        if (since is None or day >= since) and (until is None or day < until)
    ]
    if not rows:
        return None
    return {"kwh": sum(r["kwh"] for r in rows), "gbp": sum(r["gbp"] for r in rows)}


def estimate(kwh: float, since: date, until: date, schedule: Schedule) -> float:
    """£ for electricity used evenly between two days with no battery or solar: at the day
    rate, or the UK average for days before the rates entered here begin."""
    real = [p.effective_from for p in schedule.periods if p.effective_from >= REAL_RATES_FROM]
    begin = min(real, default=None)
    pence, count, day = 0.0, 0, since
    while day < until:
        if begin and day >= begin:
            noon = datetime(day.year, day.month, day.day, 12)
            pence += schedule.on(day).day_rate(noon)
        else:
            pence += AVERAGE_P[min(max(day.year, min(AVERAGE_P)), max(AVERAGE_P))]
        count += 1
        day += timedelta(days=1)
    return kwh * pence / count / 100 if count else 0.0


def lifetime(
    device: Device, recorded: dict | None, began: date | None, reading: float | None,
    schedule: Schedule,
) -> dict | None:  # fmt: skip
    """All it has used. `before_kwh` is what its own counter had seen before recording began,
    and `estimated_gbp` the cost of that, when it is known since when it was used."""
    if recorded is None or began is None:
        return None
    result = {**recorded, "before_kwh": 0.0, "estimated_gbp": None}
    # A little more on its own counter than was recorded is rounding, and one reading less
    # has been reset: what was recorded is then the better figure.
    if reading is None or reading - recorded["kwh"] < max(0.5, recorded["kwh"] * 0.02):
        return result
    before = reading - recorded["kwh"]
    result.update(kwh=reading, before_kwh=before)
    if device.since and device.since < began:
        result["estimated_gbp"] = estimate(before, device.since, began, schedule)
        result["gbp"] += result["estimated_gbp"]
    return result
