"""What the heat pump is doing, and an estimated SCOP from it.

A heat pump does one job at a time: a valve sends its heat either to the hot water cylinder
or to the radiators. So if Home Assistant shows which mode it is in, each bit of its
electricity can be put down to hot water or heating exactly, rather than guessed from the
tank temperature.

Without a heat meter, the heat it gave out has to be estimated:

* Hot water: the cylinder's temperature rise in each reheat, times its size. Water drawn
  off during a reheat and the tank's own losses hide some heat. A cylinder's sensor sits
  part-way up, though: after showers it reads the cold water that has risen past it while
  the top is still hot, and that would count the whole tank as rising from the sensor's
  reading. Given the sensor's height, the tank is taken in two parts (see reheat_heat), and
  given the heat pump's output, no reheat can be credited with more than it could make.
* With a heat meter (the heat_meter_* options), whole days it covers use the heat it
  measured, and those days set eta and the hot water COP for every day before it, so the
  modelled months and the metered ones add up to one SCOP.
* Heating: modelled. A heat pump's efficiency follows the "lift" between the outdoor air
  and the water it sends round the radiators, as a share (eta) of the ideal Carnot figure.
  Eta comes from the design SCOP and design flow temperature (worked back over the SCOP
  standard's average climate), or a share entered by hand, or a typical figure. Not from
  the hot water reheats: a cylinder sensor low in the tank overstates their heat, and the
  flow reading often freezes during a reheat, so both sides of that sum are unreliable.

SCOP is all the heat divided by all the electricity, never an average of per-day figures.
"""

from __future__ import annotations

import logging
import math
from bisect import bisect_left, bisect_right
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import httpx

from . import weather
from .db import Database
from .hotwater import MIN_COVER, Spells, Tank, caught_up
from .usage import half_hour_slots

log = logging.getLogger("heatpump")

HOT_WATER_MODE = "hot_water_mode"  # 1 while heating the hot water, 0 otherwise
HEATING_MODE = "heating_mode"  # 1 while space heating is switched on
FLOW = "flow_temperature"  # °C of the water leaving the heat pump
FLOW_TARGET = "flow_target"  # °C the heating is asking for (a climate entity's set temperature)
METRICS = [HOT_WATER_MODE, HEATING_MODE, FLOW, FLOW_TARGET]

HOLD = timedelta(hours=2)  # a reading says nothing about the time this long after it
HISTORY_DAYS = 10  # what Home Assistant's recorder keeps by default
EVERY = 300  # seconds between the readings filled in from history

WATER_KWH_PER_LITRE_K = 0.001163  # heat to warm a litre of water by one degree
LEGIONELLA_C = 57.0  # a reheat above this is the weekly legionella cycle (partly immersion)
MIN_RUN_KWH = 0.2  # reheats using less tell little about efficiency
MIN_RUN_RISE_C = 2.0
MIN_RUNS = 3  # reheats needed to measure the hot water COP
RECENT_RUNS = 10  # the hot water COP is measured on the latest reheats only
TOP_LOOKBACK = timedelta(hours=30)  # the last reheat's peak, for the top of the tank
DEFAULT_ETA = 0.45  # typical for a modern inverter heat pump
ETA_RANGE = (0.3, 0.75)  # a design SCOP or entered share outside this is not believable
# Eta measured by a heat meter: wider, as it is a measurement, not a typed-in figure (short
# cycling at low flow temperatures can give well under 0.3). Outside it the meter is wrong.
METERED_ETA_RANGE = (0.15, 0.8)
METER_GAP = timedelta(minutes=20)  # heat meter readings further apart leave a day uncovered
METER_RESET_KWH = 0.5  # a day's heat this far below zero is a meter reset, not defrosts
MIN_METERED_HEATING_KWH = 10.0  # heating electricity on metered days behind a metered eta
MIN_METERED_HOT_WATER_KWH = 3.0  # and hot water electricity behind a metered hot water COP
# EN 14825 average climate: hours a year at each outdoor temperature (°C), the basis of SCOP.
SCOP_CLIMATE_HOURS = {
    -10: 1,
    -9: 25,
    -8: 23,
    -7: 24,
    -6: 27,
    -5: 68,
    -4: 91,
    -3: 89,
    -2: 165,
    -1: 173,
    0: 240,
    1: 280,
    2: 320,
    3: 357,
    4: 356,
    5: 303,
    6: 330,
    7: 326,
    8: 348,
    9: 335,
    10: 315,
    11: 215,
    12: 169,
    13: 151,
    14: 105,
    15: 74,
}
SCOP_NO_HEAT_C = 16.0  # the standard's heating load falls to nothing here
DEFAULT_HOT_WATER_COP = 2.5
HOT_WATER_COP_RANGE = (1.0, 7.0)  # outside this, a reading or setting is wrong (as heating)
MIN_HEATING_KWH = 5.0  # below this a period's heating SCOP means little
MIN_HOT_WATER_KWH = 2.0
DAY_MINIMUM = 1.0  # kWh: a single day's COP needs less behind it
REHEAT_FLOW_C = 48.0  # space heating flow stays below this; a cylinder reheat climbs past it
REHEAT_RISE_RATE = 0.2  # °C a minute: how fast the flow climbs at the start of a reheat
REHEAT_STEP = timedelta(minutes=10)  # flow readings further apart than this say nothing
REHEAT_WINDOW = timedelta(minutes=5)  # the climb's rate is judged over this long
# Tank and flow both unchanged for this long up to the end of a reheat: the readings had
# frozen. In 20 real reheats (30 Oct to 10 Nov 2026) the longest such quiet was 2.7 minutes.
FROZEN = timedelta(minutes=10)

UNKNOWN = {"unavailable", "unknown", ""}
OFF = {"off", "idle", "standby", "none", "false", "0"}
HEATING_ON = {"heat", "heat_cool", "auto", "heating"}


