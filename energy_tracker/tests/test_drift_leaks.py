"""The drift watch, and the rooms that lose heat fastest."""

import random
from datetime import UTC, date, datetime, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient
from house import LONDON, ROOMS, build, days_ago

from energy_tracker import api, comfort, drift, effect, heatdays, leaks
from energy_tracker.config import load_metrics
from energy_tracker.normalise import normalise

client = TestClient(api.app)


# --- The comparison itself ----------------------------------------------------------------------


def days_of(count, mean_dd, factor=1.0, seed=1, noise=0.5):
    rng = random.Random(seed)
    return [
        (dd, factor * (3 + 1.1 * dd) + rng.gauss(0, noise))
        for dd in (mean_dd + rng.uniform(-3, 3) for _ in range(count))
    ]


def test_colder_weather_alone_is_not_a_change():
    found = effect.compare(days_of(14, 6), days_of(14, 10, seed=2))
    assert found.after > found.before + 3  # it did use much more...
    assert not found.sure and abs(found.change) < 1  # ...and the cold explains it


def test_a_real_change_is_found_whatever_the_weather_did():
    found = effect.compare(days_of(14, 6), days_of(14, 10, factor=0.8, seed=2))
    assert found.sure and found.percent == pytest.approx(-20, abs=6)


def test_chance_is_called_a_change_about_as_often_as_it_should_be():
    wrong = sum(
        effect.compare(days_of(14, 6, seed=s), days_of(14, 8, seed=s + 5000)).sure
        for s in range(1000)
    )
    assert 25 <= wrong <= 80  # 5% of 1,000
    strict = sum(
        effect.compare(days_of(28, 6, seed=s), days_of(7, 8, seed=s + 5000), strict=True).sure
        for s in range(1000)
    )
    assert strict <= 22  # 1%


def test_too_few_days_say_nothing():
    assert effect.compare(days_of(14, 6), days_of(3, 6)) is None


def test_a_measured_cop_is_never_set_against_a_modelled_one():
    modelled = [{"degree_days": d, "heating_cop": 3.0, "metered": False} for d in range(10)]
    metered = [{"degree_days": d, "heating_cop": 4.5, "metered": True} for d in range(10)]
    first, second, was = heatdays.cop_pairs(modelled, metered, "heating_cop")
    assert was and first == [] and len(second) == 10
    first, second, was = heatdays.cop_pairs(modelled, modelled, "heating_cop")
    assert not was and len(first) == len(second) == 10


def test_the_heat_pump_is_not_seen_while_the_car_charges_on_its_circuit():
    start = datetime(2026, 12, 1, tzinfo=UTC)
    times = [start + n * timedelta(minutes=5) for n in range(6)]
    ev = [(t, 7.0 if 2 <= n < 4 else 0.01) for n, t in enumerate(times)]
    known = heatdays.circuit_known([(t, 1.2 + v) for t, v in ev], ev, True)
    assert [None if v is None else round(v, 2) for _, v in known] == [
        1.2,
        1.2,
        None,
        None,
        1.2,
        1.2,
    ]


# --- Drift watch --------------------------------------------------------------------------------


def tripped(found):
    return {item["key"] for item in found["checks"] if item["tripped"]}


def test_a_steady_house_trips_nothing():
    build()
    found = client.get("/api/drift").json()
    assert found["has_data"] and tripped(found) == set() and found["tripped"] == 0
    keys = {item["key"] for item in found["checks"]}
    assert {"heating_kwh", "hot_water_kwh", "always_on_kw", "battery", "pressure_bar"} <= keys
    assert f"room:sensor.{next(iter(ROOMS))}" in keys


@pytest.mark.parametrize(
    ("fault", "key"),
    [
        ({"changed": 8, "factor": 1.35}, "heating_kwh"),
        ({"standby_from": 7}, "always_on_kw"),
        ({"cold_room_from": 7}, "room:sensor.bedroom"),
        ({"lossy_from": 7}, "battery"),
        ({"pressure_from": 7}, "pressure_bar"),
    ],
)
def test_each_fault_is_found_and_only_it(fault, key):
    build(**{k: days_ago(v) if isinstance(v, int) else v for k, v in fault.items()})
    found = client.get("/api/drift").json()
    assert tripped(found) == {key}
    first = found["checks"][0]
    assert first["key"] == key and first["means"]  # what tripped comes first, with a reason
    if key == "always_on_kw":
        assert first["change"] == pytest.approx(150, abs=15)


def test_a_new_install_waits_for_enough_days():
    build(days=9)
    found = client.get("/api/drift").json()
    assert found["tripped"] == 0 and "Heating electricity" in found["waiting"]
    assert not client.get("/api/drift").json()["checks"]


def test_with_no_readings_nothing_is_said():
    assert client.get("/api/drift").json()["has_data"] is False
    assert client.get("/api/leaks").json()["has_data"] is False


def test_improvements_do_not_trip():
    days = {
        date(2026, 11, 1) + timedelta(days=n): {
            "degree_days": 8.0 + n % 4,
            "always_on_kw": (0.4 if n < 28 else 0.2) + n % 2 * 0.01,
        }
        for n in range(35)
    }
    found = drift.check(days, date(2026, 12, 6), [])
    assert found["checks"][0]["direction"] == "down" and found["tripped"] == 0


