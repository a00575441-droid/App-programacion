"""Pruebas HTTP de la demostración local de traslados."""

from datetime import date, timedelta
from http.client import HTTPConnection
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from urllib.parse import parse_qs, urlsplit

from src.app.journey_server import start_monitor


class PruebasTraslados(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.monitor = start_monitor(Path(temp.name) / "traslados.sqlite3")
        self.addCleanup(self.monitor.server_close)
        self.addCleanup(self.monitor.shutdown)
        self.rh = self.token()
        self.ana = self.token("demo-01")
        self.luis = self.token("demo-02")

    def token(self, worker=None):
        fragment = urlsplit(self.monitor.launch_link(worker)).fragment
        return parse_qs(fragment)["session"][0]

    def request(self, path, token=None, *, data=None, status=200, origin=None):
        headers = {}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        if origin:
            headers["Origin"] = origin
        if data is not None:
            headers["Content-Type"] = "application/json"
        connection = HTTPConnection("127.0.0.1", self.monitor.server_port, timeout=5)
        try:
            method = "GET" if data is None else "POST"
            body = None if data is None else json.dumps(data).encode("utf-8")
            connection.request(method, path, body, headers)
            response = connection.getresponse()
            payload = json.loads(response.read())
            self.assertEqual(response.status, status, payload)
            return payload
        finally:
            connection.close()

    def start(self, token, direction="ida", **scope):
        data = {"direction": direction, "transport": "autobus", **scope}
        return self.request("/api/start", token, data=data)["journey"]

    def finish(self, token, trip, **survey):
        data = {"journey_id": trip["id"], **survey}
        return self.request("/api/finish", token, data=data)["journey"]

    def test_roles_y_seguimiento_de_ida_y_vuelta(self):
        self.request("/api/overview", status=401)
        self.request("/api/overview", self.ana, status=403)
        self.request("/api/start", self.rh, data={"direction": "ida", "transport": "autobus"}, status=403)
        self.assertEqual(self.request("/api/session", self.ana)["worker"], "demo-01")
        self.assertEqual(self.request("/api/session", self.rh)["role"], "rh")

        ida = self.start(self.ana)
        self.assertIsNone(self.request("/api/current", self.luis)["journey"])
        boarding = self.request("/api/overview", self.rh)
        self.assertEqual([trip["id"] for trip in boarding["active"]], [ida["id"]])

        coordinates = {"journey_id": ida["id"], "lat": 21.12, "lon": -101.68, "accuracy": 10, "simulated": True}
        with_point = self.request("/api/position", self.ana, data=coordinates)["journey"]
        self.assertTrue(with_point["points"][0]["simulated"])
        report = {"journey_id": ida["id"], "kind": "accidente", "note": "Choque en el camino"}
        self.request("/api/incident", self.ana, data=report)
        overview = self.request("/api/overview", self.rh)
        self.assertEqual(overview["active"][0]["incidents"][0]["note"], report["note"])
        self.assertEqual(overview["stats"]["open_incident_count"], 1)

        review = {"journey_id": ida["id"], "status": "en_revision", "note": "Contacto pendiente"}
        self.request("/api/review", self.ana, data=review, status=403)
        self.assertEqual(self.request("/api/review", self.rh, data=review)["journey"]["review_status"], "en_revision")
        review.update(status="atendido", note="Se avisó al transportista")
        self.assertEqual(self.request("/api/review", self.rh, data=review)["journey"]["review_note"], review["note"])

        self.request("/api/finish", self.ana, data={"journey_id": ida["id"]})
        vuelta = self.start(self.ana, "vuelta")
        self.request("/api/finish", self.ana, data={"journey_id": vuelta["id"]})
        self.assertIsNone(self.request("/api/current", self.ana)["journey"])
        overview = self.request("/api/overview", self.rh)
        self.assertFalse(overview["active"])
        self.assertEqual({trip["direction"] for trip in overview["recent"]}, {"ida", "vuelta"})
        self.assertEqual(overview["stats"]["completed_count"], 2)
        self.assertEqual(overview["stats"]["incident_count"], 1)
        self.assertEqual(overview["stats"]["open_incident_count"], 0)

    def test_ubicacion_necesita_permiso_del_viaje_y_de_la_sesion(self):
        trip = self.start(self.ana)
        location = {"journey_id": trip["id"], "lat": 21.12, "lon": -101.68, "accuracy": 10}
        self.request("/api/position", self.ana, data=location, status=400)
        toggle = {"journey_id": trip["id"], "enabled": True}
        self.request("/api/location", self.ana, data=toggle, origin="https://example.invalid", status=403)
        self.request("/api/position", self.ana, data=location, status=400)

        self.assertTrue(self.request("/api/location", self.ana, data=toggle)["sharing"])
        self.request("/api/position", self.token("demo-01"), data=location, status=400)
        points = self.request("/api/position", self.ana, data=location)["journey"]["points"]
        self.assertEqual(len(points), 1)
        self.assertFalse(points[0]["simulated"])
        self.assertFalse(self.request("/api/location", self.ana, data={**toggle, "enabled": False})["sharing"])
        self.request("/api/position", self.ana, data=location, status=400)

    def test_una_pestana_anterior_no_cambia_el_viaje_actual(self):
        earlier = self.start(self.ana)
        self.request("/api/finish", self.ana, data={"journey_id": earlier["id"]})
        current = self.start(self.ana, "vuelta")

        for path, data in (
            ("/api/finish", {}),
            ("/api/incident", {"kind": "otro", "note": "De otro viaje"}),
            ("/api/location", {"enabled": True}),
            ("/api/position", {"lat": 21.12, "lon": -101.68, "accuracy": 10, "simulated": True}),
        ):
            with self.subTest(path=path):
                self.request(path, self.ana, data=data, status=400)
                self.request(path, self.ana, data={**data, "journey_id": earlier["id"]}, status=400)

        active = self.request("/api/current", self.ana)["journey"]
        self.assertEqual(active["id"], current["id"])
        self.assertFalse(active["points"])
        self.assertFalse(active["incidents"])

    def test_encuesta_de_llegada_es_opcional_y_valida_respuestas(self):
        trip = self.start(self.ana, route="Ruta Norte", stop="Las Palmas", shift="Noche")
        self.assertEqual((trip["route"], trip["stop"], trip["shift"]), ("Ruta Norte", "Las Palmas", "Noche"))
        for survey in (
            {"feedback": "otro"},
            {"wait_minutes": -1},
            {"wait_minutes": 181},
            {"wait_minutes": True},
            {"wait_minutes": 4.5},
        ):
            with self.subTest(survey=survey):
                self.request("/api/finish", self.ana, data={"journey_id": trip["id"], **survey}, status=400)
                self.assertEqual(self.request("/api/current", self.ana)["journey"]["id"], trip["id"])

        finished = self.finish(self.ana, trip, feedback="parada_insegura", wait_minutes=0)
        self.assertEqual((finished["status"], finished["feedback"], finished["wait_minutes"]),
                         ("finalizado", "parada_insegura", 0))

        earlier_client = self.start(self.ana, "vuelta")
        skipped = self.finish(self.ana, earlier_client)
        self.assertEqual(skipped["status"], "finalizado")
        self.assertIsNone(skipped["feedback"])
        self.assertIsNone(skipped["wait_minutes"])

    def test_plan_de_accion_compara_el_alcance_y_conserva_la_evaluacion(self):
        scope = {"direction": "vuelta", "route": "Ruta Norte", "stop": "Las Palmas", "shift": "Noche"}
        proposal = {
            **scope,
            "stop_after": "Parada Iluminada",
            "title": "Ajustar la parada nocturna",
            "owner": "Coordinación de movilidad",
            "due_date": (date.today() + timedelta(days=14)).isoformat(),
            "measure": "Probar el punto de abordaje junto a la entrada iluminada.",
        }
        self.request("/api/actions", status=401)
        self.request("/api/actions", self.ana, status=403)
        self.request("/api/action", self.ana, data=proposal, status=403)

        first = self.start(self.ana, **scope)
        self.request("/api/incident", self.ana, data={"journey_id": first["id"], "kind": "bloqueo"})
        self.finish(self.ana, first, feedback="espera_larga", wait_minutes=30)
        same_scope = {**scope, "route": "  ruta NORTE  ", "stop": "LAS PALMAS", "shift": "noche"}
        self.finish(self.luis, self.start(self.luis, **same_scope), feedback="parada_insegura", wait_minutes=20)
        different_stop = {**scope, "stop": "Mirador"}
        self.finish(self.luis, self.start(self.luis, **different_stop), feedback="todo_bien", wait_minutes=2)
        new_stop = {**scope, "stop": "parada ILUMINADA"}
        self.finish(self.luis, self.start(self.luis, **new_stop), feedback="todo_bien", wait_minutes=3)

        groups = self.request("/api/actions", self.rh)["groups"]
        matching = [group for group in groups if group["stop"].casefold() == "las palmas"]
        self.assertEqual(len(matching), 1)
        group = matching[0]
        self.assertEqual((group["trips"], group["responses"], group["issues"]), (2, 2, 2))
        self.assertEqual(group["issue_counts"]["espera_larga"], 1)
        self.assertEqual(group["issue_counts"]["parada_insegura"], 1)

        self.request("/api/action", self.rh, data={**proposal, "cost_mxn": -1}, status=400)
        action = self.request("/api/action", self.rh, data=proposal)["action"]
        self.assertEqual(action["status"], "pendiente")
        self.assertEqual(action["stop_after"], proposal["stop_after"])
        self.assertIsNone(action["comparison"])
        start_action = {"action_id": action["id"], "status": "en_curso"}
        self.request("/api/action-status", self.rh, data={**start_action, "status": "evaluada"}, status=400)
        self.request("/api/action-status", self.ana, data=start_action, status=403)
        applied = self.request("/api/action-status", self.rh, data=start_action)["action"]
        before = applied["comparison"]["before"]
        self.assertEqual((before["trips"], before["completed"], before["responses"], before["issues"]), (2, 2, 2, 2))
        self.assertEqual((before["incidents"], before["wait_samples"], before["average_wait_min"]), (1, 2, 25))
        self.assertEqual(applied["comparison"]["after"]["trips"], 0)

        self.finish(self.ana, self.start(self.ana, **new_stop), feedback="todo_bien", wait_minutes=8)
        self.finish(self.luis, self.start(self.luis, **scope), feedback="espera_larga", wait_minutes=47)
        repeated = self.request("/api/action-status", self.rh, data=start_action)["action"]
        self.assertEqual(repeated["applied_at"], applied["applied_at"])
        self.assertEqual(repeated["comparison"]["after"]["completed"], 1)
        evaluation = {"action_id": action["id"], "status": "evaluada", "cost_mxn": 250.5, "outcome": "Revisar en otra semana."}
        evaluated = self.request("/api/action-status", self.rh, data=evaluation)["action"]
        after = evaluated["comparison"]["after"]
        self.assertEqual(evaluated["status"], "evaluada")
        self.assertEqual(evaluated["outcome"], evaluation["outcome"])
        self.assertEqual(evaluated["cost_mxn"], evaluation["cost_mxn"])
        self.assertEqual((after["trips"], after["completed"], after["responses"], after["issues"]), (1, 1, 1, 0))
        self.assertEqual((after["wait_samples"], after["average_wait_min"]), (1, 8))

        self.finish(self.luis, self.start(self.luis, **new_stop), feedback="no_paso", wait_minutes=32)
        saved = self.request("/api/actions", self.rh)["actions"][0]
        self.assertEqual(saved["comparison"], evaluated["comparison"])