# --- Reading Home Assistant ---------------------------------------------------------------------


def mode(state: dict | None, heating: bool = False) -> float | None:
    """1.0 if the entity shows that mode is on, 0.0 if not, None if it cannot be read.

    Hot water: anything but off (Samsung's water heater shows "heat_pump" only while it is
    reheating the tank). Heating: a climate entity set to heat.
    """
    if not state:
        return None
    value = str(state.get("state", "")).strip().lower()
    if value in UNKNOWN:
        return None
    if heating:
        return 1.0 if value in HEATING_ON or value == "on" else 0.0
    return 0.0 if value in OFF else 1.0


def flow_value(state: dict | None, from_attribute: bool) -> float | None:
    """The flow temperature: a sensor's state, or a climate entity's current temperature."""
    if not state:
        return None
    if from_attribute:
        value = weather.celsius(state.get("attributes", {}).get("current_temperature"), None)
    else:
        value = weather.reading(state)
    return value if value is not None and 5 <= value <= 85 else None


def target_value(state: dict | None) -> float | None:
    """The flow temperature the heating is asking for: a climate entity's set temperature."""
    if not state:
        return None
    value = weather.celsius(state.get("attributes", {}).get("temperature"), None)
    return value if value is not None and 5 <= value <= 85 else None


def sources(hot_water: str, heating: str, flow: str) -> list[tuple[str, str, Callable]]:
    """(entity, metric, how to read a state) for each entity named in the options."""
    found = []
    if hot_water:
        found.append((hot_water, HOT_WATER_MODE, mode))
    if heating:
        found.append((heating, HEATING_MODE, lambda s: mode(s, heating=True)))
    if flow:
        found.append((flow, FLOW, lambda s: flow_value(s, False)))
    elif heating.startswith("climate."):
        found.append((heating, FLOW, lambda s: flow_value(s, True)))
    if heating.startswith("climate."):
        found.append((heating, FLOW_TARGET, target_value))
    return found


def rows(
    states: dict[str, dict], hot_water: str, heating: str, flow: str, now: datetime
) -> list[tuple[datetime, str, float]]:
    """Database rows for the heat pump's modes and flow temperature now."""
    found = []
    for entity, metric, read in sources(hot_water, heating, flow):
        value = read(states.get(entity))
        if value is not None:
            found.append((now, metric, value))
    return found


def fill_in(
    changes: list[tuple[datetime, float | None]], end: datetime
) -> list[tuple[datetime, float]]:
    """Readings every few minutes from a list of changes, as if they had been polled.

    History only records changes: a heat pump off for six hours has one entry. Repeating
    each value until the next change makes it look like the readings collected live.
    """
    filled = []
    ordered = sorted(changes, key=lambda c: c[0])
    for index, (when, value) in enumerate(ordered):
        if value is None:
            continue
        until = ordered[index + 1][0] if index + 1 < len(ordered) else end
        cursor = when
        while cursor < until:
            filled.append((cursor, value))
            cursor += timedelta(seconds=EVERY)
    return filled


def backfill(
    db: Database, client: httpx.Client, hot_water: str, heating: str, flow: str, now: datetime
) -> int:
    """Bring in the modes Home Assistant still has (about ten days), once for each entity."""
    added = 0
    for entity, metric, read in sources(hot_water, heating, flow):
        done = f"heatpump_backfilled:{entity}:{metric}"
        if db.get_setting(done):
            continue
        start = now - timedelta(days=HISTORY_DAYS)
        response = client.get(
            f"/api/history/period/{start.astimezone(UTC):%Y-%m-%dT%H:%M:%S}+00:00",
            params={
                "end_time": now.astimezone(UTC).isoformat(),
                "filter_entity_id": entity,
                "significant_changes_only": "0",
            },
            timeout=120,
        )
        response.raise_for_status()
        changes = []
        for series in response.json():
            for state in series:
                when = state.get("last_updated") or state.get("last_changed")
                if when:
                    moment = datetime.fromisoformat(when).astimezone(UTC)
                    changes.append((moment, read({**state, "entity_id": entity})))
        added += db.insert_readings((when, metric, value) for when, value in fill_in(changes, now))
        db.set_setting(done, now.isoformat())
    return added


# --- A heat meter ------------------------------------------------------------------------------


def _meter_at(stamps: list[float], values: list[float], moment: float) -> float | None:
    """A meter's reading at a moment, in a straight line between the readings either side;
    None unless there are readings within METER_GAP on both sides."""
    index = bisect_left(stamps, moment)
    if index < len(stamps) and stamps[index] == moment:
        return values[index]
    if index == 0 or index == len(stamps):
        return None
    s0, s1 = stamps[index - 1], stamps[index]
    if s1 - s0 > METER_GAP.total_seconds():
        return None
    return values[index - 1] + (values[index] - values[index - 1]) * (moment - s0) / (s1 - s0)


def _covered(stamps: list[float], start: float, end: float) -> bool:
    """True if no two readings (counting the ones either side of the period) are more than
    METER_GAP apart between `start` and `end`."""
    low = max(0, bisect_right(stamps, start) - 1)
    high = min(len(stamps), bisect_left(stamps, end) + 1)
    inside = stamps[low:high]
    if not inside or inside[0] > start or inside[-1] < end:
        return False
    gap = METER_GAP.total_seconds()
    return all(b - a <= gap for a, b in zip(inside, inside[1:], strict=False))


def _meters(*series: list[tuple[datetime, float]]) -> list[tuple[list[float], list[float]]]:
    found = []
    for samples in series:
        points = sorted((t.astimezone(UTC).timestamp(), v) for t, v in samples)
        found.append(([t for t, _ in points], [v for _, v in points]))
    return found


