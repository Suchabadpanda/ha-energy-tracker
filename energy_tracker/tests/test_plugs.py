"""Plugs and appliances: what each used and cost."""

import json
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from energy_tracker import api, devices, plugs
from energy_tracker.tariff import Schedule, build_tariff
from energy_tracker.usage import Counter

client = TestClient(api.app)
LONDON = ZoneInfo("Europe/London")
PC, WASHER = "sensor.pc_energy_month", "sensor.washer_energy"
GAP = timedelta(minutes=75)


def rates(**more):
    bands = [
        {"start": "00:00", "end": "06:00", "p_per_kwh": 7.0},
        {"start": "06:00", "end": "24:00", "p_per_kwh": 27.0},
    ]
    return build_tariff("Test", bands, 0, 0, **more)


def stamp(*when):
    return int(datetime(*when, tzinfo=UTC).timestamp())


def counter(start, *per_hour):
    """A counter that moves by these kWh in each hour from `start`."""
    value, out = 100.0, [(start, 100.0)]
    for n, kwh in enumerate(per_hour):
        for half in (1, 2):
            value += kwh / 2
            out.append((start + timedelta(hours=n, minutes=30 * half), value))
    return Counter(out, GAP)


@pytest.fixture(autouse=True)
def clean():
    yield
    plugs.following, plugs.seen, plugs._asked = [], [], None


def test_an_hour_is_priced_by_where_the_house_got_its_power():
    start = datetime(2026, 11, 20, 5, tzinfo=UTC)  # GMT: local hours are UTC hours
    counters = {
        #            05:00 cheap, charging | 06:00 battery | 07:00 half grid | 08:00 solar
        devices.LOAD: counter(start, 1.0, 1.0, 2.0, 1.0),
        devices.IMPORT: counter(start, 6.0, 0.0, 1.0, 0.0),
        plugs.DISCHARGE: counter(start, 0.0, 1.0, 0.5, 0.0),
    }
    price = plugs.hour_price(counters, Schedule([rates()]), LONDON)
    hours = [price(int((start + timedelta(hours=n)).timestamp())) for n in range(4)]
    assert hours == pytest.approx([0.07, 0.07, 0.5 * 0.27 + 0.25 * 0.07, 0.0])
    # Before the house's own readings: all from the grid.
    assert price(stamp(2026, 11, 19, 12)) == pytest.approx(0.27)
    assert price(stamp(2026, 11, 19, 3)) == pytest.approx(0.07)


def test_days_are_local_and_leave_out_impossible_hours():
    # British Summer Time: 23:00 UTC is the next day
    hours = [(stamp(2026, 7, 1, 22), 0.5), (stamp(2026, 7, 1, 23), 0.25), (stamp(2026, 7, 3, 9), 9)]
    days = plugs.daily(hours, date(2026, 7, 1), date(2026, 7, 3), lambda _: 0.1, 3.5, LONDON)
    assert [d["kwh"] for d in days.values()] == [0.5, 0.25, 0.0]
    assert days[date(2026, 7, 1)]["gbp"] == pytest.approx(0.05)
    assert plugs.added(days, date(2026, 7, 2))["kwh"] == 0.25
    assert plugs.added(days, date(2026, 8, 1)) is None


def test_the_hour_under_way_comes_from_the_five_minute_figures():
    def row(change, *when):
        return {"start": stamp(*when) * 1000, "change": change}

    hourly = [row(0.3, 2026, 11, 20, 8), row(-4.0, 2026, 11, 20, 9)]
    five = [
        row(0.1, 2026, 11, 20, 9, 55),
        row(0.02, 2026, 11, 20, 10, 0),
        row(0.03, 2026, 11, 20, 10, 5),
    ]
    assert plugs.by_hour(hourly, five) == {
        stamp(2026, 11, 20, 8): 0.3,
        stamp(2026, 11, 20, 9): 0.0,
        stamp(2026, 11, 20, 10): pytest.approx(0.05),
    }


