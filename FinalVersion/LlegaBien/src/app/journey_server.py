"""Serve the local LlegaBien journey demo and separate worker and HR access."""

from dataclasses import dataclass
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from secrets import token_urlsafe
from sqlite3 import Error as DatabaseError
from threading import Lock, Thread
from time import monotonic

from src.core.journey_store import JourneyStore


DEMO_WORKERS = {"demo-01": "Ana Pérez", "demo-02": "Luis Torres", "demo-03": "María López"}
ASSETS = Path(__file__).with_name("journey_web")
PAGES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/styles.css": ("styles.css", "text/css; charset=utf-8"),
}
MAX_BODY_BYTES = 4096
SESSION_SECONDS = 8 * 60 * 60
GET_ROLES = {"/api/session": None, "/api/current": "worker", "/api/overview": "rh", "/api/actions": "rh"}
WORKER_ACTIONS = {"/api/start", "/api/location", "/api/position", "/api/incident", "/api/finish"}
HR_ACTIONS = {"/api/review", "/api/action", "/api/action-status"}


@dataclass(frozen=True)
class Session:
    role: str
    name: str
    worker: str | None
    expires: float


class JourneyMonitor(ThreadingHTTPServer):
    """A loopback-only demo server. The desktop app creates each access link."""

    def __init__(self, db_path):
        self.store = JourneyStore(db_path)
        self.sessions = {}
        self.sharing = {}
        self.lock = Lock()
        super().__init__(("127.0.0.1", 0), JourneyHandler)
        self.host = f"127.0.0.1:{self.server_port}"
        self.origin = f"http://{self.host}"

    def launch_link(self, worker=None):
        name = "Recursos Humanos" if worker is None else DEMO_WORKERS[worker]
        role = "rh" if worker is None else "worker"
        token = token_urlsafe(32)
        with self.lock:
            now = monotonic()
            self.sessions = {key: value for key, value in self.sessions.items() if value.expires > now}
            if len(self.sessions) >= 32:
                del self.sessions[next(iter(self.sessions))]
            self.sessions[token] = Session(role, name, worker, now + SESSION_SECONDS)
        return f"{self.origin}/#session={token}"

    def session(self, token):
        session = self.sessions.get(token)
        return session if session and session.expires > monotonic() else None

    def worker_action(self, action, worker, token, data):
        if action == "/api/start":
            return {"journey": self.store.start(
                worker, data.get("direction"), data.get("transport"),
                route=data.get("route", ""), stop=data.get("stop", ""), shift=data.get("shift", "")
            )}

        journey_id = data.get("journey_id")
        journey = self.store.current(worker)
        if type(journey_id) is not int or (journey and journey_id != journey["id"]):
            raise ValueError("Este traslado ya cambió. Actualiza la página.")
        if action == "/api/finish":
            finished = self.store.finish(
                worker, journey_id=journey_id, feedback=data.get("feedback"), wait_minutes=data.get("wait_minutes")
            )
            sharing = self.sharing.get(worker)
            if sharing and sharing[1] == journey_id:
                del self.sharing[worker]
            return {"journey": finished}

        if not journey:
            raise ValueError("Primero inicia un traslado.")
        access = (token, journey["id"])

        if action == "/api/location":
            enabled = data.get("enabled")
            if type(enabled) is not bool:
                raise ValueError("Indica si quieres compartir tu ubicación.")
            if enabled:
                self.sharing[worker] = access
            elif self.sharing.get(worker) == access:
                del self.sharing[worker]
            return {"sharing": self.sharing.get(worker) == access}
        if action == "/api/position":
            simulated = data.get("simulated", False)
            if simulated is False and self.sharing.get(worker) != access:
                raise ValueError("Activa la ubicación para compartir el recorrido.")
            return {"journey": self.store.position(
                worker, data.get("lat"), data.get("lon"), data.get("accuracy"),
                simulated=simulated, journey_id=journey_id
            )}
        return {"journey": self.store.incident(
            worker, data.get("kind"), data.get("note", ""), journey_id=journey_id
        )}

    def hr_action(self, action, data):
        if action == "/api/action":
            return {"action": self.store.create_action(data)}
        if action == "/api/action-status":
            return {"action": self.store.update_action(data)}
        return {"journey": self.store.review(data.get("journey_id"), data.get("status"), data.get("note", ""))}