def _between(meters: list, start: datetime, end: datetime) -> dict | None:
    """Heat from each meter between two moments, or None unless both cover all of it."""
    first, last = start.timestamp(), end.timestamp()
    heats = []
    for stamps, values in meters:
        if not _covered(stamps, first, last):
            return None
        before, after = _meter_at(stamps, values, first), _meter_at(stamps, values, last)
        if before is None or after is None or after - before < -METER_RESET_KWH:
            return None
        heats.append(after - before)
    return {"heating_heat_kwh": heats[0], "hot_water_heat_kwh": heats[1]}


def metered_between(
    heating: list[tuple[datetime, float]],
    hot_water: list[tuple[datetime, float]],
    start: datetime,
    end: datetime,
) -> dict | None:
    """A heat meter's heat between two moments (today so far, say), as metered_heat gives
    a day's; None unless both meters cover all of it."""
    return _between(_meters(heating, hot_water), start, end)


def metered_heat(
    heating: list[tuple[datetime, float]],
    hot_water: list[tuple[datetime, float]],
    start: datetime,
    end: datetime,
    timezone: ZoneInfo,
) -> dict[date, dict]:
    """Each whole local day's heat from a heat meter's two lifetime readings (heating, hot
    water): {"heating_heat_kwh", "hot_water_heat_kwh"} for the days both meters cover.

    The raw differences, not a Counter's: the meters fall a little during defrosts, and
    that heat really is taken back. A fall bigger than METER_RESET_KWH is a meter that was
    reset or replaced, and that day is left out.
    """
    meters = _meters(heating, hot_water)
    found: dict[date, dict] = {}
    day = start.astimezone(timezone).date()
    while True:
        a = datetime.combine(day, datetime.min.time(), timezone)
        b = datetime.combine(day + timedelta(days=1), datetime.min.time(), timezone)
        if b > end:
            break
        if a >= start:
            heat = _between(meters, a, b)
            if heat is not None:
                found[day] = heat
        day += timedelta(days=1)
    return found


def from_meter(tuned: dict, metered: dict[date, dict], measured: dict[date, dict]) -> dict:
    """Eta and the hot water COP set from the days a heat meter covers (and the heat pump's
    modes split): the heat it measured over the electricity, against the ideal efficiency
    at those days' flow temperatures. Figures without enough behind them are left alone."""
    result = dict(tuned)
    heat = ideal_heat = heating_kwh = water_heat = water_kwh = 0.0
    days = 0
    for day, meter in metered.items():
        row = measured.get(day)
        if not row:
            continue
        days += 1
        water_heat += meter["hot_water_heat_kwh"]
        water_kwh += row["hot_water_kwh"]
        if row["heating_kwh"] > 0 and row["ideal_kwh"] >= 0.5 * row["heating_kwh"]:
            heat += meter["heating_heat_kwh"]
            ideal_heat += row["heating_kwh"] * row["ideal"] / row["ideal_kwh"]
            heating_kwh += row["heating_kwh"]
    result["metered_days"] = days
    if heating_kwh >= MIN_METERED_HEATING_KWH and ideal_heat > 0:
        eta = heat / ideal_heat
        if METERED_ETA_RANGE[0] <= eta <= METERED_ETA_RANGE[1]:
            result["eta"], result["eta_source"] = round(eta, 3), "metered"
        else:
            result["eta_metered"] = round(eta, 3)  # kept to show, not used
    if water_kwh >= MIN_METERED_HOT_WATER_KWH:
        cop = water_heat / water_kwh
        if HOT_WATER_COP_RANGE[0] <= cop <= HOT_WATER_COP_RANGE[1]:
            result["hot_water_cop"], result["hot_water_cop_source"] = round(cop, 2), "metered"
        else:
            result["hot_water_cop_metered"] = round(cop, 2)
    return result


# --- Working with the readings ------------------------------------------------------------------


class Steps:
    """A reading that holds until the next one (for at most HOLD): a mode, or a temperature."""

    def __init__(self, samples: list[tuple[datetime, float]]) -> None:
        points = sorted((t.astimezone(UTC).timestamp(), v) for t, v in samples)
        self.stamps = [t for t, _ in points]
        self.values = [v for _, v in points]
        self.hold = HOLD.total_seconds()

    def __bool__(self) -> bool:
        return bool(self.stamps)

    def _pieces(self, a: float, b: float):
        """(seconds, value) for each stretch of [a, b) a reading covers."""
        index = max(0, bisect_right(self.stamps, a) - 1)
        while index < len(self.stamps) and self.stamps[index] < b:
            begun = self.stamps[index]
            follows = self.stamps[index + 1] if index + 1 < len(self.stamps) else begun + self.hold
            low, high = max(begun, a), min(follows, begun + self.hold, b)
            if high > low:
                yield high - low, self.values[index]
            index += 1

    def mean(self, start: datetime, end: datetime, cover: float = 0.5) -> float | None:
        """Time-weighted average between two moments; None if under `cover` of it is known."""
        a, b = start.timestamp(), end.timestamp()
        seconds = weighted = 0.0
        for length, value in self._pieces(a, b):
            if value is None:  # not known then (see thawed)
                continue
            seconds += length
            weighted += length * value
        return weighted / seconds if b > a and seconds >= cover * (b - a) else None

    def highest(self, start: datetime, end: datetime) -> float | None:
        """The highest reading in force at any time between two moments; None if none."""
        pieces = self._pieces(start.timestamp(), end.timestamp())
        values = [value for _, value in pieces if value is not None]
        return max(values) if values else None

    def runs(self, start: datetime, end: datetime) -> list[tuple[datetime, datetime]]:
        """Stretches during which the mode was on (an average of a half or more)."""
        found: list[list[float]] = []
        a, b = start.timestamp(), end.timestamp()
        index = max(0, bisect_right(self.stamps, a) - 1)
        while index < len(self.stamps) and self.stamps[index] < b:
            begun = self.stamps[index]
            follows = self.stamps[index + 1] if index + 1 < len(self.stamps) else begun + self.hold
            stop = min(follows, begun + self.hold, b)
            if self.values[index] >= 0.5 and stop > begun:
                if found and begun - found[-1][1] <= 1:
                    found[-1][1] = stop
                else:
                    found.append([max(begun, a), stop])
            index += 1
        return [(datetime.fromtimestamp(s, UTC), datetime.fromtimestamp(e, UTC)) for s, e in found]


