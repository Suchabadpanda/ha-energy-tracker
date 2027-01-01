"""The app: web dashboard and API, with the collector running in the background.

Run with:  python -m energy_tracker
"""

from __future__ import annotations

import asyncio
import gzip
import hashlib
import inspect
import json
import logging
import sqlite3
import tempfile
import threading
import time
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime, timedelta
from datetime import time as clock
from functools import lru_cache, wraps
from pathlib import Path
from typing import Annotated

import httpx
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field

from . import (
    access,
    averages,
    billcheck,
    billreader,
    collector,
    comfort,
    db,
    devices,
    drift,
    ha_prices,
    headroom,
    heatdays,
    heatgen,
    heating,
    heatpump,
    history,
    hotwater,
    import_history,
    income,
    leaks,
    live,
    lookup,
    overnight,
    panels,
    performance,
    planner,
    plugs,
    prices,
    roi,
    shift,
    tariff_store,
    upgrade,
    weather,
)
from .config import (
    HEAT_METER_HEATING,
    HEAT_METER_HOT_WATER,
    WATER_PRESSURE,
    Metric,
    Settings,
    load_metrics,
    load_settings,
)
from .costs import combine
from .db import Database
from .tariff import Schedule, Tariff, build_tariff
from .today import COST_COUNTERS, DEVICE_COUNTERS, cost_since, energy_by_device, local_midnight
from .usage import Counter

log = logging.getLogger("app")

WEB_DIR = Path(__file__).parent / "web"
MAX_UPLOAD_BYTES = 20 * 1024 * 1024


@lru_cache
def settings() -> Settings:
    return load_settings()


@lru_cache
def database() -> Database:
    return Database(settings().database_path, settings().timezone)


@lru_cache
def metrics_by_name() -> dict[str, Metric]:
    return {
        m.name: m
        for m in load_metrics(
            heat_pump_entity=settings().heat_pump_energy_entity,
            heat_meter_heating_entity=settings().heat_meter_heating_entity,
            heat_meter_hot_water_entity=settings().heat_meter_hot_water_entity,
            water_pressure_entity=settings().water_pressure_entity,
        )
    }


def local_timezone():
    return settings().timezone


# Set to have published half-hourly prices fetched straight away (a tariff was just saved).
price_refresh = threading.Event()


def prices_wanted_from() -> datetime:
    """How far back published prices are worth having: to when readings began."""
    first = database().first_time(COST_COUNTERS[0])
    return first or datetime.now(UTC) - timedelta(days=30)


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Start the collector alongside the web server, and stop it cleanly on shutdown."""
    stop = threading.Event()
    thread = None
    # Import prices recorded from a Home Assistant sensor, if one is set (see ha_prices.py)
    prices.ha_source = ha_prices.source_for(settings().import_rate_entity)
    if settings().collecting:
        metrics = list(metrics_by_name().values())
        thread = threading.Thread(
            target=collector.run,
            args=(settings(), database(), metrics, stop, clear_caches),
            name="collector",
            daemon=True,
        )
        thread.start()
        threading.Thread(
            target=live.run, args=(settings(), metrics, stop), name="live", daemon=True
        ).start()
    else:
        log.warning("No Home Assistant connection configured: showing stored readings only")
    threading.Thread(target=keep_figures_ready, args=(stop,), name="figures", daemon=True).start()
    threading.Thread(
        target=prices.run,
        args=(database(), stop, price_refresh, prices_wanted_from, prices_changed, settings()),
        name="prices",
        daemon=True,
    ).start()
    yield
    stop.set()
    _kept.wake.set()  # let the background worker see it is time to stop
    price_refresh.set()
    if thread:
        await asyncio.to_thread(thread.join, 10)


app = FastAPI(title="Energy Tracker", version="0.70.0", lifespan=lifespan)
# The page and its chart data are mostly text: sent compressed, they are a quarter the size.
app.add_middleware(GZipMiddleware, minimum_size=1000)


VIEW_ONLY = "View only: your Home Assistant account can't change Energy Tracker's settings."


@app.middleware("http")
async def only_from_home_assistant(request: Request, call_next):
    """As an add-on, accept connections only from Home Assistant, which handles the login."""
    allowed = settings().allowed_client
    if allowed and (request.client is None or request.client.host != allowed):
        return JSONResponse({"detail": "Open this from the Home Assistant sidebar"}, 403)
    # Anyone signed into Home Assistant may look; saving or deleting needs edit rights.
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        ok, why, who = await asyncio.to_thread(access.can_change, settings(), request.headers)
        if not ok:
            name = who.label if who else "?"
            log.info("Refused %s %s for %s: %s", request.method, request.url.path, name, why)
            return JSONResponse({"detail": VIEW_ONLY}, 403)
    return await call_next(request)


@app.get("/api/access")
def who_may_change(request: Request) -> dict:
    """Whether the person viewing may change things, so the page can hide what they can't."""
    ok, why, who = access.can_change(settings(), request.headers)
    return {"can_change": ok, "why": why, "user": who.label if who else None}


@app.exception_handler(sqlite3.Error)
async def database_error(_: Request, exc: sqlite3.Error) -> JSONResponse:
    log.error("Database error: %s", exc)
    return JSONResponse({"detail": "Database unavailable"}, 503)


def schedule() -> Schedule:
    return tariff_store.load_schedule(database())


def counter_samples(
    names: list[str], since: datetime, bucket_minutes: int, until: datetime | None = None
) -> dict[str, list]:
    """The last reading of each counter in every time bucket from `since` (to `until`)."""
    return database().last_in_buckets(
        names, since, until or datetime.now(UTC) + timedelta(days=1), bucket_minutes * 60
    )


# The dashboard's pages, by address. Each holds some of the sections; they share one
# stylesheet and one script.
PAGES = {
    "": "overview",
    "today": "today",
    "history": "history",
    "devices": "devices",
    "money": "money",
    "settings": "settings",
}
PAGE_FILES = {"overview": "index.html"}
# When each page was last opened, so the figures it shows are only kept ready while it is in
# use (see keep_figures_ready).
page_opened: dict[str, float] = {}


@lru_cache(maxsize=16)
def page_text(name: str) -> str:
    # The stylesheet and script are named with the version, so a browser keeps them until the
    # app is updated, then fetches the new ones.
    return (WEB_DIR / name).read_text().replace("__VERSION__", app.version)


def load_pages_opened() -> None:
    """When each page was last opened, as saved: so after a restart the figures for the
    pages in use are worked out straight away, before anyone opens them."""
    try:
        saved = json.loads(database().get_setting("pages_opened") or "{}")
        page_opened.update({k: float(v) for k, v in saved.items() if k in PAGES.values()})
    except (ValueError, TypeError, sqlite3.Error):
        pass


def page(key: str) -> Response:
    now = time.time()
    opened = page_opened.get(key)
    page_opened[key] = now
    if opened is None or now - opened >= PAGE_IN_USE:
        # Back in use: have its figures worked out in the background from now on.
        _kept.cleared = True
        _kept.wake.set()
    if opened is None or now - opened >= 3600:  # saved now and then, not on every visit
        database().set_setting("pages_opened", json.dumps(page_opened))
    # Always fetched fresh, so an update shows up without clearing the browser's cache.
    return Response(
        page_text(PAGE_FILES.get(key, f"{key}.html")),
        media_type="text/html",
        headers={"Cache-Control": "no-cache"},
    )


@app.get("/", include_in_schema=False)
def dashboard() -> Response:
    return page("overview")


@app.get("/healthz")
def healthz() -> dict:
    """Whether the app is up, and how long ago a poll of Home Assistant last went through
    (None before the first): a figure that keeps growing means readings are not coming in."""
    last = collector.last_poll_ok
    ago = round((datetime.now(UTC) - last).total_seconds()) if last else None
    return {"status": "ok", "collecting": settings().collecting, "last_poll_seconds_ago": ago}


@app.get("/api/metrics")
def list_metrics() -> list[dict]:
    """The metrics being collected, with their labels and units."""
    units = {"power": "kW", "energy": "kWh", "percent": "%", "pressure": "bar"}
    return [
        {"name": m.name, "label": m.label, "kind": m.kind, "unit": units[m.kind]}
        for m in metrics_by_name().values()
    ]


# If none of these are in Home Assistant, this is probably not a Sigenergy system.
CORE_METRICS = ("pv_power", "load_power", "grid_power", "battery_power")


@app.get("/api/setup")
def setup() -> dict:
    """Which optional equipment was found, so the dashboard can leave out what is not there."""
    known = metrics_by_name()

    def found(name: str) -> bool:
        return name in known and name not in collector.missing

    return {
        "collecting": settings().collecting,
        "currency": {
            "symbol": settings().currency_symbol,
            "minor": settings().currency_minor,
        },
        "database_mb": round(database().size_bytes() / 1e6, 1),
        "keep_years": settings().keep_years,
        # Until the first poll there is nothing to judge by, so assume the best.
        "sigenergy_found": not collector.polled or any(found(name) for name in CORE_METRICS),
        "smart_load": found("smart_load_power") or found(devices.HEAT_PUMP),
        "smart_load_label": settings().smart_load_label,
        "ev_charger": found("ev_charger_power"),
        "ev_on_smart_load": settings().ev_on_smart_load,
        # Usable size of the battery, for showing how much energy is left in it.
        "battery_kwh": battery_size().get("kwh"),
    }


@app.get("/api/latest")
def latest() -> dict[str, dict]:
    """Most recent value of every metric (ignores anything older than a day)."""
    since = datetime.now(UTC) - timedelta(days=1)
    found = database().latest(list(metrics_by_name()), since)
    return {name: {"time": when, "value": value} for name, (when, value) in found.items()}


# What the "right now" tiles show.
LIVE_AFTER = timedelta(minutes=5)


@app.get("/api/live")
def live_readings() -> dict:
    """The newest value of each power and battery-level sensor, straight from Home Assistant.

    These follow the sensors as they change, between the stored readings. A value that has
    not been heard for a few minutes is left out, so the page falls back to what is stored.
    """
    cutoff = datetime.now(UTC) - LIVE_AFTER
    return {
        "live": live.connected,
        "values": {
            name: {"time": when, "value": value}
            for name, (when, value) in live.snapshot().items()
            if when >= cutoff and name in metrics_by_name()
        },
    }


