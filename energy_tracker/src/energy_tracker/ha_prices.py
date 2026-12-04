"""Import prices recorded from a Home Assistant sensor, for tariffs whose price can change
at short notice (such as E.ON Next Drive Smart's extra cheap charging slots).

The sensor gives the price right now (in GBP per kWh). Its history is turned into one price
per half hour, kept with the other half-hourly prices, so a day is priced at what was
actually charged. Half hours planned as cheap slots (from an optional schedule sensor) are
stored ahead at the slot rate, and replaced by what really happened once they pass.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta

import httpx

from .db import Database
from .tariff import SLOT_SECONDS

log = logging.getLogger("ha_prices")

PREFIX = "ha:"
# Home Assistant's recorder keeps about this long by default (the user's keeps 30 days).
HISTORY_DAYS = 29
# A half hour's price is the sensor's value this far into it: the sensor updates within a
# minute of a change on the hour or half hour.
SAMPLE_OFFSET = 15 * 60
# Half hours already recorded are fetched again this far back, in case a slot changed late.
OVERLAP = timedelta(hours=2)


def source_for(entity_id: str) -> str:
    return f"{PREFIX}{entity_id}" if entity_id else ""


def _number(state: object) -> float | None:
    try:
        value = float(state)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    return value if value >= 0 else None


def _floor(ts: float) -> int:
    return int(ts) // SLOT_SECONDS * SLOT_SECONDS


def history_changes(
    client: httpx.Client, entity_id: str, start: datetime, end: datetime
) -> list[tuple[float, float]]:
    """The sensor's numeric values from Home Assistant's history: [(seconds, GBP/kWh)]."""
    response = client.get(
        f"/api/history/period/{start.isoformat()}",
        params={
            "filter_entity_id": entity_id,
            "end_time": end.isoformat(),
            "minimal_response": "",
            "no_attributes": "",
            "significant_changes_only": "0",
        },
    )
    response.raise_for_status()
    changes: list[tuple[float, float]] = []
    for series in response.json() or []:
        for item in series:
            when = item.get("last_changed") or item.get("last_updated")
            value = _number(item.get("state"))
            if when and value is not None:
                changes.append((datetime.fromisoformat(when).timestamp(), value))
    changes.sort()
    return changes


def half_hour_prices(
    changes: list[tuple[float, float]], start: datetime, now: datetime
) -> list[tuple[int, float]]:
    """One price per half hour from `start` up to and including the current one, in pence:
    the value the sensor showed a quarter of an hour in (or now, for the current one)."""
    out: list[tuple[int, float]] = []
    if not changes:
        return out
    i = -1
    slot = _floor(start.timestamp())
    last = _floor(now.timestamp())
    while slot <= last:
        sample = min(slot + SAMPLE_OFFSET, now.timestamp())
        while i + 1 < len(changes) and changes[i + 1][0] <= sample:
            i += 1
        if i >= 0:
            out.append((slot, round(changes[i][1] * 100, 4)))
        slot += SLOT_SECONDS
    return out


def planned_prices(
    client: httpx.Client, schedule_entity: str, rate_entity: str, now: datetime
) -> list[tuple[int, float]]:
    """Half hours after the current one that fall in a planned slot, at the slot rate."""
    if not schedule_entity or not rate_entity:
        return []
    schedule = client.get(f"/api/states/{schedule_entity}")
    rate = client.get(f"/api/states/{rate_entity}")
    if schedule.status_code != 200 or rate.status_code != 200:
        return []
    pence = _number(rate.json().get("state"))
    slots = (schedule.json().get("attributes") or {}).get("schedule") or []
    if pence is None or not isinstance(slots, list):
        return []
    out: dict[int, float] = {}
    first = _floor(now.timestamp()) + SLOT_SECONDS
    for item in slots:
        try:
            begin = datetime.fromisoformat(item["start"]).timestamp()
            end = datetime.fromisoformat(item["end"]).timestamp()
        except (KeyError, TypeError, ValueError):
            continue
        slot = max(_floor(begin), first)
        while slot < end:
            out[slot] = round(pence * 100, 4)
            slot += SLOT_SECONDS
    return sorted(out.items())


def refresh(
    db: Database,
    client: httpx.Client,
    entity_id: str,
    now: datetime,
    earliest: datetime,
    schedule_entity: str = "",
    slot_rate_entity: str = "",
) -> int:
    """Record what's missing for the sensor, and the planned slots ahead. Returns how many
    half hours were stored."""
    source = source_for(entity_id)
    held = db.slot_prices(source)
    now_slot = _floor(now.timestamp())
    recorded = [t for t in held if t < now_slot]
    oldest = now - timedelta(days=HISTORY_DAYS)
    if recorded:
        start = datetime.fromtimestamp(max(recorded), UTC) - OVERLAP
    else:
        start = earliest
    start = max(start, oldest)
    past = half_hour_prices(history_changes(client, entity_id, start, now), start, now)
    planned = planned_prices(client, schedule_entity, slot_rate_entity, now)
    stored = 0
    # Planned half hours are replaced whenever the plan changes, so a dropped slot goes.
    if dict(planned) != {t: p for t, p in held.items() if t > now_slot}:
        db.delete_slot_prices_after(source, now_slot)
        stored += db.save_slot_prices(source, planned) if planned else 0
    # Only prices that are new or different: saving a past price makes those days be
    # worked out again.
    changed = [(t, p) for t, p in past if held.get(t) != p]
    stored += db.save_slot_prices(source, changed) if changed else 0
    return stored