def frozen_ends(
    hot_water: Steps, tank: Steps, flow: Steps | None, start: datetime, end: datetime
) -> list[tuple[datetime, datetime]]:
    """(from, to) of the end of each hot water run where the readings had frozen.

    SmartThings sometimes stops sending just as a reheat ends, so the hot water mode stays
    "on" until the integration is reloaded (11 Nov 2026: the reheat ended at 04:38, the mode
    read on until 05:30, and 0.8 kWh of heating was counted as hot water). In a real reheat
    the tank or the flow changes every minute or two. So where neither changed for FROZEN or
    more up to the end of a run, though the tank was still being read, the reheat ended at
    the last change.
    """

    def changes(steps: Steps | None) -> list[float]:
        if not steps:
            return []
        pairs = zip(steps.stamps[1:], steps.values, steps.values[1:], strict=False)
        return [
            t
            for t, was, now in pairs
            if was is not None and now is not None and abs(now - was) > 1e-6
        ]

    moved = sorted(changes(tank) + changes(flow))
    found = []
    for begun, finished in hot_water.runs(start, end):
        a, b = begun.timestamp(), finished.timestamp()
        index = bisect_left(moved, b) - 1
        if index < 0 or moved[index] <= a:
            continue  # nothing moved in the whole run: no telling when it ended
        last = moved[index]
        # Readings taken in the quiet: sparse readings (history brought in every five
        # minutes or more) can't tell a quiet from the gap between two of them.
        read = bisect_left(tank.stamps, b) - bisect_right(tank.stamps, last)
        if b - last >= FROZEN.total_seconds() and read >= 2:
            found.append((datetime.fromtimestamp(last, UTC), finished))
    return found


def thawed(modes: dict[str, list], tank: list) -> dict[str, list]:
    """The mode readings with the frozen end of each hot water run (frozen_ends) put right:
    the hot water off from when the readings froze, and the heating mode and the flow not
    known until they came back (so that electricity counts as heating, at the day's other
    flow temperatures)."""
    hot = modes.get(HOT_WATER_MODE) or []
    if not hot or not tank:
        return modes
    spells = frozen_ends(
        Steps(hot),
        Steps(tank),
        Steps(modes.get(FLOW) or []),
        hot[0][0],
        hot[-1][0] + timedelta(seconds=1),
    )
    if not spells:
        return modes
    starts = [a for a, _ in spells]

    def frozen(when: datetime) -> bool:
        index = bisect_right(starts, when) - 1
        return index >= 0 and when < spells[index][1]

    fixed = dict(modes)
    for metric, value in ((HOT_WATER_MODE, 0.0), (HEATING_MODE, None), (FLOW, None)):
        if modes.get(metric):
            kept = [p for p in modes[metric] if not frozen(p[0])]
            fixed[metric] = sorted(kept + [(a, value) for a in starts], key=lambda p: p[0])
    return fixed


def flow_reheats(
    flow: Steps, target: Steps | None = None
) -> list[tuple[datetime, datetime, float]]:
    """(start, end, rise) of each climb of the flow past REHEAT_FLOW_C.

    Only a cylinder reheat sends the flow that hot, so the climb is hot water whatever the
    mode entities say: SmartThings sometimes stops sending the mode changes while the flow
    temperature keeps coming (28 Oct 2026: heating "on", water heater "off" through a
    reheat). Each climb is followed back to where it began, while it was rising by
    REHEAT_RISE_RATE or more, and forward until it stops rising. Only the climb counts: the
    flow stays hot for half an hour after a reheat while it cools.

    `target` is the flow the heating was asking for. A climb that reached REHEAT_FLOW_C
    while it asked for that much or more is the heating doing as told, not a reheat: on
    27 Oct 2026 a plumber set the heating to 50–64 °C to test a radiator and the flow
    climbed to 55 °C with the hot water off. Weather compensation could ask for that much
    in a hard frost.
    """
    points = [(t, v) for t, v in zip(flow.stamps, flow.values, strict=True) if v is not None]
    stamps = [t for t, _ in points]
    step = REHEAT_STEP.total_seconds()
    window = REHEAT_WINDOW.total_seconds()

    def rise_before(index: int) -> float:
        """How much the flow rose in the window up to this reading."""
        earlier = bisect_right(stamps, stamps[index] - window) - 1
        return points[index][1] - points[earlier][1] if earlier >= 0 else 0.0

    found: list[tuple[datetime, datetime, float]] = []
    index = 1
    while index < len(points):
        (t0, v0), (t1, v1) = points[index - 1], points[index]
        if not (v1 > v0 and v1 >= REHEAT_FLOW_C and t1 - t0 <= step):
            index += 1
            continue
        end, risen = index, t1
        ahead = index + 1
        while ahead < len(points):
            (ta, va), (tb, vb) = points[ahead - 1], points[ahead]
            if tb - ta > step or vb < va or (vb == va and tb - risen > window):
                break
            if vb > va:
                end, risen = ahead, tb
            ahead += 1
        begun = index - 1
        while begun >= 1:
            (ta, va), (tb, vb) = points[begun - 1], points[begun]
            if tb - ta > step or va > vb or rise_before(begun) < REHEAT_RISE_RATE * window / 60:
                break
            begun -= 1
        first = datetime.fromtimestamp(points[begun][0], UTC)
        last = datetime.fromtimestamp(points[end][0], UTC)
        # What the heating asked for when the flow reached REHEAT_FLOW_C: Samsung's set
        # temperature can jump later in a real reheat, so only that moment counts.
        crossed = next(t for t, v in points[begun : end + 1] if v >= REHEAT_FLOW_C)
        moment = datetime.fromtimestamp(crossed, UTC)
        asked = target.highest(moment - timedelta(seconds=1), moment) if target else None
        if asked is None or asked < REHEAT_FLOW_C:
            found.append((first, last, points[end][1] - points[begun][1]))
        index = ahead
    return found