def test_lifetime_counts_and_estimates_what_came_before_recording():
    schedule = Schedule([rates(), rates(effective_from=date(2024, 1, 1))])
    recorded, began = {"kwh": 10.0, "gbp": 1.0}, date(2026, 12, 8)
    machine = plugs.Device(WASHER, "Washer", WASHER)
    found = plugs.lifetime(machine, recorded, began, 110.0, schedule)
    assert (found["kwh"], found["before_kwh"], found["gbp"]) == (110.0, 100.0, 1.0)
    assert found["estimated_gbp"] is None
    # Known since when: two years of it at the day rate entered here...
    machine = plugs.Device(WASHER, "Washer", WASHER, date(2024, 12, 8))
    found = plugs.lifetime(machine, recorded, began, 110.0, schedule)
    assert found["estimated_gbp"] == pytest.approx(27.0)
    assert found["gbp"] == pytest.approx(28.0)
    # ...and the UK average for a year the rates here do not reach.
    assert plugs.estimate(100, date(2019, 1, 1), date(2020, 1, 1), schedule) == pytest.approx(16.7)
    # A counter that has been reset, or agrees but for rounding: what was recorded.
    for reading in (4.0, 10.3, None):
        assert plugs.lifetime(machine, recorded, began, reading, schedule)["before_kwh"] == 0


def test_dates_of_first_use():
    assert plugs.first_day("2018-10") == date(2018, 10, 1)
    assert plugs.first_day("2018-10-14") == date(2018, 10, 14)
    assert [plugs.first_day(t) for t in ("", None, "2018", "2018-13", "2023-02-30")] == [None] * 5


def home_assistant(now, per_hour, hours):
    """Stands in for Home Assistant: each counter moves the same every hour."""
    asked = []
    this_hour = now.replace(minute=0, second=0, microsecond=0)

    def ask(url, token, questions):
        asked.append(questions)
        out = []
        for q in questions:
            since = datetime.fromisoformat(q["start_time"])
            found = {}
            for entity in q["statistic_ids"]:
                kwh, rows = per_hour[entity], []
                if q["period"] == "hour":
                    for n in range(hours, 0, -1):
                        start = this_hour - timedelta(hours=n)
                        if start >= since:
                            reading = 1000.0 - n * kwh
                            at = start.timestamp() * 1000
                            rows.append({"start": at, "change": kwh, "state": reading})
                found[entity] = rows
            out.append(found)
        return out

    return ask, asked


def test_the_whole_way_from_home_assistant_to_the_table():
    now = datetime.now(UTC).replace(microsecond=0)
    today = now.astimezone(LONDON).date()
    body = {
        "source": "panda",
        "devices": [
            {"name": "Computer", "entity": PC},
            {"name": "Washing machine", "entity": WASHER, "lifetime": WASHER, "since": "2018-10"},
        ],
    }
    assert client.get("/api/plugs").json()["configured"] is False
    saved = client.post("/api/plugs/settings", json=body)
    assert saved.status_code == 200 and saved.json()["configured"] is True
    assert [d.entity for d in plugs.following] == [PC, WASHER]
    assert saved.json()["devices"][0]["today"] is None  # nothing read yet

    ask, asked = home_assistant(now, {PC: 0.2, WASHER: 0.01}, hours=24 * 70)
    db = api.database()
    assert plugs.collect(db, "ws://ha", "x", now, ask) is True
    assert plugs.collect(db, "ws://ha", "x", now, ask) is False  # not asked at every poll
    assert len(asked) == 1
    api.clear_caches()

    data = client.get("/api/plugs").json()
    pc, washer = data["devices"]
    whole = [d for d in db.plug_hours(PC)]
    assert len(whole) == 24 * 70
    assert pc["lifetime"]["kwh"] == pytest.approx(0.2 * 24 * 70)
    assert pc["lifetime"]["before_kwh"] == 0
    assert washer["lifetime"]["kwh"] == pytest.approx(999.99)
    assert washer["lifetime"]["estimated_gbp"] > 0
    # Every period is the sum of the hours since it began.
    for name, first in (
        ("today", today),
        ("week", today - timedelta(days=today.weekday())),
        ("month", today.replace(day=1)),
    ):
        begin = datetime(first.year, first.month, first.day, tzinfo=LONDON).timestamp()
        assert pc[name]["kwh"] == pytest.approx(sum(k for t, k in whole if t >= begin)), name
    # Last year: its own months, and nothing of this one's.
    before = [m for m in data["months"] if m["month"].startswith(str(today.year - 1))]
    expected = sum(m["devices"][PC]["kwh"] for m in before)
    assert (pc["last_year"] or {"kwh": 0})["kwh"] == pytest.approx(expected)
    # Day by day, for the Panda Dashboard: every finished day, and not today.
    by_day = client.get("/api/plugs/days").json()["devices"][PC]
    assert today.isoformat() not in by_day and len(by_day) >= 68
    for month in data["months"][1:-1]:
        days = [v for day, v in by_day.items() if day.startswith(month["month"])]
        if month["month"] < f"{today - timedelta(days=2):%Y-%m}":
            assert sum(v[0] for v in days) == pytest.approx(month["devices"][PC]["kwh"], abs=0.1)
            assert sum(v[1] for v in days) == pytest.approx(month["devices"][PC]["gbp"], abs=0.01)
    by_month = sum(m["devices"][PC]["kwh"] for m in data["months"])
    assert by_month == pytest.approx(pc["lifetime"]["kwh"])

    # Days that are over are kept; worked out again, the answer is the same.
    with db._connect() as conn:
        kept = conn.execute("SELECT COUNT(*) FROM day_figures WHERE kind LIKE 'plug:%'").fetchone()
    assert kept[0] >= 2 * 68
    api.clear_caches()
    again = client.get("/api/plugs").json()
    assert again["devices"][0]["lifetime"]["gbp"] == pytest.approx(pc["lifetime"]["gbp"])

    # Later, only the last hours are asked for.
    later = now + timedelta(minutes=6)
    plugs.collect(db, "ws://ha", "x", later, ask)
    hourly = [q for q in asked[-1] if q["period"] == "hour"]
    assert datetime.fromisoformat(hourly[0]["start_time"]) > now - timedelta(hours=4)
    assert len(db.plug_hours(PC)) == 24 * 70


