"""Arrival survey and before/after measurements for the local action plan."""

from collections import Counter
from datetime import date, datetime, timedelta
import json
import unicodedata


FEEDBACK_OPTIONS = ("todo_bien", "espera_larga", "parada_insegura", "no_paso")
WINDOW_DAYS = 14
_WINDOW = timedelta(days=WINDOW_DAYS)
_SCOPE_FIELDS = ("route", "stop", "shift")

SCHEMA = """
CREATE TABLE IF NOT EXISTS journey_action (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    direction TEXT NOT NULL CHECK (direction IN ('', 'ida', 'vuelta')),
    route TEXT NOT NULL,
    stop TEXT NOT NULL,
    stop_after TEXT NOT NULL DEFAULT '',
    shift TEXT NOT NULL,
    owner TEXT NOT NULL,
    due_date TEXT NOT NULL,
    measure TEXT NOT NULL,
    cost_mxn REAL,
    status TEXT NOT NULL CHECK (status IN ('pendiente', 'en_curso', 'evaluada')),
    created_at TEXT NOT NULL,
    applied_at TEXT,
    evaluated_at TEXT,
    outcome TEXT NOT NULL DEFAULT '',
    before_json TEXT,
    after_json TEXT
);
CREATE INDEX IF NOT EXISTS action_observation_windows ON journey_action (applied_at)
    WHERE status = 'en_curso' AND after_json IS NULL;
CREATE INDEX IF NOT EXISTS journey_confirmed_arrival ON journey (ended_at)
    WHERE status = 'finalizado';
"""


def migrate(connection):
    columns = {row["name"] for row in connection.execute("PRAGMA table_info(journey)")}
    additions = {
        "first_reviewed_at": "TEXT",
        "route": "TEXT NOT NULL DEFAULT ''",
        "stop": "TEXT NOT NULL DEFAULT ''",
        "shift": "TEXT NOT NULL DEFAULT ''",
        "feedback": "TEXT CHECK (feedback IN ('todo_bien', 'espera_larga', 'parada_insegura', 'no_paso'))",
        "wait_minutes": "INTEGER CHECK (wait_minutes BETWEEN 0 AND 180)",
    }
    for column, definition in additions.items():
        if column not in columns:
            connection.execute(f"ALTER TABLE journey ADD COLUMN {column} {definition}")
    action_columns = {row["name"] for row in connection.execute("PRAGMA table_info(journey_action)")}
    if "stop_after" not in action_columns:
        connection.execute("ALTER TABLE journey_action ADD COLUMN stop_after TEXT NOT NULL DEFAULT ''")


def _timestamp(instant):
    return instant.isoformat(timespec="microseconds")


def _text(value, label, limit, required=False):
    if not isinstance(value, str) or "\x00" in value:
        raise ValueError(f"{label}: escribe un texto válido.")
    value = " ".join(value.split())
    if required and not value:
        raise ValueError(f"{label}: completa este campo.")
    if len(value) > limit:
        raise ValueError(f"{label}: máximo {limit} caracteres.")
    return value


def scope_fields(route, stop, shift, *, require_route=False):
    return (
        _text(route, "Ruta", 80, require_route),
        _text(stop, "Parada", 80),
        _text(shift, "Turno", 80),
    )


def scope_key(value):
    return unicodedata.normalize("NFC", value).casefold()


def survey_values(feedback, wait_minutes):
    if feedback in (None, ""):
        feedback = None
    elif feedback not in FEEDBACK_OPTIONS:
        raise ValueError("Elige una respuesta válida para la encuesta.")
    if wait_minutes is not None and (type(wait_minutes) is not int or not 0 <= wait_minutes <= 180):
        raise ValueError("La espera debe indicarse en minutos enteros entre 0 y 180.")
    return feedback, wait_minutes


def _valid_cost(value):
    if value is None:
        return None
    if type(value) not in (int, float) or not 0 <= value <= 1_000_000_000:
        raise ValueError("Escribe un costo válido en pesos mexicanos.")
    return round(value, 2)


def _due_date(value):
    if not isinstance(value, str):
        raise ValueError("Elige una fecha límite válida.")
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        raise ValueError("Elige una fecha límite válida.") from None
    if parsed.isoformat() != value:
        raise ValueError("Elige una fecha límite válida.")
    return value


def _matches_scope(action, trip):
    return (not action["direction"] or action["direction"] == trip["direction"]) and all(
        not action[field] or scope_key(action[field]) == scope_key(trip[field])
        for field in _SCOPE_FIELDS
    )


def _measure_period(connection, action, start, end):
    from_at, to_at = _timestamp(start), _timestamp(end)
    matching = [
        row for row in connection.execute(
            """SELECT j.direction, j.route, j.stop, j.shift, j.status, j.ended_at, j.feedback,
                      j.wait_minutes, COUNT(i.id) AS incident_count
               FROM journey j LEFT JOIN journey_incident i ON i.journey_id = j.id AND i.recorded_at < ?
               WHERE j.started_at >= ? AND j.started_at < ? GROUP BY j.id""",
            (to_at, from_at, to_at),
        ) if _matches_scope(action, row)
    ]
    arrivals = [row for row in matching if row["status"] == "finalizado" and row["ended_at"] < to_at]
    answers = [row["feedback"] for row in arrivals if row["feedback"] is not None]
    waits = [row["wait_minutes"] for row in arrivals if row["wait_minutes"] is not None]
    return {
        "from_at": from_at, "to_at": to_at,
        "trips": len(matching), "completed": len(arrivals), "responses": len(answers),
        "issues": sum(answer != "todo_bien" for answer in answers),
        "incidents": sum(row["incident_count"] for row in matching),
        "average_wait_min": round(sum(waits) / len(waits), 1) if waits else None,
        "wait_samples": len(waits),
    }


