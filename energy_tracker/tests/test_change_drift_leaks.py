"""Did that change help?, the drift watch, and the rooms that lose heat fastest."""

import random
from datetime import UTC, date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from house import LONDON, ROOMS, build, days_ago

from energy_tracker import api, change, drift, effect, heatdays, leaks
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


def test_starts_leave_out_the_car_and_days_with_gaps():
    start = datetime(2026, 12, 1, tzinfo=UTC)
    step = timedelta(minutes=5)
    # Two days: ten minutes on, twenty off
    circuit = [(start + n * step, 1.2 if n % 6 < 2 else 0.05) for n in range(576)]
    assert heatdays.starts(circuit, LONDON)[date(2026, 12, 2)] == 48
    ev = [(t, 7.0 if 24 <= n < 48 else 0.0) for n, (t, _) in enumerate(circuit)]
    shared = heatdays.circuit_known(
        [(t, v + e) for (t, v), (_, e) in zip(circuit, ev, strict=True)], ev, True
    )
    assert all(shared[n][1] is None for n in range(24, 48))
    assert heatdays.starts(shared, LONDON)[date(2026, 12, 1)] == 43  # not made up while charging
    assert date(2026, 12, 1) not in heatdays.starts(circuit[200:], LONDON)


# --- Did that change help? ----------------------------------------------------------------------


def test_a_change_that_saved_is_said_so():
    build(changed=days_ago(15), factor=0.75)
    client.post("/api/notes", json={"day": str(days_ago(15)), "text": "Pump to speed I"})
    client.post("/api/notes", json={"day": str(days_ago(12)), "text": "Hot water earlier"})
    found = client.get(f"/api/change?day={days_ago(15)}&days=14").json()
    assert found["has_data"] and found["before"]["days"] == found["after"]["days"] == 14
    rows = {row["key"]: row for row in found["rows"]}
    assert rows["heating_kwh"]["verdict"] == "better"
    assert rows["heating_kwh"]["percent"] == pytest.approx(-25, abs=7)
    assert rows["hot_water_kwh"]["verdict"] == "same"
    assert {"house_c", "starts", "heat_pump_gbp"} <= set(rows)
    assert "less" in found["summary"]
    assert {note["text"] for note in found["notes"]} == {"Pump to speed I", "Hot water earlier"}
    # A note added later shows at once
    client.post("/api/notes", json={"day": str(days_ago(10)), "text": "Away"})
    again = client.get(f"/api/change?day={days_ago(15)}&days=14").json()
    assert len(again["notes"]) == 3


def test_a_change_that_did_nothing_is_too_close_to_call():
    build()
    found = client.get(f"/api/change?day={days_ago(15)}&days=14").json()
    rows = {row["key"]: row for row in found["rows"]}
    assert rows["heat_pump_kwh"]["verdict"] == "same"
    assert found["summary"].startswith("Too close to call")


def test_a_change_too_recent_says_how_many_days_to_wait():
    build(days=20)
    found = client.get(f"/api/change?day={days_ago(2)}&days=14").json()
    assert not found["has_data"] and found["days_wanted"] == 3
    assert not client.get("/api/change?day=2020-01-01&days=7").json()["has_data"]
    assert client.get("/api/change?day=nonsense").status_code == 422


def test_a_cooler_house_is_not_given_the_credit_for():
    rows = {
        day: {
            "temperature": 6.0 + day.day % 3,
            "degree_days": 9.5 - day.day % 3,
            "heat_pump_kwh": (12.0 if day < date(2026, 12, 10) else 9.0) + day.day % 2 * 0.2,
            "house_c": (21.5 if day < date(2026, 12, 10) else 20.5) + day.day % 2 * 0.1,
        }
        for day in (date(2026, 11, 26) + timedelta(days=n) for n in range(29))
    }
    found = change.compare(rows, date(2026, 12, 10), date(2026, 12, 25), 14)
    assert "saves electricity by itself" in found["summary"]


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


# --- The water pressure -------------------------------------------------------------------------


def test_the_pressure_sensor_is_an_option_and_read_in_bar():
    assert "water_pressure" not in {m.name for m in load_metrics()}
    added = {m.name: m for m in load_metrics(water_pressure_entity="sensor.p")}
    assert added["water_pressure"].kind == "pressure"
    assert normalise("160", "kPa", "pressure") == pytest.approx(1.6)
    assert normalise("1.6", "bar", "pressure") == 1.6