def test_a_day_is_kept_only_when_all_of_it_has_been_read():
    now = datetime.now(UTC).replace(microsecond=0)
    client.post("/api/plugs/settings", json={"devices": [{"name": "PC", "entity": PC}]})
    ask, _ = home_assistant(now - timedelta(days=3), {PC: 0.1}, hours=24 * 10)
    db = api.database()
    plugs.collect(db, "ws://ha", "x", now - timedelta(days=3), ask)
    api.clear_caches()
    client.get("/api/plugs")
    with db._connect() as conn:
        rows = conn.execute("SELECT day FROM day_figures WHERE kind LIKE 'plug:%'").fetchall()
    newest = max(date.fromisoformat(day) for (day,) in rows)
    assert newest < (now - timedelta(days=3)).astimezone(LONDON).date()


def test_a_failure_is_not_tried_again_at_every_poll():
    plugs.following = [plugs.Device(PC, "PC")]

    def broken(*_):
        raise OSError("no answer")

    now = datetime.now(UTC)
    with pytest.raises(OSError):
        plugs.collect(api.database(), "ws://ha", "x", now, broken)
    assert plugs.collect(api.database(), "ws://ha", "x", now, broken) is False


def test_only_counters_with_statistics_are_offered():
    def sensor(unit, state_class, name):
        attributes = {"unit_of_measurement": unit, "friendly_name": name}
        return {"state": "1", "attributes": {**attributes, "state_class": state_class}}

    plugs.note_sensors(
        {
            "sensor.b": sensor("kWh", "total_increasing", "TV"),
            "sensor.a": sensor("Wh", "total", "Computer"),
            "sensor.c": sensor("W", "measurement", "Power"),
            "sensor.d": sensor("kWh", None, "No statistics"),
        }
    )
    assert [s["entity"] for s in client.get("/api/plugs/sensors").json()["sensors"]] == [
        "sensor.a",
        "sensor.b",
    ]


@pytest.mark.parametrize(
    "devices_",
    [
        [{"name": "A", "entity": PC}, {"name": "B", "entity": PC}],
        [{"name": "A", "entity": "switch.pc"}],
        [{"name": "A", "entity": PC, "since": "2023-02-30"}],
        [{"name": "", "entity": PC}],
    ],
)
def test_lists_that_make_no_sense_are_refused(devices_):
    assert client.post("/api/plugs/settings", json={"devices": devices_}).status_code == 422


def test_the_list_is_in_the_settings_backup():
    client.post("/api/plugs/settings", json={"devices": [{"name": "PC", "entity": PC}]})
    saved = client.get("/api/backup").json()["settings"]["plugs"]
    assert json.loads(saved)["devices"][0]["entity"] == PC


def test_home_assistant_is_asked_over_one_connection():
    import threading

    from websockets.sync.server import serve

    heard = []

    def answer(ws):
        ws.send(json.dumps({"type": "auth_required"}))
        heard.append(json.loads(ws.recv()))
        ws.send(json.dumps({"type": "auth_ok"}))
        for message in ws:
            question = json.loads(message)
            heard.append(question)
            row = {"start": 1000, "change": 0.5, "state": 9.0}
            reply = {"id": question["id"], "type": "result", "success": True}
            ws.send(json.dumps({**reply, "result": {question["statistic_ids"][0]: [row]}}))

    with serve(answer, "127.0.0.1", 0) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        url = f"ws://127.0.0.1:{server.socket.getsockname()[1]}"
        questions = [{"statistic_ids": [e], "period": "hour", "start_time": "x"} for e in "ab"]
        found = plugs.ask(url, "token", questions)
        server.shutdown()
    assert [list(f) for f in found] == [["a"], ["b"]]
    assert heard[0] == {"type": "auth", "access_token": "token"}
    assert heard[1]["types"] == ["change", "state"] and heard[1]["units"] == {"energy": "kWh"}


