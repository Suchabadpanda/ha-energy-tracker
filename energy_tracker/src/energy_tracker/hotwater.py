"""Telling the heat pump's hot water from its heating, by watching the cylinder.

When the heat pump reheats the hot water cylinder, the tank temperature climbs quickly:
several degrees in half an hour. Water being used makes it fall, and standing losses make
it drift down slowly, so a rise means the cylinder is being heated. The heat pump's
electricity in half hours where the tank rose is counted as hot water, the rest as heating.

An immersion heater (a legionella cycle, say) also makes the tank rise; if it is not on the
heat pump's meter it adds no heat pump electricity, so it does no harm here.
"""

from __future__ import annotations

from bisect import bisect_right
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from .usage import Counter, half_hour_pieces

TANK = "hot_water_tank_temperature"
RISE_C = 1.0  # a half hour in which the tank rose this much is a reheat
MAX_GAP = timedelta(hours=2)  # readings further apart than this tell nothing
MIN_COVER = 0.8  # share of a day the tank readings must cover for it to count as measured
MIN_SHAPE_KWH = 0.05  # a day with less on the circuit than this says nothing about when
SETTLE = 3600  # seconds: a counter first read this far into a day still covers it

# Catching up after the readings froze. SmartThings sometimes stops sending anything for
# hours while Home Assistant keeps showing the last values: on the night of 22–23 Oct 2026
# the tank read 16 °C (and the heat pump "not heating hot water") from 23:43 to 03:00, then
# jumped to 56 °C, though the cylinder had been reheated 01:00–02:45. A rise faster than a
# heat pump can manage (a 5 kW one warms 250 litres by about 0.3 °C a minute) right after a
# frozen spell means the readings had stopped, not that nothing happened.
CATCH_UP_C = 3.0  # at least this big a jump
CATCH_UP_RATE = 0.6  # °C a minute, or faster
CATCH_UP_MAX = timedelta(hours=8)  # look no further back for the frozen spell


class Tank:
    """The tank temperature over time, interpolated between readings."""

    def __init__(self, samples: list[tuple[datetime, float]]) -> None:
        points = sorted((t.astimezone(UTC).timestamp(), v) for t, v in samples)
        self.stamps = [t for t, _ in points]
        self.values = [v for _, v in points]

    def __bool__(self) -> bool:
        return len(self.stamps) >= 2

    def at(self, when: datetime) -> float | None:
        """Temperature at a moment, or None outside the readings or across a long gap."""
        stamp = when.timestamp()
        index = bisect_right(self.stamps, stamp)
        if index == 0 or index == len(self.stamps):
            return self.values[index - 1] if index and stamp == self.stamps[-1] else None
        s0, s1 = self.stamps[index - 1], self.stamps[index]
        if s1 - s0 > MAX_GAP.total_seconds():
            return None
        v0, v1 = self.values[index - 1], self.values[index]
        return v0 + (v1 - v0) * (stamp - s0) / (s1 - s0)


def catch_ups(samples: list[tuple[datetime, float]]) -> list[tuple[datetime, datetime, float]]:
    """(start, end, rise) of each spell where the tank reading froze and then jumped up.

    The spell runs from the last time the frozen value was first read (it may have been a
    true reading) to the first reading after the jump: the reheat happened somewhere in it.
    A jump across a gap in the readings counts too.
    """
    points = sorted((t, v) for t, v in samples if v is not None)
    found: list[tuple[datetime, datetime, float]] = []
    for index in range(1, len(points)):
        (t0, v0), (t1, v1) = points[index - 1], points[index]
        rise = v1 - v0
        if rise < CATCH_UP_C:
            continue
        minutes = (t1 - t0).total_seconds() / 60
        gap = t1 - t0 > MAX_GAP
        frozen = index >= 2 and points[index - 2][1] == v0
        if not (gap or (frozen and (minutes <= 0 or rise / minutes >= CATCH_UP_RATE))):
            continue
        begun = index - 1
        while (
            begun > 0 and points[begun - 1][1] == v0 and t0 - points[begun - 1][0] <= CATCH_UP_MAX
        ):
            begun -= 1
        found.append((points[begun][0], t1, rise))
    return found


class Spells:
    """Spells (start, end, ...) sorted by their ends, so the few that meet a half hour are
    found without looking through every one of a year's."""

    def __init__(self, spells) -> None:
        if isinstance(spells, Spells):
            spells = spells.items
        self.items = sorted(spells or [], key=lambda spell: spell[1])
        self.ends = [spell[1] for spell in self.items]
        self.longest = max((b - a for a, b, *_ in self.items), default=timedelta(0))

    def __bool__(self) -> bool:
        return bool(self.items)

    def __iter__(self):
        return iter(self.items)

    def meeting(self, start: datetime, end: datetime) -> list:
        """The spells that overlap [start, end)."""
        found = []
        index = bisect_right(self.ends, start)  # the first ending after `start`
        # No spell is longer than the longest, so once one ends that long after `end`, the
        # rest begin after it too.
        while index < len(self.items) and self.ends[index] - self.longest < end:
            if self.items[index][0] < end:
                found.append(self.items[index])
            index += 1
        return found