def carnot(flow_c: float, outdoor_c: float) -> float:
    """The ideal efficiency between outdoor air and the flow water, allowing for the
    few degrees each heat exchanger needs (3 °C above the flow, 5 °C below outside)."""
    hot = flow_c + 3
    lift = max(5.0, hot - (outdoor_c - 5))
    return (hot + 273.15) / lift


def used_in(
    spans: list[tuple[datetime, datetime]],
    used: Callable[[datetime, datetime], float],
    start: datetime,
    end: datetime,
) -> float | None:
    """The electricity used in the parts of [start, end) the spans cover (overlaps counted
    once); None if they cover none of it."""
    pieces = sorted((max(a, start), min(b, end)) for a, b in spans if a < end and b > start)
    merged: list[list[datetime]] = []
    for a, b in pieces:
        if b <= a:
            continue
        if merged and a <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    if not merged:
        return None
    return sum(max(0.0, used(a, b) or 0.0) for a, b in merged)


def split(
    hot_water: Steps,
    heating: Steps,
    flow: Steps,
    outdoor: Tank,
    used: Callable[[datetime, datetime], float],
    start: datetime,
    end: datetime,
    timezone: ZoneInfo,
    spells: list | None = None,
    target: Steps | None = None,
) -> dict[date, dict]:
    """Hot water, heating and standby kWh for each day the hot water mode covers.

    In each half hour, hot water gets the electricity used while the hot water mode was on
    (or the half hour's electricity times the share of it the mode was on, where its minutes
    can't be told apart); the rest goes to heating if heating was switched on, otherwise to
    standby. Also
    gathers, for heating, the electricity times the ideal efficiency at that half hour's
    flow and outdoor temperatures (multiplied by eta later, it gives the heat), and the
    (outdoor, flow) pairs for working out the weather compensation curve.

    `spells` are catch-ups after the readings froze (hotwater.catch_ups): the modes read
    then were stale, so electricity in them goes to hot water, unless heating was on. A
    climb of the flow past REHEAT_FLOW_C (flow_reheats) is hot water even if heating was on,
    unless the heating's `target` flow was that high itself.
    """
    climbs = Spells(flow_reheats(flow, target) if flow else [])
    spells = Spells(spells)
    days: dict[date, dict] = {}
    for piece_start, piece_end in half_hour_slots(start, end):
        day = days.setdefault(
            piece_start.astimezone(timezone).date(),
            {
                "hot_water_kwh": 0.0,
                "heating_kwh": 0.0,
                "other_kwh": 0.0,
                "ideal": 0.0,
                "ideal_kwh": 0.0,
                "pairs": [],
                "covered_hours": 0.0,
                "hours": 0.0,
            },
        )
        hours = (piece_end - piece_start).total_seconds() / 3600
        day["hours"] += hours
        kwh = max(0.0, used(piece_start, piece_end) or 0.0)
        share = hot_water.mean(piece_start, piece_end)
        heating_on = heating.mean(piece_start, piece_end) if heating else None
        stale = caught_up(spells, piece_start, piece_end)
        if stale and not (heating_on is not None and heating_on > 0):
            share = max(share or 0.0, stale)
        climbing = caught_up(climbs, piece_start, piece_end)
        if climbing and share is not None:
            share = max(share, climbing)
        if share is None:
            day["heating_kwh"] += kwh  # not known: left out of the measured days below
            continue
        day["covered_hours"] += hours
        # Hot water gets the electricity used in its own minutes, not the half hour's average:
        # a reheat draws hardest near its end (3-5 kW against 1-2 kW for the heating), so a
        # share of time would leave part of it in heating.
        spans = hot_water.runs(piece_start, piece_end)
        spans += [(a, b) for a, b, _ in climbs.meeting(piece_start, piece_end)]
        if stale and not (heating_on is not None and heating_on > 0):
            spans += [(a, b) for a, b, _ in spells.meeting(piece_start, piece_end)]
        water = used_in(spans, used, piece_start, piece_end) if share > 0 else 0.0
        if water is None:
            water = kwh * share
        water = min(kwh, water)
        rest = kwh - water
        day["hot_water_kwh"] += water
        if heating_on is not None and heating_on <= 0:
            day["other_kwh"] += rest
            continue
        day["heating_kwh"] += rest
        # The flow sensor shows the hot water's flow during a reheat: only use it when the
        # half hour was mostly heating.
        middle = piece_start + (piece_end - piece_start) / 2
        out = outdoor.at(middle) if outdoor else None
        temperature = flow.mean(piece_start, piece_end) if flow and share < 0.2 else None
        if rest > 0.01 and out is not None and temperature is not None:
            day["ideal"] += rest * carnot(temperature, out)
            day["ideal_kwh"] += rest
            day["pairs"].append((out, temperature, rest))

    return {
        when: {k: v for k, v in row.items() if k not in ("covered_hours", "hours")}
        for when, row in days.items()
        if row["hours"] and row["covered_hours"] / row["hours"] >= MIN_COVER
    }


