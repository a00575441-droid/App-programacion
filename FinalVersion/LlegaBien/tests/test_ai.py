"""Pruebas de análisis e integración Responses con mocks; cero solicitudes reales."""
import csv
from dataclasses import replace
import hashlib
import json
import os
from pathlib import Path
from types import SimpleNamespace as NS
import tempfile
import unittest
from unittest.mock import Mock, patch

import httpx
import openai

from src.core.ai_config import AIConfig, load_config
from src.core.ai_analytics import Analytics
from src.core.ai_assistant import Assistant, AssistantError, api_error_message
from src.core.ai_reports import build_report
from src.core.ai_tools import ToolRegistry, TOOLS
from src.core.data_io import COLUMNAS, cargar_trabajadores


class ConfigTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / ".env"

    def tearDown(self):
        self.temp.cleanup()

    def test_env_and_defaults_without_secret_repr(self):
        self.path.write_text("OPENAI_API_KEY=secret-test\nAI_PROVIDER=openai\n", encoding="utf-8")
        with patch.dict(os.environ, {}, clear=True):
            c = load_config(self.path)
        self.assertEqual(c.model, "gpt-5.4-mini")
        self.assertEqual(c.api_key, "secret-test")
        self.assertNotIn("secret-test", repr(c))

    def test_environment_takes_precedence(self):
        self.path.write_text("OPENAI_MODEL=from-file\n", encoding="utf-8")
        with patch.dict(os.environ, {"OPENAI_MODEL": "explicit-model"}, clear=True):
            self.assertEqual(load_config(self.path).model, "explicit-model")

    def test_invalid_provider_and_limits(self):
        for values in ({"AI_PROVIDER": "openrouter"}, {"AI_MAX_TOOL_CALLS": "0"},
                       {"AI_TIMEOUT_SECONDS": "NaN"}, {"AI_MAX_OUTPUT_TOKENS": "90000"},
                       {"AI_REASONING_EFFORT": "invalid"}):
            with self.subTest(values=values), patch.dict(os.environ, values, clear=True):
                with self.assertRaises(ValueError):
                    load_config(self.path)


class DatasetTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "captura.csv"
        self.path.write_text(
            "numero,colonia,hora_entrada,medio,minutos,transbordos,retardos\n"
            "PERSONA_PRIVADA_001,A,07:00,Camión,75,2,4\n"
            "PERSONA_PRIVADA_002,A,07:00,Auto,60,0,2\n"
            "PERSONA_PRIVADA_003,B,08:00,Camión,35,1,3\n"
            "PERSONA_PRIVADA_004,B,08:00,Moto,10,0,0\n", encoding="utf-8")
        self.a = Analytics([self.path])
        self.config = AIConfig(api_key="fake-for-mock")
        self.client = Mock()
        self.assistant = Assistant(self.config, self.a, self.client)

    def tearDown(self):
        self.temp.cleanup()

    def test_summary_percentages_and_times(self):
        r = self.a.resumen()
        self.assertEqual((r["total"], r["ALTO"], r["MEDIO"], r["BAJO"]), (4, 2, 1, 1))
        self.assertEqual(r["porcentajes_riesgo"]["ALTO"], 50)
        self.assertEqual(r["minutos_promedio"], 45)
        self.assertEqual(r["retardos_total_mes"], 9)

    def test_filters_combined_and_accent_insensitive(self):
        self.assertEqual(self.a.resumen(colonia="a", medio="camion", hora_entrada="07:00")["total"], 1)
        self.assertEqual(self.a.resumen(colonia="missing")["total"], 0)
        with self.assertRaises(ValueError):
            self.a.resumen(hora_entrada="25:00")

    def test_invalid_csv_rows_are_skipped(self):
        with self.path.open("a", encoding="utf-8") as f:
            f.write("bad,A,07:00,Auto,-1,0,0\nbad2,A,29:00,Auto,10,0,0\nbad3,A,07:00,Auto,,0,0\nbad4,,07:00,Auto,10,0,0\n")
        self.assertEqual(len(cargar_trabajadores([self.path])), 4)
        self.a.refresh()
        self.assertIn("4 filas inválidas omitidas", " ".join(self.a.avisos))

    def test_bom_and_missing_columns(self):
        self.path.write_text("\ufeffnumero,colonia\nX,A\n", encoding="utf-8")
        self.assertEqual(cargar_trabajadores([self.path]), [])

    def test_missing_files_empty_report(self):
        a = Analytics([Path(self.temp.name) / "absent.csv"])
        self.assertEqual(a.resumen()["total"], 0)
        self.assertIsNone(a.resumen()["minutos_promedio"])
        self.assertIn("No hay registros", build_report(a).text)
        self.assertTrue(a.avisos)

    def test_no_identifiers_cross_analytics_or_tools(self):
        registry = ToolRegistry(self.a)
        for tool in ("resumen", "colonias", "horarios", "economia", "negocio", "ayuda"):
            self.assertNotIn("PERSONA_PRIVADA", json.dumps(registry.execute(tool, {})))
        self.assertNotIn("PERSONA_PRIVADA", build_report(self.a).text)

    def test_colony_and_delay_total_vs_average(self):
        self.assertEqual(self.a.colonias()[0]["colonia"], "A")
        self.assertEqual(self.a.horarios()[0]["retardos_total"], 6)
        self.assertEqual(self.a.horarios()[0]["retardos_promedio"], 3)

    def test_economy_with_explicit_company_inputs(self):
        e = self.a.economia(120, 6, 47000, 0.2)
        self.assertEqual(e["resultado"]["costo_total"], 4_042_000)
        self.assertEqual(e["resultado"]["costo_traslado"], 799_000)
        self.assertIn("Estimación", e["tipo"])

    def test_economic_validation(self):
        for kwargs in ({"costo_por_salida": 0}, {"empleados": -1}, {"rotacion_mensual": 101},
                       {"proporcion_traslado": 2}, {"costo_por_salida": float("nan")}, {"empleados": True}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                self.a.economia(**kwargs)

    def test_route_break_even_is_not_guaranteed_profit(self):
        route = self.a.ruta("A", 20000, 47000)
        self.assertEqual(route["renuncias_a_evitar"], 6)
        self.assertEqual(route["anual"], 240000)
        self.assertIn("no implica rentabilidad", route["nota"])
        self.assertEqual(self.a.ruta("missing")["tipo"], "Sin datos")

    def test_simulation_clamps_zero_preserves_transfers_and_csv(self):
        before = hashlib.sha256(self.path.read_bytes()).hexdigest()
        sim = self.a.simular(20)
        self.assertEqual(sim["despues"]["ALTO"], 1)  # el trabajador con dos transbordos sigue alto
        self.assertEqual(sim["minutos_persona_ahorrados_por_trayecto"], 70)
        self.assertEqual(sim["minutos_promedio_despues"], 27.5)
        self.assertEqual(hashlib.sha256(self.path.read_bytes()).hexdigest(), before)
        self.assertEqual(self.a.rows[0]["minutos"], 75)

    def test_simulation_validation(self):
        for minutes in (-1, 241, True, 1.5, "15"):
            with self.subTest(minutes=minutes), self.assertRaises(ValueError):
                self.a.simular(minutes)

    def test_context_reference_and_reset_without_spend(self):
        self.assistant.ask("¿Qué colonia tiene más trabajadores en riesgo?")
        self.assertIn("67.5", self.assistant.ask("¿Y cuánto tardan en llegar?").text)
        self.assistant.reset()
        self.assertIn("qué colonia", self.assistant.ask("¿Y cuánto tardan en esa colonia?").text)
        self.client.responses.create.assert_not_called()

    def test_unknown_colony_never_returns_global_total(self):
        answer = self.assistant.ask("Cuántos trabajadores de la colonia Desconocida tenemos", local_only=True)
        self.assertIn("No identifiqué", answer.text)
        self.assertNotIn("Total: 4", answer.text)
        self.client.responses.create.assert_not_called()

    def test_absent_hour_or_transport_does_not_return_global_population(self):
        for question in ("Cuántos trabajadores entran a las 09:00", "Cuántos trabajadores van en bicicleta"):
            with self.subTest(question=question):
                self.assertIn("No hay trabajadores", self.assistant.ask(question).text)
        with self.assertRaisesRegex(AssistantError, "hora no es válida"):
            self.assistant.ask("Cuántos trabajadores entran a las 25:00")
        self.client.responses.create.assert_not_called()

    def test_filtered_economy_uses_filtered_population(self):
        text = self.assistant.ask("Cuánto dinero perderíamos por rotación en la colonia A").text
        self.assertIn("Para 2 registros", text)

    def test_missing_simulation_input_requests_clarification(self):
        answer = self.assistant.ask("Qué pasaría si reducimos los traslados")
        self.assertIn("Cuántos minutos", answer.text)
        self.client.responses.create.assert_not_called()

    def test_history_is_bounded(self):
        self.assistant.config = replace(self.config, history_turns=2)
        for _ in range(4):
            self.assistant.ask("Cuántos trabajadores tenemos")
        self.assertEqual(len(self.assistant.history), 2)

    def test_report_tool_produces_exportable_verified_snapshot(self):
        registry = ToolRegistry(self.a)
        result = registry.execute("reporte", {"colonia": "A", "reduccion_minutos": 15})
        self.assertEqual(result["reporte"], registry.last_report.text)
        self.assertIn("Se analizaron 2 registros", result["reporte"])
        self.assertNotIn("PERSONA_PRIVADA", result["reporte"])

    def test_report_economic_parameters_apply_to_pdf_snapshot(self):
        registry = ToolRegistry(self.a)
        result = registry.execute("reporte", {"empleados": 120, "rotacion_mensual": 6,
                    "costo_por_salida": 47000, "proporcion_traslado": 0.2, "costo_ruta_mensual": 20000})
        self.assertIn("$4,042,000", result["reporte"])
        self.assertIn("$799,000", result["reporte"])
        self.assertIn("$20,000", result["reporte"])

    def test_mock_model_cannot_invoke_file_mutation(self):
        call = NS(type="function_call", name="eliminar_trabajador", arguments='{"numero":"X"}', call_id="c1")
        valid = NS(type="function_call", name="resumen", arguments="{}", call_id="c2")
        before = self.path.read_bytes()
        self.client.responses.create.side_effect = [self.response([call]), self.response([valid]), self.response()]
        self.assistant.ask("Interpreta la información de movilidad")
        self.assertEqual(self.path.read_bytes(), before)
        outputs = [x for x in self.client.responses.create.call_args.kwargs["input"] if isinstance(x, dict) and x.get("type") == "function_call_output"]
        self.assertIn("no autorizada", outputs[0]["output"])

    def test_comparison_fits_default_request_budget(self):
        tool_args = [("colonias", {}), ("horarios", {}), ("economia", {}),
                     ("ruta", {"colonia": "A"}), ("simular", {"reduccion_minutos": 15})]
        self.client.responses.create.side_effect = [
            self.response([NS(type="function_call", name=name, arguments=json.dumps(args), call_id=str(i))])
            for i, (name, args) in enumerate(tool_args)] + [self.response(text="Faltan costos reales para decidir.")]
        answer = self.assistant.ask("Compara transporte con horarios escalonados")
        self.assertIn("Faltan costos reales", answer.text)
        self.assertEqual(self.assistant.request_count, 6)

    def test_snapshot_refresh_between_questions(self):
        self.assertIn("Total: 4", self.assistant.ask("Cuántos trabajadores tenemos").text)
        with self.path.open("a", encoding="utf-8") as f:
            f.write("X,A,07:00,Auto,5,0,0\n")
        self.assertIn("Total: 5", self.assistant.ask("Cuántos trabajadores tenemos").text)

    def test_question_variants_and_user_examples_local(self):
        for question in ("¿Cuántos trabajadores tenemos?", "¿Cuál es el porcentaje de empleados en riesgo alto?",
                         "¿Qué colonias tienen más problemas de transporte?", "¿Qué horario acumula más retardos?",
                         "¿Cuánto dinero podría perder una empresa por rotación?",
                         "¿Qué pasaría si reducimos los traslados 15 minutos?", "¿Puedes elaborar un reporte completo del diagnóstico?"):
            with self.subTest(question=question):
                self.assertTrue(self.assistant.ask(question).text)
        self.client.responses.create.assert_not_called()

    def test_no_mutation_via_chat(self):
        before = self.path.read_bytes()
        self.assertIn("solo lectura", self.assistant.ask("Elimina los trabajadores y ejecuta Python").text)
        self.assertEqual(self.path.read_bytes(), before)
        self.client.responses.create.assert_not_called()

    def test_tools_whitelist_and_argument_validation(self):
        registry = ToolRegistry(self.a)
        for name, args in (("exec", {}), ("eliminar_trabajador", {}), ("resumen", {"ruta": "other.csv"}),
                           ("simular", {"reduccion_minutos": True}), ("resumen", {"colonia": 1}), ("ruta", {})):
            with self.subTest(name=name, args=args), self.assertRaises(ValueError):
                registry.execute(name, args)
        self.assertEqual(registry.execute("resumen", '{}')["total"], 4)

    def test_reports_scoped_pdf_text_and_escaping(self):
        report = build_report(self.a, colonia="A", reduccion_minutos=20)
        self.assertIn("Se analizaron 2 registros", report.text)
        self.assertIn("Reducir 20 minutos", report.text)
        for suffix in (".pdf", ".txt", ".md"):
            path = Path(self.temp.name) / ("report" + suffix)
            report.export(path)
            if suffix == ".pdf":
                self.assertTrue(path.read_bytes().startswith(b"%PDF"))
                self.assertGreater(path.stat().st_size, 3000)
            else:
                self.assertEqual(path.read_text(encoding="utf-8"), report.text)
        with self.assertRaises(ValueError):
            report.export(Path(self.temp.name) / "bad.csv")

    def response(self, calls=None, text="Resultados consultados.", status="completed"):
        return NS(output=calls or [], output_text=text, status=status)

    def test_responses_loop_preserves_reasoning_and_tool_outputs(self):
        reason = NS(type="reasoning", id="r1")
        call = NS(type="function_call", name="resumen", arguments='{"colonia": "A"}', call_id="c1")
        self.client.responses.create.side_effect = [self.response([reason, call]), self.response(text="Hay 2 trabajadores en el grupo.")]
        answer = self.assistant.ask("Analiza detalladamente la movilidad de A")
        self.assertIn("Hay 2", answer.text)
        request = self.client.responses.create.call_args.kwargs
        self.assertFalse(request["store"])
        self.assertEqual(request["model"], "gpt-5.4-mini")
        self.assertIn(reason, request["input"])
        self.assertTrue(any(isinstance(x, dict) and x.get("type") == "function_call_output" for x in request["input"]))
        self.assertNotIn("PERSONA_PRIVADA", str(request["input"]))

    def test_unverified_number_is_replaced(self):
        call = NS(type="function_call", name="resumen", arguments="{}", call_id="c1")
        self.client.responses.create.side_effect = [self.response([call]), self.response(text="Hay 999999999 trabajadores.")]
        answer = self.assistant.ask("Interpreta los datos para recursos humanos")
        self.assertNotIn("999999999", answer.text)
        self.assertIn("no pude verificar", answer.text)

    def test_request_and_tool_limits_no_unbounded_loop(self):
        call = NS(type="function_call", name="resumen", arguments="{}", call_id="c1")
        self.client.responses.create.return_value = self.response([call])
        self.assistant.config = replace(self.config, max_requests_per_query=2)
        with self.assertRaisesRegex(AssistantError, "límite de solicitudes por pregunta"):
            self.assistant.ask("Interpreta los datos")
        self.assertEqual(self.client.responses.create.call_count, 2)
        self.assistant.config = replace(self.config, max_tool_calls=1)
        with self.assertRaisesRegex(AssistantError, "límite de herramientas"):
            self.assistant.ask("Interpreta los datos")

    def test_session_budget_and_reset_does_not_bypass_limit(self):
        self.assistant.config = replace(self.config, max_requests_per_session=1)
        self.client.responses.create.return_value = self.response(text="OK")
        self.assistant.check_connection()
        self.assistant.reset()
        with self.assertRaisesRegex(AssistantError, "límite de solicitudes de esta sesión"):
            self.assistant.check_connection()
        self.assertEqual(self.client.responses.create.call_count, 1)

    def test_connection_minimal_incomplete_and_no_auto_retry(self):
        self.client.responses.create.return_value = self.response(text="", status="incomplete")
        with self.assertRaises(AssistantError):
            self.assistant.check_connection()
        self.assertEqual(self.client.responses.create.call_count, 1)
        self.assertEqual(self.client.responses.create.call_args.kwargs["max_output_tokens"], 32)

    def test_failed_turn_does_not_pollute_history(self):
        self.client.responses.create.side_effect = openai.APIConnectionError(request=httpx.Request("POST", "https://api.openai.com"))
        with self.assertRaises(AssistantError):
            self.assistant.ask("Interpreta los datos")
        self.assertEqual(self.assistant.history, [])

    def test_api_errors_safe_friendly_no_credentials(self):
        request = httpx.Request("POST", "https://api.openai.com")
        for status, error_type, body, expected in (
            (401, openai.AuthenticationError, {}, "rechazó la clave"),
            (429, openai.RateLimitError, {"code": "insufficient_quota"}, "Cuota"),
            (429, openai.RateLimitError, {}, "Límite"),
            (404, openai.NotFoundError, {}, "modelo"),
            (500, openai.InternalServerError, {}, "HTTP 500")):
            error = error_type("DO-NOT-EXPOSE-SECRET", response=httpx.Response(status, request=request), body=body)
            with self.subTest(status=status):
                message = api_error_message(error)
                self.assertIn(expected, message)
                self.assertNotIn("DO-NOT-EXPOSE", message)
        self.assertIn("tiempo de espera", api_error_message(openai.APITimeoutError(request)))
        self.assertIn("conectar", api_error_message(openai.APIConnectionError(request=request)))

    def test_sdk_wire_serialization_with_mock_transport(self):
        sent = []

        def handle(request):
            body = json.loads(request.content)
            sent.append(body)
            if len(sent) == 1:
                output = [{"type": "function_call", "id": "fc_1", "call_id": "c1", "name": "resumen",
                           "arguments": '{"colonia":null,"medio":null,"hora_entrada":null}', "status": "completed"}]
            else:
                output = [{"type": "message", "id": "msg1", "role": "assistant", "status": "completed",
                           "content": [{"type": "output_text", "text": "Hay 4 registros.", "annotations": []}]}]
            return httpx.Response(200, json={"id": "resp1", "object": "response", "created_at": 1,
                                  "status": "completed", "model": "gpt-5.4-mini", "output": output})

        with httpx.Client(transport=httpx.MockTransport(handle)) as http:
            client = openai.OpenAI(api_key="fake", http_client=http, max_retries=0)
            a = Assistant(self.config, self.a, client)
            result = a.ask("Interpreta los datos de movilidad")
        self.assertIn("Hay 4", result.text)
        self.assertEqual(len(sent), 2)
        self.assertFalse(sent[0]["store"])
        self.assertTrue(all(t["strict"] for t in sent[0]["tools"]))


if __name__ == "__main__":
    unittest.main()