class JourneyHandler(BaseHTTPRequestHandler):
    timeout = 5

    def log_message(self, _format, *_args):
        pass

    def send_payload(self, status, payload, content_type="application/json; charset=utf-8"):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Permissions-Policy", "geolocation=(self)")
        self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        self.end_headers()
        self.wfile.write(payload)

    def send_json(self, status, value):
        self.send_payload(status, json.dumps(value, ensure_ascii=False).encode("utf-8"))

    def authorize(self, role=None):
        method, _, token = self.headers.get("Authorization", "").partition(" ")
        session = self.server.session(token) if method == "Bearer" else None
        if session is None:
            self.send_json(HTTPStatus.UNAUTHORIZED, {"error": "Abre una vista desde LlegaBien."})
            return None, None
        if role is not None and session.role != role:
            self.send_json(HTTPStatus.FORBIDDEN, {"error": "Esta vista no tiene acceso a esa acción."})
            return None, None
        return session, token

    def validate_origin(self):
        origin = self.headers.get("Origin")
        valid = self.headers.get("Host") == self.server.host and origin in (None, self.server.origin)
        if not valid:
            self.send_json(HTTPStatus.FORBIDDEN, {"error": "Origen no permitido."})
        return valid

    def do_GET(self):
        if not self.validate_origin():
            return
        if self.path in PAGES:
            filename, content_type = PAGES[self.path]
            try:
                content = (ASSETS / filename).read_bytes()
            except OSError:
                self.send_json(HTTPStatus.NOT_FOUND, {"error": "No se encontró la vista de Traslados."})
                return
            self.send_payload(HTTPStatus.OK, content, content_type)
            return

        if self.path not in GET_ROLES:
            self.send_json(HTTPStatus.NOT_FOUND, {"error": "Página no encontrada."})
            return
        try:
            with self.server.lock:
                session, _ = self.authorize(GET_ROLES[self.path])
                if session is None:
                    return
                if self.path == "/api/session":
                    result = {"role": session.role, "name": session.name, "worker": session.worker, "demo": True}
                elif self.path == "/api/current":
                    result = {"journey": self.server.store.current(session.worker)}
                elif self.path == "/api/overview":
                    result = {**self.server.store.overview(), "worker_names": DEMO_WORKERS}
                else:
                    result = self.server.store.action_overview()
        except DatabaseError:
            self.send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"error": "No se pudo consultar el registro de traslados."})
            return
        self.send_json(HTTPStatus.OK, result)

    def do_POST(self):
        if not self.validate_origin():
            return
        if self.path in WORKER_ACTIONS:
            role = "worker"
        elif self.path in HR_ACTIONS:
            role = "rh"
        else:
            self.send_json(HTTPStatus.NOT_FOUND, {"error": "Acción no encontrada."})
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= MAX_BODY_BYTES or self.headers.get_content_type() != "application/json":
                raise ValueError
            data = json.loads(self.rfile.read(size))
            if not isinstance(data, dict):
                raise ValueError
        except (ValueError, UnicodeError, RecursionError, TimeoutError):
            self.send_json(HTTPStatus.BAD_REQUEST, {"error": "La solicitud no tiene un formato válido."})
            return

        try:
            with self.server.lock:
                session, token = self.authorize(role)
                if session is None:
                    return
                if role == "worker":
                    result = self.server.worker_action(self.path, session.worker, token, data)
                else:
                    result = self.server.hr_action(self.path, data)
        except UnicodeError:
            self.send_json(HTTPStatus.BAD_REQUEST, {"error": "La solicitud contiene texto inválido."})
            return
        except ValueError as error:
            self.send_json(HTTPStatus.BAD_REQUEST, {"error": str(error)})
            return
        except DatabaseError:
            self.send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"error": "No se pudo guardar el cambio. Intenta de nuevo."})
            return
        self.send_json(HTTPStatus.OK, result)


def start_monitor(db_path):
    monitor = JourneyMonitor(db_path)
    Thread(target=monitor.serve_forever, name="llegabien-traslados", daemon=True).start()
    return monitor