def mains_c(day: date) -> float:
    """A typical UK mains water temperature for the day of the year: about 8 °C in February,
    17 °C in August."""
    return 12.5 + 4.5 * math.cos(2 * math.pi * (day.timetuple().tm_yday - 220) / 365)


def reheat_heat(
    litres: float,
    before: float,
    peak: float,
    sensor_height: float | None = None,
    top: float | None = None,
    cold: float | None = None,
) -> float:
    """Heat put into the cylinder by a reheat, kWh.

    Without the sensor's height, the whole tank is taken to rise from the sensor's reading to
    its peak. With it (a share of the tank's height, from the bottom), the tank is taken in two
    parts, as it sits in layers: cold mains water comes in at the bottom and pushes the hot
    water up. How far the sensor has fallen from the top's temperature towards the mains
    temperature says how much cold water has come in (none after standing losses only, the
    most when the sensor reads the mains):

    * below the sensor, the water runs from the sensor's reading down to the mains
      temperature at the bottom, in proportion;
    * above it, from the sensor's reading up to the top, which is still at the last reheat's
      peak (the showers did not run cold);
    * at the end the sensor reads the peak and the whole tank is at least that.
    """
    if sensor_height is None or not 0 < sensor_height < 1:
        return litres * WATER_KWH_PER_LITRE_K * max(0.0, peak - before)
    top = peak if top is None else max(before, min(top, peak))
    cold = before if cold is None else min(cold, before)
    drawn = (top - before) / (top - cold) if top > cold else 0.0
    bottom = before - drawn * (before - cold)
    lower = peak - (bottom + before) / 2
    upper = peak - (before + top) / 2
    rise = sensor_height * lower + (1 - sensor_height) * upper
    return litres * WATER_KWH_PER_LITRE_K * max(0.0, rise)


def reheats(
    hot_water: Steps,
    tank: Steps,
    flow: Steps,
    outdoor: Tank,
    used: Callable[[datetime, datetime], float],
    litres: float,
    start: datetime,
    end: datetime,
    timezone: ZoneInfo,
    cylinder: dict | None = None,
) -> list[dict]:
    """Each hot water reheat: electricity used, heat put into the cylinder, conditions.

    `cylinder` may give the sensor's height in the tank (sensor_height_pct), the heat pump's
    most output (max_output_kw) and the mains water temperature (cold_water_c); see
    reheat_heat."""
    cylinder = cylinder or {}
    height = cylinder.get("sensor_height_pct")
    height = height / 100 if height else None
    max_kw = cylinder.get("max_output_kw")
    found = []
    for begun, finished in hot_water.runs(start, end):
        kwh = max(0.0, used(begun, finished) or 0.0)

        # The coolest the tank was around the start (a draw-off may still be settling), and
        # its peak: it keeps reading higher for a few minutes after the reheat stops.
        def readings(a: datetime, b: datetime) -> list[float]:
            low = bisect_left(tank.stamps, a.timestamp())
            return tank.values[low : bisect_right(tank.stamps, b.timestamp(), low)]

        held = tank.mean(begun, begun + timedelta(minutes=1), 0.5)
        around = readings(begun - timedelta(minutes=10), begun + timedelta(minutes=10))
        before = min([*around, *([held] if held is not None else [])], default=None)
        peak = max(readings(begun, finished + timedelta(minutes=20)), default=None)
        if before is None or peak is None:
            continue
        rise = max(0.0, peak - before)
        day = begun.astimezone(timezone).date()
        # The top of the tank: as hot as the last reheat left it.
        top = tank.highest(begun - TOP_LOOKBACK, begun - timedelta(minutes=10))
        cold = cylinder.get("cold_water_c") or mains_c(day)
        heat = reheat_heat(litres, before, peak, height, top, cold)
        capped = False
        if max_kw:
            most = max_kw * (finished - begun).total_seconds() / 3600
            if heat > most:
                heat, capped = most, True
        middle = begun + (finished - begun) / 2
        out = outdoor.at(middle) if outdoor else None
        temperature = flow.mean(begun, finished, 0.3) if flow else None
        found.append(
            {
                "day": day,
                "start": begun,
                "minutes": round((finished - begun).total_seconds() / 60),
                "kwh": kwh,
                "heat_kwh": heat,
                "capped": capped,
                "from_c": before,
                "to_c": peak,
                "rise_c": rise,
                "legionella": peak >= LEGIONELLA_C,
                # Without a flow reading, the flow runs a few degrees above the tank.
                "ideal": carnot(
                    temperature if temperature else peak + 5, out if out is not None else 10.0
                ),
            }
        )
    return found


def design_eta(scop: float, flow_c: float, outdoor_c: float, indoor_c: float = 20.0) -> float:
    """The share of the ideal efficiency that gives this SCOP, the way SCOP is rated: over
    the standard's average climate, the load falling from full at the design outdoor
    temperature to nothing at 16 °C, the flow following a straight weather compensation
    curve from the design flow down to the indoor temperature."""
    heat = ideal_electricity = 0.0
    for outdoor, hours in SCOP_CLIMATE_HOURS.items():
        load = max(0.0, SCOP_NO_HEAT_C - outdoor) * hours
        share = (indoor_c - outdoor) / (indoor_c - outdoor_c) if indoor_c > outdoor_c else 1.0
        flow = min(flow_c, max(indoor_c, indoor_c + (flow_c - indoor_c) * share))
        heat += load
        ideal_electricity += load / carnot(flow, outdoor)
    return scop * ideal_electricity / heat