@app.get("/api/series")
def series(
    metric: Annotated[list[str], Query(description="One or more metric names")],
    hours: Annotated[int, Query(ge=1, le=24 * 31)] = 24,
) -> dict[str, list]:
    """Averaged history for the requested metrics over the last N hours."""
    unknown = sorted(set(metric) - metrics_by_name().keys())
    if unknown:
        raise HTTPException(status_code=400, detail=f"Unknown metric(s): {', '.join(unknown)}")

    # Aim for roughly 300 points per line whatever the time range.
    bucket_seconds = max(1, hours * 60 // 300) * 60
    since = datetime.now(UTC) - timedelta(hours=hours)
    found = database().series(metric, since, bucket_seconds)
    return {name: [[when, round(value, 4)] for when, value in found[name]] for name in metric}


@app.get("/api/today")
def today() -> dict:
    """Energy used today by device, and what today has cost so far."""
    now = datetime.now(UTC)
    midnight = local_midnight(now, local_timezone())

    # Reaching back a day before midnight lets the midnight value be worked out even if
    # nothing was being collected at midnight itself.
    samples = counter_samples(
        sorted({*DEVICE_COUNTERS, *COST_COUNTERS, *devices.ALL_COUNTERS, hotwater.TANK}),
        midnight - timedelta(days=1),
        5,
    )
    used = database().latest(["load_energy_today"], midnight).get("load_energy_today")
    cost = cost_since(samples, midnight, now, local_timezone(), schedule())

    return {
        "energy": energy_by_device(
            samples,
            now,
            local_timezone(),
            used[1] if used else None,
            settings().ev_on_smart_load,
        ),
        "cost": cost,
        "income": income_for(midnight.date(), midnight.date(), cost),
        "by_device": cost_by_device(samples, midnight, now, cost),
    }


def income_for(first: date, last: date, cost: dict | None) -> dict | None:
    """Extra income (Axle events and the like) for the local days `first` to `last`, and
    the net cost after it. None when there is none for those days.

    An event is counted once it has been measured, a few minutes after it ends; until then
    it is listed as still to be measured.
    """
    entries = [
        entry
        for entry in database().income_rows()
        if first <= date.fromisoformat(entry["day"]) <= last
    ]
    if not entries:
        return None
    earned = sum(entry["amount_gbp"] or 0.0 for entry in entries)
    return {
        "extra_income_gbp": round(earned, 2),
        "entries": len(entries),
        # Recorded events not yet measured (still to come, running, or just finished).
        "pending": sum(1 for entry in entries if entry["amount_gbp"] is None),
        # Some of it is the app's estimate (kWh exported times the rate), not a real payment.
        "estimated": any(e["estimated"] and e["amount_gbp"] is not None for e in entries),
        "net_after_income_gbp": round(cost["net_gbp"] - earned, 2) if cost else None,
        # Recorded grid events, for marking on the History chart.
        "events": [
            {
                "start": entry["event_start"],
                "end": entry["event_end"],
                "kwh": entry["kwh"],
                "amount_gbp": entry["amount_gbp"],
                "estimated": entry["estimated"],
                "description": entry["description"],
            }
            for entry in sorted(
                entries, key=lambda e: e["event_start"] or datetime.min.replace(tzinfo=UTC)
            )
            if entry["event_start"] and entry["event_end"]
        ],
    }


def cost_by_device(
    samples: dict[str, list],
    start: datetime,
    end: datetime,
    cost: dict | None,
    gap: timedelta | None = None,
) -> dict | None:
    """The period's import cost shared between the heat pump, the EV charger and the rest
    of the house, by how much of each day's electricity each used.

    Only worth showing where a smart load or an EV charger is fitted. The shares are scaled
    to the import cost shown beside them, so they add up to it exactly.

    Where solar and export are recorded, each part also has a "true cost": its import cost
    plus the export payment given up by using solar. The heat pump's is split into heating
    and hot water where the weather comparison has worked out its hot-water use.
    """
    if not cost or cost.get("import_gbp") is None:
        return None
    counters = {
        name: Counter(samples.get(name, []), *([gap] if gap else []))
        for name in devices.ALL_COUNTERS
    }
    if not counters[devices.LOAD] or not counters[devices.IMPORT]:
        return None
    if not any(counters[name] for name in (devices.CIRCUIT, devices.HEAT_PUMP, devices.EV)):
        return None
    # Only from when every device was being read; before that a device's use would be
    # counted as the house's.
    begun = devices.readings_start(counters)
    partial = None
    if begun and begun > start:
        if begun >= end:
            return None
        start, partial = begun, begun.astimezone(local_timezone()).date()
    days = devices.daily(
        counters, start, end, local_timezone(), schedule(), settings().ev_on_smart_load
    )
    if not days:
        return None
    worked_out = sum(
        row.get(f"{part}_gbp", 0.0)
        for row in days.values()
        for part in (*devices.PARTS, "battery_export")
    )
    followed = all(row.get("followed") for row in days.values())
    # Followed through the battery, the parts are what the energy each used cost, which
    # differs from the period's import by energy still in the battery or bought before.
    # Shared by day, they are scaled to add up to the import exactly (unless they cover
    # only part of the period, when they are left as they are).
    scale = (
        1.0 if followed or partial else (cost["import_gbp"] / worked_out if worked_out > 0 else 0.0)
    )
    valued = any(f"{part}_solar_gbp" in row for row in days.values() for part in devices.PARTS)

    parts = {}
    for part in devices.PARTS:
        if not any(f"{part}_kwh" in row for row in days.values()):
            continue
        kwh = sum(row.get(f"{part}_kwh", 0.0) for row in days.values())
        gbp = sum(row.get(f"{part}_gbp", 0.0) for row in days.values()) * scale
        solar = sum(row.get(f"{part}_solar_gbp", 0.0) for row in days.values())
        parts[part] = {
            "kwh": round(kwh, 1),
            "gbp": round(gbp, 2),
            "share_percent": round(gbp / (worked_out * scale) * 100) if worked_out > 0 else 0,
            # Import cost plus the export payment given up on the solar it used.
            "true_gbp": round(gbp + solar, 2) if valued else None,
            "solar_gbp": round(solar, 2) if valued else None,
        }

    # Electricity stored in the battery and sold back to the grid: no device's cost.
    sold_kwh = sum(row.get("battery_export_kwh", 0.0) for row in days.values())
    sold_gbp = sum(row.get("battery_export_gbp", 0.0) for row in days.values()) * scale
    battery_export = (
        {
            "kwh": round(sold_kwh, 1),
            "gbp": round(sold_gbp, 2),
            "share_percent": round(sold_gbp / (worked_out * scale) * 100) if worked_out > 0 else 0,
        }
        if sold_kwh >= 0.05
        else None
    )

    heat_pump = parts.get("heat_pump")
    if heat_pump:
        heat_pump.update(hot_water_split(days, samples, start, end, gap, scale, valued))
        heat_pump["efficiency"] = heat_pump_efficiency(start, end)
    return {
        "parts": parts,
        "battery_export": battery_export,
        "smart_load_label": settings().smart_load_label,
        "followed": followed,
        # Import paid for in the period but not yet used (still in the battery, or lost
        # charging it); below zero when the period used energy bought before it.
        "carried_gbp": None if partial else round(cost["import_gbp"] - worked_out * scale, 2),
        # Set when the device readings began part-way through the period.
        "from": partial,
    }


def split_by_modes(
    modes: dict[str, list], outdoor: list, start: datetime, end: datetime, litres: float | None
) -> tuple[dict, list]:
    """The heat pump's use split by its modes, day by day, and its hot water reheats."""
    zone = local_timezone()
    splitting = (devices.CIRCUIT, devices.EV, devices.HEAT_PUMP, settings().ev_on_smart_load)
    # The modes are read often: worth finer electricity readings than half hours.
    fine = counter_samples(
        [devices.CIRCUIT, devices.EV, devices.HEAT_PUMP], start - timedelta(hours=1), 2, end
    )
    # The tank by the minute: for the reheats, and to spot catch-ups after frozen readings
    # From further back than the catch-ups need: the last reheat's peak is the top of the tank.
    detail = database().series([hotwater.TANK], start - heatpump.TOP_LOOKBACK, 60)
    recent = [p for p in detail[hotwater.TANK] if p[0] >= start - timedelta(hours=9)]
    measured = hotwater.by_mode(
        fine, start, end, zone, *splitting, HALF_HOURLY_GAP, modes, outdoor, recent
    )
    used_by = hotwater.electricity(fine, *splitting, HALF_HOURLY_GAP, zone)
    runs: list = []
    if litres and used_by:
        runs = heatpump.reheats(
            heatpump.Steps(modes[heatpump.HOT_WATER_MODE]),
            heatpump.Steps(detail[hotwater.TANK]),
            heatpump.Steps(modes.get(heatpump.FLOW, [])),
            hotwater.Tank(outdoor),
            used_by,
            litres,
            start,
            end,
            zone,
            cylinder=heating_design(),
        )
    return measured, runs


def heat_pump_efficiency(start: datetime, end: datetime) -> dict | None:
    """The heat pump's estimated COP between two moments: today so far, or a month.

    Whole days come from the figures Heat pump and the weather worked out; today, so far,
    is worked out here with the same calibration. Kept for five minutes, as the page asks
    for today every few seconds.

    Until Heat pump and the weather has been worked out (after a restart or a change of
    settings) there is none: the costs are not held up for it, and it is worked out in
    the background, ready for a later refresh.
    """
    if not heat_pump_and_weather.held():
        heat_pump_and_weather.soon()
        return None
    return _kept.get(
        ("heat_pump_efficiency", start.isoformat(), int(end.timestamp() // 300)),
        lambda: _heat_pump_efficiency(start, end),
    )


def _heat_pump_efficiency(start: datetime, end: datetime) -> dict | None:
    try:
        found = heat_pump_and_weather().get("efficiency")
    except Exception:  # noqa: BLE001 - the costs stand without it
        log.exception("Could not work out the heat pump's efficiency")
        return None
    if not found or not found.get("has_data"):
        return None
    zone = local_timezone()
    midnight = local_midnight(datetime.now(UTC), zone)
    first_day = start.astimezone(zone).date()
    last_day = (end - timedelta(seconds=1)).astimezone(zone).date()

    def as_date(value) -> date:
        return value if isinstance(value, date) else date.fromisoformat(value)

    days = [
        item
        for item in found.get("daily", [])
        if first_day <= as_date(item["day"]) <= last_day and as_date(item["day"]) < midnight.date()
    ]
    if end > midnight and start <= midnight:  # today so far
        modes, outdoor = mode_readings(midnight)
        if modes.get(heatpump.HOT_WATER_MODE):
            litres = found.get("litres")
            measured, runs = split_by_modes(modes, outdoor, midnight, end, litres)
            today = midnight.date()
            outside = [v for t, v in outdoor if t >= midnight]
            meter = heat_meter_readings(midnight, end)
            metered_today = None
            if meter and all(meter):
                # Up to the latest reading, a few seconds old, if it is recent.
                upto = min(end, *(series[-1][0] for series in meter))
                if end - upto <= heatpump.METER_GAP:
                    metered_today = heatpump.metered_between(*meter, midnight, upto)
            live = heatpump.estimate(
                {},
                {today: sum(outside) / len(outside)} if outside else {},
                measured,
                runs,
                {},
                None,
                today,
                litres,
                calibration=found,
                metered={today: metered_today} if metered_today else None,
            )
            days += live["daily"]
    if not days:
        return None
    one_day = len(days) == 1
    summary = heatpump.summarise(
        "", days, heatpump.DAY_MINIMUM if one_day else heatpump.MIN_HEATING_KWH
    )
    summary["eta_source"] = found.get("eta_source")
    summary["hot_water_cop_source"] = found.get("hot_water_cop_source")
    summary["metered_from"] = found.get("metered_from")
    return summary


def split_by_modes_kept(
    modes_from: datetime, end: datetime, litres: float | None, design: dict | None, now: datetime
) -> tuple[dict, list]:
    """split_by_modes from `modes_from` to `end` (a midnight), with the days that are over
    kept in the database: worked out from two-minute readings, the whole history took
    seconds (tens of seconds on a small Home Assistant box), and only the days since the
    last kept one change. A day before is worked out again with them, so a reheat running
    over midnight is seen whole."""
    zone = local_timezone()
    version = hashlib.sha256(
        json.dumps(
            [
                figures_version(),
                litres,
                design,
                settings().hot_water_mode_entity,
                settings().heating_mode_entity,
                settings().flow_temperature_entity,
                settings().hot_water_tank_entity,
            ],
            sort_keys=True,
            default=str,
        ).encode()
    ).hexdigest()[:16]
    first_day = modes_from.astimezone(zone).date()
    held, needed = kept_days("mode_split", version, first_day, now)
    measured = {day: row["split"] for day, row in held.items() if row["split"] is not None}
    runs = [
        {
            **run,
            "day": date.fromisoformat(run["day"]),
            "start": datetime.fromisoformat(run["start"]),
        }
        for row in held.values()
        for run in row["runs"]
    ]
    work_from = max(
        modes_from, datetime.combine(needed - timedelta(days=1), datetime.min.time(), zone)
    )
    if work_from >= end:
        return measured, runs
    modes, outdoor = mode_readings(work_from)
    if not modes.get(heatpump.HOT_WATER_MODE):
        return measured, runs
    fresh, fresh_runs = split_by_modes(modes, outdoor, work_from, end, litres)
    fresh = {day: row for day, row in fresh.items() if day >= needed}
    fresh_runs = [run for run in fresh_runs if run["day"] >= needed]
    try:
        by_day: dict = {day: {"split": row, "runs": []} for day, row in fresh.items()}
        # A day without figures (nothing collected) is kept too, so it is not tried again
        day = needed
        while day < end.astimezone(zone).date():
            by_day.setdefault(day, {"split": None, "runs": []})
            day += timedelta(days=1)
        for run in fresh_runs:
            by_day.setdefault(run["day"], {"split": None, "runs": []})["runs"].append(
                {**run, "day": run["day"].isoformat(), "start": run["start"].isoformat()}
            )
        # Plain JSON only: anything that would not come back as it went in is not kept
        keep_days(
            "mode_split", version, {d: json.loads(json.dumps(r)) for d, r in by_day.items()}, now
        )
    except (TypeError, ValueError):
        log.warning("Could not keep the heat pump's days; they are worked out each time")
    return {**measured, **fresh}, sorted([*runs, *fresh_runs], key=lambda run: run["start"])


MODE_BUCKET = 120  # seconds: the heat pump's modes, averaged over two minutes
METER_BUCKET = 300  # seconds: a heat meter's readings, one every five minutes is plenty
HEAT_METERS = [HEAT_METER_HEATING, HEAT_METER_HOT_WATER]


def heat_meter_readings(start: datetime, end: datetime) -> list[list] | None:
    """The heat meter's two lifetime readings (heating, hot water) from a little before
    `start` to a little after `end`; None without a heat meter in the options."""
    if not all(name in metrics_by_name() for name in HEAT_METERS):
        return None
    if not database().first_time(HEAT_METER_HEATING):
        return None
    pad = heatpump.METER_GAP
    found = database().last_in_buckets(HEAT_METERS, start - pad, end + pad, METER_BUCKET)
    return [found[name] for name in HEAT_METERS]


def mode_readings(start: datetime, end: datetime | None = None) -> tuple[dict[str, list], list]:
    """The heat pump's modes and flow temperature, and hourly outdoor temperatures, since
    `start` (a little before, for the first reading). Empty when no modes are collected.

    For a period that is over, give its `end`: they are read every few seconds, so reading on
    to today took longer the further back the period was. A day more is read, for a reheat
    running over the end and readings that froze then."""
    since = start - timedelta(hours=2)
    until = end + timedelta(days=1) if end else None
    if not database().first_time(heatpump.HOT_WATER_MODE):
        return {}, []
    modes = database().series(heatpump.METRICS, since, MODE_BUCKET, until)
    # A reheat whose readings froze before it was seen to end: ended where they froze.
    tank = database().series([hotwater.TANK], since, MODE_BUCKET, until)[hotwater.TANK]
    modes = heatpump.thawed(modes, tank)
    outdoor = database().series([weather.METRIC], since, 3600, until)[weather.METRIC]
    return modes, outdoor


def hot_water_split(
    days: dict[date, dict],
    samples: dict[str, list],
    start: datetime,
    end: datetime,
    gap: timedelta | None,
    scale: float,
    valued: bool,
) -> dict:
    """The heat pump's use and cost split into heating and hot water, day by day.

    Measured from the cylinder's reheats where the tank temperature was recorded. Other days
    use the share the measured days had or, without any, the heat pump's usual use on warm
    days as hot water. Empty when there is nothing to go on.
    """
    measured = hotwater.measured_hot_water(
        samples,
        start,
        end,
        local_timezone(),
        devices.CIRCUIT,
        devices.EV,
        devices.HEAT_PUMP,
        settings().ev_on_smart_load,
        gap,
        *mode_readings(start, end),
    )
    measured = {day: kwh for day, kwh in measured.items() if day in days}
    used_on_measured = sum(days[day].get("heat_pump_kwh", 0.0) for day in measured)
    share = sum(measured.values()) / used_on_measured if used_on_measured > 0.5 else None
    warm_day = None
    if share is None:
        try:
            warm_day = heat_pump_and_weather().get("warm_day_kwh")
        except Exception:  # noqa: BLE001 - the split is a nice extra; the costs stand without it
            log.exception("Could not work out hot-water use")
        if not warm_day:
            return {}
    hot = {"kwh": 0.0, "gbp": 0.0, "true_gbp": 0.0}
    total = {"kwh": 0.0, "gbp": 0.0, "true_gbp": 0.0}
    for day, row in days.items():
        used = row.get("heat_pump_kwh", 0.0)
        gbp = row.get("heat_pump_gbp", 0.0) * scale
        true = gbp + row.get("heat_pump_solar_gbp", 0.0)
        total["kwh"] += used
        total["gbp"] += gbp
        total["true_gbp"] += true
        if used <= 0:
            continue
        if day in measured:
            water = min(used, measured[day])
        elif share is not None:
            water = used * share
        else:
            water = min(used, warm_day)
        fraction = water / used
        hot["kwh"] += water
        hot["gbp"] += gbp * fraction
        hot["true_gbp"] += true * fraction

    def rounded(values: dict) -> dict:
        return {
            "kwh": round(values["kwh"], 1),
            "gbp": round(values["gbp"], 2),
            "true_gbp": round(values["true_gbp"], 2) if valued else None,
        }

    heating = {key: total[key] - hot[key] for key in total}
    return {
        "hot_water": rounded(hot),
        "heating": rounded(heating),
        # How the split was made: days measured from the tank, and the rest.
        "split_measured_days": len(measured),
        "split_days": len(days),
        "hot_water_per_day_kwh": warm_day,
    }


# --- Costs by month and by year ---------------------------------------------------------------

# Half-hourly samples are plenty for month and year totals; allow for that spacing when
# deciding whether a stretch has no readings.
HALF_HOURLY = 30
HALF_HOURLY_GAP = timedelta(minutes=75)


def month_start(year: int, month_number: int) -> datetime:
    return datetime(year, month_number, 1, tzinfo=local_timezone())


def following_month(start: datetime) -> datetime:
    return month_start(start.year + start.month // 12, start.month % 12 + 1)


def previous_month(start: datetime) -> datetime:
    return month_start(start.year - (start.month == 1), (start.month - 2) % 12 + 1)


def month_key(start: datetime) -> str:
    return f"{start:%Y-%m}"


def first_cost_reading() -> datetime | None:
    """When cost data starts: the earliest reading of the import counter."""
    return database().first_time(COST_COUNTERS[0])


def cost_of_month(samples: dict[str, list], start: datetime, now: datetime, rates: Schedule):
    end = min(now, following_month(start))
    return cost_since(samples, start, end, local_timezone(), rates, gap=HALF_HOURLY_GAP)


def kept_month_cost(start: datetime, now: datetime) -> dict | None:
    """What the month from `start` cost. Once it has been over for an hour (so readings
    arriving a little late are in it) it is kept until something it depends on changes."""

    def work() -> dict | None:
        # Only what the cost needs: the devices' share is worked out (and kept) separately.
        samples = counter_samples(
            COST_COUNTERS,
            start - timedelta(days=1),
            HALF_HOURLY,
            following_month(start) + timedelta(days=1),
        )
        return cost_of_month(samples, start, now, schedule())

    if following_month(start) + timedelta(hours=1) > now:
        return work()
    return _kept.get(("month_cost", month_key(start), db.forgotten), work, lasting=True)


@app.get("/api/month")
def month(
    month: Annotated[
        str | None,
        Query(pattern=r"^\d{4}-(0[1-9]|1[0-2])$", description="YYYY-MM; defaults to this month"),
    ] = None,
) -> dict:
    """What a calendar month cost (so far, for the current month), with the standing charge."""
    now = datetime.now(UTC)
    current = local_midnight(now, local_timezone()).replace(day=1)
    start = current if month is None else month_start(*map(int, month.split("-")))
    if start > current:
        raise HTTPException(status_code=404, detail="That month has not started yet")

    first = first_cost_reading()
    earliest = (
        first.astimezone(local_timezone()).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        if first
        else current
    )
    return {
        "key": month_key(start),
        "month": f"{start:%B %Y}",
        "is_current": start == current,
        "previous": month_key(previous_month(start)) if start > earliest else None,
        "next": month_key(following_month(start)) if start < current else None,
        "cost": (cost := kept_month_cost(start, now)),
        "income": income_for(
            start.date(),
            min(
                following_month(start).date() - timedelta(days=1),
                now.astimezone(local_timezone()).date(),
            ),
            cost,
        ),
        "by_device": month_by_device(month_key(start)),
    }


MONTH_DEVICES_SECONDS = 5 * 60  # the current month's cost by device: worked out this often


def month_by_device(key: str, fresh: bool = False) -> dict | None:
    """The month's cost shared between the devices (see cost_by_device).

    It walks the whole month, and the page asks for it every few seconds, so it is kept:
    a month that is over until something changes it, the current month for five minutes.
    After that the last one is still served at once, and worked out again in the
    background, so the page never waits for it."""
    now = datetime.now(UTC)
    start = month_start(*map(int, key.split("-")))
    over = following_month(start) <= now
    return _kept.get(
        month_by_device_key(key, over),
        lambda: _month_by_device(start),
        fresh=fresh,
        lasting=over,
        max_age=MONTH_DEVICES_SECONDS,
    )


def month_by_device_key(key: str, over: bool) -> tuple:
    # Until the heat pump's figures are ready (just after a restart) a month is worked out
    # without its efficiency. One that is over would be kept like that for good, so it is
    # worked out again once they are.
    return ("month_by_device", key, db.forgotten, over and heat_pump_and_weather.held())


def _month_by_device(start: datetime) -> dict | None:
    now = datetime.now(UTC)
    samples = counter_samples(
        sorted({*COST_COUNTERS, *DEVICE_COUNTERS, *devices.ALL_COUNTERS, hotwater.TANK}),
        start - timedelta(days=1),
        HALF_HOURLY,
        following_month(start) + timedelta(days=1),
    )
    cost = cost_of_month(samples, start, now, schedule())
    return cost_by_device(samples, start, min(now, following_month(start)), cost, HALF_HOURLY_GAP)


def this_month_by_device() -> dict | None:
    """The current month's cost by device: kept ready for the Overview and History."""
    return month_by_device(month_key(local_midnight(datetime.now(UTC), local_timezone())))


this_month_by_device.fresh = lambda: month_by_device(
    month_key(local_midnight(datetime.now(UTC), local_timezone())), fresh=True
)


PAST_MONTHS_READY = 24  # how many months that are over are kept ready, the latest first


def past_months() -> list[datetime]:
    """The starts of the months that are over and have readings, the latest first."""
    first = first_cost_reading()
    now = datetime.now(UTC)
    found: list[datetime] = []
    start = previous_month(local_midnight(now, local_timezone()).replace(day=1))
    while first and following_month(start) > first and len(found) < PAST_MONTHS_READY:
        # Left for an hour first, so readings arriving a little late are in it.
        if following_month(start) + timedelta(hours=1) <= now:
            found.append(start)
        start = previous_month(start)
    return found


def past_month_held(start: datetime) -> bool:
    """Whether everything the Overview shows for a month that is over is ready."""
    return all(
        [
            _kept.holds(("month_cost", month_key(start), db.forgotten)),
            _kept.holds(month_by_device_key(month_key(start), True)),
            _kept.holds(past_period_key("month", start, True)),
        ]
    )


def prepare_past_month(start: datetime) -> None:
    """Work out what the Overview shows for a month that is over, so its arrows answer at
    once. All of it is kept until something it depends on changes."""
    month(month_key(start))
    past_period("month", start.date())


# --- Keeping worked-out figures ready -----------------------------------------------------------
#
# The figures that cover a long stretch (years, payback, comparisons, performance) take
# seconds to work out on a small machine and change slowly, most of them only at midnight.
# They are kept once worked out, and a background task works them out afresh every few
# minutes, so opening the page never has to wait for them.

CACHE_SECONDS = 10 * 60  # a kept figure older than this is worked out again
# Until then, a figure up to this old is still served at once, and brought up to date in the
# background: opening the page never waits for one that is merely a little old.
STALE_SECONDS = 12 * 3600
PAGE_IN_USE = 24 * 3600  # a page's figures are kept ready for a day after it was last opened
SLOW_ROUNDS = 6  # figures over months and years: worked out afresh every hour
KEEP_FRESH_SECONDS = 10 * 60  # how often the page's opening figures are worked out again
CACHE_SIZE = 200


class Kept:
    """Results by key, each with the moment it was worked out; the least recently used first."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._values: dict[tuple, tuple[float, object]] = {}
        self._working: dict[tuple, threading.Lock] = {}
        self._generation = 0
        self._due: dict[tuple, object] = {}  # served while old: to work out again soon
        self.cleared = False  # everything was forgotten: the opening figures are needed again
        self.wake = threading.Event()  # tells the background worker there is work

    def clear(self) -> None:
        with self._lock:
            self._values.clear()
            self._due.clear()
            self._generation += 1  # anything being worked out now is out of date already
            self.cleared = True
        self.wake.set()

    def age(self) -> None:
        """Make everything a little old: still served, but worked out again once asked for.
        Lasting results are left as they are, as their age does not count."""
        with self._lock:
            old = time.monotonic() - CACHE_SECONDS
            for key, (when, value) in self._values.items():
                self._values[key] = (min(when, old), value)

    def _used(self, key: tuple) -> None:
        """Move a result to the end of the queue to be dropped (the lock must be held)."""
        self._values[key] = self._values.pop(key)

    def get(
        self,
        key: tuple,
        work,
        fresh: bool = False,
        lasting: bool = False,
        max_age: float = CACHE_SECONDS,
    ):
        """The kept result for `key`, working it out if there is none (or `fresh` is set).
        A `lasting` result never goes out of date by age: its key says when it would. Others
        older than `max_age` are still served, and worked out again in the background."""
        with self._lock:
            held = self._values.get(key)
            if held:
                self._used(key)
            if held and not fresh:
                if lasting:
                    return held[1]
                age = time.monotonic() - held[0]
                if age < max_age:
                    return held[1]
                if age < STALE_SECONDS:
                    self._due[key] = work
                    self.wake.set()
                    return held[1]
            working = self._working.setdefault(key, threading.Lock())
        with working:  # one caller works it out; any others wait and share the result
            with self._lock:
                held = self._values.get(key)
                generation = self._generation
                if held and not fresh and time.monotonic() - held[0] < max_age:
                    return held[1]
            try:
                value = work()
                with self._lock:
                    if generation == self._generation:
                        self._values.pop(key, None)
                        if len(self._values) >= CACHE_SIZE:
                            # The one longest unused, not the one worked out longest ago:
                            # that would be the whole-day figures everything else leans on.
                            del self._values[next(iter(self._values))]
                        self._values[key] = (time.monotonic(), value)
                        self._due.pop(key, None)
            finally:
                with self._lock:
                    self._working.pop(key, None)  # keys change by the minute: leave none behind
            return value

    def soon(self, key: tuple, work) -> None:
        """Have the background worker work this out, if nothing holds it yet."""
        with self._lock:
            if key not in self._values:
                self._due[key] = work
        self.wake.set()

    def holds(self, key: tuple) -> bool:
        with self._lock:
            if key not in self._values:
                return False
            self._used(key)  # the background asks this of the figures it keeps ready
            return True

    def next_due(self) -> tuple[tuple, object] | None:
        """A figure that was served while old, to work out again."""
        with self._lock:
            return self._due.popitem() if self._due else None


_kept = Kept()


def kept(func):
    """Keep an endpoint's result for each set of arguments. `func.fresh(...)` works it out
    again regardless."""
    signature = inspect.signature(func)

    def key(args: tuple, kwargs: dict) -> tuple:
        bound = signature.bind(*args, **kwargs)
        bound.apply_defaults()
        return (func.__name__, *bound.arguments.items())

    @wraps(func)
    def wrapper(*args, **kwargs):
        return _kept.get(key(args, kwargs), lambda: func(*args, **kwargs))

    wrapper.fresh = lambda *args, **kwargs: _kept.get(
        key(args, kwargs), lambda: func(*args, **kwargs), fresh=True
    )
    wrapper.held = lambda *args, **kwargs: _kept.holds(key(args, kwargs))
    return wrapper


def until_midnight(func):
    """Like `kept`, for figures over whole days that are over: kept until midnight, as
    nothing else can change them except what clears the caches (new rates, settings) or
    readings arriving late for a day already past. The page and the background never wait
    for them to be worked out again every few minutes."""
    signature = inspect.signature(func)

    def key(args: tuple, kwargs: dict) -> tuple:
        bound = signature.bind(*args, **kwargs)
        bound.apply_defaults()
        day = datetime.now(UTC).astimezone(local_timezone()).date()
        return (func.__name__, day, db.forgotten, *bound.arguments.items())

    @wraps(func)
    def wrapper(*args, **kwargs):
        return _kept.get(key(args, kwargs), lambda: func(*args, **kwargs), lasting=True)

    wrapper.fresh = lambda *args, **kwargs: _kept.get(
        key(args, kwargs), lambda: func(*args, **kwargs), fresh=True
    )
    wrapper.held = lambda *args, **kwargs: _kept.holds(key(args, kwargs))
    wrapper.soon = lambda *args, **kwargs: _kept.soon(
        key(args, kwargs), lambda: func(*args, **kwargs)
    )
    wrapper.lasting = True
    return wrapper


def clear_caches() -> None:
    """Forget worked-out costs, after anything they depend on has changed."""
    _kept.clear()


# How many times kept days had been forgotten when prices last changed (see prices_changed).
_forgotten_at_last_price = 0


def prices_changed() -> None:
    """After half-hourly prices were stored. One for a day that is over changes what was
    worked out for that day, so everything is worked out again. The usual case is today's,
    coming in from Home Assistant every half hour: figures over days that are over stand (the
    heat pump's COP among them), and those that include today are brought up to date."""
    global _forgotten_at_last_price  # noqa: PLW0603 - a simple marker for the whole process
    if db.forgotten != _forgotten_at_last_price:
        _forgotten_at_last_price = db.forgotten
        clear_caches()
    else:
        _kept.age()


def keep_figures_ready(stop: threading.Event) -> None:
    """Work out the figures the page opens with, now and every few minutes after; at once
    after anything they depend on has changed; and any served while old."""
    # By the page they are on, in the order they appear there, so the top is ready first.
    # The battery's size is shown on every page.
    # Figures over months and years hardly change in ten minutes: those marked slow are
    # worked out afresh every SLOW_ROUNDS rounds (an hour), unless something they depend on
    # changes. A page asking for one more than ten minutes old still gets it brought up to
    # date in the background.
    opening = (
        ("", battery_size, (), True),
        # The heat pump's split and COP: always kept ready, as the Panda Dashboard asks
        # for it (through ingress, with a time limit) even when this page is never opened
        ("", heat_pump_and_weather, (), False),
        # The Panda Dashboard lists anything the drift watch finds
        ("", drift_found, (), False),
        ("overview", this_month_by_device, (), False),
        ("overview", years, (), True),
        ("overview", payback_figures, (), True),
        ("overview", device_costs, (), False),
        ("history", this_month_by_device, (), False),
        ("history", device_days, (), False),  # History's cost by device
        ("history", years, (), True),
        ("history", monthly_summary, (None,), True),
        ("history", yearly_report, (None,), True),
        ("history", daily_averages, (), True),
        ("history", system_performance, ("12m",), True),
        ("history", more_panels, (), True),
        ("history", upgrade_comparison, ("60",), True),
        ("devices", device_costs, (), False),
        ("devices", plug_costs, (), False),
        ("devices", heat_pump_and_weather, (), False),
        ("devices", room_comfort, ("comfort",), True),
        ("devices", room_leaks, (), False),
        ("devices", supply_headroom, (None,), True),
        ("devices", overnight_charge, ("30d",), True),
        ("money", payback_figures, (), True),
        ("money", bills, (), True),
        ("money", compare, ("12m",), True),
        ("money", switch_planner, (None,), True),
    )

    def in_use(page_key: str) -> bool:
        """True for a page opened in the last day (and for what every page shows)."""
        opened = page_opened.get(page_key)
        return not page_key or (opened is not None and time.time() - opened < PAGE_IN_USE)

    load_pages_opened()
    rounds = 0

    def attempt(work) -> None:
        try:
            work()
        except Exception:  # one failing must not stop the others
            log.exception("Could not prepare figures in the background")
        stop.wait(0.5)  # leave room for the page between the heavy jobs

    stop.wait(5)  # let the collector make its first reading and fill any gap
    next_round = 0.0
    while not stop.is_set():
        _kept.wake.clear()
        everything = time.monotonic() >= next_round
        if everything or _kept.cleared:
            _kept.cleared = False
            done = set()
            for page_key, func, args, slow in opening:
                if stop.is_set():
                    return
                # Only for pages in use: the rest are worked out when they are opened.
                if not in_use(page_key) or (func, args) in done:
                    continue
                done.add((func, args))
                lasting = getattr(func, "lasting", False)
                fresh = everything and not lasting and (not slow or rounds % SLOW_ROUNDS == 0)
                if (slow or lasting) and everything and not fresh and func.held(*args):
                    continue  # kept, and not due to be worked out again yet
                # After a change, anything the page has already asked for again is kept.
                attempt(lambda f=func, a=args, e=fresh: f.fresh(*a) if e else f(*a))
            if everything:
                rounds += 1
                next_round = time.monotonic() + KEEP_FRESH_SECONDS
        while (due := _kept.next_due()) and not stop.is_set():
            key, work = due
            attempt(lambda k=key, w=work: _kept.get(k, w, fresh=True))
        # Last, the months that are over, which the Overview and History step back through.
        # Anything else that comes up goes first: they carry on after it.
        if in_use("overview") or in_use("history"):
            for start in past_months():
                if stop.is_set() or _kept.wake.is_set():
                    break
                if not past_month_held(start):
                    attempt(lambda s=start: prepare_past_month(s))
        _kept.wake.wait(max(1.0, next_round - time.monotonic()))


@app.get("/api/years")
@kept
def years() -> dict:
    """Costs for every month and year since readings began, for comparing years."""
    now = datetime.now(UTC)
    first = first_cost_reading()
    result: dict = {"years": []}
    if first is not None:
        rates = schedule()
        local_first = first.astimezone(local_timezone())
        current = local_midnight(now, local_timezone()).replace(day=1)
        # Months that are over are kept, by their last day: only the rest are worked out.
        version = figures_version()
        held = database().day_figures("month_cost", version)

        def last_day(start: datetime) -> date:
            return (following_month(start) - timedelta(days=1)).date()

        def over(start: datetime) -> bool:
            return following_month(start) + timedelta(hours=1) <= now

        starts = [
            month_start(year, number)
            for year in range(local_first.year, current.year + 1)
            for number in range(1, 13)
        ]
        to_do = [s for s in starts if s <= current and not (over(s) and last_day(s) in held)]
        samples = (
            counter_samples(COST_COUNTERS, max(first, min(to_do)) - timedelta(days=1), HALF_HOURLY)
            if to_do
            else {}
        )
        worked_out: dict[date, dict] = {}

        def month_cost(start: datetime) -> dict | None:
            if start > current:
                return None
            if start not in to_do:
                cost = dict(held[last_day(start)])
                cost["since"] = datetime.fromisoformat(cost["since"])
                return cost
            cost = cost_of_month(samples, start, now, rates)
            if cost and over(start):
                worked_out[last_day(start)] = cost
            return cost

        for year in range(local_first.year, current.year + 1):
            months = []
            for number in range(1, 13):
                start = month_start(year, number)
                cost = month_cost(start)
                months.append({"key": month_key(start), "label": f"{start:%b}", "cost": cost})
            counted = [m["cost"] for m in months if m["cost"]]
            total = combine(counted)
            if total:
                # A whole year needs all twelve months, each counted in full.
                total["full_period"] = (
                    total["full_period"] and len(counted) == 12 and year < current.year
                )
            result["years"].append({"year": year, "cost": total, "months": months})
        if worked_out:
            database().save_day_figures("month_cost", version, worked_out)
        add_income(result, now)

    return result


def add_income(result: dict, now: datetime) -> None:
    """Extra income for each month and year of `years`, over the same days as the
    electricity, and the net cost after it."""
    zone = local_timezone()
    today = now.astimezone(zone).date()
    income: dict[date, float] = {}
    for entry in database().income_rows():
        if entry["amount_gbp"]:
            day = date.fromisoformat(entry["day"])
            income[day] = income.get(day, 0.0) + entry["amount_gbp"]
    result["has_income"] = bool(income)
    for row in result["years"]:
        earned_in_year = 0.0
        for month in row["months"]:
            if not month["cost"]:
                continue
            # The days the electricity was counted: from the first reading, up to today.
            since = month["cost"]["since"]
            first = max(
                date.fromisoformat(month["key"] + "-01"),
                (since if isinstance(since, datetime) else datetime.fromisoformat(since))
                .astimezone(zone)
                .date(),
            )
            last = min(
                following_month(month_start(*map(int, month["key"].split("-")))).date()
                - timedelta(days=1),
                today,
            )
            earned = sum(v for d, v in income.items() if first <= d <= last)
            month["extra_income_gbp"] = round(earned, 2)
            month["total_gbp"] = round(month["cost"]["net_gbp"] - earned, 2)
            earned_in_year += earned
        if row["cost"]:
            row["extra_income_gbp"] = round(earned_in_year, 2)
            row["total_gbp"] = round(row["cost"]["net_gbp"] - earned_in_year, 2)


# --- Tariff rates ----------------------------------------------------------------------------


class BandIn(BaseModel):
    start: str
    end: str
    p_per_kwh: float = Field(ge=0, le=500)


# A tariff that follows published half-hourly prices names them as "PRODUCT/REGION".
DYNAMIC = Field(default="", pattern=r"^([A-Z0-9-]{3,60}/[A-P])?$")


class TariffIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    effective_from: date
    export_p_per_kwh: float = Field(ge=0, le=500)
    standing_charge_p_per_day: float = Field(ge=0, le=1000)
    vat_percent: float = Field(default=0, ge=0, le=100)
    import_bands: list[BandIn] = Field(min_length=1, max_length=48)
    dynamic: str = DYNAMIC
    fixed_until: date | None = None


def published_prices(source: str) -> dict | None:
    """For a tariff that follows published prices: how far they reach, and any problem."""
    if not source:
        return None
    state = prices.status.get(source, {})
    since, until = prices.held(database(), source)
    return {"source": source, "from": since, "until": until, "error": state.get("error")}


def tariff_json(tariff: Tariff) -> dict:
    return {
        "dynamic": tariff.dynamic,
        "published": published_prices(tariff.dynamic),
        # Import follows a Home Assistant price sensor (ha_prices.py) where it was recorded
        "live_rates": tariff.live_rates,
        "fixed_until": tariff.fixed_until,
        "effective_from": tariff.effective_from,
        "name": tariff.name,
        "export_p_per_kwh": tariff.export_p_per_kwh,
        "standing_charge_p_per_day": tariff.standing_charge_p_per_day,
        "vat_percent": tariff.vat_percent,
        "import_bands": [
            {"start": b.start, "end": b.end, "p_per_kwh": b.p_per_kwh} for b in tariff.import_bands
        ],
    }


@app.get("/api/tariffs")
def list_tariffs() -> dict:
    """Every tariff period, oldest first, and which one applies today."""
    current = schedule()
    today_local = datetime.now(local_timezone()).date()
    return {
        "current_from": current.on(today_local).effective_from,
        "periods": [tariff_json(p) for p in current.periods],
        "recorded": recorded_exceptions(current, datetime.now(UTC)),
        "reminders": reminders(current, today_local),
    }


def recorded_exceptions(current: Schedule, now: datetime) -> list[list]:
    """The half hours whose recorded price was not the tariff's own for that time of day, such
    as an extra cheap charging slot: [start in seconds since 1970, pence with VAT]. With the
    periods, that is what every past half hour cost (the Panda Dashboard prices from it)."""
    if not prices.ha_source:
        return []
    zone = local_timezone()
    found = []
    for start, pence in sorted(prices.slot_prices(database(), prices.ha_source).items()):
        if start > now.timestamp():
            break
        local = datetime.fromtimestamp(start, zone)
        tariff = current.on(local.date())
        if tariff.dynamic:
            continue
        if abs(tariff.band_at(local).p_per_kwh * tariff.vat_multiplier - pence) > 0.01:
            found.append([start, pence])
    return found


REMIND_DAYS = 30


def reminders(current: Schedule, today_local: date) -> list[dict]:
    """Things about the rates that need attention soon."""
    found: list[dict] = []
    in_use = current.on(today_local)
    later = [p for p in current.periods if p.effective_from > today_local]
    ends = in_use.fixed_until
    # Nothing to say once the rates that follow have been entered.
    if ends and (ends - today_local).days <= REMIND_DAYS:
        follow_on = [p for p in later if p.effective_from <= ends + timedelta(days=1)]
        if not follow_on and not (later and ends < today_local):
            days = (ends - today_local).days
            found.append(
                {
                    "kind": "fixed_ended" if days < 0 else "fixed_ending",
                    "date": ends,
                    "days": days,
                    "tariff": in_use.name,
                }
            )
    for period in current.periods:
        state = prices.status.get(period.dynamic, {}) if period.dynamic else {}
        if state.get("error"):
            found.append({"kind": "prices_failed", "tariff": period.name, "error": state["error"]})
    return found


@app.post("/api/tariffs")
def save_tariff(body: TariffIn) -> dict:
    """Add a tariff period, or replace the one that starts on the same date."""
    try:
        tariff = build_tariff(
            name=body.name.strip(),
            import_bands=[band.model_dump() for band in body.import_bands],
            export_p_per_kwh=body.export_p_per_kwh,
            standing_charge_p_per_day=body.standing_charge_p_per_day,
            effective_from=body.effective_from,
            vat_percent=body.vat_percent,
            dynamic=body.dynamic,
            fixed_until=body.fixed_until,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    tariff_store.save_period(database(), tariff)
    clear_caches()  # costs must be worked out again with the new rates
    if body.dynamic:
        price_refresh.set()
    return list_tariffs()


@app.delete("/api/tariffs/{effective_from}")
def delete_tariff(effective_from: date) -> dict:
    try:
        found = tariff_store.delete_period(database(), effective_from)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if not found:
        raise HTTPException(status_code=404, detail="No tariff period starts on that date")
    clear_caches()
    return list_tariffs()


# --- Comparing tariffs -------------------------------------------------------------------------

# How far back each choice of period reaches. None means everything stored.
COMPARE_PERIODS = {"30d": 30, "90d": 90, "12m": 365, "all": None}
# Charging that could be done at any time of day: into the battery, and into the car.
FLEXIBLE_COUNTERS = ["battery_charge_energy_total", "ev_charger_energy_total"]


class ComparisonIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    export_p_per_kwh: float = Field(ge=0, le=500)
    standing_charge_p_per_day: float = Field(ge=0, le=1000)
    vat_percent: float = Field(default=0, ge=0, le=100)
    import_bands: list[BandIn] = Field(min_length=1, max_length=48)
    dynamic: str = DYNAMIC


def comparison_tariff(row: dict) -> Tariff:
    return build_tariff(
        name=row["name"],
        import_bands=row["import_bands"],
        export_p_per_kwh=row["export_p_per_kwh"],
        standing_charge_p_per_day=row["standing_charge_p_per_day"],
        vat_percent=row["vat_percent"],
        dynamic=row.get("dynamic") or "",
        slot_prices=prices.for_row(database(), row),
    )


@app.get("/api/compare")
@kept
def compare(period: Annotated[str, Query(pattern="^(30d|90d|12m|all)$")] = "12m") -> dict:
    """What the same imports and exports would have cost on each saved tariff.

    The usage is replayed exactly as it happened, half hour by half hour. It does not allow
    for habits changing to suit a different tariff (such as charging the battery at other
    times), so a tariff with a different cheap window may do better in practice.
    """
    now = datetime.now(UTC)
    first = first_cost_reading()
    rows = database().comparison_rows()
    result: dict = {"period": period, "actual": None, "candidates": []}
    if first is None:
        result["candidates"] = [{**row, "cost": None, "difference_gbp": None} for row in rows]
        return result

    days = COMPARE_PERIODS[period]
    # Whole local days, ending now, so the standing charge is counted fairly.
    wanted = local_midnight(now, local_timezone()) - timedelta(days=days) if days else first
    start = max(wanted, first)
    samples = counter_samples(
        [*COST_COUNTERS, *FLEXIBLE_COUNTERS], start - timedelta(days=1), HALF_HOURLY, now
    )
    counters = {name: Counter(series, HALF_HOURLY_GAP) for name, series in samples.items()}

    def cost_on(rates: Schedule) -> dict | None:
        return cost_since(samples, start, now, local_timezone(), rates, gap=HALF_HOURLY_GAP)

    def with_charging_moved(rates: Schedule, cost: dict | None) -> dict | None:
        """The same cost with battery and car charging moved to the tariff's cheapest times."""
        if not cost or not actual:
            return None
        moved = shift.shifted_import(
            counters[COST_COUNTERS[0]],
            [counters[name] for name in FLEXIBLE_COUNTERS],
            cost["since"],
            now,
            local_timezone(),
            rates,
        )
        if moved is None:
            return None
        net = round(cost["net_gbp"] - cost["import_gbp"] + moved["import_gbp"], 2)
        return {**moved, "net_gbp": net, "difference_gbp": round(net - actual["net_gbp"], 2)}

    actual = cost_on(schedule())
    result["actual"] = actual
    result["from"] = actual["since"] if actual else start
    result["days"] = actual["standing_charge_days"] if actual else 0
    for row in rows:
        rates = Schedule([comparison_tariff(row)])
        cost = cost_on(rates)
        difference = round(cost["net_gbp"] - actual["net_gbp"], 2) if cost and actual else None
        result["candidates"].append(
            {
                **row,
                "published": published_prices(row.get("dynamic") or ""),
                "cost": cost,
                "difference_gbp": difference,
                "shifted": with_charging_moved(rates, cost),
            }
        )
    return result


@app.post("/api/compare/tariffs")
def save_comparison(body: ComparisonIn, id: int | None = None) -> dict:  # noqa: A002
    """Add a tariff to compare against, or replace the one with the given id."""
    row = body.model_dump()
    row["name"] = row["name"].strip()
    try:
        comparison_tariff(row)  # checks the bands cover the whole day
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    saved = database().save_comparison_row(row, id)
    clear_caches()  # the comparison, and payback if it is measured against this tariff
    if body.dynamic:
        price_refresh.set()
    return {"id": saved}


@app.delete("/api/compare/tariffs/{row_id}")
def delete_comparison(row_id: int) -> dict:
    if not database().delete_comparison_row(row_id):
        raise HTTPException(status_code=404, detail="That tariff is not in the list")
    clear_caches()
    return {"removed": row_id}


# --- Planning a switch of tariff -----------------------------------------------------------------

PLAN_COUNTERS = {
    "load": "load_energy_total",
    "solar": "pv_energy_total",
    "ev": "ev_charger_energy_total",
    "charge": "battery_charge_energy_total",
    "discharge": "battery_discharge_energy_total",
}


class PlannerIn(BaseModel):
    """The battery the plan is worked out for. Empty means: work it out from the readings."""

    battery_kwh: float | None = Field(default=None, ge=1, le=500)
    charge_kw: float | None = Field(default=None, ge=0.5, le=100)


@until_midnight
def battery_size() -> dict:
    """The battery's usable size: as entered for the planner, or else worked out from the
    last 90 days of charging. The estimate hardly changes from one day to the next, so it
    is worked out once a day and stored: every page asks for it as it opens, and after a
    restart it is there at once."""
    stored = json.loads(database().get_setting("planner") or "{}")
    if stored.get("battery_kwh"):
        return {"kwh": stored["battery_kwh"], "source": "entered"}
    today = datetime.now(UTC).astimezone(local_timezone()).date().isoformat()
    try:
        saved = json.loads(database().get_setting("battery_estimate") or "{}")
    except ValueError:
        saved = {}
    if saved.get("day") == today:
        return saved["size"]
    size = estimate_battery_size()
    if size:  # nothing to go on yet (a new install): try again next time
        database().set_setting("battery_estimate", json.dumps({"day": today, "size": size}))
    return size


def estimate_battery_size() -> dict:
    end = datetime.now(UTC)
    start = end - timedelta(days=90)
    names = [PLAN_COUNTERS["charge"], PLAN_COUNTERS["discharge"]]
    samples = counter_samples(names, start, HALF_HOURLY, end)
    charge, discharge = (Counter(samples[name], HALF_HOURLY_GAP) for name in names)
    levels = database().last_in_buckets(["battery_soc"], start, end, 1800)["battery_soc"]
    capacity, _ = planner.estimate_battery(levels, charge, discharge)
    return {"kwh": capacity, "source": "estimated"} if capacity else {}


@app.post("/api/planner/settings")
def save_planner_settings(body: PlannerIn) -> dict:
    database().set_setting("planner", body.model_dump_json())
    clear_caches()
    return {"saved": True}


@app.get("/api/planner")
@kept
def switch_planner(tariff: Annotated[int | None, Query(ge=1)] = None) -> dict:
    """The last twelve months on another tariff, month by month, with a charging plan.

    `tariff` is the id of a tariff saved under Compare tariffs (the first one if left out).
    """
    zone = local_timezone()
    now = datetime.now(UTC)
    rows = database().comparison_rows()
    stored = json.loads(database().get_setting("planner") or "{}")
    result: dict = {
        "has_data": False,
        "tariffs": [{"id": row["id"], "name": row["name"]} for row in rows],
        "settings": stored,
    }
    chosen = next((row for row in rows if row["id"] == tariff), rows[0] if rows else None)
    first = first_cost_reading()
    load_first = database().first_time(PLAN_COUNTERS["load"])
    end = local_midnight(now, zone)
    if chosen is None or first is None or load_first is None:
        return result
    start = max(end - timedelta(days=365), first, load_first).astimezone(zone)
    if start.time() != clock(0):  # begin on the first whole day
        start = datetime.combine(start.date() + timedelta(days=1), clock(0), zone)
    if start >= end:
        return result

    names = [*COST_COUNTERS, *PLAN_COUNTERS.values()]
    samples = counter_samples(names, start - timedelta(days=1), HALF_HOURLY, end)
    counters = {name: Counter(series, HALF_HOURLY_GAP) for name, series in samples.items()}
    plan = {key: counters[name] for key, name in PLAN_COUNTERS.items()}
    own, other = schedule(), Schedule([comparison_tariff(chosen)])

    # The battery: as entered, or else as worked out from how it has been charging.
    levels = database().last_in_buckets(["battery_soc"], end - timedelta(days=90), end, 1800)
    capacity, speed = planner.estimate_battery(
        levels["battery_soc"], plan["charge"], plan["discharge"]
    )
    charged = plan["charge"].between(start, end) if plan["charge"] else 0.0
    given = plan["discharge"].between(start, end) if plan["discharge"] else 0.0
    measured = given / charged if charged >= 50 else None
    efficiency = measured if measured and 0.6 <= measured <= 1 else planner.DEFAULT_EFFICIENCY
    battery = None
    if (stored.get("battery_kwh") or capacity) and (stored.get("charge_kw") or speed):
        battery = planner.Battery(
            stored.get("battery_kwh") or capacity, stored.get("charge_kw") or speed, efficiency
        )
    result["battery"] = {
        "estimated_kwh": capacity,
        "estimated_kw": speed,
        "used_kwh": battery.capacity_kwh if battery else None,
        "used_kw": battery.charge_kw if battery else None,
        "efficiency_percent": round(efficiency * 100),
    }

    modelled = modelled_own = None
    if battery:
        modelled = planner.simulate(plan, start, end, zone, other, battery)
        modelled_own = planner.simulate(plan, start, end, zone, own, battery)

    def in_month(days: dict | None, key: str) -> float | None:
        if days is None:
            return None
        return round(sum(row["gbp"] for day, row in days.items() if f"{day:%Y-%m}" == key), 2)

    months = []
    cursor = start
    while cursor < end:
        month_end = min(following_month(cursor.replace(day=1)), end)
        paid = cost_since(samples, cursor, month_end, zone, own, gap=HALF_HOURLY_GAP)
        replayed = cost_since(samples, cursor, month_end, zone, other, gap=HALF_HOURLY_GAP)
        moved = None
        if replayed:
            shifted = shift.shifted_import(
                counters[COST_COUNTERS[0]],
                [plan["charge"], plan["ev"]],
                replayed["since"],
                month_end,
                zone,
                other,
            )
            if shifted:
                moved = round(
                    replayed["net_gbp"] - replayed["import_gbp"] + shifted["import_gbp"], 2
                )
        key = month_key(cursor)
        months.append(
            {
                "month": key,
                "days": (month_end - cursor).days,
                "paid_gbp": paid["net_gbp"] if paid else None,
                "replayed_gbp": replayed["net_gbp"] if replayed else None,
                "moved_gbp": moved,
                "planned_gbp": in_month(modelled, key),
                "planned_own_gbp": in_month(modelled_own, key),
            }
        )
        cursor = month_end

    def total(key: str) -> float | None:
        values = [month[key] for month in months]
        return None if any(v is None for v in values) else round(sum(values), 2)

    result.update(
        has_data=True,
        tariff={"id": chosen["id"], "name": chosen["name"], "dynamic": bool(chosen.get("dynamic"))},
        own_name=own.on(end.date() - timedelta(days=1)).name,
        first_day=start.date(),
        last_day=(end - timedelta(days=1)).date(),
        days=(end - start).days,
        months=months,
        totals={key: total(key) for key in months[0] if key.endswith("_gbp")},
        cheap_times=planner.cheap_times(other.periods[0]),
        own_cheap_times=planner.cheap_times(own.on(end.date() - timedelta(days=1))),
        shortfall=planner.shortfall(modelled) if modelled else None,
        own_shortfall=planner.shortfall(modelled_own) if modelled_own else None,
    )
    return result


# --- More panels or a bigger inverter -----------------------------------------------------------


class PanelsIn(BaseModel):
    """The solar system as it is, for working out what more of it would add."""

    kwp: float | None = Field(default=None, gt=0, le=100)
    inverter_kw: float | None = Field(default=None, gt=0, le=100)
    new_inverter_kw: float | None = Field(default=None, gt=0, le=100)
    cost_per_kwp: float | None = Field(default=None, ge=0, le=10_000)


@app.post("/api/panels/settings")
def save_panel_settings(body: PanelsIn) -> dict:
    database().set_setting("panels", body.model_dump_json())
    clear_caches()
    return more_panels()


@app.get("/api/panels")
@until_midnight
def more_panels() -> dict:
    """What extra panels, with today's inverter or a bigger one, would have saved in a year."""
    zone = local_timezone()
    now = datetime.now(UTC)
    stored = json.loads(database().get_setting("panels") or "{}")
    result: dict = {"has_data": False, "settings": stored}
    end = local_midnight(now, zone)
    firsts = [database().first_time(PLAN_COUNTERS[key]) for key in ("load", "solar")]
    if not all(firsts):
        return result
    start = max(end - timedelta(days=365), *firsts).astimezone(zone)
    if start.time() != clock(0):
        start = datetime.combine(start.date() + timedelta(days=1), clock(0), zone)
    if end - start < timedelta(days=14):
        return result
    names = list(PLAN_COUNTERS.values())
    samples = counter_samples(names, start - timedelta(days=1), HALF_HOURLY, end)
    counters = {key: Counter(samples[name], HALF_HOURLY_GAP) for key, name in PLAN_COUNTERS.items()}
    estimate = panels.estimate_kwp(counters["solar"], start, end)
    kwp = stored.get("kwp") or estimate
    result.update(estimated_kwp=estimate, used_kwp=kwp)
    if not kwp:
        return result

    # The same battery the planner uses, so the two agree.
    levels = database().last_in_buckets(["battery_soc"], end - timedelta(days=90), end, 1800)
    capacity, speed = planner.estimate_battery(
        levels["battery_soc"], counters["charge"], counters["discharge"]
    )
    plan_settings = json.loads(database().get_setting("planner") or "{}")
    battery = planner.Battery(
        plan_settings.get("battery_kwh") or capacity or 0.01,
        plan_settings.get("charge_kw") or speed or 0.01,
    )
    found = panels.options(
        {key: counters[key] for key in ("load", "solar", "ev")},
        start,
        end,
        zone,
        schedule(),
        battery,
        kwp,
        stored.get("inverter_kw"),
        stored.get("new_inverter_kw"),
    )
    cost = stored.get("cost_per_kwp")
    for row in found["options"]:
        row["cost_gbp"] = round(cost * row["extra_kwp"]) if cost else None
        row["payback_years"] = (
            round(row["cost_gbp"] / row["saved_gbp_year"], 1)
            if cost and row["saved_gbp_year"] > 0
            else None
        )
    result.update(has_data=True, first_day=start.date(), battery_kwh=battery.capacity_kwh, **found)
    return result


# --- Room comfort and balance ---------------------------------------------------------------------


class RoomIn(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    temperature: str = Field(pattern=comfort.ENTITY.pattern)
    humidity: str = Field(default="", pattern=r"^$|" + comfort.ENTITY.pattern)
    bedroom: bool = False


class ComfortIn(BaseModel):
    """The rooms, the temperature aimed for and the hours that count."""

    rooms: list[RoomIn] = Field(default_factory=list, max_length=comfort.MAX_ROOMS)
    target_c: float = Field(default=comfort.DEFAULT_TARGET, ge=10, le=30)
    band_c: float = Field(default=comfort.DEFAULT_BAND, ge=0.2, le=5)
    hours_from: str = Field(default=comfort.DEFAULT_HOURS[0], pattern=r"^([01]\d|2[0-3]):[03]0$")
    hours_to: str = Field(
        default=comfort.DEFAULT_HOURS[1], pattern=r"^([01]\d|2[0-3]):[03]0$|^24:00$"
    )
    # Bedrooms at night (the hours outside the comfort hours).
    night_target_c: float = Field(default=comfort.DEFAULT_NIGHT_TARGET, ge=10, le=28)
    night_band_c: float = Field(default=comfort.DEFAULT_NIGHT_BAND, ge=0.2, le=5)


def comfort_settings() -> dict:
    try:
        return ComfortIn(**json.loads(database().get_setting("comfort") or "{}")).model_dump()
    except (ValueError, TypeError):
        return ComfortIn().model_dump()


@app.get("/api/comfort/sensors")
def comfort_sensors() -> dict:
    """Temperature and humidity sensors in Home Assistant, to choose rooms from."""
    return {
        "collecting": settings().collecting,
        "polled": collector.polled,
        "sensors": comfort.seen,
    }


@app.post("/api/comfort/settings")
def save_comfort_settings(body: ComfortIn) -> dict:
    keys = [room.temperature for room in body.rooms]
    if len(set(keys)) != len(keys):
        raise HTTPException(status_code=422, detail="Each room needs its own temperature sensor")
    database().set_setting("comfort", body.model_dump_json())
    comfort.load(database())  # the collector reads the new rooms from its next poll
    clear_caches()
    return room_comfort()


@app.get("/api/comfort")
@kept
def room_comfort(
    hours: Annotated[str, Query(pattern="^(comfort|all|night)$")] = "comfort",
) -> dict:
    """Each room against the target, and the balance between rooms, by day, week, month
    and year. `night`: the bedrooms only, at night, against the night target."""
    zone = local_timezone()
    now = datetime.now(UTC)
    stored = comfort_settings()
    every = comfort.parse(stored)
    bedrooms = [r for r in every if r.bedroom]
    chosen = bedrooms if hours == "night" else every
    result: dict = {
        "settings": stored,
        "hours": hours,
        "rooms": [
            {"key": r.key, "name": r.name, "humidity": bool(r.humidity), "bedroom": r.bedroom}
            for r in chosen
        ],
        "has_bedrooms": bool(bedrooms),
        "has_data": False,
    }
    if not chosen:
        return result
    names = comfort.metrics(every)
    firsts = [t for name in names if (t := database().first_time(name))]
    if not firsts:
        return result
    hourly = database().series([*names, weather.METRIC], min(firsts), 3600)
    temperatures = {r.key: hourly.get(comfort.TEMPERATURE + r.temperature, []) for r in chosen}
    humidities = {
        r.key: hourly.get(comfort.HUMIDITY + r.humidity, []) for r in chosen if r.humidity
    }
    day_hours = (stored["hours_from"], stored["hours_to"])
    night_hours = (stored["hours_to"], stored["hours_from"])
    outdoor = hourly.get(weather.METRIC, [])
    today = now.astimezone(zone).date()

    def at_night(rooms: list) -> dict:
        return comfort.analyse(
            rooms,
            temperatures,
            humidities,
            outdoor,
            zone,
            stored["night_target_c"],
            stored["night_band_c"],
            night_hours,
            today,
            night=True,
            now_local=now.astimezone(zone),
        )

    if hours == "night":
        found = at_night(chosen)
    else:
        found = comfort.analyse(
            chosen,
            temperatures,
            humidities,
            outdoor,
            zone,
            stored["target_c"],
            stored["band_c"],
            None if hours == "all" else day_hours,
            today,
        )
        # The bedrooms' last 7 nights, for a tile beside the day's figures.
        if bedrooms:
            nights = at_night(bedrooms)
            result["night_summary"] = nights.get("summary")
            result["last_night"] = nights["days"][-1] if nights.get("days") else None
    result["night_hours"] = night_hours
    latest = database().latest(names, now - timedelta(hours=2))
    result.update(found)
    result["now"] = {
        r.key: {
            "temperature": latest.get(comfort.TEMPERATURE + r.temperature, (None, None))[1],
            "humidity": latest.get(comfort.HUMIDITY + r.humidity, (None, None))[1]
            if r.humidity
            else None,
        }
        for r in chosen
    }
    return result


# --- Before and after an upgrade ------------------------------------------------------------------


class UpgradeIn(BaseModel):
    """The day the system changed, and its size either side (for the expected change)."""

    day: date | None = None
    label: str = Field(default="", max_length=80)
    kwp_before: float | None = Field(default=None, gt=0, le=100)
    kwp_after: float | None = Field(default=None, gt=0, le=100)


UPGRADE_LENGTHS = {"30": 30, "60": 60, "90": 90}


def home_latitude() -> tuple[float, bool]:
    """The home's latitude, from Home Assistant's home zone, and whether it was known."""
    try:
        return float(database().get_setting("home_latitude") or ""), True
    except ValueError:
        return upgrade.DEFAULT_LATITUDE, False


@app.post("/api/upgrade/settings")
def save_upgrade_settings(body: UpgradeIn) -> dict:
    database().set_setting("upgrade", body.model_dump_json())
    clear_caches()
    return upgrade_comparison()


@app.get("/api/upgrade")
@until_midnight
def upgrade_comparison(
    days: Annotated[str, Query(pattern="^(30|60|90)$")] = "60",
) -> dict:
    """The weeks before an upgrade against the weeks after it, allowing for the season."""
    zone = local_timezone()
    now = datetime.now(UTC)
    stored = json.loads(database().get_setting("upgrade") or "{}")
    result: dict = {"settings": stored, "has_data": False}
    if not stored.get("day"):
        return result
    upgrade_day = date.fromisoformat(stored["day"])
    length = UPGRADE_LENGTHS[days]
    first = first_cost_reading()
    end = local_midnight(now, zone)  # whole days, to the end of yesterday
    if first is None:
        return result
    begin = max(
        datetime.combine(upgrade_day - timedelta(days=length), clock(0), zone),
        first.astimezone(zone),
    )
    if begin.time() != clock(0):  # readings began partway through a day: start on the next
        begin = datetime.combine(begin.date() + timedelta(days=1), clock(0), zone)
    finish = min(end, datetime.combine(upgrade_day + timedelta(days=length + 1), clock(0), zone))
    if begin >= finish:
        return result
    rates = schedule()
    names = list(dict.fromkeys([*performance.COUNTERS, *COST_COUNTERS]))
    samples = counter_samples(names, begin - timedelta(days=1), HALF_HOURLY, finish)
    counters = {name: Counter(series, HALF_HOURLY_GAP) for name, series in samples.items()}
    rows = performance.daily(counters, begin, finish, zone, rates)
    for day, gbp in roi.daily_costs(
        counters[COST_COUNTERS[0]], counters[COST_COUNTERS[1]] or None, begin, finish, zone, rates
    ).items():
        if day in rows:
            rows[day]["net_gbp"] = gbp
    hourly = database().series([weather.METRIC], begin, 3600).get(weather.METRIC, [])
    for day, value in heating.daily_means(hourly, zone).items():
        if day in rows:
            rows[day]["temperature"] = value
    latitude, known = home_latitude()
    found = upgrade.compare(
        rows,
        upgrade_day,
        end.date(),
        length,
        latitude,
        stored.get("kwp_before"),
        stored.get("kwp_after"),
    )
    result.update(has_data=True, latitude_known=known, **found)
    return result


# --- Supply headroom ------------------------------------------------------------------------------


class SupplyIn(BaseModel):
    """The supply's main fuse, and the export limit agreed with the network operator."""

    fuse_amps: float | None = Field(default=None, ge=20, le=200)
    export_limit_kw: float | None = Field(default=None, gt=0, le=100)


@app.post("/api/headroom/settings")
def save_supply_settings(body: SupplyIn) -> dict:
    database().set_setting("supply", body.model_dump_json())
    clear_caches()
    return supply_headroom()


@app.get("/api/headroom")
@kept
def supply_headroom(
    days: Annotated[int | None, Query(ge=1, le=3650)] = None,
) -> dict:
    """How close the house came to what the supply can carry, and what was running then.
    Over the readings kept in full detail (`days`, at most `detail_days`)."""
    now = datetime.now(UTC)
    stored = json.loads(database().get_setting("supply") or "{}")
    span = min(days or settings().detail_days, settings().detail_days)
    since = now - timedelta(days=span)
    series = database().series(headroom.POWERS, since, 60)
    supply = headroom.supply_kw(stored.get("fuse_amps"))
    result = headroom.analyse(
        series, local_timezone(), supply, stored.get("export_limit_kw"), settings().ev_on_smart_load
    )
    # The busiest half hour from the import counter, which is kept for every day stored.
    imports = counter_samples([COST_COUNTERS[0]], now - timedelta(days=365), HALF_HOURLY, now)
    result.update(
        settings=stored,
        detail_days=settings().detail_days,
        busiest_half_hour=headroom.busiest_half_hour(imports[COST_COUNTERS[0]]),
    )
    return result


# --- The overnight charge -------------------------------------------------------------------------


class OvernightIn(BaseModel):
    """The level the battery is kept above. Empty: worked out from the readings."""

    reserve_percent: float | None = Field(default=None, ge=0, le=90)


OVERNIGHT_PERIODS = {"30d": 30, "90d": 90, "12m": 365}


@app.post("/api/overnight/settings")
def save_overnight_settings(body: OvernightIn) -> dict:
    database().set_setting("overnight", body.model_dump_json())
    clear_caches()
    return overnight_charge()


@app.get("/api/overnight")
@kept
def overnight_charge(
    period: Annotated[str, Query(pattern="^(30d|90d|12m)$")] = "30d",
) -> dict:
    """Whether the battery was charged about right in the cheap window, day by day."""
    zone = local_timezone()
    now = datetime.now(UTC)
    stored = json.loads(database().get_setting("overnight") or "{}")
    result: dict = {"period": period, "settings": stored, "has_data": False}
    capacity = battery_size().get("kwh")
    if not capacity:
        result["why"] = "battery"
        return result
    span = OVERNIGHT_PERIODS[period]
    today = now.astimezone(zone).date()
    first = today - timedelta(days=span)
    since = datetime.combine(first, clock(0), zone)
    samples = database().last_in_buckets(["battery_soc"], since, now, 300)["battery_soc"]
    recent = database().last_in_buckets(["battery_soc"], now - timedelta(days=90), now, 1800)[
        "battery_soc"
    ]
    estimated = overnight.estimate_reserve([value for _, value in recent])
    reserve = stored.get("reserve_percent")
    if reserve is None:
        reserve = estimated if estimated is not None else 0.0
    names = [PLAN_COUNTERS["charge"], PLAN_COUNTERS["discharge"], COST_COUNTERS[0]]
    counters = counter_samples(names, since - timedelta(days=1), HALF_HOURLY, now)
    charge, discharge, imports = (Counter(counters[name], HALF_HOURLY_GAP) for name in names)
    rows = overnight.nights(
        overnight.Levels(samples),
        charge or None,
        discharge or None,
        imports,
        schedule(),
        zone,
        first,
        today,
        capacity,
        reserve,
        now,
    )
    result.update(
        capacity_kwh=capacity,
        capacity_source=battery_size().get("source"),
        reserve_percent=reserve,
        estimated_reserve_percent=estimated,
    )
    if not rows:
        result["why"] = "windows" if schedule().on(today).dynamic else "readings"
        return result
    result.update(
        has_data=True,
        summary=overnight.summarise(rows, capacity),
        months=overnight.by_month(rows, capacity) if span > 31 else [],
        days=rows[::-1],
    )
    return result


# --- The heat pump against the weather ------------------------------------------------------------


class HeatingIn(BaseModel):
    """The house's heat loss survey, for estimating the heat pump's SCOP."""

    heat_loss_kw: float | None = Field(default=None, gt=0, le=50)
    outdoor_c: float = Field(default=-3.0, ge=-25, le=10)
    indoor_c: float = Field(default=21.0, ge=12, le=26)
    # Degree days are counted below this; lower than indoors, for free heat in the house.
    base_c: float = Field(default=15.5, ge=10, le=20)
    # Optional, from the survey: a typical year's degree days and the expected SCOP.
    degree_days: float | None = Field(default=None, ge=100, le=6000)
    design_scop: float | None = Field(default=None, ge=1, le=8)
    # The flow temperature the design SCOP is for: with it, the SCOP sets the heating model.
    design_flow_c: float | None = Field(default=None, ge=25, le=75)
    # Or the heating model's share of the ideal efficiency, entered directly (a heat meter's).
    heating_share_pct: float | None = Field(default=None, ge=20, le=80)
    # The hot water cylinder's size, for the heat put into it at each reheat.
    cylinder_litres: float | None = Field(default=None, ge=30, le=1000)
    # Where its temperature sensor sits, as a share of its height from the bottom: the reheats'
    # heat allows for the hot water above it. And the heat pump's most output, which caps it.
    sensor_height_pct: float | None = Field(default=None, ge=5, le=95)
    max_output_kw: float | None = Field(default=None, ge=1, le=30)
    # The mains water temperature, if known; otherwise a typical one for the time of year.
    cold_water_c: float | None = Field(default=None, ge=2, le=25)


def heating_design() -> dict | None:
    stored = database().get_setting("heating_design")
    return json.loads(stored) if stored else None


@app.post("/api/heating/settings")
def save_heating_design(body: HeatingIn) -> dict:
    if body.indoor_c <= body.outdoor_c:
        raise HTTPException(status_code=422, detail="Indoor must be warmer than outdoor")
    database().set_setting("heating_design", body.model_dump_json())
    clear_caches()
    return heat_pump_and_weather()


@app.delete("/api/heating/settings")
def clear_heating_design() -> dict:
    database().delete_setting("heating_design")
    clear_caches()
    return heat_pump_and_weather()


@app.get("/api/heating")
@until_midnight
def heat_pump_and_weather() -> dict:
    """The heat pump's daily use set against the outdoor temperature."""
    design = heating_design()
    zone = local_timezone()
    now = datetime.now(UTC)
    result: dict = {
        "has_data": False,
        "entity": weather.entity_in_use or settings().outdoor_temperature_entity or None,
        "smart_load_label": settings().smart_load_label,
        "design": design,
    }
    first_heat = database().first_time(devices.HEAT_PUMP) or database().first_time(devices.CIRCUIT)
    first_temperature = database().first_time(weather.METRIC)
    result.update(has_heat_pump=bool(first_heat), has_temperature=bool(first_temperature))
    if not first_heat or not first_temperature:
        return result
    end = local_midnight(now, zone)  # whole days
    start = max(end - timedelta(days=3 * 365), first_heat, first_temperature).astimezone(zone)
    if start >= end:
        return result
    # Only the energy each device used matters here, so the quicker costing will do.
    samples = counter_samples(
        [*devices.COUNTERS, hotwater.TANK], start - timedelta(days=1), HALF_HOURLY, end
    )
    counters = {name: Counter(series, HALF_HOURLY_GAP) for name, series in samples.items()}
    if not counters[devices.LOAD] or not counters[devices.IMPORT]:
        return result
    # Only the energy matters here, not the costs: the quick day-by-day kWh will do.
    days = devices.daily_kwh(counters, start, end, zone, settings().ev_on_smart_load)
    used = {day: row["heat_pump_kwh"] for day, row in days.items() if "heat_pump_kwh" in row}
    hourly = database().series([weather.METRIC], start, 3600)[weather.METRIC]
    temperature = heating.daily_means(hourly, zone)
    result.update(heating.analyse(used, temperature))
    splitting = (devices.CIRCUIT, devices.EV, devices.HEAT_PUMP, settings().ev_on_smart_load)
    from_tank = hotwater.by_tank(samples, start, end, zone, *splitting, HALF_HOURLY_GAP)
    measured_modes: dict = {}
    runs: list = []
    litres = (design or {}).get("cylinder_litres")
    first = database().first_time(heatpump.HOT_WATER_MODE)
    if first and first < end:
        # The modes are recent, and read often: worth finer electricity readings.
        # From the first whole day of them.
        midnight = local_midnight(first, zone)
        modes_from = max(start, midnight if midnight == first else midnight + timedelta(days=1))
        measured_modes, runs = split_by_modes_kept(modes_from, end, litres, design, now)
    yesterday = (end - timedelta(days=1)).astimezone(zone).date()
    if measured_modes:
        meter = heat_meter_readings(start, end)
        metered = heatpump.metered_heat(*meter, start, end, zone) if meter else {}
        result["efficiency"] = heatpump.estimate(
            used,
            temperature,
            measured_modes,
            runs,
            from_tank,
            result.get("warm_day_kwh"),
            yesterday,
            litres,
            design=design,
            metered=metered,
        )
        result["heat_generated"] = heatgen.summary(
            result["efficiency"]["daily"],
            temperature,
            end.astimezone(zone).date(),
            (design or {}).get("base_c") or heating.BASE_C,
            result["efficiency"]["years"],
        )
    if design and design.get("heat_loss_kw"):
        hot_water = {
            **from_tank,
            **{day: row["hot_water_kwh"] for day, row in measured_modes.items()},
        }
        result["scop"] = heating.scop(result, design, yesterday, hot_water)
    return result


# --- The drift watch, and rooms that lose heat ---------------------------------------------------


def heat_days(first: date) -> dict[date, dict]:
    """Each whole day's figures for the heat pump and the rooms, from `first`."""
    zone = local_timezone()
    begin = datetime.combine(first, clock(0), zone)
    circuit, ev, load = "smart_load_power", "ev_charger_power", "load_power"
    names = [circuit, ev, load, WATER_PRESSURE]
    power = database().series(names[:3], begin, heatdays.BUCKET)
    shared = settings().ev_on_smart_load
    more = {
        "always_on_kw": heatdays.always_on(power[load], power[circuit], power[ev], shared, zone),
    }
    pressure = database().series([WATER_PRESSURE], begin, 3600)[WATER_PRESSURE]
    more["pressure_bar"] = heatdays.daily_highest(pressure, zone)
    rooms = room_comfort("all")
    return heatdays.gather(
        heat_pump_and_weather(),
        rooms if rooms["has_data"] else {},
        more,
    )


def notes_between(first: date, last: date) -> list[dict]:
    """Notes pinned to those days: what was changed on purpose."""
    return [
        note
        for note in database().note_rows()
        if first <= date.fromisoformat(str(note["day"])) <= last
    ]


def battery_drift(today_local: date) -> tuple[float, float, float] | None:
    """The battery's efficiency (%) over the drift watch's usual days and its recent ones,
    allowing for how full it was at each end, and the kWh charged in the recent ones."""
    zone = local_timezone()
    capacity = battery_size().get("kwh")
    if not capacity:
        return None
    end = datetime.combine(today_local, clock(0), zone)
    split = datetime.combine(today_local - timedelta(days=drift.RECENT_DAYS), clock(0), zone)
    start = datetime.combine(split.date() - timedelta(days=drift.USUAL_DAYS), clock(0), zone)
    samples = counter_samples(
        [devices.CHARGE, devices.DISCHARGE], start - timedelta(hours=2), HALF_HOURLY, end
    )
    charge, discharge = (
        Counter(samples[name], HALF_HOURLY_GAP) for name in (devices.CHARGE, devices.DISCHARGE)
    )
    first = charge.first_time
    if not first or first > start + timedelta(days=1):
        return None  # the usual days are not all there
    levels = heatpump.Steps(
        database().last_in_buckets(["battery_soc"], start - timedelta(hours=2), end, 1800)[
            "battery_soc"
        ]
    )

    def efficiency(a: datetime, b: datetime) -> tuple[float, float] | None:
        held = [levels.mean(t - timedelta(hours=1), t) for t in (a, b)]
        put, taken = charge.between(a, b), discharge.between(a, b)
        if None in held or not put:
            return None
        stored = (held[1] - held[0]) / 100 * capacity
        return (taken / (put - stored) * 100, put) if put - stored > 0 else None

    usual, recent = efficiency(start, split), efficiency(split, end)
    if not usual or not recent or not all(50 < e[0] <= 101 for e in (usual, recent)):
        return None
    return usual[0], recent[0], recent[1]


@until_midnight
def drift_found() -> dict:
    today_local = datetime.now(UTC).astimezone(local_timezone()).date()
    first = today_local - timedelta(days=drift.RECENT_DAYS + drift.USUAL_DAYS)
    chosen = [(room.key, room.name) for room in comfort.parse(comfort_settings())]
    return drift.check(heat_days(first), today_local, chosen, battery_drift(today_local))


@app.get("/api/drift")
def drift_watch() -> dict:
    """Slow changes: the last 7 whole days against the 28 before them, in the same weather."""
    found = drift_found()
    today_local = datetime.now(UTC).astimezone(local_timezone()).date()
    return {**found, "notes": notes_between(found["usual_from"], today_local)}


@app.get("/api/leaks")
@until_midnight
def room_leaks() -> dict:
    """Which rooms lose heat fastest, from how they cool at night with the radiators off."""
    zone = local_timezone()
    chosen = [(room.key, room.name) for room in comfort.parse(comfort_settings())]
    result: dict = {"has_data": False, "rooms": [], "why": "rooms"}
    if not chosen:
        return result
    end = local_midnight(datetime.now(UTC), zone)
    start = end - leaks.LOOK_BACK
    circuit, ev = "smart_load_power", "ev_charger_power"
    power = database().series([circuit, ev, heatpump.HOT_WATER_MODE], start, leaks.BUCKET)
    if not power[circuit]:
        return {**result, "why": "power"}
    names = {key: comfort.TEMPERATURE + key for key, _ in chosen}
    series = database().series(list(names.values()), start, leaks.BUCKET)
    outdoor = database().series([weather.METRIC], start, 3600)[weather.METRIC]
    known = heatdays.circuit_known(power[circuit], power[ev], settings().ev_on_smart_load)
    stops = leaks.pauses(known, power[heatpump.HOT_WATER_MODE], heatdays.RUNNING_KW, zone)
    return leaks.rank(
        chosen, {key: series[name] for key, name in names.items()}, outdoor, stops, zone
    )


# --- Running cost by device ----------------------------------------------------------------------


def figures_version() -> str:
    """What kept day figures were worked out with: the app's version, the tariff rates and
    the settings that change them. Kept days worked out with anything else are not used."""
    tariff_store.load_periods(database())  # stores the starting rates on first use
    tariffs = database().dump()["tariff_periods"]
    basis = json.dumps(
        [app.version, settings().ev_on_smart_load, settings().heat_pump_energy_entity, tariffs],
        sort_keys=True,
        default=str,
    )
    return hashlib.sha256(basis.encode()).hexdigest()[:16]


def kept_days(kind: str, version: str, first: date, now: datetime) -> tuple[dict, date]:
    """The finished days kept for `kind` from `first`, and the first day after them that
    still needs working out. A day is only kept once it has been over for an hour, so
    readings arriving a little late are in it."""
    found = database().day_figures(kind, version)
    held, day = {}, first
    while day in found:
        held[day] = found[day]
        day += timedelta(days=1)
    return held, day


def keep_days(kind: str, version: str, days: dict, now: datetime) -> None:
    """Keep the days that have been over for at least an hour."""
    zone = local_timezone()
    over = {
        day: row
        for day, row in days.items()
        if datetime(day.year, day.month, day.day, tzinfo=zone) + timedelta(days=1, hours=1) <= now
    }
    if over:
        database().save_day_figures(kind, version, over)


@kept
def device_days() -> dict:
    """Each day's figures for the heat pump (or other smart load), the EV charger and the
    rest of the house, from the first whole day every device counter was read. Worked out
    once and shared: by Running costs by device, and by Averages. Days that are over are
    kept in the database, so only the days since need working out."""
    zone = local_timezone()
    now = datetime.now(UTC)
    first = {name: database().first_time(name) for name in devices.ALL_COUNTERS}
    if not first[devices.LOAD] or not first[devices.IMPORT]:
        return {}
    start = max(first[devices.LOAD], first[devices.IMPORT]).astimezone(zone)
    # From the first whole day every device counter was being read.
    meter = devices.HEAT_PUMP if first[devices.HEAT_PUMP] else devices.CIRCUIT
    begun = max(
        t for name in (devices.LOAD, devices.IMPORT, meter, devices.EV) if (t := first[name])
    )
    if begun > start:
        midnight = local_midnight(begun, zone)
        start = (midnight if midnight == begun else midnight + timedelta(days=1)).astimezone(zone)
    version = figures_version()
    held, needed = kept_days("devices", version, start.date(), now)
    work_from = max(start, datetime(needed.year, needed.month, needed.day, tzinfo=zone))
    samples = counter_samples(devices.ALL_COUNTERS, work_from - timedelta(days=1), HALF_HOURLY, now)
    counters = {name: Counter(series, HALF_HOURLY_GAP) for name, series in samples.items()}
    fresh = devices.daily(counters, work_from, now, zone, schedule(), settings().ev_on_smart_load)
    keep_days("devices", version, fresh, now)
    return {
        "days": {**held, **fresh},
        "heat_pump": bool(first[devices.CIRCUIT] or first[devices.HEAT_PUMP]),
        "ev_charger": bool(first[devices.EV]),
    }


def whole_house_before(split: date) -> dict | None:
    """What the whole house used, heat pump and car included, on the days before every device
    counter was being read (`split`, the first day of `device_days`): in all and by year.
    None if there are no such days. They are over and done with, so each is worked out once
    and kept."""
    first = [database().first_time(name) for name in (devices.LOAD, devices.IMPORT)]
    if not all(first):
        return None
    zone = local_timezone()
    now = datetime.now(UTC)
    begun = max(first).astimezone(zone)
    if begun.date() >= split:
        return None
    version = figures_version()
    days, needed = kept_days("whole_house", version, begun.date(), now)
    if needed < split:
        work_from = max(begun, datetime(needed.year, needed.month, needed.day, tzinfo=zone))
        end = datetime(split.year, split.month, split.day, tzinfo=zone)
        names = [devices.LOAD, devices.IMPORT, *devices.SOLAR_COUNTERS, *devices.BATTERY_COUNTERS]
        samples = counter_samples(
            names, work_from - timedelta(days=1), HALF_HOURLY, end + timedelta(days=1)
        )
        counters = {name: Counter(series, HALF_HOURLY_GAP) for name, series in samples.items()}
        # With no device counters, everything used is "the rest of the house".
        fresh = devices.daily(counters, work_from, end, zone, schedule())
        keep_days("whole_house", version, fresh, now)
        days.update(fresh)
    days = {day: row for day, row in days.items() if day < split}
    return {
        "from": min(days),
        "to": max(days),
        "years": [
            {"year": y["year"], "days": y["days"], "kwh": y["rest_kwh"], "gbp": y["rest_gbp"]}
            for y in devices.by_month_and_year(days)["years"]
        ],
    }


@app.get("/api/devices")
@kept
def device_costs() -> dict:
    """What the heat pump (or other smart load), the EV charger and the rest of the house
    cost to run: today, and for every month and year with readings."""
    result: dict = {"has_data": False, "smart_load_label": settings().smart_load_label}
    found = device_days()
    days = found.get("days")
    if days:
        today_local = datetime.now(UTC).astimezone(local_timezone()).date()
        result = {
            **result,
            "has_data": True,
            "from": min(days),
            "heat_pump": found["heat_pump"],
            "ev_charger": found["ev_charger"],
            # Electricity stored in the battery and sold back to the grid.
            "battery_export": any(
                row.get("battery_export_kwh", 0.0) >= 0.05 for row in days.values()
            ),
            "today": devices.total([days[today_local]]) if today_local in days else None,
            "before": whole_house_before(min(days)),
            **devices.by_month_and_year(days),
        }
    return result


# --- Plugs and appliances ------------------------------------------------------------------------


class PlugIn(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    entity: str = Field(pattern=plugs.SENSOR.pattern)
    lifetime: str = Field(default="", pattern=r"^$|" + plugs.SENSOR.pattern)
    since: str = Field(default="", pattern=r"^$|" + plugs.SINCE.pattern)
    max_kw: float = Field(default=plugs.DEFAULT_MAX_KW, ge=0.1, le=25)


class PlugsIn(BaseModel):
    """The plugs and appliances, as saved on the page. `loaded` is which of them its form had
    to begin with: one that is no longer there was removed, and one that came from the Panda
    Dashboard since is not touched. Without it, the list is taken as the whole of it."""

    devices: list[PlugIn] = Field(default_factory=list, max_length=plugs.MAX_DEVICES)
    loaded: list[str] | None = None
    source: str = Field(default="", pattern="^(panda)?$")  # Panda 0.3.186 offers its list so


class PlugList(BaseModel):
    """What is stored: the list, the last one the Panda Dashboard offered, and what was taken
    off the list here, so that it is not put back."""

    devices: list[PlugIn] = Field(default_factory=list)
    offered: list[PlugIn] = Field(default_factory=list)
    removed: list[str] = Field(default_factory=list)


def plug_list() -> PlugList:
    try:
        return PlugList(**json.loads(database().get_setting(plugs.SETTING) or "{}"))
    except (ValueError, TypeError):
        return PlugList()


def checked_plugs(devices: list[PlugIn]) -> None:
    entities = [device.entity for device in devices]
    if len(set(entities)) != len(entities):
        raise HTTPException(status_code=422, detail="Each device needs its own energy sensor")
    for device in devices:
        if device.since and plugs.first_day(device.since) is None:
            raise HTTPException(status_code=422, detail=f"{device.since} is not a date")


def store_plugs(found: PlugList) -> dict:
    found.devices = found.devices[: plugs.MAX_DEVICES]
    database().set_setting(plugs.SETTING, found.model_dump_json())
    plugs.load(database())  # the collector reads the new ones from its next poll
    return plug_costs.fresh()


@app.get("/api/plugs/sensors")
def plug_sensors() -> dict:
    """Energy counters in Home Assistant, to choose plugs and appliances from."""
    return {"collecting": settings().collecting, "sensors": plugs.seen}


@app.post("/api/plugs/settings")
def save_plug_settings(body: PlugsIn) -> dict:
    """Save the list as it was left on the page."""
    if body.source == "panda":
        return offer_plugs(body)
    checked_plugs(body.devices)
    stored = plug_list()
    saved = {device.entity for device in body.devices}
    loaded = saved | {d.entity for d in stored.devices} if body.loaded is None else body.loaded
    others = [d for d in stored.devices if d.entity not in saved]
    stored.removed = sorted(
        ({d.entity for d in others if d.entity in loaded} | set(stored.removed)) - saved
    )
    stored.devices = [*body.devices, *(d for d in others if d.entity not in loaded)]
    return store_plugs(stored)


@app.post("/api/plugs/offer")
def offer_plugs(body: PlugsIn) -> dict:
    """The Panda Dashboard's list. What it has and this one lacks is added, unless it was
    removed here. A change made there is followed, unless the device was changed here too.
    Nothing is taken off: a device gone from the dashboard keeps its history here."""
    checked_plugs(body.devices)
    stored = plug_list()
    before = {device.entity: device for device in stored.offered}
    offered = {device.entity: device for device in body.devices}
    stored.devices = [
        offered[d.entity] if d.entity in offered and d == before.get(d.entity) else d
        for d in stored.devices
    ]
    known = {d.entity for d in stored.devices} | set(stored.removed)
    stored.devices += [device for entity, device in offered.items() if entity not in known]
    stored.offered = body.devices
    return store_plugs(stored)


def worked_plug_days(chosen: list[plugs.Device], now: datetime) -> dict:
    """Each device's days so far, oldest first, and the moment its hours have been read up to.
    Days that are over are kept, as for Running costs by device."""
    zone = local_timezone()
    today_local = now.astimezone(zone).date()
    read = plugs.state(database())
    version = figures_version()
    held, work_from = {}, {}
    for device in chosen:
        first = database().first_plug_hour(device.entity)
        if first is None:
            continue
        begun = datetime.fromtimestamp(first, UTC).astimezone(zone).date()
        kind = f"plug:{device.entity}:{device.max_kw:g}"
        held[device], work_from[device] = kept_days(kind, version, begun, now)
    if not held:
        return {}
    since = datetime.combine(min(work_from.values()), clock(0), zone)
    samples = counter_samples(plugs.HOUSE, since - timedelta(days=1), HALF_HOURLY, now)
    counters = {name: Counter(series, HALF_HOURLY_GAP) for name, series in samples.items()}
    price = plugs.hour_price(counters, schedule(), zone)
    found = {}
    for device, first in work_from.items():
        midnight = datetime.combine(first, clock(0), zone)
        hours = database().plug_hours(device.entity, int(midnight.timestamp()))
        fresh = plugs.daily(hours, first, today_local, price, device.max_kw, zone)
        # Only days whose every hour has been read from Home Assistant.
        read_to = datetime.fromtimestamp(read.get(device.entity, {}).get("to", 0), UTC)
        kind = f"plug:{device.entity}:{device.max_kw:g}"
        keep_days(kind, version, fresh, min(now, read_to))
        found[device] = ({**held[device], **fresh}, min(now, read_to))
    return found


@app.get("/api/plugs/days")
@kept
def plug_days() -> dict:
    """Each finished day's kWh and cost for every plug and appliance. The Panda Dashboard shows
    these, so the two apps agree: it has no readings of the house from before Home Assistant
    began recording the inverter, and this app may."""
    zone = local_timezone()
    now = datetime.now(UTC)
    chosen = plugs.parse(plug_list().model_dump())
    devices_ = {}
    for device, (days, read_to) in worked_plug_days(chosen, now).items():
        devices_[device.entity] = {
            day.isoformat(): [round(row["kwh"], 3), round(row["gbp"], 4)]
            for day, row in days.items()
            if datetime.combine(day + timedelta(days=1), clock(1), zone) <= read_to
        }
    return {"devices": devices_}


@app.get("/api/plugs")
@kept
def plug_costs() -> dict:
    """What each plug and appliance used and cost today, this week (from Monday), this month,
    this year, last year and in its lifetime, and by month."""
    zone = local_timezone()
    now = datetime.now(UTC)
    today_local = now.astimezone(zone).date()
    stored = plug_list().model_dump()
    chosen = plugs.parse(stored)
    result: dict = {
        "configured": database().get_setting(plugs.SETTING) is not None,
        "settings": stored,
        "devices": [],
        "months": [],
    }
    if not chosen:
        return result
    rates = schedule()
    read = plugs.state(database())
    worked = worked_plug_days(chosen, now)
    starts = {
        "today": today_local,
        "week": today_local - timedelta(days=today_local.weekday()),
        "month": today_local.replace(day=1),
        "year": today_local.replace(month=1, day=1),
    }
    months: dict[str, dict] = {}
    for device in chosen:
        days: dict[date, dict] = worked[device][0] if device in worked else {}
        begun = min(days, default=None)
        row: dict = {"entity": device.entity, "name": device.name, "since": begun}
        row.update({name: plugs.added(days, day) for name, day in starts.items()})
        new_year = starts["year"]
        row["last_year"] = plugs.added(days, new_year.replace(year=new_year.year - 1), new_year)
        reading = read.get(device.lifetime, {}).get("reading") if device.lifetime else None
        row["lifetime"] = plugs.lifetime(device, plugs.added(days), begun, reading, rates)
        result["devices"].append(row)
        for day, figures in days.items():
            entry = months.setdefault(f"{day:%Y-%m}", {}).setdefault(
                device.entity, {"kwh": 0.0, "gbp": 0.0}
            )
            entry["kwh"] += figures["kwh"]
            entry["gbp"] += figures["gbp"]
    result["months"] = [{"month": m, "devices": months[m]} for m in sorted(months)]
    return result


# --- Averages per day ---------------------------------------------------------------------------


@app.get("/api/averages")
@until_midnight
def daily_averages() -> dict:
    """Averages per day by month and by year, with the devices, costs and the weather."""
    zone = local_timezone()
    now = datetime.now(UTC)
    firsts = [database().first_time(name) for name in (averages.LOAD, averages.IMPORT)]
    if not all(firsts):
        return {"has_data": False}
    end = local_midnight(now, zone)  # whole days, up to the end of yesterday
    start = local_midnight(max(firsts), zone) + timedelta(days=1)
    if start >= end:
        return {"has_data": False}
    # Days that are over are kept: only the days since the last kept one are worked out.
    version = figures_version()
    held, needed = kept_days("averages", version, start.date(), now)
    found = device_days()
    days = dict(held)
    work_from = max(start, datetime(needed.year, needed.month, needed.day, tzinfo=zone))
    if work_from < end:
        days.update(averages_for(work_from, end, found.get("days", {})))
        keep_days("averages", version, {d: r for d, r in days.items() if d not in held}, now)
    return {
        **averages.build(days, end.date()),
        "smart_load_label": settings().smart_load_label,
        "heat_pump": bool(found.get("heat_pump")),
        "ev_charger": bool(found.get("ev_charger")),
    }


def averages_for(start: datetime, end: datetime, device_rows: dict) -> dict:
    """Each whole day's figures for Averages, from `start` to `end` (local midnights)."""
    zone = local_timezone()
    samples = counter_samples(averages.COUNTERS, start - timedelta(days=1), HALF_HOURLY, end)
    counters = {name: Counter(series, HALF_HOURLY_GAP) for name, series in samples.items()}
    last_day = (end - timedelta(days=1)).date()
    days = averages.daily_energy(counters, start.date(), last_day, zone)
    # Net cost of each day: import at its price, less export credit, plus standing charge.
    for day, gbp in roi.daily_costs(
        counters[averages.IMPORT], counters[averages.EXPORT] or None, start, end, zone, schedule()
    ).items():
        if day in days:
            days[day]["net_gbp"] = gbp
    # The devices, from when every device counter was being read.
    for day, row in device_rows.items():
        if day in days:
            days[day].update(
                house_kwh=row.get("rest_kwh"),
                ev_kwh=row.get("ev_charger_kwh"),
                heat_pump_kwh=row.get("heat_pump_kwh"),
            )
    # The outdoor temperature, where it has been recorded.
    hourly = database().series([weather.METRIC], start, 3600).get(weather.METRIC, [])
    for day, value in heating.daily_means(hourly, zone).items():
        if day in days:
            days[day]["temperature"] = value
    return days


# --- Performance and battery sizing --------------------------------------------------------------


@app.get("/api/performance")
@until_midnight
def system_performance(
    period: Annotated[str, Query(pattern="^(30d|90d|12m|all)$")] = "12m",
) -> dict:
    """Self-sufficiency, battery efficiency and what a bigger battery would have saved."""
    zone = local_timezone()
    now = datetime.now(UTC)
    first = first_cost_reading()
    result: dict = {"period": period, "has_data": False}
    end = local_midnight(now, zone)  # whole days only, up to the end of yesterday
    if first is not None:
        span = COMPARE_PERIODS[period]
        start = max(end - timedelta(days=span) if span else first, first).astimezone(zone)
        if start.time() != clock(0):  # begin on the first whole day
            start = datetime.combine(start.date() + timedelta(days=1), clock(0), zone)
        if start < end:
            samples = counter_samples(
                performance.COUNTERS, start - timedelta(days=1), HALF_HOURLY, end
            )
            counters = {name: Counter(series, HALF_HOURLY_GAP) for name, series in samples.items()}
            days = performance.daily(counters, start, end, zone, schedule())
            overall = performance.figures(list(days.values()))
            measured = overall["battery_efficiency_percent"]
            result = {
                "period": period,
                "has_data": True,
                "from": start.date(),
                "days": len(days),
                "overall": overall,
                "monthly": performance.monthly(days),
                # Use the battery's own measured efficiency when it is believable.
                "sizing": performance.sizing(
                    days, measured / 100 if measured and 60 <= measured <= 100 else None
                ),
            }
    return result


# --- Monthly summary ---------------------------------------------------------------------------


def month_figures(
    start: datetime, now: datetime, finish: datetime | None = None, by_month: bool = False
) -> dict | None:
    """Everything a summary says about one calendar month (or any period from `start` to
    `finish`), or None if it has no readings. `by_month` adds a line for each month in it."""
    zone = local_timezone()
    finish = finish or following_month(start)
    end = min(finish, local_midnight(now, zone))  # whole days only
    first = first_cost_reading()
    if first is None or start >= end or first >= end:
        return None
    begin = max(start, first.astimezone(zone))
    if begin.time() != clock(0):  # readings began partway through a day: start on the next
        begin = datetime.combine(begin.date() + timedelta(days=1), clock(0), zone)
    if begin >= end:
        return None
    rates = schedule()
    names = list(dict.fromkeys([*performance.COUNTERS, *COST_COUNTERS]))
    samples = counter_samples(names, begin - timedelta(days=1), HALF_HOURLY, end)
    counters = {name: Counter(series, HALF_HOURLY_GAP) for name, series in samples.items()}
    days = performance.daily(counters, begin, end, zone, rates)
    cost = cost_since(samples, begin, end, zone, rates, gap=HALF_HOURLY_GAP)
    if cost is None:
        return None
    net_by_day = roi.daily_costs(
        counters[COST_COUNTERS[0]], counters[COST_COUNTERS[1]], begin, end, zone, rates
    )
    last_day = (end - timedelta(days=1)).date()
    extra = sum(
        entry["amount_gbp"] or 0.0
        for entry in database().income_rows()
        if begin.date().isoformat() <= entry["day"] <= last_day.isoformat()
    )

    def standout(values: dict, highest: bool) -> dict | None:
        usable = {day: value for day, value in values.items() if value is not None}
        if not usable:
            return None
        day = (max if highest else min)(usable, key=usable.get)
        return {"day": day, "value": round(usable[day], 2)}

    months = None
    if by_month:
        net: dict[str, float] = {}
        for day, value in net_by_day.items():
            net[f"{day:%Y-%m}"] = net.get(f"{day:%Y-%m}", 0.0) + value
        months = [
            {**row, "net_gbp": round(net.get(row["month"], 0.0), 2)}
            for row in performance.monthly(days)
        ]

    return {
        "months": months,
        "from": begin.date(),
        "to": last_day,
        "days": len(days),
        "complete": begin == start and end == finish,
        "cost": cost,
        "extra_income_gbp": round(extra, 2),
        **performance.figures(list(days.values())),
        "dearest_day": standout(net_by_day, True),
        "cheapest_day": standout(net_by_day, False),
        "sunniest_day": standout({d: v[performance.SOLAR] for d, v in days.items()}, True),
        "busiest_day": standout({d: v[performance.LOAD] for d, v in days.items()}, True),
    }


@app.get("/api/summary")
@kept
def monthly_summary(
    month: Annotated[
        str | None,
        Query(pattern=r"^\d{4}-(0[1-9]|1[0-2])$", description="YYYY-MM; defaults to last month"),
    ] = None,
) -> dict:
    """A calendar month in one page, set beside the month before and the same month last year."""
    now = datetime.now(UTC)
    zone = local_timezone()
    current = local_midnight(now, zone).replace(day=1)
    start = previous_month(current) if month is None else month_start(*map(int, month.split("-")))
    if start > current:
        raise HTTPException(status_code=404, detail="That month has not started yet")
    first = first_cost_reading()
    earliest = (
        first.astimezone(zone).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        if first
        else current
    )
    # With no earlier month to show, fall back to the current one.
    if month is None and start < earliest:
        start = current
    return {
        "key": month_key(start),
        "month": f"{start:%B %Y}",
        "previous": month_key(previous_month(start)) if start > earliest else None,
        "next": month_key(following_month(start)) if start < current else None,
        "this": month_figures(start, now),
        "month_before": month_figures(previous_month(start), now),
        "year_before": month_figures(month_start(start.year - 1, start.month), now),
    }


# --- Notes on the timeline ----------------------------------------------------------------------


class NoteIn(BaseModel):
    day: date
    text: str = Field(min_length=1, max_length=200)


@app.get("/api/notes")
def notes() -> dict:
    """Notes pinned to days, newest first."""
    return {"notes": database().note_rows()}


@app.post("/api/notes")
def save_note(body: NoteIn, id: int | None = None) -> dict:  # noqa: A002
    """Add a note, or change the one with the given id."""
    database().save_note(body.day, body.text.strip(), id)
    return notes()


@app.delete("/api/notes/{row_id}")
def delete_note(row_id: int) -> dict:
    if not database().delete_note(row_id):
        raise HTTPException(status_code=404, detail="That note is not in the list")
    return notes()


# --- Yearly report -------------------------------------------------------------------------------


@app.get("/api/yearly")
@kept
def yearly_report(year: Annotated[int | None, Query(ge=2000, le=2200)] = None) -> dict:
    """A calendar year on one page, beside the year before."""
    zone = local_timezone()
    now = datetime.now(UTC)
    this_year = now.astimezone(zone).year
    first = first_cost_reading()
    first_year = first.astimezone(zone).year if first else this_year
    chosen = year or this_year
    if not first_year <= chosen <= this_year:
        raise HTTPException(status_code=404, detail="There are no readings for that year")

    def figures(which: int, by_month: bool = False) -> dict | None:
        return month_figures(month_start(which, 1), now, month_start(which + 1, 1), by_month)

    device_years = {row["year"]: row for row in device_costs().get("years", [])}
    payback = payback_figures().get("payback") or {}
    saved = None
    if payback.get("has_data"):
        # Savings to date as they stood at the end of the year (the chart's weekly points).
        upto = [value for day, value in payback["series"] if str(day) <= f"{chosen}-12-31"]
        saved = upto[-1] if upto else None
    cost = payback_figures().get("total_cost_gbp")
    return {
        "year": chosen,
        "previous": chosen - 1 if chosen > first_year else None,
        "next": chosen + 1 if chosen < this_year else None,
        "is_current": chosen == this_year,
        "this": figures(chosen, by_month=True),
        "year_before": figures(chosen - 1) if chosen > first_year else None,
        "devices": device_years.get(str(chosen)),
        "smart_load_label": settings().smart_load_label,
        "saved_by_year_end_gbp": saved,
        "system_cost_gbp": cost,
    }


# --- Backing up and restoring settings -----------------------------------------------------------

# Settings worth carrying to another install. Left out: how far old readings have been
# thinned, which belongs to this install's readings.
BACKUP_SETTINGS = (
    "payback",
    "planner",
    "layout",
    "axle_rate_p",
    "heating_design",
    "upgrade",
    "supply",
    "overnight",
    "comfort",
    "plugs",
)
BACKUP_FORMAT = 1


@app.get("/api/backup")
def download_backup() -> Response:
    """Everything the user has entered, as one file. Readings are not included: they are
    covered by Home Assistant's own backups."""
    tariff_store.load_periods(database())  # so the starting rates are in the file too
    content = {
        "app": "energy-tracker",
        "format": BACKUP_FORMAT,
        "version": app.version,
        "saved": datetime.now(UTC).isoformat(timespec="seconds"),
        "tables": database().dump(),
        "settings": {
            key: value
            for key in BACKUP_SETTINGS
            if (value := database().get_setting(key)) is not None
        },
    }
    name = f"energy-tracker-settings-{datetime.now(local_timezone()):%Y-%m-%d}.json"
    return Response(
        json.dumps(content, indent=1),
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


def checked_backup(body: bytes) -> tuple[dict[str, list[dict]], dict[str, str]]:
    """Read a backup file and make sure every part of it can be used, before anything is
    replaced. Raises ValueError with a message fit to show."""
    try:
        content = json.loads(body)
    except ValueError:
        raise ValueError("That is not a settings file saved by Energy Tracker") from None
    if not isinstance(content, dict) or content.get("app") != "energy-tracker":
        raise ValueError("That is not a settings file saved by Energy Tracker")
    if content.get("format") != BACKUP_FORMAT:
        raise ValueError("That file was saved by a newer version: update Energy Tracker first")
    tables, stored = content.get("tables"), content.get("settings", {})
    if not isinstance(tables, dict) or not isinstance(stored, dict):
        raise ValueError("That settings file is damaged")
    for table in Database.BACKED_UP:
        rows = tables.get(table, [])
        if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
            raise ValueError("That settings file is damaged")
    if not tables.get("tariff_periods"):
        raise ValueError("That file has no tariff rates in it")
    try:
        for row in [*tables["tariff_periods"], *tables.get("comparison_tariffs", [])]:
            bands = json.loads(row["import_bands"])
            build_tariff(**{**row, "import_bands": bands})
            if "effective_from" in row:
                date.fromisoformat(row["effective_from"])
        for row in tables.get("bills", []):
            date.fromisoformat(row["first_day"]), date.fromisoformat(row["last_day"])
        for row in tables.get("extra_income", []):
            date.fromisoformat(row["day"])
            str(row["description"])
        for row in tables.get("notes", []):
            date.fromisoformat(row["day"])
            if not isinstance(row["text"], str):
                raise ValueError("a note has no text")
        settings_ = {}
        for key in BACKUP_SETTINGS:
            if key in stored:
                if key != "axle_rate_p":  # the rest are JSON
                    json.loads(stored[key])
                settings_[key] = str(stored[key])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(f"That settings file is damaged ({exc})") from None
    # A table missing from an older file is left as it is when restoring.
    return {table: tables[table] for table in Database.BACKED_UP if table in tables}, settings_


@app.post("/api/restore")
async def restore_backup(request: Request, dry_run: bool = True) -> dict:
    """Replace everything the user has entered with a settings file's contents.

    With `dry_run` (the default) the file is only checked, and what it holds is reported.
    """
    body = await request.body()
    if len(body) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="That file is too large (20 MB at most)")
    try:
        tables, stored = checked_backup(body)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    found = {
        "tariff_periods": len(tables["tariff_periods"]),
        "comparison_tariffs": len(tables.get("comparison_tariffs", [])),
        "bills": len(tables.get("bills", [])),
        "extra_income": len(tables.get("extra_income", [])),
        "notes": len(tables.get("notes", [])),
        "settings": sorted(stored),
        "saved": json.loads(body).get("saved"),
        "version": json.loads(body).get("version"),
    }
    if not dry_run:
        try:
            database().restore(
                tables, stored, [key for key in BACKUP_SETTINGS if key not in stored]
            )
        except sqlite3.Error as exc:
            raise HTTPException(
                status_code=422, detail=f"That settings file could not be stored ({exc})"
            ) from exc
        prices.forget()
        comfort.load(database())
        plugs.load(database())
        clear_caches()
        price_refresh.set()
    return {"restored": not dry_run, "found": found}


# --- Checking a bill ---------------------------------------------------------------------------


class BillIn(BaseModel):
    first_day: date
    last_day: date
    import_kwh: float | None = Field(default=None, ge=0, le=1_000_000)
    charge_gbp: float | None = Field(default=None, ge=0, le=1_000_000)
    export_kwh: float | None = Field(default=None, ge=0, le=1_000_000)
    export_gbp: float | None = Field(default=None, ge=0, le=1_000_000)


def difference(billed: float | None, measured: float | None) -> dict | None:
    """How far the bill is from the tracker's figure: positive means the bill is higher."""
    if billed is None or measured is None:
        return None
    return {
        "amount": round(billed - measured, 2),
        "percent": round((billed - measured) / measured * 100, 1) if measured else None,
    }


@app.get("/api/bills")
@kept
def bills() -> dict:
    """Bills entered by hand, each beside the tracker's own figures for the same dates."""
    zone = local_timezone()
    now = datetime.now(UTC)
    rates = schedule()
    checked = []
    for row in database().bill_rows():
        start = datetime.combine(date.fromisoformat(row["first_day"]), clock(0), zone)
        end = datetime.combine(
            date.fromisoformat(row["last_day"]) + timedelta(days=1), clock(0), zone
        )
        samples = counter_samples(COST_COUNTERS, start - timedelta(days=1), HALF_HOURLY, end)
        cost = None
        if start < now:
            cost = cost_since(samples, start, min(end, now), zone, rates, gap=HALF_HOURLY_GAP)
        measured = None
        if cost:
            measured = {
                "import_kwh": cost["import_kwh"],
                # What a bill charges: energy and standing charge together, VAT included.
                "charge_gbp": round(cost["import_gbp"] + cost["standing_charge_gbp"], 2),
                "export_kwh": cost["export_kwh"],
                "export_gbp": cost["export_credit_gbp"],
                "covers_whole_bill": cost["full_period"] and end <= now,
                "estimated_hours": cost["estimated_hours"],
            }
        checked.append(
            {
                **row,
                "tracker": measured,
                "differences": {
                    key: difference(row[key], measured[key] if measured else None)
                    for key in ("import_kwh", "charge_gbp", "export_kwh", "export_gbp")
                },
            }
        )
    return {"bills": checked}


@app.post("/api/bills")
def save_bill(body: BillIn, id: int | None = None) -> dict:  # noqa: A002
    if body.last_day < body.first_day:
        raise HTTPException(
            status_code=422, detail="The bill must end on or after the day it starts"
        )
    if (body.last_day - body.first_day).days > 400:
        raise HTTPException(status_code=422, detail="A bill can cover at most about a year")
    if all(v is None for v in (body.import_kwh, body.charge_gbp, body.export_kwh, body.export_gbp)):
        raise HTTPException(status_code=422, detail="Enter at least one figure from the bill")
    database().save_bill(body.model_dump(), id)
    clear_caches()
    return bills()


@app.post("/api/bills/read")
async def read_bill(request: Request) -> dict:
    """Pick the figures out of a bill PDF sent as the request body.

    The file is read in memory and not kept. Nothing is saved: the figures go back to the
    page for the person to check and save themselves.
    """
    body = await request.body()
    if not body:
        raise HTTPException(status_code=422, detail="Choose a PDF file first")
    if len(body) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="That file is too large (20 MB at most)")
    try:
        result = await asyncio.to_thread(billreader.read_pdf, body)
    except billreader.BillError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    result["tariff_check"] = billcheck.check(
        result["kind"],
        result["found"]["first_day"],
        [rate["p_per_kwh"] for rate in result["rates"]],
        result["standing_charge_p_per_day"],
        result["vat_percent"],
        schedule(),
    )
    return result


class RatesIn(BaseModel):
    """The rates read off a bill, sent back to be compared with the tracker's again."""

    kind: str = Field(pattern="^(import|export)$")
    first_day: date
    rates: list[Annotated[float, Field(ge=0, le=500)]] = Field(default=[], max_length=20)
    standing_charge_p_per_day: float | None = Field(default=None, ge=0, le=1000)
    vat_percent: float | None = Field(default=None, ge=0, le=100)


@app.post("/api/bills/tariff-check")
def check_bill_rates(body: RatesIn) -> dict:
    """Compare a bill's rates with the tracker's for the same dates (after a correction, say)."""
    return billcheck.check(
        body.kind,
        body.first_day,
        body.rates,
        body.standing_charge_p_per_day,
        body.vat_percent,
        schedule(),
    )


@app.delete("/api/bills/{row_id}")
def delete_bill(row_id: int) -> dict:
    if not database().delete_bill(row_id):
        raise HTTPException(status_code=404, detail="That bill is not in the list")
    clear_caches()
    return bills()


# --- Extra income ----------------------------------------------------------------------------


class IncomeIn(BaseModel):
    day: date
    description: str = Field(min_length=1, max_length=80)
    amount_gbp: float = Field(ge=0, le=100_000)
    # Whether it can be expected to carry on (Axle's monthly payments), or is a one-off (a
    # referral bonus). Left out: told from the description ("Axle" is regular).
    regular: bool | None = None


class AxleRateIn(BaseModel):
    p_per_kwh: float = Field(ge=0, le=2000)


@app.get("/api/income")
def extra_income() -> dict:
    """Income on top of the tariff: entries typed in, and recorded Axle Energy events."""
    entries = database().income_rows()
    by_year: dict[str, float] = {}
    regular = one_off = 0.0
    for entry in entries:
        if entry["amount_gbp"]:
            year = entry["day"][:4]
            by_year[year] = round(by_year.get(year, 0.0) + entry["amount_gbp"], 2)
            if entry["regular"]:
                regular += entry["amount_gbp"]
            else:
                one_off += entry["amount_gbp"]
    return {
        "entries": entries,
        "total_gbp": round(sum(by_year.values()), 2),
        "regular_gbp": round(regular, 2),
        "one_off_gbp": round(one_off, 2),
        "by_year": dict(sorted(by_year.items())),
        "axle": {
            "entity": settings().axle_event_entity,
            "status": collector.axle_status,
            "rate_p": income.rate_p(database()),
        },
    }


@app.post("/api/income")
def save_income(body: IncomeIn, id: int | None = None) -> dict:  # noqa: A002
    """Add an entry, or correct the one with the given id."""
    database().save_income(body.day, body.description.strip(), body.amount_gbp, id, body.regular)
    clear_caches()
    return extra_income()


@app.delete("/api/income/{row_id}")
def remove_income(row_id: int) -> dict:
    if not database().remove_income(row_id):
        raise HTTPException(status_code=404, detail="That entry is not in the list")
    clear_caches()
    return extra_income()


@app.post("/api/income/axle-rate")
def set_axle_rate(body: AxleRateIn) -> dict:
    """What Axle pays per kWh exported during an event. Used for events measured from now on."""
    database().set_setting("axle_rate_p", str(body.p_per_kwh))
    return extra_income()


# --- History for any period, and exporting it ----------------------------------------------------

PERIOD = Annotated[str, Query(pattern="^(day|week|month|year)$")]


def history_rows(period: str, day: date | None, interval: str) -> tuple[datetime, datetime, list]:
    zone = local_timezone()
    now = datetime.now(UTC)
    start, end = history.period_bounds(period, day or now.astimezone(zone).date(), zone)
    # Half-hourly export needs every reading; coarser views are fine with one per half hour.
    bucket = 5 if interval == "halfhour" else HALF_HOURLY
    samples = counter_samples(
        history.COUNTERS, start - timedelta(days=1), bucket, end + timedelta(hours=1)
    )
    gap = timedelta(minutes=15) if interval == "halfhour" else HALF_HOURLY_GAP
    counters = {name: Counter(series, gap) for name, series in samples.items()}
    return start, end, history.rows(counters, start, end, interval, zone, schedule(), now)


def past_period_key(period: str, start: datetime, over: bool) -> tuple:
    return ("history", period, start.date(), db.forgotten, over or int(time.time() // 60))


@app.get("/api/history")
def past_period(period: PERIOD = "day", day: date | None = None) -> dict:
    """Energy and cost for the day, week, month or year containing `day` (default today).

    A period that is over is kept until something it depends on changes (rates, settings,
    readings arriving late); the current one for a minute, so stepping back and forth
    through the periods does not work each one out again."""
    zone = local_timezone()
    now = datetime.now(UTC)
    start, end = history.period_bounds(period, day or now.astimezone(zone).date(), zone)
    over = end <= local_midnight(now, zone)
    return _kept.get(
        past_period_key(period, start, over),
        lambda: _past_period(period, day),
        lasting=over,
    )


def _past_period(period: str, day: date | None) -> dict:
    zone = local_timezone()
    now = datetime.now(UTC)
    start, end, data = history_rows(period, day, history.VIEW_INTERVAL[period])
    first = first_cost_reading()
    earliest = first.astimezone(zone) if first else now.astimezone(zone)
    cost = None
    if start < now and (first is None or first < end):
        samples = counter_samples(COST_COUNTERS, start - timedelta(days=1), HALF_HOURLY, end)
        cost = cost_since(samples, start, min(end, now), zone, schedule(), gap=HALF_HOURLY_GAP)
    previous_day = (start - timedelta(days=1)).date()
    return {
        "period": period,
        "interval": history.VIEW_INTERVAL[period],
        "start": start.date(),
        "end": (end - timedelta(days=1)).date(),
        "previous": previous_day if start > earliest else None,
        "next": end.date() if end <= now.astimezone(zone) else None,
        "rows": data,
        "totals": history.totals(data),
        "cost": cost,
        "income": income_for(
            start.date(),
            min((end - timedelta(days=1)).date(), now.astimezone(zone).date()),
            cost,
        ),
    }


@app.get("/api/history/devices")
def past_period_devices(period: PERIOD = "day", day: date | None = None) -> dict:
    """What each device cost over the History period: the days worked out for Running
    costs by device, added up, so the two pages agree."""
    zone = local_timezone()
    start, end = history.period_bounds(
        period, day or datetime.now(UTC).astimezone(zone).date(), zone
    )
    first, last = start.date(), (end - timedelta(days=1)).date()
    found = device_days()
    days = found.get("days") or {}
    rows = [row for when, row in days.items() if first <= when <= last]
    if not rows:
        return {"has_data": False}
    begun = min(days)
    return {
        "has_data": True,
        "heat_pump": found["heat_pump"],
        "ev_charger": found["ev_charger"],
        "smart_load_label": settings().smart_load_label,
        "days": len(rows),
        # Set when the device readings began part-way through the period.
        "from": begun if begun > first else None,
        "totals": devices.total(rows),
    }


@app.get("/api/export.csv")
def export_csv(
    period: PERIOD = "day",
    day: date | None = None,
    interval: Annotated[str, Query(pattern="^(halfhour|hour|day|month)$")] = "hour",
) -> Response:
    """The same figures as a spreadsheet file, at the level of detail asked for."""
    start, end, data = history_rows(period, day, interval)
    name = f"energy-{period}-{start:%Y-%m-%d}-{interval}.csv"
    return Response(
        history.to_csv(data, local_timezone()),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


# --- Payback -----------------------------------------------------------------------------------

LOAD_COUNTER = "load_energy_total"
SOLAR_COUNTER = "pv_energy_total"


class CostIn(BaseModel):
    date: date
    description: str = Field(default="", max_length=80)
    amount: float = Field(gt=0, le=10_000_000)


class LayoutIn(BaseModel):
    """Which parts of the page are folded away."""

    folded: list[Annotated[str, Field(max_length=80)]] = Field(default=[], max_length=100)
    bill_years: list[Annotated[int, Field(ge=1990, le=2200)]] = Field(default=[], max_length=100)


@app.get("/api/layout")
def layout() -> dict:
    """The folded sections, kept here so every device and browser shows the same."""
    saved = database().get_setting("layout")
    if saved is None:
        return {"saved": False, "folded": [], "bill_years": []}
    return {"saved": True, **LayoutIn.model_validate_json(saved).model_dump()}


@app.post("/api/layout")
def save_layout(body: LayoutIn) -> dict:
    database().set_setting("layout", body.model_dump_json())
    return layout()


class PaybackIn(BaseModel):
    install_date: date
    # "own": the tariff you were on each day. Otherwise the id of a tariff saved for comparison.
    baseline: str = Field(default="own", pattern=r"^(own|\d{1,9})$")
    # A second tariff to measure against, drawn as its own line ("" for none): the id of a
    # tariff saved for comparison, such as a standard variable rate.
    second_baseline: str = Field(default="", pattern=r"^(\d{1,9})?$")
    costs: list[CostIn] = Field(max_length=20)
    # Optional yearly assumptions for the adjusted estimate, in percent. 0 leaves one out.
    panel_ageing_percent: float = Field(default=0, ge=0, le=5)
    battery_ageing_percent: float = Field(default=0, ge=0, le=10)
    price_change_percent: float = Field(default=0, ge=-10, le=20)
    # Whether regular extra income (Axle's payments) is assumed to carry on at the same rate.
    # Either way it counts towards what has been saved so far. One-off income (a referral
    # bonus, say) is never assumed to carry on.
    project_extra_income: bool = True
    # The least regular income is projected at, a month: Axle's guaranteed minimum, say.
    regular_income_minimum_gbp: float = Field(default=0, ge=0, le=1000)
    # How long after the install date the chart and the profit estimate run.
    horizon_years: int = Field(default=20, ge=5, le=40)


def payback_settings() -> dict | None:
    stored = database().get_setting("payback")
    return json.loads(stored) if stored else None


@app.post("/api/roi/settings")
def save_payback_settings(body: PaybackIn) -> dict:
    database().set_setting("payback", body.model_dump_json())
    clear_caches()
    return payback_figures()


@app.get("/api/roi")
@kept
def payback_figures() -> dict:
    """Savings from the system so far and the estimated date it will have paid for itself."""
    settings_ = payback_settings()
    baselines = [{"id": "own", "name": "My own tariff, without solar or battery"}] + [
        {"id": str(row["id"]), "name": row["name"]} for row in database().comparison_rows()
    ]
    result: dict = {
        "configured": settings_ is not None,
        "settings": settings_,
        "baselines": baselines,
    }
    if settings_ is None:
        return result

    zone = local_timezone()
    now = datetime.now(UTC)
    today_local = now.astimezone(zone).date()
    installed = date.fromisoformat(settings_["install_date"])
    total_cost = sum(item["amount"] for item in settings_["costs"])

    rows = {str(row["id"]): row for row in database().comparison_rows()}
    chosen = rows.get(settings_["baseline"])
    without_system = Schedule([comparison_tariff(chosen)]) if chosen else schedule()
    result["baseline_name"] = chosen["name"] if chosen else "your own tariff"
    result["total_cost_gbp"] = round(total_cost, 2)

    counters = {}
    firsts = []
    for name in (*COST_COUNTERS, LOAD_COUNTER):
        first = database().first_time(name)
        if first is None:
            result["payback"] = {"has_data": False}
            return result
        firsts.append(first)
    # Whole local days only: from the later of the install date and the first reading, up to
    # the end of yesterday.
    start = max(datetime.combine(installed, clock(0), zone), max(firsts).astimezone(zone))
    end = local_midnight(now, zone)
    if start >= end:
        result["payback"] = {"has_data": False}
        return result
    samples = counter_samples(
        [*COST_COUNTERS, LOAD_COUNTER, SOLAR_COUNTER], start - timedelta(days=1), HALF_HOURLY, end
    )
    for name, series in samples.items():
        counters[name] = Counter(series, HALF_HOURLY_GAP)

    paid = roi.daily_costs(
        counters[COST_COUNTERS[0]], counters[COST_COUNTERS[1]], start, end, zone, schedule()
    )
    otherwise = roi.daily_costs(counters[LOAD_COUNTER], None, start, end, zone, without_system)
    savings = {day: otherwise[day] - paid[day] for day in paid}
    # Extra income (grid event payments and the like) counts towards paying the system off.
    # Regular income (Axle) is projected forward if chosen; one-offs never are.
    extra = 0.0
    extra_by_day: dict[date, float] = {}
    regular_by_day: dict[date, float] = {}
    one_off_by_day: dict[date, float] = {}
    for entry in database().income_rows():
        day = date.fromisoformat(entry["day"])
        if entry["amount_gbp"] and day in savings:
            savings[day] += entry["amount_gbp"]
            extra_by_day[day] = extra_by_day.get(day, 0.0) + entry["amount_gbp"]
            kind = regular_by_day if entry["regular"] else one_off_by_day
            kind[day] = kind.get(day, 0.0) + entry["amount_gbp"]
            extra += entry["amount_gbp"]
    result["extra_income_gbp"] = round(extra, 2)
    result["regular_income_gbp"] = round(sum(regular_by_day.values()), 2)
    result["one_off_income_gbp"] = round(sum(one_off_by_day.values()), 2)
    carry_on = settings_.get("project_extra_income", True)
    result["extra_income_projected"] = carry_on
    # How each line treats income in its projection.
    if carry_on:
        not_projected = one_off_by_day
        projected = {
            "regular": regular_by_day,
            "regular_minimum_per_year": settings_.get("regular_income_minimum_gbp", 0) * 12,
        }
    else:
        not_projected = extra_by_day
        projected = {}
    # The panels' share of the saving, where solar generation has been recorded.
    solar = None
    if counters[SOLAR_COUNTER]:
        solar = roi.daily_solar_value(
            counters[SOLAR_COUNTER],
            counters[LOAD_COUNTER],
            start,
            end,
            zone,
            without_system,
            schedule(),
        )
    # The same savings, worked out from the bills wherever there are bills.
    paid_before_export = roi.daily_costs(
        counters[COST_COUNTERS[0]], None, start, end, zone, schedule()
    )
    payback = result["payback"] = roi.payback(
        savings,
        total_cost,
        installed,
        today_local,
        solar,
        settings_.get("panel_ageing_percent", 0) / 100,
        settings_.get("battery_ageing_percent", 0) / 100,
        settings_.get("price_change_percent", 0) / 100,
        not_projected,
        settings_.get("horizon_years", 20),
        **projected,
    )
    if payback.get("has_data"):
        billed = roi.billed_line(
            otherwise,
            paid,
            paid_before_export,
            database().bill_rows(),
            extra_by_day,
            payback["estimated_before_gbp"],
        )
        if billed:
            # Carried forward the same way as the tracker's line, from the last billed day,
            # at the rate the bills show.
            ahead = roi.payback(
                billed.pop("savings"),
                total_cost,
                installed,
                today_local,
                one_off=not_projected,
                horizon_years=settings_.get("horizon_years", 20),
                **projected,
            )
            billed.update(
                projection=ahead["projection"],
                break_even=ahead["break_even"],
                already_reached=ahead["already_reached"],
                years_from_install=ahead["years_from_install"],
                yearly_gbp=ahead["yearly_gbp"],
                profit_at_horizon_gbp=ahead["profit_at_horizon_gbp"],
                rough=ahead["rough"],
            )
        result["bills_line"] = billed

        # Savings against a second tariff, such as the standard variable rate.
        second = rows.get(settings_.get("second_baseline") or "")
        result["second_line"] = None
        if second:
            alternative = Schedule([comparison_tariff(second)])
            instead = roi.daily_costs(counters[LOAD_COUNTER], None, start, end, zone, alternative)
            against = {day: instead[day] - paid[day] + extra_by_day.get(day, 0.0) for day in paid}
            other = roi.payback(
                against,
                total_cost,
                installed,
                today_local,
                one_off=not_projected,
                horizon_years=settings_.get("horizon_years", 20),
                **projected,
            )
            result["second_line"] = {
                "name": second["name"],
                "follows_published": bool(second.get("dynamic")),
                **{
                    key: other[key]
                    for key in (
                        "series",
                        "projection",
                        "saved_gbp",
                        "break_even",
                        "already_reached",
                        "years_from_install",
                        "yearly_gbp",
                        "profit_at_horizon_gbp",
                        "rough",
                    )
                },
            }

    return result


# --- Looking up published prices ---------------------------------------------------------------


def lookup_client() -> httpx.Client:
    return httpx.Client(timeout=20, headers={"User-Agent": "ha-energy-tracker"})


@app.get("/api/lookup/octopus")
def octopus_products() -> dict:
    """Octopus Energy import tariffs on sale now, and the regions prices are published for."""
    try:
        with lookup_client() as client:
            products, half_hourly = lookup.product_lists(client)
    except lookup.PriceLookupError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return {
        "regions": [{"code": code, "name": name} for code, name in lookup.REGIONS.items()],
        "products": products,
        # Tariffs whose price changes every half hour: followed day by day, not typed in.
        "half_hourly": half_hourly,
    }


@app.get("/api/lookup/octopus/tariff")
def octopus_tariff(
    product: Annotated[str, Query(pattern=r"^[A-Z0-9-]{3,60}$")],
    region: Annotated[str, Query(pattern=r"^[A-P]$")],
) -> dict:
    """Today's prices for one Octopus Energy tariff, ready to drop into the comparison form."""
    today_local = datetime.now(local_timezone()).date()
    try:
        with lookup_client() as client:
            return lookup.fetch_tariff(client, product, region, local_timezone(), today_local)
    except lookup.PriceLookupError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


# --- Importing older history -----------------------------------------------------------------


@app.post("/api/import-history")
async def import_older_history(
    request: Request,
    offpeak_share: Annotated[float, Query(ge=0, le=1)] = 0.99,
    cheap_until: Annotated[str, Query(pattern=r"^([01]\d|2[0-3]):[03]0$")] = "06:00",
    dry_run: bool = False,
) -> dict:
    """Import hourly history from Home Assistant, and optionally a Sigenergy export.

    The request body is the Sigenergy .xlsx file itself (or empty to use Home Assistant only).
    """
    if not settings().collecting:
        raise HTTPException(status_code=409, detail="No Home Assistant connection is configured")
    body = await request.body()
    if len(body) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="That file is too large (20 MB at most)")

    def work() -> list[str]:
        with tempfile.TemporaryDirectory() as folder:
            path = None
            if body:
                path = Path(folder) / "export.xlsx"
                path.write_bytes(body)
            return import_history.run(
                settings(),
                database(),
                path,
                offpeak_share,
                clock.fromisoformat(cheap_until),
                dry_run,
            )

    try:
        report = await asyncio.to_thread(work)
    except sqlite3.Error:
        raise
    except Exception as exc:  # a bad file, or Home Assistant not answering: tell the user why
        log.warning("History import failed: %s", exc)
        raise HTTPException(status_code=422, detail=f"Import failed: {exc}") from exc
    clear_caches()
    return {"report": report, "dry_run": dry_run}


# Last, so it never hides another address.
SHARED_FILES = {
    "app.css": "text/css",
    "app.js": "text/javascript",
    "overview.js": "text/javascript",
    "barlow-400.woff2": "font/woff2",
    "barlow-500.woff2": "font/woff2",
    "barlow-600.woff2": "font/woff2",
    "barlow-semi-condensed-600.woff2": "font/woff2",
}


@lru_cache(maxsize=len(SHARED_FILES))
def packed(name: str) -> tuple[bytes, bytes]:
    """A shared file, and the same compressed once, so it is not compressed afresh for
    every visit (the script is around 200 KB)."""
    raw = (WEB_DIR / name).read_bytes()
    return raw, gzip.compress(raw, compresslevel=9, mtime=0)


@app.get("/{name}", include_in_schema=False)
def other_page(name: str, request: Request) -> Response:
    if name in SHARED_FILES:
        raw, small = packed(name)
        # Fonts are compressed already.
        compressed = not name.endswith(".woff2") and "gzip" in request.headers.get(
            "accept-encoding", ""
        )
        headers = {
            # Named with the version (?v=), so a browser can keep it until an update.
            # The fonts are not: they never change under the same name.
            "Cache-Control": "public, max-age=31536000, immutable",
            "Vary": "Accept-Encoding",
        }
        if compressed:
            headers["Content-Encoding"] = "gzip"
        return Response(
            small if compressed else raw,
            media_type=SHARED_FILES[name],
            headers=headers,
        )
    if name not in PAGES or not name:
        raise HTTPException(status_code=404, detail="Not found")
    return page(PAGES[name])
