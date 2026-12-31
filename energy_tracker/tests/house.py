"""A made-up house with a heat pump, for tests: five-minute readings up to now, whose leaks,
heat pump and faults are known, so what the app works out can be checked against them."""

import json
import math
import random
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from energy_tracker import api, comfort, devices, heatpump, hotwater, weather

LONDON = ZoneInfo("Europe/London")
ROOMS = {"office": 0.030, "kitchen": 0.018, "living": 0.015, "bedroom": 0.012}  # share an hour
CAPACITY = 27.0


def build(
    days: int = 45,
    changed: date | None = None,  # from this day the heating uses `factor` times as much
    factor: float = 1.0,
    standby_from: date | None = None,  # from this day the always-on load is 0.15 kW more
    cold_room_from: date | None = None,  # from this day the bedroom is 1.2 °C colder
    lossy_from: date | None = None,  # from this day the battery gives back less
    pressure_from: date | None = None,  # from this day the pressure falls 0.05 bar a day
    seed: int = 4,
) -> None:
    rng = random.Random(seed)
    now = datetime.now(UTC).replace(second=0, microsecond=0)
    now -= timedelta(minutes=now.minute % 5)
    today = now.astimezone(LONDON).date()
    t = datetime.combine(today - timedelta(days=days), datetime.min.time(), LONDON).astimezone(UTC)
    counters = dict.fromkeys(devices.ALL_COUNTERS, 1000.0)
    warmth = {room: 21.0 for room in ROOMS}
    tank, soc = 45.0, 50.0
    rows: list[tuple] = []
    day = None
    while t <= now:
        local = t.astimezone(LONDON)
        if local.date() != day:
            day = local.date()
            chill = 7 + 4 * math.sin(day.toordinal() / 5) + rng.gauss(0, 1.5)  # outside, on average
            heating = 1.1 * max(0.0, 15.5 - chill) * rng.gauss(1, 0.05)
            if changed and day > changed:
                heating *= factor
            standby = 0.25 + (0.15 if standby_from and day >= standby_from else 0.0)
            back = 0.90 if not (lossy_from and day >= lossy_from) else 0.80
            pressure = 1.6
            if pressure_from and day >= pressure_from:
                pressure -= 0.05 * ((day - pressure_from).days + 1)
        clock = local.hour + local.minute / 60
        outside = chill + 3 * math.sin((clock - 9) / 24 * 2 * math.pi)
        water = 2 <= clock < 3.25
        # Heating at 0.9 kW or more, for as much of each hour as the day needs
        steps = min(10, math.ceil(heating / 22.75 / 0.9 * 12))
        on = not water and local.minute < steps * 5
        kw = 1.5 if water else heating / 22.75 * 12 / steps if on else 0.05
        base = standby + (0.4 * rng.random() if 7 <= clock < 23 else 0.03 * rng.random())
        cheap = clock < 6
        load = base + kw
        fill = max(0.0, min(5.0, (95 - soc) / 100 * CAPACITY * 12)) if cheap else 0.0
        give = load if not cheap and soc > 5 else 0.0
        soc += (fill - give / back) / 12 / CAPACITY * 100
        for room, share in ROOMS.items():
            goal = 21.0 - 15 * (share - 0.018) - (0.02 if room == "office" else 0) * (10 - outside)
            if cold_room_from and room == "bedroom" and day >= cold_room_from:
                goal -= 1.2
            if on:
                warmth[room] += (goal - warmth[room]) * 0.08
            else:
                warmth[room] -= share * (warmth[room] - outside) / 12
        tank = tank + 1.5 if water and tank < 50 else tank - (0.12 if 7 <= clock < 22 else 0.01)
        for name, power in (
            (devices.LOAD, load),
            (devices.HEAT_PUMP, kw),
            (devices.CIRCUIT, kw),
            (devices.IMPORT, load + fill - give),
            (devices.CHARGE, fill),
            (devices.DISCHARGE, give),
        ):
            counters[name] += power / 12
        rows += [(t, name, counters[name]) for name in devices.ALL_COUNTERS]
        rows += [
            (t, "load_power", load),
            (t, "smart_load_power", kw),
            (t, "ev_charger_power", 0.0),
            (t, "battery_soc", soc),
            (t, "water_pressure", pressure - (0.1 if on else 0.0)),
            (t, heatpump.HOT_WATER_MODE, 1.0 if water else 0.0),
            (t, heatpump.HEATING_MODE, 1.0),
            (t, heatpump.FLOW, 54.0 if water else 36.0),
            (t, hotwater.TANK, tank),
            (t, weather.METRIC, outside),
        ]
        rows += [
            (t, f"{comfort.TEMPERATURE}sensor.{room}", round(value + rng.gauss(0, 0.03), 1))
            for room, value in warmth.items()
        ]
        t += timedelta(minutes=5)
    db = api.database()
    db.insert_readings(rows)
    db.set_setting("heating_design", '{"cylinder_litres": 250}')
    db.set_setting("planner", json.dumps({"battery_kwh": CAPACITY}))
    rooms = [{"name": r.title(), "temperature": f"sensor.{r}"} for r in ROOMS]
    db.set_setting("comfort", json.dumps({"rooms": rooms, "target_c": 21}))
    api.clear_caches()


def days_ago(count: int) -> date:
    return datetime.now(UTC).astimezone(LONDON).date() - timedelta(days=count)