def caught_up(spells, start: datetime, end: datetime) -> float:
    """Share of [start, end) inside a catch-up spell (0 if none). `spells` is a list, or a
    Spells for speed when asked about many half hours."""
    if not spells or end <= start:
        return 0.0
    if isinstance(spells, Spells):
        spells = spells.meeting(start, end)
    inside = 0.0
    for a, b, _ in spells:
        low, high = max(a, start), min(b, end)
        if high > low:
            inside += (high - low).total_seconds()
    return min(1.0, inside / (end - start).total_seconds())


def split(
    tank: Tank,
    heat_pump: Counter,
    ev: Counter | None,
    start: datetime,
    end: datetime,
    timezone: ZoneInfo,
    ev_on_circuit: bool = False,
    spells: list | None = None,
) -> dict[date, dict]:
    """Hot water and heating kWh for each local day the tank readings cover.

    Electricity in a catch-up spell (`spells`, see catch_ups) is counted as hot water.

    `heat_pump` is the heat pump's electricity: its own meter, or the smart load circuit (in
    which case `ev_on_circuit` takes the EV charger's use off it, half hour by half hour).
    Days with too few tank readings are left out, to be estimated instead.
    """
    spells = Spells(spells)
    days: dict[date, dict] = {}
    for piece_start, piece_end, a, b in half_hour_pieces(start, end):
        day = days.setdefault(
            piece_start.astimezone(timezone).date(),
            {"hot_water_kwh": 0.0, "heating_kwh": 0.0, "covered_hours": 0.0, "hours": 0.0},
        )
        hours = (piece_end - piece_start).total_seconds() / 3600
        day["hours"] += hours
        used = max(0.0, heat_pump.kwh(a, b) or 0.0)
        if ev_on_circuit and ev:
            used = max(0.0, used - (ev.kwh(a, b) or 0.0))
        share = caught_up(spells, piece_start, piece_end)
        if share:
            day["covered_hours"] += hours
            day["hot_water_kwh"] += used * share
            day["heating_kwh"] += used * (1 - share)
            continue
        before, after = tank.at(piece_start), tank.at(piece_end)
        if before is None or after is None:
            day["heating_kwh"] += used  # unknown: kept out of the measured share below
            continue
        day["covered_hours"] += hours
        # Scale the threshold to the piece's length (the first and last may be short).
        if after - before >= RISE_C * hours / 0.5:
            day["hot_water_kwh"] += used
        else:
            day["heating_kwh"] += used
    return {
        when: {"hot_water_kwh": row["hot_water_kwh"], "heating_kwh": row["heating_kwh"]}
        for when, row in days.items()
        if row["hours"] and row["covered_hours"] / row["hours"] >= MIN_COVER
    }


def electricity(
    samples: dict[str, list],
    circuit_name: str,
    ev_name: str,
    meter_name: str,
    ev_on_smart_load: bool,
    gap: timedelta | None = None,
    timezone: ZoneInfo | None = None,
):
    """The heat pump's kWh between two moments. None if there is neither a smart load
    circuit nor a heat pump meter.

    With both, the heat pump's own meter decides how much and the circuit decides when. The
    circuit (less the EV charger, if it shares the circuit) is read every few seconds, but it
    overstates the heat pump: it also carries whatever else is on that port, such as an EV
    charger's own standby, which the charger's energy counter leaves out. The meter may only
    report now and then. So each day's circuit figures are scaled to what the meter counted
    that day (local days, in `timezone`), and a day gets exactly the meter's kWh. Today is
    scaled by the meter up to its latest reading. Days the meter does not cover from their
    start use the circuit; days the circuit does not, or with almost nothing on it, the meter.
    """

    def counter(name: str) -> Counter:
        return Counter(samples.get(name, []), *([gap] if gap else []))

    circuit, ev, meter = counter(circuit_name), counter(ev_name), counter(meter_name)
    if not circuit and not meter:
        return None

    def on_circuit(a: float, b: float) -> float:
        kwh = circuit.kwh(a, b) or 0.0
        if ev_on_smart_load and ev:
            kwh -= ev.kwh(a, b) or 0.0
        return max(0.0, kwh)

    if not meter:
        return lambda start, end: on_circuit(start.timestamp(), end.timestamp())
    if not circuit:
        return lambda start, end: max(0.0, meter.between(start, end) or 0.0)

    zone = timezone or UTC
    circuit_from, circuit_to = circuit.stamps[0], circuit.stamps[-1]
    meter_from, meter_to = meter.stamps[0], meter.stamps[-1]
    ratios: dict[float, float | None] = {}  # by the day's start: meter kWh per circuit kWh

    def day_of(stamp: float) -> tuple[float, float]:
        midnight = datetime.fromtimestamp(stamp, zone).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        return midnight.timestamp(), (midnight + timedelta(days=1)).timestamp()

    def ratio(day: float, day_end: float) -> float | None:
        """The day's meter kWh per circuit kWh, or None to use the meter on its own."""
        if day not in ratios:
            a, b = max(day, meter_from), min(day_end, meter_to)
            if meter_from > day + SETTLE or meter_to <= day:
                ratios[day] = 1.0  # the meter missed (the start of) the day: the circuit
            elif circuit_from > day + SETTLE or circuit_to < b - SETTLE:
                ratios[day] = None  # the circuit missed part of it: the meter
            else:
                shape = on_circuit(a, b)
                ratios[day] = (meter.kwh(a, b) or 0.0) / shape if shape > MIN_SHAPE_KWH else None
        return ratios[day]

    def used(start: datetime, end: datetime) -> float:
        a, b = start.timestamp(), end.timestamp()
        total = 0.0
        while a < b:
            day, day_end = day_of(a)
            piece_end = min(b, day_end)
            scale = ratio(day, day_end)
            if scale is None:
                total += meter.kwh(a, piece_end) or 0.0
            else:
                total += on_circuit(a, piece_end) * scale
            a = piece_end
        return total

    return used