def _after_period(connection, action, now):
    applied = datetime.fromisoformat(action["applied_at"])
    scope = dict(action, stop=action["stop_after"] or action["stop"])
    return _measure_period(connection, scope, applied, min(now, applied + _WINDOW))


def archive_closed_windows(connection, now):
    for action in connection.execute(
        """SELECT * FROM journey_action WHERE status = 'en_curso' AND after_json IS NULL AND applied_at <= ?""",
        (_timestamp(now - _WINDOW),),
    ).fetchall():
        summary = _after_period(connection, action, now)
        connection.execute("UPDATE journey_action SET after_json = ? WHERE id = ?", (json.dumps(summary), action["id"]))


def _public_action(connection, row, now):
    action = dict(row)
    before_json = action.pop("before_json")
    after_json = action.pop("after_json")
    action["comparison"] = None if before_json is None else {
        "before": json.loads(before_json),
        "after": json.loads(after_json) if after_json is not None else _after_period(connection, row, now),
    }
    return action


def _arrival_groups(connection, now):
    groups = {}
    for trip in connection.execute(
        """SELECT direction, route, stop, shift, feedback FROM journey
           WHERE status = 'finalizado' AND ended_at >= ? AND route != ''
           ORDER BY ended_at DESC, id DESC""",
        (_timestamp(now - _WINDOW),),
    ):
        direction = trip["direction"]
        scope = tuple(trip[field] for field in _SCOPE_FIELDS)
        key = (direction, *(scope_key(value) for value in scope))
        group = groups.setdefault(key, {
            "direction": direction, **dict(zip(_SCOPE_FIELDS, scope)), "trips": 0, "answers": Counter(),
        })
        group["trips"] += 1
        if trip["feedback"] is not None:
            group["answers"][trip["feedback"]] += 1
    results = []
    for group in groups.values():
        answers = group.pop("answers")
        if answers:
            results.append({
                **group, "responses": answers.total(), "issues": answers.total() - answers["todo_bien"],
                "issue_counts": {code: answers[code] for code in FEEDBACK_OPTIONS},
            })
    return sorted(results, key=lambda group: (-group["issues"], -group["responses"], group["route"]))


def action_overview(connection, now):
    actions = connection.execute("SELECT * FROM journey_action ORDER BY created_at DESC, id DESC").fetchall()
    return {"window_days": WINDOW_DAYS, "groups": _arrival_groups(connection, now),
            "actions": [_public_action(connection, action, now) for action in actions]}


def _get_action(connection, action_id):
    if type(action_id) is not int or not 0 < action_id <= 2**63 - 1:
        raise ValueError("Identificador de acción inválido.")
    action = connection.execute("SELECT * FROM journey_action WHERE id = ?", (action_id,)).fetchone()
    if action is None:
        raise ValueError("La acción ya no está disponible.")
    return action


def create_action(connection, now, data):
    title = _text(data.get("title"), "Título", 100, required=True)
    direction = data.get("direction", "")
    if direction not in ("", "ida", "vuelta"):
        raise ValueError("Elige un sentido válido.")
    route, stop, shift = scope_fields(*(data.get(field, "") for field in _SCOPE_FIELDS), require_route=True)
    stop_after = _text(data.get("stop_after", ""), "Parada nueva", 80)
    if stop_after and not stop:
        raise ValueError("Indica la parada actual para comparar con la nueva.")
    owner = _text(data.get("owner"), "Responsable", 80, required=True)
    due = _due_date(data.get("due_date"))
    measure = _text(data.get("measure"), "Medida", 500, required=True)
    cost = _valid_cost(data.get("cost_mxn"))
    cursor = connection.execute(
        """INSERT INTO journey_action (title, direction, route, stop, stop_after, shift, owner, due_date, measure,
                                       cost_mxn, status, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pendiente', ?)""",
        (title, direction, route, stop, stop_after, shift, owner, due, measure, cost, _timestamp(now)),
    )
    return _public_action(connection, _get_action(connection, cursor.lastrowid), now)


def update_action(connection, now, data):
    action = _get_action(connection, data.get("action_id"))
    status = data.get("status")
    if status not in ("en_curso", "evaluada"):
        raise ValueError("Elige un estado de acción válido.")
    if (action["status"], status) in (("pendiente", "evaluada"), ("evaluada", "en_curso")):
        raise ValueError("Primero aplica la medida y después registra su evaluación.")

    cost = _valid_cost(data.get("cost_mxn", action["cost_mxn"]))
    outcome = _text(data.get("outcome", action["outcome"]), "Resultado", 500)
    applied, evaluated = action["applied_at"], action["evaluated_at"]
    before_json, after_json = action["before_json"], action["after_json"]
    if status == "en_curso" and applied is None:
        applied = _timestamp(now)
        before_json = json.dumps(_measure_period(connection, action, now - _WINDOW, now))
    if status == "evaluada" and evaluated is None:
        evaluated = _timestamp(now)
        if after_json is None:
            after_json = json.dumps(_after_period(connection, action, now))
    connection.execute(
        """UPDATE journey_action SET status = ?, cost_mxn = ?, outcome = ?, applied_at = ?, evaluated_at = ?,
                                     before_json = ?, after_json = ? WHERE id = ?""",
        (status, cost, outcome, applied, evaluated, before_json, after_json, action["id"]),
    )
    return _public_action(connection, _get_action(connection, action["id"]), now)