# --- Rooms that lose heat -----------------------------------------------------------------------


def test_the_rooms_are_ranked_by_how_leaky_they_really_are():
    build(days=60)
    found = client.get("/api/leaks").json()
    assert found["has_data"] and found["pauses"] >= 50
    order = [room["key"].removeprefix("sensor.") for room in found["rooms"]]
    assert order == sorted(ROOMS, key=ROOMS.get, reverse=True)
    for room in found["rooms"]:
        share = ROOMS[room["key"].removeprefix("sensor.")]
        assert room["rate"] == pytest.approx(share * leaks.STANDARD_C, rel=0.15)
    office = found["rooms"][0]
    assert office["stands_out"] and office["times"] > 1.4


def test_a_room_that_falls_behind_in_the_cold_is_measured_against_the_others():
    outdoor = {n: n % 10 for n in range(30)}  # 0 to 9 °C outside
    nights = {
        n: {"a": 21.0 - 0.05 * (9 - t), "b": 21.0 + n % 3 * 0.05, "c": 20.0}
        for n, t in outdoor.items()
    }
    found = leaks.falls_behind(nights, outdoor, "a")
    assert found["per_10"] == pytest.approx(-0.5, abs=0.1) and found["sure"]
    assert leaks.falls_behind(nights, dict.fromkeys(outdoor, 5.0), "a") is None  # all alike


def test_pauses_are_at_night_long_enough_and_include_hot_water():
    start = datetime(2026, 12, 1, 12, tzinfo=UTC)
    step = timedelta(minutes=5)
    times = [start + n * step for n in range(288)]  # noon to noon

    def at(when, a, b):
        return a <= (when - start).total_seconds() / 3600 < b

    power = [(t, 0.05 if at(t, 3, 5) or at(t, 12, 12.5) else 1.5) for t in times]
    water = [(t, 1.0 if at(t, 14, 15.25) else 0.0) for t in times]
    assert leaks.pauses(power, water, 0.3, LONDON) == [  # not the afternoon's, nor the short one
        (start + timedelta(hours=14), start + timedelta(hours=15, minutes=15))
    ]


class HomeAssistant:
    """Its history of one sensor: only the changes, as it records them."""

    def __init__(self, readings):
        self.asked = 0
        self.states = []
        for when, value in readings:
            if not self.states or self.states[-1]["state"] != str(value):
                self.states.append({"state": str(value), "last_updated": when.isoformat()})
        for state in self.states:
            state["attributes"] = {"unit_of_measurement": "°C"}

    def get(self, _url, params, timeout):
        self.asked += 1
        return httpx.Response(200, json=[self.states], request=httpx.Request("GET", "http://ha"))


def test_a_room_chosen_today_gets_its_last_ten_days_in_detail():
    """The 1F landing: its sensor was chosen again, so all that was held of it before then was
    hourly averages, and every night was left out."""
    build(days=30)
    db = api.database()
    now = datetime.now(UTC)
    metric = "room_temperature:sensor.office"
    since = now - timedelta(days=60)
    detail = db.last_in_buckets([metric], since, now, 60)[metric]
    hourly = db.series([metric], since, 3600)[metric]
    db.delete_before([metric], now + timedelta(days=1))
    db.insert_readings((t, metric, v) for t, v in hourly)
    api.clear_caches()
    office = next(r for r in client.get("/api/leaks").json()["rooms"] if r["name"] == "Office")
    assert not office["ready"] and office["hours"] == 0

    ha = HomeAssistant([(t, v) for t, v in detail if t > now - timedelta(days=10)])
    room = comfort.Room("sensor.office", "Office", "sensor.office")
    assert comfort.bring_detail(db, ha, room, now) > 2000
    api.clear_caches()
    office = next(r for r in client.get("/api/leaks").json()["rooms"] if r["name"] == "Office")
    assert office["ready"] and office["hours"] >= leaks.MIN_HOURS
    assert office["rate"] == pytest.approx(ROOMS["office"] * leaks.STANDARD_C, rel=0.15)
    # The hourly averages before those ten days are still there, and it is only done once
    first = db.first_time(metric)
    assert first < now - timedelta(days=25)
    assert comfort.bring_detail(db, ha, room, now) == 0 and ha.asked == 1


@pytest.mark.parametrize("minute", [0, 12, 45, 59])
def test_a_room_already_read_in_detail_is_left_alone(minute):
    build(days=12)
    ha = HomeAssistant([])
    room = comfort.Room("sensor.office", "Office", "sensor.office")
    now = datetime.now(UTC).replace(minute=minute) - timedelta(hours=1)
    assert comfort.bring_detail(api.database(), ha, room, now) == 0
    assert ha.asked == 0


# --- The water pressure -------------------------------------------------------------------------


def test_the_pressure_sensor_is_an_option_and_read_in_bar():
    assert "water_pressure" not in {m.name for m in load_metrics()}
    added = {m.name: m for m in load_metrics(water_pressure_entity="sensor.p")}
    assert added["water_pressure"].kind == "pressure"
    assert normalise("160", "kPa", "pressure") == pytest.approx(1.6)
    assert normalise("1.6", "bar", "pressure") == 1.6