def measured_hot_water(
    samples: dict[str, list],
    start: datetime,
    end: datetime,
    timezone: ZoneInfo,
    circuit_name: str,
    ev_name: str,
    meter_name: str,
    ev_on_smart_load: bool,
    gap: timedelta | None = None,
    modes: dict[str, list] | None = None,
    outdoor: list | None = None,
) -> dict[date, float]:
    """kWh of hot water on each day it can be measured, from stored samples.

    Best is the heat pump's own hot water mode (`modes`), which says exactly when it was
    heating the cylinder; otherwise the cylinder's temperature rises. The smart load circuit
    is preferred to the heat pump's own meter, as it is read every few seconds; a maker's
    meter may only report now and then, which would blur when the energy was used.
    """
    found = by_tank(
        samples, start, end, timezone, circuit_name, ev_name, meter_name, ev_on_smart_load, gap
    )
    split_by_mode = by_mode(
        samples,
        start,
        end,
        timezone,
        circuit_name,
        ev_name,
        meter_name,
        ev_on_smart_load,
        gap,
        modes,
        outdoor,
    )
    found.update({day: row["hot_water_kwh"] for day, row in split_by_mode.items()})
    return found


def by_mode(
    samples: dict[str, list],
    start: datetime,
    end: datetime,
    timezone: ZoneInfo,
    circuit_name: str,
    ev_name: str,
    meter_name: str,
    ev_on_smart_load: bool,
    gap: timedelta | None = None,
    modes: dict[str, list] | None = None,
    outdoor: list | None = None,
    tank: list | None = None,
) -> dict[date, dict]:
    """The split by the heat pump's own modes, day by day (see heatpump.split).

    `tank`: the cylinder's temperatures (else those in `samples`), to spot catch-ups after
    the heat pump's readings froze.
    """
    from . import heatpump  # it builds on this module

    if not modes or not modes.get(heatpump.HOT_WATER_MODE):
        return {}
    used = electricity(
        samples, circuit_name, ev_name, meter_name, ev_on_smart_load, gap, timezone
    )
    if used is None:
        return {}
    return heatpump.split(
        heatpump.Steps(modes[heatpump.HOT_WATER_MODE]),
        heatpump.Steps(modes.get(heatpump.HEATING_MODE, [])),
        heatpump.Steps(modes.get(heatpump.FLOW, [])),
        Tank(outdoor or []),
        used,
        start,
        end,
        timezone,
        spells=catch_ups(tank if tank is not None else samples.get(TANK, [])),
        target=heatpump.Steps(modes.get(heatpump.FLOW_TARGET, [])),
    )


def by_tank(
    samples: dict[str, list],
    start: datetime,
    end: datetime,
    timezone: ZoneInfo,
    circuit_name: str,
    ev_name: str,
    meter_name: str,
    ev_on_smart_load: bool,
    gap: timedelta | None = None,
) -> dict[date, float]:
    """kWh of hot water on each day the tank readings cover, from its temperature rises."""
    tank = Tank(samples.get(TANK, []))
    if not tank:
        return {}
    spells = catch_ups(samples.get(TANK, []))

    def counter(name: str) -> Counter:
        return Counter(samples.get(name, []), *([gap] if gap else []))

    circuit, ev, meter = counter(circuit_name), counter(ev_name), counter(meter_name)
    if circuit:
        found = split(tank, circuit, ev, start, end, timezone, ev_on_smart_load, spells)
        # The circuit only carries the heat pump from when it was read; before, the meter.
        first = circuit.first_time
        if meter and first and first > start:
            found = {**split(tank, meter, None, start, first, timezone, spells=spells), **found}
    elif meter:
        found = split(tank, meter, None, start, end, timezone, spells=spells)
    else:
        return {}
    return {day: row["hot_water_kwh"] for day, row in found.items()}
