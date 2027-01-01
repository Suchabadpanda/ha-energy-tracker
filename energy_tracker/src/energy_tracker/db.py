"""All database access. Readings and tariff rates live in one SQLite file.

SQLite needs no server and suits a small always-on box. Times are stored as whole seconds
since 1970 (UTC), which keeps the file small and time arithmetic simple.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterable
from contextlib import closing
from datetime import UTC, date, datetime, timedelta, tzinfo
from pathlib import Path

Row = tuple[datetime, str, float]
HALF_HOUR = 1800  # seconds; the summary kept of energy counters (see half_hours below)
Sample = tuple[datetime, float]

SCHEMA = """
    CREATE TABLE IF NOT EXISTS readings (
        metric TEXT    NOT NULL,
        time   INTEGER NOT NULL,
        value  REAL    NOT NULL,
        PRIMARY KEY (metric, time)
    ) WITHOUT ROWID;

    -- The last reading of each energy counter in every half hour, kept so that figures over
    -- months and years need not read every stored reading each time. Filled in as it is
    -- asked for; `half_hours_done` says how far each metric has been filled in.
    CREATE TABLE IF NOT EXISTS half_hours (
        metric TEXT    NOT NULL,
        bucket INTEGER NOT NULL,              -- time // 1800
        time   INTEGER NOT NULL,              -- of the reading itself
        value  REAL    NOT NULL,
        PRIMARY KEY (metric, bucket)
    ) WITHOUT ROWID;
    CREATE TABLE IF NOT EXISTS half_hours_done (
        metric TEXT PRIMARY KEY,
        until  INTEGER NOT NULL               -- every half hour before this is filled in
    );

    -- Figures for whole days that are over, kept so they need not be worked out again:
    -- each day's figures for Averages, and for each device. `version` says what they were
    -- worked out with (the app's version, the rates and settings); others are ignored.
    CREATE TABLE IF NOT EXISTS day_figures (
        kind    TEXT NOT NULL,
        day     TEXT NOT NULL,
        version TEXT NOT NULL,
        data    TEXT NOT NULL,
        PRIMARY KEY (kind, day)
    ) WITHOUT ROWID;

    -- kWh used by each plug or appliance in every hour (see plugs.py), by its energy counter.
    CREATE TABLE IF NOT EXISTS plug_hours (
        entity TEXT    NOT NULL,
        time   INTEGER NOT NULL,              -- the hour's start
        kwh    REAL    NOT NULL,
        PRIMARY KEY (entity, time)
    ) WITHOUT ROWID;

    CREATE TABLE IF NOT EXISTS tariff_periods (
        effective_from            TEXT PRIMARY KEY,
        name                      TEXT NOT NULL,
        export_p_per_kwh          REAL NOT NULL,
        standing_charge_p_per_day REAL NOT NULL,
        vat_percent               REAL NOT NULL DEFAULT 0,
        import_bands              TEXT NOT NULL
    );

    -- Published half-hourly prices (pence per kWh including VAT), by where they came from.
    CREATE TABLE IF NOT EXISTS slot_prices (
        source TEXT    NOT NULL,
        time   INTEGER NOT NULL,
        price  REAL    NOT NULL,
        PRIMARY KEY (source, time)
    ) WITHOUT ROWID;

    CREATE TABLE IF NOT EXISTS comparison_tariffs (
        id                        INTEGER PRIMARY KEY,
        name                      TEXT NOT NULL,
        export_p_per_kwh          REAL NOT NULL,
        standing_charge_p_per_day REAL NOT NULL,
        vat_percent               REAL NOT NULL DEFAULT 0,
        import_bands              TEXT NOT NULL
    );

    CREATE TABLE IF NOT EXISTS extra_income (
        id          INTEGER PRIMARY KEY,
        day         TEXT NOT NULL,            -- local date the income belongs to
        description TEXT NOT NULL,
        amount_gbp  REAL,                     -- empty until an event has been measured
        source      TEXT NOT NULL DEFAULT 'manual',
        event_start INTEGER UNIQUE,           -- for recorded events: when it ran
        event_end   INTEGER,
        kwh         REAL,
        estimated   INTEGER NOT NULL DEFAULT 0,
        hidden      INTEGER NOT NULL DEFAULT 0,
        regular     INTEGER                   -- 1: can be expected to carry on (Axle)
    );

    -- Notes the user pins to a day ("new tariff", "heat pump serviced").
    CREATE TABLE IF NOT EXISTS notes (
        id   INTEGER PRIMARY KEY,
        day  TEXT NOT NULL,
        text TEXT NOT NULL
    );

    CREATE TABLE IF NOT EXISTS bills (
        id          INTEGER PRIMARY KEY,
        first_day   TEXT NOT NULL,
        last_day    TEXT NOT NULL,
        import_kwh  REAL,
        charge_gbp  REAL,
        export_kwh  REAL,
        export_gbp  REAL
    );

    CREATE TABLE IF NOT EXISTS meta (
        key   TEXT PRIMARY KEY,
        value TEXT NOT NULL
    );
"""


def _seconds(when: datetime) -> int:
    return int(when.timestamp())


def _when(seconds: int) -> datetime:
    return datetime.fromtimestamp(seconds, UTC)


LATEST_SECONDS = 2**62  # later than any reading
LATE_SECONDS = 15 * 60  # readings older than this on arrival change days already kept


# How many times kept days have been forgotten in this run: figures kept until midnight
# (see api.until_midnight) are worked out again when it changes.
forgotten = 0


def _forget_days(conn: sqlite3.Connection, since: date | None = None) -> None:
    global forgotten  # noqa: PLW0603 - a simple counter for the whole process
    forgotten += 1
    if since is None:
        conn.execute("DELETE FROM day_figures")
    else:
        conn.execute("DELETE FROM day_figures WHERE day >= ?", (since.isoformat(),))


def _sort_income(conn: sqlite3.Connection) -> None:
    """Decide, for income not yet sorted, whether it can be expected to carry on.

    Axle pays every month (a minimum, plus its events), so its income is regular. Anything
    else typed in, such as a referral bonus, is taken to be a one-off.
    """
    conn.execute(
        "UPDATE extra_income SET regular = CASE WHEN source != 'manual' "
        "OR lower(description) LIKE '%axle%' THEN 1 ELSE 0 END WHERE regular IS NULL"
    )


class Database:
    def __init__(self, path: Path, zone: tzinfo = UTC) -> None:
        self.path = Path(path)
        self.zone = zone  # the local time zone: days that are over end at its midnight
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as conn:
            # WAL lets the dashboard read while the collector writes.
            conn.execute("PRAGMA journal_mode = WAL")
            conn.executescript(SCHEMA)
            # Added in 0.16: tariffs that follow published half-hourly prices.
            for table in ("tariff_periods", "comparison_tariffs"):
                columns = {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
                if "dynamic" not in columns:
                    conn.execute(f"ALTER TABLE {table} ADD COLUMN dynamic TEXT NOT NULL DEFAULT ''")
            # Added in 0.19: the day a fixed-price deal ends.
            columns = {row[1] for row in conn.execute("PRAGMA table_info(tariff_periods)")}
            if "fixed_until" not in columns:
                conn.execute("ALTER TABLE tariff_periods ADD COLUMN fixed_until TEXT")
            # Added in 0.28: income that can be expected to carry on, apart from one-offs.
            columns = {row[1] for row in conn.execute("PRAGMA table_info(extra_income)")}
            if "regular" not in columns:
                conn.execute("ALTER TABLE extra_income ADD COLUMN regular INTEGER")
            _sort_income(conn)
            # Gas bills (0.39.0) were taken out again in 0.40.0.
            conn.execute("DROP TABLE IF EXISTS gas_bills")
            conn.execute("DELETE FROM meta WHERE key = 'gas'")
            conn.commit()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=30)
        conn.execute("PRAGMA synchronous = NORMAL")
        return conn

    # --- readings --------------------------------------------------------------------------

    def insert_readings(self, rows: Iterable[Row]) -> int:
        """Store readings, leaving any that already exist. Returns how many were new."""
        data = [(metric, _seconds(when), value) for when, metric, value in rows]
        # The earliest reading of each metric: if it falls in a half hour already summarised
        # (history brought in from Home Assistant, say), that summary is redone.
        earliest: dict[str, int] = {}
        for metric, seconds, _ in data:
            if seconds < earliest.get(metric, seconds + 1):
                earliest[metric] = seconds
        with closing(self._connect()) as conn, conn:
            before = conn.total_changes
            conn.executemany("INSERT OR IGNORE INTO readings VALUES (?, ?, ?)", data)
            added = conn.total_changes - before
            if added and earliest:
                conn.executemany(
                    "UPDATE half_hours_done SET until = ? WHERE metric = ? AND until > ?",
                    [(s - s % HALF_HOUR, m, s - s % HALF_HOUR) for m, s in earliest.items()],
                )
                # Readings for a time already past (history brought in after a break, say):
                # the days kept from then on are worked out again. Live readings, a
                # moment old, leave them be.
                oldest = min(earliest.values())
                if oldest < datetime.now(UTC).timestamp() - LATE_SECONDS and self._over(oldest):
                    _forget_days(conn, _when(oldest).date() - timedelta(days=1))
            return added

    # --- figures for whole days that are over ---------------------------------------------

    def day_figures(self, kind: str, version: str) -> dict[date, dict]:
        """The days kept for `kind`, worked out with `version`."""
        with closing(self._connect()) as conn:
            rows = conn.execute(
                "SELECT day, data FROM day_figures WHERE kind = ? AND version = ?", (kind, version)
            ).fetchall()
        return {date.fromisoformat(day): json.loads(data) for day, data in rows}

    def save_day_figures(self, kind: str, version: str, days: dict[date, dict]) -> None:
        """Keep these days' figures, replacing any for the same days, and drop any of this
        kind worked out with something else."""
        with closing(self._connect()) as conn, conn:
            conn.execute("DELETE FROM day_figures WHERE kind = ? AND version != ?", (kind, version))
            conn.executemany(
                "INSERT OR REPLACE INTO day_figures VALUES (?, ?, ?, ?)",
                [
                    (kind, day.isoformat(), version, json.dumps(row, default=str))
                    for day, row in days.items()
                ],
            )

    def _over(self, seconds: float) -> bool:
        """True when `seconds` falls in a local day that is over (before today's midnight).
        Figures kept for whole days only change for data in those days."""
        today = datetime.now(UTC).astimezone(self.zone).date()
        midnight = datetime.combine(today, datetime.min.time(), self.zone)
        return seconds < midnight.timestamp()

    def forget_days(self, since: date | None = None) -> None:
        """Forget the kept days from `since` on (all of them without it)."""
        with closing(self._connect()) as conn, conn:
            _forget_days(conn, since)

    def delete_before(self, metrics: list[str], before: datetime) -> int:
        """Remove all readings of these metrics older than `before`."""
        with closing(self._connect()) as conn, conn:
            start = conn.total_changes
            for metric in metrics:
                conn.execute(
                    "DELETE FROM readings WHERE metric = ? AND time < ?", (metric, _seconds(before))
                )
                # Summarised again from what is left, the next time it is asked for.
                conn.execute("DELETE FROM half_hours_done WHERE metric = ?", (metric,))
            removed = conn.total_changes - start
            _forget_days(conn)
            return removed

    def latest(self, metrics: list[str], since: datetime) -> dict[str, Sample]:
        """The most recent reading of each metric, ignoring anything older than `since`."""
        result: dict[str, Sample] = {}
        with closing(self._connect()) as conn:
            for metric in metrics:
                row = conn.execute(
                    "SELECT time, value FROM readings WHERE metric = ? AND time >= ? "
                    "ORDER BY time DESC LIMIT 1",
                    (metric, _seconds(since)),
                ).fetchone()
                if row:
                    result[metric] = (_when(row[0]), row[1])
        return result

    def series(
        self,
        metrics: list[str],
        since: datetime,
        bucket_seconds: int,
        until: datetime | None = None,
    ) -> dict[str, list]:
        """Average of each metric in every time bucket since `since` (and before `until`)."""
        end = _seconds(until) if until else LATEST_SECONDS
        result: dict[str, list] = {}
        with closing(self._connect()) as conn:
            for metric in metrics:
                rows = conn.execute(
                    "SELECT (time / ?) * ? AS bucket, avg(value) FROM readings "
                    "WHERE metric = ? AND time >= ? AND time < ? GROUP BY bucket ORDER BY bucket",
                    (bucket_seconds, bucket_seconds, metric, _seconds(since), end),
                ).fetchall()
                result[metric] = [(_when(bucket), value) for bucket, value in rows]
        return result

    def last_in_buckets(
        self, metrics: list[str], since: datetime, until: datetime, bucket_seconds: int
    ) -> dict[str, list[Sample]]:
        """The last reading of each metric in every time bucket between `since` and `until`.

        One reading per bucket is plenty for energy totals, and keeps this fast however
        often readings are collected. Half hours come from the kept summary (filled in
        first, where new readings have arrived); the half hour under way from the readings.
        """
        if bucket_seconds == HALF_HOUR:
            return self._half_hours(metrics, _seconds(since), _seconds(until))
        result: dict[str, list[Sample]] = {}
        with closing(self._connect()) as conn:
            for metric in metrics:
                # SQLite returns `value` from the same row as max(time).
                rows = conn.execute(
                    "SELECT max(time), value FROM readings "
                    "WHERE metric = ? AND time >= ? AND time <= ? GROUP BY time / ? ORDER BY 1",
                    (metric, _seconds(since), _seconds(until), bucket_seconds),
                ).fetchall()
                result[metric] = [(_when(t), value) for t, value in rows]
        return result

    def _half_hours(self, metrics: list[str], since: int, until: int) -> dict[str, list[Sample]]:
        """last_in_buckets for half hours, through the `half_hours` summary."""
        now = int(datetime.now(UTC).timestamp())
        finished = now - now % HALF_HOUR  # half hours before this are over
        result: dict[str, list[Sample]] = {}
        with closing(self._connect()) as conn, conn:
            for metric in metrics:
                row = conn.execute(
                    "SELECT until FROM half_hours_done WHERE metric = ?", (metric,)
                ).fetchone()
                done = row[0] if row else 0
                if done < finished:  # bring the summary up to date
                    conn.execute(
                        "DELETE FROM half_hours WHERE metric = ? AND bucket >= ?",
                        (metric, done // HALF_HOUR),
                    )
                    conn.execute(
                        "INSERT INTO half_hours SELECT metric, time / ?, max(time), value "
                        "FROM readings WHERE metric = ? AND time >= ? AND time < ? "
                        "GROUP BY time / ?",
                        (HALF_HOUR, metric, done, finished, HALF_HOUR),
                    )
                    conn.execute(
                        "INSERT INTO half_hours_done VALUES (?, ?) "
                        "ON CONFLICT (metric) DO UPDATE SET until = excluded.until",
                        (metric, finished),
                    )
                # The summary up to the half hour holding `until` (which may end part-way
                # through it), the readings themselves from there.
                split = min(finished, until - until % HALF_HOUR)
                # SQLite returns `value` from the same row as max(time).
                rows = conn.execute(
                    "SELECT time, value FROM half_hours WHERE metric = ? AND bucket >= ? "
                    "AND bucket < ? AND time >= ? AND time <= ? "
                    "UNION ALL "
                    "SELECT max(time), value FROM readings WHERE metric = ? AND time >= ? "
                    "AND time >= ? AND time <= ? GROUP BY time / ? ORDER BY 1",
                    (
                        metric,
                        since // HALF_HOUR,
                        split // HALF_HOUR,
                        since,
                        until,
                        metric,
                        split,
                        since,
                        until,
                        HALF_HOUR,
                    ),
                ).fetchall()
                result[metric] = [(_when(t), value) for t, value in rows if t is not None]
        return result

    def first_time(self, metric: str) -> datetime | None:
        with closing(self._connect()) as conn:
            row = conn.execute(
                "SELECT min(time) FROM readings WHERE metric = ?", (metric,)
            ).fetchone()
        return _when(row[0]) if row and row[0] is not None else None

    def minutes_with_readings(self, metrics: list[str], since: datetime) -> list[datetime]:
        """Every minute since `since` in which at least one reading was stored."""
        minutes: set[int] = set()
        with closing(self._connect()) as conn:
            for metric in metrics:
                minutes.update(
                    row[0]
                    for row in conn.execute(
                        "SELECT DISTINCT time / 60 FROM readings WHERE metric = ? AND time >= ?",
                        (metric, _seconds(since)),
                    )
                )
        return [_when(minute * 60) for minute in sorted(minutes)]

    def replace_hours(
        self, metric: str, hours: Iterable[datetime], rows: list[tuple[datetime, float]]
    ) -> int:
        """Put more detailed readings in place of those stored in these hours. Returns how
        many were stored."""
        with closing(self._connect()) as conn, conn:
            conn.executemany(
                "DELETE FROM readings WHERE metric = ? AND time >= ? AND time < ?",
                [(metric, _seconds(h), _seconds(h) + 3600) for h in hours],
            )
        return self.insert_readings((when, metric, value) for when, value in rows)

    def thin(self, metrics: list[str], older_than: datetime, keep_every_seconds: int = 300) -> int:
        """Keep only the last reading in each 5 minutes for readings older than `older_than`.

        Remembers how far it got, so each run only looks at newly aged readings.
        """
        with closing(self._connect()) as conn, conn:
            row = conn.execute("SELECT value FROM meta WHERE key = 'thinned_until'").fetchone()
            start, end = int(row[0]) if row else 0, _seconds(older_than)
            # Stop on a bucket boundary so no bucket is split across two runs.
            end -= end % keep_every_seconds
            if end <= start:
                return 0
            before = conn.total_changes
            for metric in metrics:
                conn.execute(
                    "DELETE FROM readings WHERE metric = :m AND time >= :a AND time < :b "
                    "AND time NOT IN (SELECT max(time) FROM readings WHERE metric = :m "
                    "AND time >= :a AND time < :b GROUP BY time / :every)",
                    {"m": metric, "a": start, "b": end, "every": keep_every_seconds},
                )
            conn.execute(
                "INSERT INTO meta VALUES ('thinned_until', ?) "
                "ON CONFLICT (key) DO UPDATE SET value = excluded.value",
                (str(end),),
            )
            return conn.total_changes - before - 1

    # --- plugs and appliances, by the hour ---------------------------------------------------

    def save_plug_hours(self, entity: str, hours: dict[int, float]) -> None:
        """Store kWh by hour, replacing those already there (the last was not over)."""
        with closing(self._connect()) as conn, conn:
            conn.executemany(
                "INSERT OR REPLACE INTO plug_hours VALUES (?, ?, ?)",
                [(entity, start, kwh) for start, kwh in hours.items()],
            )

    def plug_hours(self, entity: str, since: int = 0) -> list[tuple[int, float]]:
        with closing(self._connect()) as conn:
            return conn.execute(
                "SELECT time, kwh FROM plug_hours WHERE entity = ? AND time >= ? ORDER BY time",
                (entity, since),
            ).fetchall()

    def first_plug_hour(self, entity: str) -> int | None:
        with closing(self._connect()) as conn:
            query = "SELECT MIN(time) FROM plug_hours WHERE entity = ?"
            return conn.execute(query, (entity,)).fetchone()[0]

    def delete_older_than(self, cutoff: datetime) -> int:
        """Remove every reading older than `cutoff`, whichever metric it belongs to."""
        with closing(self._connect()) as conn, conn:
            before = conn.total_changes
            # One metric at a time, so each delete can use the (metric, time) index.
            metrics = [row[0] for row in conn.execute("SELECT DISTINCT metric FROM readings")]
            for metric in metrics:
                conn.execute(
                    "DELETE FROM readings WHERE metric = ? AND time < ?", (metric, _seconds(cutoff))
                )
            removed = conn.total_changes - before
            conn.execute(
                "DELETE FROM half_hours WHERE bucket < ?", (_seconds(cutoff) // HALF_HOUR,)
            )
            conn.execute("DELETE FROM day_figures WHERE day < ?", (cutoff.date().isoformat(),))
            conn.execute("DELETE FROM plug_hours WHERE time < ?", (_seconds(cutoff),))
            return removed

    def size_bytes(self) -> int:
        """Space the database takes on disk, including its write-ahead log."""
        files = (self.path, self.path.with_name(self.path.name + "-wal"))
        total = 0
        for f in files:
            # SQLite removes the -wal file at a checkpoint, which can happen between
            # listing it and reading its size: a file that has gone counts as nothing.
            try:
                total += f.stat().st_size
            except FileNotFoundError:
                pass
        return total

    # --- tariff periods ---------------------------------------------------------------------

    def tariff_rows(self) -> list[dict]:
        with closing(self._connect()) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute("SELECT * FROM tariff_periods ORDER BY effective_from").fetchall()
        return [
            {
                **dict(row),
                "effective_from": date.fromisoformat(row["effective_from"]),
                "import_bands": json.loads(row["import_bands"]),
            }
            for row in rows
        ]

    def save_tariff_row(self, row: dict) -> None:
        """Add a tariff period, or replace the one that starts on the same date."""
        with closing(self._connect()) as conn, conn:
            conn.execute(
                "INSERT OR REPLACE INTO tariff_periods (effective_from, name, export_p_per_kwh, "
                "standing_charge_p_per_day, vat_percent, import_bands, dynamic, fixed_until) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    row["effective_from"].isoformat(),
                    row["name"],
                    row["export_p_per_kwh"],
                    row["standing_charge_p_per_day"],
                    row["vat_percent"],
                    json.dumps(row["import_bands"]),
                    row.get("dynamic") or "",
                    row["fixed_until"].isoformat() if row.get("fixed_until") else None,
                ),
            )

    def delete_tariff_row(self, effective_from: date) -> bool:
        with closing(self._connect()) as conn, conn:
            before = conn.total_changes
            conn.execute(
                "DELETE FROM tariff_periods WHERE effective_from = ?", (effective_from.isoformat(),)
            )
            return conn.total_changes > before

    # --- published half-hourly prices --------------------------------------------------------

    def save_slot_prices(self, source: str, rows: Iterable[tuple[int, float]]) -> int:
        """Store prices, replacing any already held for the same half hours."""
        data = [(source, int(time), float(price)) for time, price in rows]
        with closing(self._connect()) as conn, conn:
            conn.executemany("INSERT OR REPLACE INTO slot_prices VALUES (?, ?, ?)", data)
            # Prices for half hours already past change what those days cost.
            past = [time for _, time, _ in data if time < datetime.now(UTC).timestamp()]
            # Only for days that are over: a price followed from Home Assistant is stored
            # as each half hour passes, and today's change no day that is kept.
            if past and self._over(min(past)):
                _forget_days(conn, _when(min(past)).date() - timedelta(days=1))
        return len(data)

    def slot_prices(self, source: str) -> dict[int, float]:
        with closing(self._connect()) as conn:
            rows = conn.execute(
                "SELECT time, price FROM slot_prices WHERE source = ?", (source,)
            ).fetchall()
        return dict(rows)

    def slot_price_range(self, source: str) -> tuple[int | None, int | None]:
        """The first and last half hour held for a source."""
        with closing(self._connect()) as conn:
            row = conn.execute(
                "SELECT min(time), max(time) FROM slot_prices WHERE source = ?", (source,)
            ).fetchone()
        return row[0], row[1]

    def delete_slot_prices_after(self, source: str, time: int) -> int:
        """Drop a source's prices for half hours starting after `time` (planned ones)."""
        with closing(self._connect()) as conn, conn:
            return conn.execute(
                "DELETE FROM slot_prices WHERE source = ? AND time > ?", (source, int(time))
            ).rowcount

    def delete_slot_prices_except(self, sources: Iterable[str]) -> int:
        """Drop prices no tariff uses any more."""
        keep = list(sources)
        marks = ",".join("?" * len(keep))
        with closing(self._connect()) as conn, conn:
            return conn.execute(
                f"DELETE FROM slot_prices WHERE source NOT IN ({marks})",  # noqa: S608
                keep,
            ).rowcount

    # --- notes ------------------------------------------------------------------------------

    def note_rows(self) -> list[dict]:
        with closing(self._connect()) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute("SELECT * FROM notes ORDER BY day DESC, id DESC").fetchall()
        return [dict(row) for row in rows]

    def save_note(self, day: date, text: str, row_id: int | None = None) -> int:
        with closing(self._connect()) as conn, conn:
            if row_id is not None:
                cursor = conn.execute(
                    "UPDATE notes SET day = ?, text = ? WHERE id = ?",
                    (day.isoformat(), text, row_id),
                )
                if cursor.rowcount:
                    return row_id
            return conn.execute(
                "INSERT INTO notes (day, text) VALUES (?, ?)", (day.isoformat(), text)
            ).lastrowid

    def delete_note(self, row_id: int) -> bool:
        with closing(self._connect()) as conn, conn:
            return conn.execute("DELETE FROM notes WHERE id = ?", (row_id,)).rowcount > 0

    # --- backing up and restoring what the user has entered ---------------------------------

    BACKED_UP = (
        "tariff_periods",
        "comparison_tariffs",
        "bills",
        "extra_income",
        "notes",
    )

    def dump(self) -> dict[str, list[dict]]:
        """Every row of the tables holding what the user has entered, as stored."""
        with closing(self._connect()) as conn:
            conn.row_factory = sqlite3.Row
            return {
                table: [dict(row) for row in conn.execute(f"SELECT * FROM {table}")]  # noqa: S608
                for table in self.BACKED_UP
            }

    def restore(
        self, tables: dict[str, list[dict]], settings: dict[str, str], unset: list[str]
    ) -> None:
        """Replace those tables and the given settings with a backup's contents.

        All or nothing: if any row cannot be stored, nothing is changed. Columns the backup
        has that this version does not know are ignored. Settings named in `unset` are
        removed, so they go back to their defaults.
        """
        with closing(self._connect()) as conn, conn:
            conn.executemany("DELETE FROM meta WHERE key = ?", [(key,) for key in unset])
            for table in self.BACKED_UP:
                if table not in tables:
                    continue  # a backup from before this table existed: leave it as it is
                known = [row[1] for row in conn.execute(f"PRAGMA table_info({table})")]
                conn.execute(f"DELETE FROM {table}")  # noqa: S608 - fixed table names
                for row in tables.get(table, []):
                    columns = [name for name in known if name in row]
                    conn.execute(
                        f"INSERT INTO {table} ({', '.join(columns)}) "  # noqa: S608
                        f"VALUES ({', '.join('?' * len(columns))})",
                        [row[name] for name in columns],
                    )
            for key, value in settings.items():
                conn.execute(
                    "INSERT INTO meta VALUES (?, ?) "
                    "ON CONFLICT (key) DO UPDATE SET value = excluded.value",
                    (key, value),
                )
            _sort_income(conn)  # entries from a backup made before income was sorted

    # --- small settings ---------------------------------------------------------------------

    def get_setting(self, key: str) -> str | None:
        with closing(self._connect()) as conn:
            row = conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return row[0] if row else None

    def delete_setting(self, key: str) -> None:
        with closing(self._connect()) as conn, conn:
            conn.execute("DELETE FROM meta WHERE key = ?", (key,))

    def set_setting(self, key: str, value: str) -> None:
        with closing(self._connect()) as conn, conn:
            conn.execute(
                "INSERT INTO meta VALUES (?, ?) "
                "ON CONFLICT (key) DO UPDATE SET value = excluded.value",
                (key, value),
            )

    # --- tariffs to compare against ----------------------------------------------------------

    def comparison_rows(self) -> list[dict]:
        with closing(self._connect()) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute("SELECT * FROM comparison_tariffs ORDER BY id").fetchall()
        return [{**dict(row), "import_bands": json.loads(row["import_bands"])} for row in rows]

    def save_comparison_row(self, row: dict, row_id: int | None = None) -> int:
        """Add a tariff to compare against, or replace the one with this id."""
        values = (
            row["name"],
            row["export_p_per_kwh"],
            row["standing_charge_p_per_day"],
            row["vat_percent"],
            json.dumps(row["import_bands"]),
            row.get("dynamic") or "",
        )
        with closing(self._connect()) as conn, conn:
            if row_id is not None:
                cursor = conn.execute(
                    "UPDATE comparison_tariffs SET name = ?, export_p_per_kwh = ?, "
                    "standing_charge_p_per_day = ?, vat_percent = ?, import_bands = ?, "
                    "dynamic = ? WHERE id = ?",
                    (*values, row_id),
                )
                if cursor.rowcount:
                    return row_id
            cursor = conn.execute(
                "INSERT INTO comparison_tariffs (name, export_p_per_kwh, "
                "standing_charge_p_per_day, vat_percent, import_bands, dynamic) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                values,
            )
            return cursor.lastrowid

    def delete_comparison_row(self, row_id: int) -> bool:
        with closing(self._connect()) as conn, conn:
            return (
                conn.execute("DELETE FROM comparison_tariffs WHERE id = ?", (row_id,)).rowcount > 0
            )

    # --- extra income ------------------------------------------------------------------------

    def income_rows(self) -> list[dict]:
        """Every entry that has not been removed, newest first."""
        with closing(self._connect()) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                "SELECT * FROM extra_income WHERE hidden = 0 ORDER BY day DESC, id DESC"
            ).fetchall()
        return [
            {
                **dict(row),
                "estimated": bool(row["estimated"]),
                "regular": bool(row["regular"]),
                "event_start": _when(row["event_start"]) if row["event_start"] else None,
                "event_end": _when(row["event_end"]) if row["event_end"] else None,
            }
            for row in rows
        ]

    def save_income(
        self,
        day: date,
        description: str,
        amount: float,
        row_id: int | None,
        regular: bool | None = None,
    ) -> int:
        """Add an entry typed in by hand, or correct an existing one (which stops it being
        an estimate). `regular`: whether it can be expected to carry on; None to tell from
        the description."""
        flag = None if regular is None else int(regular)
        with closing(self._connect()) as conn, conn:
            if row_id is not None:
                cursor = conn.execute(
                    "UPDATE extra_income SET day = ?, description = ?, amount_gbp = ?, "
                    "estimated = 0, regular = ? WHERE id = ? AND hidden = 0",
                    (day.isoformat(), description, amount, flag, row_id),
                )
                if cursor.rowcount:
                    _sort_income(conn)
                    return row_id
            cursor = conn.execute(
                "INSERT INTO extra_income (day, description, amount_gbp, regular) "
                "VALUES (?, ?, ?, ?)",
                (day.isoformat(), description, amount, flag),
            )
            _sort_income(conn)
            return cursor.lastrowid

    def remove_income(self, row_id: int) -> bool:
        """Remove an entry. A recorded event is hidden, not deleted, so that the sensor
        still showing it does not bring it straight back."""
        with closing(self._connect()) as conn, conn:
            hidden = conn.execute(
                "UPDATE extra_income SET hidden = 1 WHERE id = ? AND source != 'manual'", (row_id,)
            ).rowcount
            deleted = conn.execute(
                "DELETE FROM extra_income WHERE id = ? AND source = 'manual'", (row_id,)
            ).rowcount
            return bool(hidden or deleted)

    def add_event(self, start: datetime, end: datetime, day: date, source: str = "axle") -> bool:
        """Record a grid event on the given local date. Returns False if already known."""
        with closing(self._connect()) as conn, conn:
            cursor = conn.execute(
                "INSERT OR IGNORE INTO extra_income (day, description, source, event_start, "
                "event_end, estimated, regular) VALUES (?, ?, ?, ?, ?, 1, 1)",
                (
                    day.isoformat(),
                    "Axle export event",
                    source,
                    _seconds(start),
                    _seconds(end),
                ),
            )
            return cursor.rowcount > 0

    def unsettled_events(self, ended_before: datetime) -> list[dict]:
        with closing(self._connect()) as conn:
            rows = conn.execute(
                "SELECT id, event_start, event_end FROM extra_income "
                "WHERE source != 'manual' AND amount_gbp IS NULL AND hidden = 0 AND event_end <= ?",
                (_seconds(ended_before),),
            ).fetchall()
        return [{"id": r[0], "event_start": _when(r[1]), "event_end": _when(r[2])} for r in rows]

    def settle_event(self, row_id: int, kwh: float | None, amount: float) -> None:
        with closing(self._connect()) as conn, conn:
            conn.execute(
                "UPDATE extra_income SET kwh = ?, amount_gbp = ? "
                "WHERE id = ? AND amount_gbp IS NULL",
                (kwh, amount, row_id),
            )

    # --- bills entered for checking -------------------------------------------------------------

    def bill_rows(self) -> list[dict]:
        with closing(self._connect()) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute("SELECT * FROM bills ORDER BY first_day DESC, id DESC").fetchall()
        return [dict(row) for row in rows]

    def save_bill(self, row: dict, row_id: int | None = None) -> int:
        values = (
            row["first_day"].isoformat(),
            row["last_day"].isoformat(),
            row["import_kwh"],
            row["charge_gbp"],
            row["export_kwh"],
            row["export_gbp"],
        )
        with closing(self._connect()) as conn, conn:
            if row_id is not None:
                cursor = conn.execute(
                    "UPDATE bills SET first_day = ?, last_day = ?, import_kwh = ?, charge_gbp = ?, "
                    "export_kwh = ?, export_gbp = ? WHERE id = ?",
                    (*values, row_id),
                )
                if cursor.rowcount:
                    return row_id
            cursor = conn.execute(
                "INSERT INTO bills (first_day, last_day, import_kwh, charge_gbp, export_kwh, "
                "export_gbp) VALUES (?, ?, ?, ?, ?, ?)",
                values,
            )
            return cursor.lastrowid

    def delete_bill(self, row_id: int) -> bool:
        with closing(self._connect()) as conn, conn:
            return conn.execute("DELETE FROM bills WHERE id = ?", (row_id,)).rowcount > 0
