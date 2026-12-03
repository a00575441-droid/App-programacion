"""Registro local de trayectos e incidentes de LlegaBien."""

from collections import defaultdict
from contextlib import closing, contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
import re
import sqlite3

from src.core import journey_actions


DIRECTIONS = ("ida", "vuelta")
TRANSPORTS = ("transporte_empresa", "autobus", "auto", "otro")
INCIDENT_KINDS = ("accidente", "averia", "bloqueo", "otro")
REVIEW_STATUSES = ("en_revision", "atendido")

_MAX_TRIP_AGE = timedelta(hours=4)
_LOCATION_RETENTION = timedelta(hours=24)
_HISTORY_RETENTION = timedelta(days=30)
_INCIDENT_POSITION_AGE = timedelta(minutes=2)
_METRICS_DAYS = 7
_MAX_POINTS = 360
_MAX_RECENT = 30
_WORKER_ID = re.compile(r"[a-zA-Z0-9_-]{1,64}\Z")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS journey (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    worker TEXT NOT NULL,
    direction TEXT NOT NULL CHECK (direction IN ('ida', 'vuelta')),
    transport TEXT NOT NULL CHECK (transport IN ('transporte_empresa', 'autobus', 'auto', 'otro')),
    status TEXT NOT NULL CHECK (status IN ('activo', 'finalizado', 'sin_cierre')),
    started_at TEXT NOT NULL,
    ended_at TEXT,
    review_status TEXT CHECK (review_status IN ('pendiente', 'en_revision', 'atendido')),
    review_note TEXT,
    reviewed_at TEXT,
    first_reviewed_at TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS one_active_journey_per_worker
    ON journey (worker) WHERE status = 'activo';
CREATE INDEX IF NOT EXISTS journey_started ON journey (started_at);

CREATE TABLE IF NOT EXISTS journey_point (
    id INTEGER PRIMARY KEY,
    journey_id INTEGER NOT NULL REFERENCES journey (id) ON DELETE CASCADE,
    lat REAL NOT NULL,
    lon REAL NOT NULL,
    accuracy REAL NOT NULL,
    simulated INTEGER NOT NULL CHECK (simulated IN (0, 1)),
    recorded_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS points_by_journey ON journey_point (journey_id, id);
CREATE INDEX IF NOT EXISTS points_by_age ON journey_point (recorded_at);

CREATE TABLE IF NOT EXISTS journey_incident (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    journey_id INTEGER NOT NULL REFERENCES journey (id) ON DELETE CASCADE,
    kind TEXT NOT NULL CHECK (kind IN ('accidente', 'averia', 'bloqueo', 'otro')),
    note TEXT NOT NULL,
    lat REAL,
    lon REAL,
    accuracy REAL,
    simulated INTEGER,
    position_at TEXT,
    recorded_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS incidents_by_journey ON journey_incident (journey_id, id);
CREATE INDEX IF NOT EXISTS incidents_by_position_age ON journey_incident (position_at)
    WHERE position_at IS NOT NULL;
"""


def _timestamp(instant):
    return instant.isoformat(timespec="microseconds")


def _worker_id(worker):
    if not isinstance(worker, str) or _WORKER_ID.fullmatch(worker) is None:
        raise ValueError("Identificador de trabajador inválido.")
    return worker


def _number(value, minimum, maximum, label):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{label} inválida.")
    if not minimum <= value <= maximum:
        raise ValueError(f"{label} fuera de rango.")
    return value


def _journey_id(journey_id):
    if type(journey_id) is not int or not 0 < journey_id <= 2**63 - 1:
        raise ValueError("Identificador de trayecto inválido.")
    return journey_id


def _note(note):
    if not isinstance(note, str) or "\x00" in note or len(note.strip()) > 280:
        raise ValueError("La nota debe tener hasta 280 caracteres.")
    return note.strip()


def _public_point(row):
    point = dict(row)
    point["simulated"] = bool(point["simulated"])
    return point


def _public_incident(row):
    incident = dict(row)
    if incident["position_at"] is not None:
        incident["simulated"] = bool(incident["simulated"])
    else:
        for key in ("lat", "lon", "accuracy", "simulated", "position_at"):
            incident.pop(key)
    return incident


def _mean_duration(rows):
    minutes = [
        (datetime.fromisoformat(row["ended_at"]) - datetime.fromisoformat(row["started_at"]))
        .total_seconds() / 60
        for row in rows if row["status"] == "finalizado"
    ]
    return round(sum(minutes) / len(minutes), 1) if minutes else None


def _group_stats(rows):
    return {
        "trip_count": len(rows),
        "incident_count": sum(row["incident_count"] for row in rows),
        "average_duration_min": _mean_duration(rows),
    }


def _mean_first_response(rows):
    response_times = [
        (datetime.fromisoformat(row["first_reviewed_at"]) - datetime.fromisoformat(row["first_incident_at"]))
        .total_seconds() / 60
        for row in rows if row["first_reviewed_at"] is not None and row["first_incident_at"] is not None
    ]
    return round(sum(response_times) / len(response_times), 1) if response_times else None


class JourneyStore:
    """Persiste los trayectos en un archivo SQLite y serializa operaciones concurrentes."""

    def __init__(self, db_path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as connection:
            with connection:
                connection.executescript("BEGIN IMMEDIATE;" + _SCHEMA + journey_actions.SCHEMA)
                journey_actions.migrate(connection)

    def _connect(self):
        connection = sqlite3.connect(self.db_path, timeout=5, isolation_level=None)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA secure_delete = ON")
        return connection

    @contextmanager
    def _transaction(self):
        with closing(self._connect()) as connection:
            with connection:
                connection.execute("BEGIN IMMEDIATE")
                now = datetime.now(timezone.utc)
                self._prune(connection, now)
                yield connection, now

    @staticmethod
    def _prune(connection, now):
        journey_actions.archive_closed_windows(connection, now)
        connection.execute(
            """UPDATE journey SET status = 'sin_cierre', ended_at = ?
               WHERE status = 'activo' AND started_at <= ?""",
            (_timestamp(now), _timestamp(now - _MAX_TRIP_AGE)),
        )
        location_cutoff = _timestamp(now - _LOCATION_RETENTION)
        connection.execute("DELETE FROM journey_point WHERE recorded_at <= ?", (location_cutoff,))
        connection.execute(
            """UPDATE journey_incident
               SET lat = NULL, lon = NULL, accuracy = NULL, simulated = NULL, position_at = NULL
               WHERE position_at <= ?""",
            (location_cutoff,),
        )
        connection.execute(
            "DELETE FROM journey WHERE started_at <= ?", (_timestamp(now - _HISTORY_RETENTION),)
        )

    @staticmethod
    def _active_journey(connection, worker):
        return connection.execute(
            "SELECT * FROM journey WHERE worker = ? AND status = 'activo'", (worker,)
        ).fetchone()

    def _require_active(self, connection, worker, journey_id):
        if journey_id is not None:
            _journey_id(journey_id)
        journey = self._active_journey(connection, worker)
        if journey is None:
            raise ValueError("El trabajador no tiene un trayecto activo.")
        if journey_id is not None and journey["id"] != journey_id:
            raise ValueError("Ese trayecto ya terminó. Actualiza la vista antes de continuar.")
        return journey

    @staticmethod
    def _get(connection, journey_id):
        return connection.execute("SELECT * FROM journey WHERE id = ?", (journey_id,)).fetchone()

    @staticmethod
    def _public_journey(connection, row):
        journey = dict(row)
        journey["points"] = [
            _public_point(point)
            for point in connection.execute(
                """SELECT lat, lon, accuracy, simulated, recorded_at
                   FROM journey_point WHERE journey_id = ? ORDER BY id""",
                (row["id"],),
            )
        ]
        journey["incidents"] = [
            _public_incident(incident)
            for incident in connection.execute(
                """SELECT id, kind, note, lat, lon, accuracy, simulated, position_at, recorded_at
                   FROM journey_incident WHERE journey_id = ? ORDER BY id""",
                (row["id"],),
            )
        ]
        return journey

    def start(self, worker, direction, transport, *, route="", stop="", shift=""):
        worker = _worker_id(worker)
        if direction not in DIRECTIONS:
            raise ValueError("Elige ida o vuelta.")
        if transport not in TRANSPORTS:
            raise ValueError("Elige un medio de transporte válido.")
        route, stop, shift = journey_actions.scope_fields(route, stop, shift)
        with self._transaction() as (connection, now):
            active = self._active_journey(connection, worker)
            if active is not None:
                changed_scope = any(
                    value and journey_actions.scope_key(value) != journey_actions.scope_key(active[field])
                    for field, value in (("route", route), ("stop", stop), ("shift", shift))
                )
                if active["direction"] != direction or active["transport"] != transport or changed_scope:
                    raise ValueError("Finaliza el trayecto activo antes de iniciar otro.")
                return self._public_journey(connection, active)
            cursor = connection.execute(
                """INSERT INTO journey (worker, direction, transport, status, started_at, route, stop, shift)
                   VALUES (?, ?, ?, 'activo', ?, ?, ?, ?)""",
                (worker, direction, transport, _timestamp(now), route, stop, shift),
            )
            return self._public_journey(connection, self._get(connection, cursor.lastrowid))

    def current(self, worker):
        worker = _worker_id(worker)
        with self._transaction() as (connection, _):
            active = self._active_journey(connection, worker)
            return self._public_journey(connection, active) if active is not None else None

    def position(self, worker, lat, lon, accuracy, simulated=False, *, journey_id=None):
        worker = _worker_id(worker)
        lat = round(_number(lat, -90, 90, "Latitud"), 4)
        lon = round(_number(lon, -180, 180, "Longitud"), 4)
        accuracy = round(_number(accuracy, 0, 1_000_000, "Precisión"), 1)
        if not isinstance(simulated, bool):
            raise ValueError("El origen de la ubicación es inválido.")
        with self._transaction() as (connection, now):
            journey = self._require_active(connection, worker, journey_id)
            connection.execute(
                """INSERT INTO journey_point (journey_id, lat, lon, accuracy, simulated, recorded_at)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (journey["id"], lat, lon, accuracy, int(simulated), _timestamp(now)),
            )
            connection.execute(
                """DELETE FROM journey_point WHERE id IN (
                       SELECT id FROM journey_point WHERE journey_id = ?
                       ORDER BY id DESC LIMIT -1 OFFSET ?
                   )""",
                (journey["id"], _MAX_POINTS),
            )
            return self._public_journey(connection, journey)

    def incident(self, worker, kind, note, *, journey_id=None):
        worker = _worker_id(worker)
        if kind not in INCIDENT_KINDS:
            raise ValueError("Elige un tipo de incidente válido.")
        note = _note(note)
        with self._transaction() as (connection, now):
            journey = self._require_active(connection, worker, journey_id)
            point = connection.execute(
                """SELECT lat, lon, accuracy, simulated, recorded_at FROM journey_point
                   WHERE journey_id = ? AND recorded_at >= ? ORDER BY id DESC LIMIT 1""",
                (journey["id"], _timestamp(now - _INCIDENT_POSITION_AGE)),
            ).fetchone()
            coordinates = tuple(point) if point is not None else (None, None, None, None, None)
            connection.execute(
                """INSERT INTO journey_incident
                   (journey_id, kind, note, recorded_at, lat, lon, accuracy, simulated, position_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (journey["id"], kind, note, _timestamp(now), *coordinates),
            )
            connection.execute("UPDATE journey SET review_status = 'pendiente' WHERE id = ?", (journey["id"],))
            return self._public_journey(connection, self._get(connection, journey["id"]))

    def finish(self, worker, *, journey_id=None, feedback=None, wait_minutes=None):
        worker = _worker_id(worker)
        feedback, wait_minutes = journey_actions.survey_values(feedback, wait_minutes)
        with self._transaction() as (connection, now):
            if journey_id is not None:
                previous = self._get(connection, _journey_id(journey_id))
                if previous is not None and previous["worker"] == worker and previous["status"] == "finalizado":
                    return self._public_journey(connection, previous)
            journey = self._require_active(connection, worker, journey_id)
            connection.execute(
                """UPDATE journey SET status = 'finalizado', ended_at = ?, feedback = ?, wait_minutes = ?
                   WHERE id = ?""",
                (_timestamp(now), feedback, wait_minutes, journey["id"]),
            )
            return self._public_journey(connection, self._get(connection, journey["id"]))

    def review(self, journey_id, status, note):
        _journey_id(journey_id)
        if status not in REVIEW_STATUSES:
            raise ValueError("Elige un estado de revisión válido.")
        note = _note(note)
        with self._transaction() as (connection, now):
            journey = self._get(connection, journey_id)
            if journey is None or journey["review_status"] is None:
                raise ValueError("El trayecto no tiene incidentes para revisar.")
            reviewed_at = _timestamp(now)
            connection.execute(
                """UPDATE journey SET review_status = ?, review_note = ?, reviewed_at = ?,
                          first_reviewed_at = COALESCE(first_reviewed_at, ?) WHERE id = ?""",
                (status, note, reviewed_at, reviewed_at, journey_id),
            )
            return self._public_journey(connection, self._get(connection, journey_id))

    def overview(self):
        with self._transaction() as (connection, now):
            active = connection.execute(
                "SELECT * FROM journey WHERE status = 'activo' ORDER BY started_at DESC, id DESC"
            ).fetchall()
            recent = connection.execute(
                """SELECT * FROM journey WHERE status != 'activo'
                   ORDER BY ended_at DESC, id DESC LIMIT ?""",
                (_MAX_RECENT,),
            ).fetchall()
            metric_rows = connection.execute(
                """SELECT j.direction, j.transport, j.status, j.started_at, j.ended_at, j.review_status,
                          j.first_reviewed_at, COUNT(i.id) AS incident_count, MIN(i.recorded_at) AS first_incident_at
                   FROM journey j LEFT JOIN journey_incident i ON i.journey_id = j.id
                   WHERE j.started_at >= ? GROUP BY j.id""",
                (_timestamp(now - timedelta(days=_METRICS_DAYS)),),
            ).fetchall()
            return {
                "active": [self._public_journey(connection, row) for row in active],
                "recent": [self._public_journey(connection, row) for row in recent],
                "stats": self._stats(metric_rows, len(active)),
            }

    def action_overview(self):
        with self._transaction() as (connection, now):
            return journey_actions.action_overview(connection, now)

    def create_action(self, data):
        with self._transaction() as (connection, now):
            return journey_actions.create_action(connection, now, data)

    def update_action(self, data):
        with self._transaction() as (connection, now):
            return journey_actions.update_action(connection, now, data)

    @staticmethod
    def _stats(rows, active_count):
        by_direction = defaultdict(list)
        by_transport = defaultdict(list)
        by_segment = defaultdict(list)
        for row in rows:
            direction, transport = row["direction"], row["transport"]
            by_direction[direction].append(row)
            by_transport[transport].append(row)
            by_segment[direction, transport].append(row)
        return {
            "window_days": _METRICS_DAYS,
            "active_count": active_count,
            "completed_count": sum(row["status"] == "finalizado" for row in rows),
            "expired_count": sum(row["status"] == "sin_cierre" for row in rows),
            "incident_count": sum(row["incident_count"] for row in rows),
            "open_incident_count": sum(
                row["incident_count"] for row in rows if row["review_status"] != "atendido"
            ),
            "average_duration_min": _mean_duration(rows),
            "average_first_response_min": _mean_first_response(rows),
            "by_direction": [
                {"key": key, **_group_stats(by_direction[key])} for key in DIRECTIONS
            ],
            "by_transport": [
                {"key": key, **_group_stats(by_transport[key])} for key in TRANSPORTS
            ],
            "by_segment": [
                {"direction": direction, "transport": transport, **_group_stats(group)}
                for (direction, transport), group in sorted(by_segment.items())
            ],
        }
