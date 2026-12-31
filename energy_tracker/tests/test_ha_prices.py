"""Import prices recorded from a Home Assistant sensor (ha_prices.py)."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import httpx

from energy_tracker import ha_prices, prices, tariff_store
from energy_tracker.db import Database

ENTITY = "sensor.import_rate_now"
SCHEDULE = "sensor.car_smart_charging_schedule"
SLOT_RATE = "input_number.slot_rate"
NOW = datetime(2026, 12, 4, 22, 40, tzinfo=UTC)


def _client(history: list[tuple[datetime, float]], slots: list[tuple[datetime, datetime]]):
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.startswith("/api/history/period/"):
            return httpx.Response(
                200,
                json=[[{"state": str(v), "last_changed": t.isoformat()} for t, v in history]],
            )
        if path == f"/api/states/{SCHEDULE}":
            schedule = [{"start": a.isoformat(), "end": b.isoformat()} for a, b in slots]
            attributes = {"schedule": schedule}
            return httpx.Response(200, json={"state": "Active", "attributes": attributes})
        if path == f"/api/states/{SLOT_RATE}":
            return httpx.Response(200, json={"state": "0.065", "attributes": {}})
        return httpx.Response(404)

    return httpx.Client(base_url="http://ha", transport=httpx.MockTransport(handler))


def _at(hour: int, minute: int = 0, day: int = 4) -> datetime:
    return datetime(2026, 12, day, hour, minute, tzinfo=UTC)


def test_half_hours_follow_the_sensor_including_a_mid_evening_slot(tmp_path):
    db = Database(tmp_path / "e.db")
    history = [(_at(20), 0.3447), (_at(21, 30), 0.065), (_at(22), 0.3447)]
    with _client(history, []) as client:
        ha_prices.refresh(db, client, ENTITY, NOW, _at(20), SCHEDULE, SLOT_RATE)
    held = db.slot_prices(ha_prices.source_for(ENTITY))
    ts = lambda d: int(d.timestamp())  # noqa: E731
    assert held[ts(_at(21))] == 34.47
    assert held[ts(_at(21, 30))] == 6.5  # the slot
    assert held[ts(_at(22))] == 34.47
    assert held[ts(_at(22, 30))] == 34.47  # the current half hour, as it stands now


def test_planned_slots_are_stored_ahead_and_dropped_when_cancelled(tmp_path):
    db = Database(tmp_path / "e.db")
    source = ha_prices.source_for(ENTITY)
    slot = (_at(23), _at(0, 0, day=5))
    with _client([(_at(20), 0.3447)], [slot]) as client:
        ha_prices.refresh(db, client, ENTITY, NOW, _at(20), SCHEDULE, SLOT_RATE)
    held = db.slot_prices(source)
    assert held[int(_at(23).timestamp())] == 6.5
    assert held[int(_at(23, 30).timestamp())] == 6.5
    with _client([(_at(20), 0.3447)], []) as client:  # E.ON dropped the slot
        ha_prices.refresh(db, client, ENTITY, NOW, _at(20), SCHEDULE, SLOT_RATE)
    assert int(_at(23).timestamp()) not in db.slot_prices(source)


def test_refreshing_again_stores_nothing_new(tmp_path):
    db = Database(tmp_path / "e.db")
    with _client([(_at(20), 0.3447)], [(_at(23), _at(23, 30))]) as client:
        assert ha_prices.refresh(db, client, ENTITY, NOW, _at(20), SCHEDULE, SLOT_RATE) > 0
        assert ha_prices.refresh(db, client, ENTITY, NOW, _at(20), SCHEDULE, SLOT_RATE) == 0


def test_tariff_prices_import_from_recorded_half_hours_but_keeps_band_day_rates(tmp_path):
    db = Database(tmp_path / "e.db")
    db.save_tariff_row(
        {
            "effective_from": date(2026, 1, 1),
            "name": "Time of use",
            "export_p_per_kwh": 12,
            "standing_charge_p_per_day": 57.14,
            "vat_percent": 0,
            "dynamic": "",
            "fixed_until": None,
            "import_bands": [
                {"start": "00:00", "end": "06:00", "p_per_kwh": 6.5},
                {"start": "06:00", "end": "24:00", "p_per_kwh": 34.47},
            ],
        }
    )
    with _client([(_at(20), 0.3447), (_at(21, 30), 0.065), (_at(22), 0.3447)], []) as client:
        ha_prices.refresh(db, client, ENTITY, NOW, _at(20), SCHEDULE, SLOT_RATE)
    prices.ha_source = ha_prices.source_for(ENTITY)
    prices.forget()
    try:
        tariff = tariff_store.load_schedule(db).on(date(2026, 12, 4))
        assert tariff.live_rates
        assert tariff.import_price(_at(21, 45)) == 6.5  # slot recorded from the sensor
        assert tariff.import_price(_at(14)) == 34.47  # nothing recorded: the band
        assert tariff.day_rate(_at(21, 45)) == 34.47  # still the dearest band
        assert tariff.cheap_rate(_at(21, 45)) == 6.5
    finally:
        prices.ha_source = ""
        prices.forget()


def test_without_a_sensor_tariffs_are_unchanged(tmp_path):
    db = Database(tmp_path / "e.db")
    tariff = tariff_store.load_schedule(db).on(date(2026, 12, 4))
    assert not tariff.live_rates
    assert tariff.slot_prices is None


def test_old_history_is_not_asked_for_beyond_the_recorder(tmp_path):
    db = Database(tmp_path / "e.db")
    asked: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        asked.append(request.url.path)
        return httpx.Response(200, json=[])

    with httpx.Client(base_url="http://ha", transport=httpx.MockTransport(handler)) as client:
        ha_prices.refresh(db, client, ENTITY, NOW, NOW - timedelta(days=400))
    start = datetime.fromisoformat(asked[0].removeprefix("/api/history/period/"))
    assert NOW - start <= timedelta(days=ha_prices.HISTORY_DAYS)


def test_the_tariff_list_gives_the_half_hours_that_were_not_at_the_usual_price():
    from fastapi.testclient import TestClient

    from energy_tracker import api

    client = TestClient(api.app)
    body = {
        "name": "Time of use",
        "effective_from": "2020-01-01",
        "export_p_per_kwh": 6,
        "standing_charge_p_per_day": 57.14,
        "vat_percent": 5,
        "import_bands": [
            {"start": "00:00", "end": "06:00", "p_per_kwh": 10},
            {"start": "06:00", "end": "24:00", "p_per_kwh": 30},
        ],
    }
    assert client.post("/api/tariffs", json=body).json()["recorded"] == []
    zone = api.local_timezone()
    noon = datetime.now(zone).replace(hour=12, minute=0, second=0, microsecond=0)
    noon -= timedelta(days=2)
    night = noon.replace(hour=3)
    at = [int(noon.timestamp()), int(noon.timestamp()) + 1800, int(night.timestamp())]
    ahead = int(datetime.now(UTC).timestamp()) // 1800 * 1800 + 7200
    prices.ha_source = ha_prices.source_for(ENTITY)
    try:
        # A cheap slot at noon, then the usual price (with VAT), a usual night, one planned.
        rows = [(at[0], 10.5), (at[1], 31.5), (at[2], 10.5), (ahead, 1.0)]
        api.database().save_slot_prices(prices.ha_source, rows)
        prices.forget()
        assert client.get("/api/tariffs").json()["recorded"] == [[at[0], 10.5]]
    finally:
        prices.ha_source = ""
        prices.forget()
