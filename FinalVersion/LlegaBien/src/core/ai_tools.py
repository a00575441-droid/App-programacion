"""Lista cerrada de herramientas Responses API. No ejecuta código ni escribe datos."""
import json


def tool(name, description, properties=None):
    properties = properties or {}
    return {"type": "function", "name": name, "description": description, "strict": True,
            "parameters": {"type": "object", "properties": properties,
                           "required": list(properties), "additionalProperties": False}}


TEXT = {"type": ["string", "null"], "maxLength": 120}
NUMBER = {"type": ["number", "null"]}
FILTERS = {"colonia": TEXT, "medio": TEXT, "hora_entrada": TEXT}
ECONOMIC_INPUTS = {"empleados": {"type": ["integer", "null"]}, "rotacion_mensual": NUMBER,
                   "costo_por_salida": NUMBER, "proporcion_traslado": NUMBER}
TOOLS = [
    tool("resumen", "Conteo, clasificación, porcentajes, tiempos y medios. Filtros exactos o null.", FILTERS),
    tool("colonias", "Todas las colonias ordenadas por cantidad de trabajadores en riesgo alto."),
    tool("horarios", "Retardos totales y promedio mensual por hora; ordenado por total."),
    tool("economia", "Estimación de rotación F4; null usa supuestos etiquetados, nunca pérdidas observadas.",
         ECONOMIC_INPUTS),
    tool("simular", "Reduce minutos hipotéticamente sin alterar CSV ni transbordos.",
         {"reduccion_minutos": {"type": "integer", "minimum": 0, "maximum": 240}, **FILTERS}),
    tool("ruta", "Costo y equilibrio hipotéticos de ruta por colonia; null usa referencias del equipo.",
         {"colonia": {"type": "string", "maxLength": 120}, "costo_ruta_mensual": NUMBER, **ECONOMIC_INPUTS}),
    tool("negocio", "Propuesta comercial y costos de LlegaBien para la plantilla CSV."),
    tool("ayuda", "Funciones, reglas, fuentes y limitaciones de la aplicación."),
    tool("reporte", "Diagnóstico completo verificado. Usa parámetros económicos explícitos del usuario y escenario opcional de minutos; null conserva supuestos etiquetados.",
         {**FILTERS, **ECONOMIC_INPUTS, "costo_ruta_mensual": NUMBER,
          "reduccion_minutos": {"type": ["integer", "null"], "minimum": 0, "maximum": 240}}),
]


class ToolRegistry:
    def __init__(self, analytics):
        self.analytics = analytics
        self.last_report = None

    def execute(self, name, arguments):
        spec = next((t for t in TOOLS if t["name"] == name), None)
        if spec is None:
            raise ValueError("Herramienta no autorizada.")
        if isinstance(arguments, str):
            if len(arguments) > 4000:
                raise ValueError("Argumentos demasiado largos.")
            arguments = json.loads(arguments)
        if not isinstance(arguments, dict) or set(arguments) - set(spec["parameters"]["properties"]):
            raise ValueError("Argumentos no autorizados.")
        for key, value in arguments.items():
            prop = spec["parameters"]["properties"][key]
            types = prop["type"] if isinstance(prop["type"], list) else [prop["type"]]
            valid = ((value is None and "null" in types)
                     or (type(value) is str and "string" in types and 0 < len(value.strip()) <= 120)
                     or (type(value) is int and "integer" in types)
                     or (type(value) in (int, float) and "number" in types))
            if not valid:
                raise ValueError(f"Tipo inválido para {key}.")
        if name == "reporte":
            from src.core.ai_reports import build_report
            try:
                self.last_report = build_report(self.analytics, **arguments)
            except TypeError:
                raise ValueError("Parámetros de reporte inválidos.") from None
            return {"reporte": self.last_report.text}
        # No getattr dinámico sobre nombres solicitados por el modelo.
        functions = {"resumen": self.analytics.resumen, "colonias": self.analytics.colonias,
                     "horarios": self.analytics.horarios, "economia": self.analytics.economia,
                     "simular": self.analytics.simular, "ruta": self.analytics.ruta,
                     "negocio": self.analytics.negocio, "ayuda": self.analytics.ayuda}
        try:
            return functions[name](**arguments)
        except TypeError:
            raise ValueError("Faltan argumentos requeridos para la herramienta.") from None