def pandas(*names):
    return [
        {"name": n, "entity": f"sensor.{n.lower()}", "lifetime": "", "since": ""} for n in names
    ]


def offer(*names):
    return client.post("/api/plugs/offer", json={"devices": pandas(*names)})


def names():
    return [d["name"] for d in client.get("/api/plugs").json()["settings"]["devices"]]


def save(devices_, loaded):
    body = {"devices": devices_, "loaded": [f"sensor.{n.lower()}" for n in loaded]}
    return client.post("/api/plugs/settings", json=body)


def test_a_list_started_here_still_gets_what_the_panda_dashboard_has():
    # What happened on 1 Jan 2027: one device saved here first, and the other five never came
    mine = {**pandas("Computer")[0], "since": "2026-01"}
    client.post("/api/plugs/settings", json={"devices": [mine]})
    assert offer("Computer", "TV", "Dryer").status_code == 200
    assert names() == ["Computer", "TV", "Dryer"]
    found = client.get("/api/plugs").json()["settings"]["devices"][0]
    assert found["since"] == "2026-01"  # as it was entered here


def test_a_form_opened_before_the_list_came_does_not_remove_it():
    offer("Computer", "TV", "Dryer")
    save(pandas("Kettle"), loaded=[])
    assert sorted(names()) == ["Computer", "Dryer", "Kettle", "TV"]


def test_what_is_removed_here_stays_removed_until_added_again():
    offer("Computer", "TV")
    save(pandas("Computer"), loaded=["Computer", "TV"])
    assert names() == ["Computer"]
    offer("Computer", "TV", "Dryer")
    assert names() == ["Computer", "Dryer"]
    save(pandas("Computer", "Dryer", "TV"), loaded=["Computer", "Dryer"])
    save(pandas("Computer", "Dryer"), loaded=["Computer", "Dryer", "TV"])
    save(pandas("TV"), loaded=[])
    assert sorted(names()) == ["Computer", "Dryer", "TV"]


def test_changes_on_the_panda_dashboard_come_across_but_not_over_changes_made_here():
    offer("Computer", "TV")
    renamed = pandas("Computer", "TV")
    renamed[0]["name"], renamed[1]["since"] = "Office PC", "2024-05"
    client.post("/api/plugs/offer", json={"devices": renamed})
    assert names() == ["Office PC", "TV"]
    save([{**renamed[0], "name": "My PC"}, renamed[1]], loaded=["Computer", "TV"])
    renamed[0]["name"], renamed[1]["name"] = "Work PC", "Telly"
    client.post("/api/plugs/offer", json={"devices": renamed})
    assert names() == ["My PC", "Telly"]


def test_a_device_gone_from_the_panda_dashboard_keeps_its_history_here():
    offer("Computer", "TV")
    offer("Computer")
    assert names() == ["Computer", "TV"]


def test_a_year_that_is_over_ends_at_new_year():
    days = {
        date(2025, 12, 31): {"kwh": 1.0, "gbp": 0.1},
        date(2026, 1, 1): {"kwh": 2.0, "gbp": 0.2},
        date(2026, 12, 31): {"kwh": 4.0, "gbp": 0.4},
        date(2027, 1, 1): {"kwh": 8.0, "gbp": 0.8},
    }
    last_year = plugs.added(days, date(2026, 1, 1), date(2027, 1, 1))
    assert last_year == {"kwh": 6.0, "gbp": pytest.approx(0.6)}
    assert plugs.added(days, date(2024, 1, 1), date(2025, 1, 1)) is None


def test_days_not_yet_read_to_their_end_are_not_handed_over():
    assert client.get("/api/plugs/days").json() == {"devices": {}}
    now = datetime.now(UTC).replace(microsecond=0)
    client.post("/api/plugs/settings", json={"devices": [{"name": "PC", "entity": PC}]})
    then = now - timedelta(days=3)
    ask, _ = home_assistant(then, {PC: 0.1}, hours=24 * 10)
    plugs.collect(api.database(), "ws://ha", "x", then, ask)
    api.clear_caches()
    days = client.get("/api/plugs/days").json()["devices"][PC]
    assert max(days) < then.astimezone(LONDON).date().isoformat()