def calibrate(runs: list[dict], design: dict | None = None) -> dict:
    """Eta from the design (or an entered share), and the hot water COP from the latest
    reheats; typical figures without them."""
    useful = [r for r in runs if r["kwh"] >= MIN_RUN_KWH and r["rise_c"] >= MIN_RUN_RISE_C]
    # The latest only, so a change to the heat pump (a booster heater kept out of the
    # reheats, say) shows within days rather than being outweighed by months of old ones.
    useful = sorted(useful, key=lambda r: r.get("start") or r["day"])[-RECENT_RUNS:]
    result = {
        "reheats": len(useful),
        "legionella_reheats": sum(1 for r in useful if r["legionella"]),
        "eta": DEFAULT_ETA,
        "eta_source": "assumed",
        "hot_water_cop": DEFAULT_HOT_WATER_COP,
        "hot_water_cop_source": "assumed",
    }
    design = design or {}
    low, high = ETA_RANGE
    if design.get("heating_share_pct"):
        found, source = design["heating_share_pct"] / 100, "set"
    elif design.get("design_scop") and design.get("design_flow_c"):
        found = design_eta(
            design["design_scop"],
            design["design_flow_c"],
            design.get("outdoor_c", -3.0),
            design.get("indoor_c", 20.0),
        )
        source = "design"
    else:
        found, source = None, None
    if found is not None:
        if low <= found <= high:
            result["eta"], result["eta_source"] = round(found, 3), source
        else:  # a figure mistyped, say: keep the typical one, and say why
            result["eta_source"], result["eta_measured"] = "out of range", round(found, 3)
    if len(useful) >= MIN_RUNS:
        kwh = sum(r["kwh"] for r in useful)
        cop = sum(r["heat_kwh"] for r in useful) / kwh if kwh > 0 else 0.0
        if HOT_WATER_COP_RANGE[0] <= cop <= HOT_WATER_COP_RANGE[1]:
            result["hot_water_cop"] = round(cop, 2)
            result["hot_water_cop_source"] = "measured"
        elif kwh > 0:
            result["hot_water_cop_source"] = "out of range"
            result["hot_water_cop_measured"] = round(cop, 2)
    return result


def curve(pairs: list[tuple[float, float, float]]) -> dict:
    """The weather compensation curve: flow temperature against outdoor temperature.

    Fitted from the half hours of heating (weighted by the electricity used); a typical
    curve (50 °C at -3 °C outside, 30 °C at 15 °C) until there is enough to go on.
    """
    weight = sum(w for _, _, w in pairs)
    slope, source = -20 / 18, "assumed"
    middle_out, middle_flow = 15.0, 30.0
    if len(pairs) >= 24 and weight > 0:
        middle_out = sum(o * w for o, _, w in pairs) / weight
        middle_flow = sum(f * w for _, f, w in pairs) / weight
        spread = sum(w * (o - middle_out) ** 2 for o, _, w in pairs) / weight
        if spread >= 4:  # outdoor temperatures at least about 2 °C apart
            fitted = (
                sum(w * (o - middle_out) * (f - middle_flow) for o, f, w in pairs) / weight / spread
            )
            slope = min(0.0, max(-3.0, fitted))
            source = "measured"
        else:
            source = "partly measured"

    def at(outdoor: float) -> float:
        return round(min(60.0, max(25.0, middle_flow + slope * (outdoor - middle_out))), 1)

    return {"source": source, "at_minus_3": at(-3), "at_7": at(7), "at_15": at(15), "flow": at}


def summarise(name: str, members: list[dict], minimum: float = MIN_HEATING_KWH) -> dict:
    """Totals and efficiencies over some days (from `estimate`'s daily figures). A figure
    is only given with at least `minimum` kWh behind it (less for hot water)."""

    def total(key: str) -> float:
        return sum(m[key] for m in members)

    water, heating_kwh, other = total("hot_water_kwh"), total("heating_kwh"), total("other_kwh")
    water_heat, heating_heat = total("hot_water_heat_kwh"), total("heating_heat_kwh")
    electricity = water + heating_kwh + other
    water_minimum = min(MIN_HOT_WATER_KWH, minimum / 2)
    return {
        "name": name,
        "days": len(members),
        "measured_days": sum(1 for m in members if m["source"] in ("modes", "metered")),
        "metered_days": sum(1 for m in members if m["source"] == "metered"),
        "kwh": round(electricity, 1),
        "hot_water_kwh": round(water, 1),
        "heating_kwh": round(heating_kwh, 1),
        "other_kwh": round(other, 1),
        "heat_kwh": round(water_heat + heating_heat),
        "hot_water_heat_kwh": round(water_heat, 1),
        "heating_heat_kwh": round(heating_heat, 1),
        "hot_water_cop": round(water_heat / water, 2) if water >= water_minimum else None,
        "heating_scop": round(heating_heat / heating_kwh, 2) if heating_kwh >= minimum else None,
        "scop": (
            round((water_heat + heating_heat) / electricity, 2) if electricity >= minimum else None
        ),
    }


def curve_from(saved: dict) -> dict:
    """A curve as `curve` returns it, from its saved points (to reuse a fitted curve)."""
    low, high = saved["at_minus_3"], saved["at_15"]

    def at(outdoor: float) -> float:
        return round(min(60.0, max(25.0, low + (high - low) * (outdoor + 3) / 18)), 1)

    return {**saved, "flow": at}


CALIBRATION = (
    "reheats",
    "legionella_reheats",
    "eta",
    "eta_source",
    "eta_measured",
    "hot_water_cop",
    "hot_water_cop_source",
    "hot_water_cop_measured",
    "metered_days",
    "eta_metered",
    "hot_water_cop_metered",
)
DAILY_KEPT = 400  # days of daily figures returned, for the cost tiles


def estimate(
    used: dict[date, float],
    temperature: dict[date, float],
    measured: dict[date, dict],
    runs: list[dict],
    hot_water_fallback: dict[date, float],
    warm_day_kwh: float | None,
    today: date,
    litres: float | None,
    calibration: dict | None = None,
    design: dict | None = None,
    metered: dict[date, dict] | None = None,
) -> dict:
    """Estimated SCOP by month and by year.

    Days a heat meter covers (`metered`, from metered_heat) and the modes split use the heat
    it measured, and set eta and the hot water COP for the rest (from_meter).

    Days with the heat pump's modes are split exactly and use their own flow temperatures;
    earlier days are split from the tank or the usual warm-day use, and take their flow
    temperature from the weather compensation curve. Every day uses the same eta and hot
    water COP, so the whole year can be estimated even though the modes only go back a
    little way.
    """
    if calibration:  # figures already worked out over a longer stretch
        tuned = {k: v for k, v in calibration.items() if k in CALIBRATION}
        weather_curve = curve_from(calibration["curve"])
    else:
        tuned = calibrate(runs if litres else [], design)
        if metered:
            tuned = from_meter(tuned, metered, measured)
        weather_curve = curve([p for row in measured.values() for p in row["pairs"]])
    eta, water_cop = tuned["eta"], tuned["hot_water_cop"]
    by_day_runs: dict[date, list[dict]] = {}
    for run in runs if litres else []:
        if run["kwh"] >= MIN_RUN_KWH:
            by_day_runs.setdefault(run["day"], []).append(run)

    metered = metered or {}
    days = []
    for day in sorted(set(used) | set(measured)):
        outside = temperature.get(day)
        if day in measured and day in metered:
            row, meter = measured[day], metered[day]
            days.append(
                {
                    "day": day,
                    "source": "metered",
                    "hot_water_kwh": row["hot_water_kwh"],
                    "heating_kwh": row["heating_kwh"],
                    "other_kwh": row["other_kwh"],
                    "hot_water_heat_kwh": meter["hot_water_heat_kwh"],
                    "heating_heat_kwh": meter["heating_heat_kwh"],
                }
            )
            continue
        if day in measured:
            row = measured[day]
            water, heating_kwh, other = row["hot_water_kwh"], row["heating_kwh"], row["other_kwh"]
            source = "modes"
        elif day in used:
            kwh = used[day]
            known = hot_water_fallback.get(day)
            water = min(kwh, known if known is not None else (warm_day_kwh or 0.0))
            heating_kwh, other = kwh - water, 0.0
            source = "tank" if known is not None else "estimated"
        else:
            continue
        if (
            heating_kwh > 0.05
            and outside is None
            and not (day in measured and measured[day]["ideal_kwh"] >= 0.5 * heating_kwh)
        ):
            continue  # no way to model this day's heating
        # Heating heat: measured flow temperatures where there are enough, else the curve.
        if day in measured and measured[day]["ideal_kwh"] >= 0.5 * heating_kwh > 0:
            ideal = measured[day]["ideal"] / measured[day]["ideal_kwh"]
        elif heating_kwh > 0 and outside is not None:
            ideal = carnot(weather_curve["flow"](outside), outside)
        else:
            ideal = 0.0
        heating_heat = heating_kwh * min(7.0, eta * ideal)
        # Hot water heat: that day's measured reheats where they cover most of it.
        today_runs = by_day_runs.get(day, [])
        run_kwh = sum(r["kwh"] for r in today_runs)
        day_cop = sum(r["heat_kwh"] for r in today_runs) / run_kwh if run_kwh else 0.0
        if (
            tuned["hot_water_cop_source"] == "measured"
            and water > 0
            and run_kwh >= 0.5 * water
            and HOT_WATER_COP_RANGE[0] <= day_cop <= HOT_WATER_COP_RANGE[1]
        ):
            water_heat = water * day_cop
        else:
            water_heat = water * water_cop
        days.append(
            {
                "day": day,
                "source": source,
                "hot_water_kwh": water,
                "heating_kwh": heating_kwh,
                "other_kwh": other,
                "hot_water_heat_kwh": water_heat,
                "heating_heat_kwh": heating_heat,
            }
        )

    def grouped(key) -> list[dict]:
        groups: dict[str, list[dict]] = {}
        for item in days:
            groups.setdefault(key(item["day"]), []).append(item)
        return [summarise(name, members) for name, members in sorted(groups.items())]

    months = grouped(lambda d: f"{d:%Y-%m}")
    years = grouped(lambda d: f"{d:%Y}")
    year_ago = [d for d in days if (today - d["day"]).days < 365]
    modes_from = min(
        (d["day"] for d in days if d["source"] in ("modes", "metered")), default=None
    )
    metered_from = min((d["day"] for d in days if d["source"] == "metered"), default=None)
    return {
        "has_data": bool(days),
        **{k: v for k, v in tuned.items()},
        "litres": litres,
        "curve": {k: v for k, v in weather_curve.items() if k != "flow"},
        "modes_from": modes_from,
        "metered_from": metered_from,
        "months": months,
        "years": years,
        "this_month": next((m for m in months if m["name"] == f"{today:%Y-%m}"), None),
        "this_year": next((y for y in years if y["name"] == f"{today:%Y}"), None),
        "last_12_months": summarise("Last 12 months", year_ago) if year_ago else None,
        # Each day's figures: for the cost tiles, and a day's COP.
        "daily": [
            {k: (round(v, 3) if isinstance(v, float) else v) for k, v in item.items()}
            for item in days[-DAILY_KEPT:]
        ],
        "yesterday": next(
            (
                summarise(f"{item['day']}", [item], DAY_MINIMUM)
                for item in days[-1:]
                if item["day"] == today
            ),
            None,
        ),
        "recent_reheats": [
            {k: (round(v, 2) if isinstance(v, float) else v) for k, v in r.items() if k != "ideal"}
            for r in runs[-10:]
        ]
        if litres
        else [],
    }
