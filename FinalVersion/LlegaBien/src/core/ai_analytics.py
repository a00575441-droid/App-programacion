"""Análisis de solo lectura; las cifras siempre se calculan en Python."""
from collections import Counter
from copy import deepcopy
import math
from pathlib import Path
import unicodedata

from src.core import logic as L
from src.core import datos_referencia as R
from src.core.data_io import RUTA_EJEMPLO, RUTA_USUARIO, cargar_trabajadores


def normalizar(texto):
    return "".join(c for c in unicodedata.normalize("NFD", str(texto).lower())
                   if unicodedata.category(c) != "Mn").strip()


def numero(valor, nombre, minimo=0, maximo=1_000_000, entero=False):
    if isinstance(valor, bool) or not isinstance(valor, (int, float)):
        raise ValueError(f"{nombre} debe ser numérico.")
    if not math.isfinite(valor) or not minimo <= valor <= maximo:
        raise ValueError(f"{nombre} fuera de rango ({minimo} a {maximo}).")
    if entero and int(valor) != valor:
        raise ValueError(f"{nombre} debe ser entero.")
    return int(valor) if entero else valor


class Analytics:
    def __init__(self, rutas=None):
        self.rutas = [Path(r) for r in rutas] if rutas is not None else [RUTA_EJEMPLO, RUTA_USUARIO]
        self.rows = []
        self.avisos = []
        self.procedencia = {}
        self.refresh()

    def refresh(self):
        self.rows, self.avisos, self.procedencia = [], [], {}
        for ruta in self.rutas:
            if not ruta.exists():
                self.avisos.append(f"No existe {ruta.name}; no se incluyó.")
                continue
            try:
                rows = cargar_trabajadores([ruta], avisos=self.avisos)
            except (OSError, UnicodeError, ValueError):
                self.avisos.append(f"No se pudo leer {ruta.name}.")
                continue
            # Excluye TODOS los campos identificadores antes de cruzar la frontera de IA.
            self.rows.extend({k: t[k] for k in ("colonia", "hora_entrada", "medio",
                                              "minutos", "transbordos", "retardos")} for t in rows)
            self.procedencia[ruta.name] = len(rows)
        if not self.rows:
            self.avisos.append("No hay registros válidos. Registra trabajadores o revisa los CSV.")

    def filtrar(self, colonia=None, medio=None, hora_entrada=None):
        filtros = {"colonia": colonia, "medio": medio, "hora_entrada": hora_entrada}
        for k, v in filtros.items():
            if v is not None and (not isinstance(v, str) or not v.strip() or len(v) > 120):
                raise ValueError(f"Filtro {k} inválido.")
        if hora_entrada is not None and not L.validar_hora(hora_entrada):
            raise ValueError("Usa una hora HH:MM válida.")
        return [t for t in self.rows if all(v is None or normalizar(t[k]) == normalizar(v)
                                          for k, v in filtros.items())]

    def resumen(self, colonia=None, medio=None, hora_entrada=None):
        rows = self.filtrar(colonia, medio, hora_entrada)
        base = L.resumir_plantilla(rows)
        base.update({
            "tipo": "Datos del CSV y cálculos derivados; no prueba causalidad",
            "filtros": {"colonia": colonia, "medio": medio, "hora_entrada": hora_entrada},
            "porcentajes_riesgo": {n: round(base[n] / len(rows) * 100, 2) if rows else 0
                                    for n in ("ALTO", "MEDIO", "BAJO")},
            "minutos_promedio": round(L.promedio([t["minutos"] for t in rows]), 2) if rows else None,
            "minutos_minimo": min((t["minutos"] for t in rows), default=None),
            "minutos_maximo": max((t["minutos"] for t in rows), default=None),
            "retardos_total_mes": sum(t["retardos"] for t in rows),
            "retardos_promedio_mes": round(L.promedio([t["retardos"] for t in rows]), 2) if rows else None,
            "transbordos_promedio": round(L.promedio([t["transbordos"] for t in rows]), 2) if rows else None,
            "medios": dict(Counter(t["medio"] for t in rows)),
            "fuentes_csv": self.procedencia, "avisos": self.avisos,
            "nota": "Los registros de trabajadores_ejemplo.csv son ficticios de demostración. "
                    "Se cuentan filas válidas, sin deduplicar entre archivos. Promedios sin datos: no disponibles.",
        })
        return base

    def colonias(self):
        salida = []
        for colonia in sorted({t["colonia"] for t in self.rows}):
            r = self.resumen(colonia=colonia)
            salida.append({"colonia": colonia, "total": r["total"], "alto": r["ALTO"],
                           "porcentaje_alto": r["porcentajes_riesgo"]["ALTO"],
                           "minutos_promedio": r["minutos_promedio"]})
        return sorted(salida, key=lambda t: (-t["alto"], t["colonia"]))

    def horarios(self):
        promedios = L.retardos_por_hora(self.rows)
        return sorted([{"hora": h, "trabajadores": sum(t["hora_entrada"] == h for t in self.rows),
                        "retardos_total": sum(t["retardos"] for t in self.rows if t["hora_entrada"] == h),
                        "retardos_promedio": round(p, 2)} for h, p in promedios.items()],
                      key=lambda t: (-t["retardos_total"], t["hora"]))

    def economia(self, empleados=None, rotacion_mensual=None, costo_por_salida=None,
                 proporcion_traslado=None):
        empleados = len(self.rows) if empleados is None else numero(empleados, "empleados", entero=True)
        rotacion = R.ROTACION_MENSUAL_EJEMPLO if rotacion_mensual is None else numero(rotacion_mensual, "rotación", 0, 100)
        costo = R.COSTO_POR_SALIDA if costo_por_salida is None else numero(costo_por_salida, "costo", 1)
        proporcion = R.PORCENTAJE_SALIDAS_POR_TRASLADO / 100 if proporcion_traslado is None else numero(proporcion_traslado, "proporción", 0, 1)
        return {"tipo": "Estimación económica; no pérdida observada ni ahorro garantizado", "moneda": "MXN",
                "supuestos": {"empleados": empleados, "rotacion_mensual_porcentaje": rotacion,
                              "costo_por_salida": costo, "proporcion_traslado": proporcion},
                "resultado": L.calcular_costo_rotacion(empleados, rotacion, costo, proporcion),
                "fuente": R.FUENTE_COSTO_SALIDA,
                "nota": "5 % mensual y 20 % por traslado son supuestos editables del equipo. "
                        "El conteo CSV se usa como plantilla salvo indicación expresa; no equivale a los 200 empleados del ejemplo. "
                        "F4 redondea salidas anuales y después salidas por traslado."}

    def simular(self, reduccion_minutos, colonia=None, medio=None, hora_entrada=None):
        reduccion_minutos = numero(reduccion_minutos, "reducción de minutos", 0, 240, entero=True)
        rows = self.filtrar(colonia, medio, hora_entrada)
        despues = deepcopy(rows)
        for t in despues:
            t["minutos"] = max(0, t["minutos"] - reduccion_minutos)
        antes, futuro = L.resumir_plantilla(rows), L.resumir_plantilla(despues)
        return {"tipo": "Simulación hipotética; NO datos observados", "reduccion_minutos": reduccion_minutos,
                "colonia": colonia, "medio": medio, "hora_entrada": hora_entrada,
                "antes": antes, "despues": futuro,
                "minutos_promedio_antes": round(L.promedio([t["minutos"] for t in rows]), 2) if rows else None,
                "minutos_promedio_despues": round(L.promedio([t["minutos"] for t in despues]), 2) if rows else None,
                "minutos_persona_ahorrados_por_trayecto": sum(a["minutos"] - b["minutos"] for a, b in zip(rows, despues)),
                "limite": "Mantiene transbordos, transporte, horarios y retardos sin cambios. "
                          "Reducir tiempo no demuestra reducción de renuncias ni retardos."}

    def ruta(self, colonia, costo_ruta_mensual=None, costo_por_salida=None,
             empleados=None, rotacion_mensual=None, proporcion_traslado=None):
        if not isinstance(colonia, str) or not colonia.strip():
            raise ValueError("Indica la colonia para evaluar la ruta.")
        rows = self.filtrar(colonia=colonia)
        if not rows:
            return {"tipo": "Sin datos", "nota": "No hay trabajadores en esa colonia; confirma la colonia."}
        costo = R.COSTO_POR_SALIDA if costo_por_salida is None else numero(costo_por_salida, "costo por salida", 1)
        mensual = L.estimar_costo_ruta(len(rows), R.COSTO_TRANSPORTE_POR_TRABAJADOR_ANIO) if costo_ruta_mensual is None else numero(costo_ruta_mensual, "costo ruta mensual", 1)
        eco = self.economia(empleados=empleados, rotacion_mensual=rotacion_mensual,
                            costo_por_salida=costo, proporcion_traslado=proporcion_traslado)
        alto = L.resumir_plantilla(rows)["ALTO"]
        asignadas = L.salidas_de_colonia(eco["resultado"]["salidas_traslado"], alto, L.resumir_plantilla(self.rows)["ALTO"])
        renuncias, posible = L.ruta_se_paga(mensual, costo, asignadas)
        return {"tipo": "Evaluación hipotética en MXN", "colonia": colonia, "pasajeros_supuesto": len(rows),
                "mensual": mensual, "anual": mensual * 12, "renuncias_a_evitar": renuncias,
                "salidas_asignadas_estimadas": asignadas, "equilibrio_potencial": posible,
                "economia_base": eco, "fuente": R.FUENTE_TRANSPORTE,
                "nota": "Estimación, no cotización. Se supone que viaja toda la colonia y se distribuyen salidas según riesgo alto. "
                        "Equilibrio potencial no implica rentabilidad: requiere que realmente se eviten esas salidas. "
                        "Faltan cotización, capacidad, recorrido, pasajeros confirmados y eficacia medida."}

    def negocio(self):
        return {"tipo": "Propuesta comercial del equipo", "precio_mxn_trabajador_mes": R.PRECIO_POR_TRABAJADOR_MES,
                "plantilla_csv": len(self.rows),
                "costos": L.calcular_costo_llegabien(len(self.rows), R.PRECIO_POR_TRABAJADOR_MES, R.COSTO_POR_SALIDA),
                "nota": "LlegaBien cobra diagnóstico y seguimiento de movilidad. Precio propuesto, pendiente de validar. "
                        "El transporte se cotiza aparte; no hay ahorro garantizado."}

    def ayuda(self):
        return {"funciones": ["Inicio", "Registro", "Plantilla", "Diagnóstico F1-F8", "Plan de rutas y horarios", "Asistente y reportes"],
                "reglas_riesgo": L.REGLA_RIESGO,
                "limites": "Solo lectura desde el chat. No predice renuncias individuales. No confirma causalidad. "
                           "TomTom del Plan estima viajes en coche y requiere su propia clave; el asistente no lo invoca. "
                           "Datos de ejemplo ficticios; fuentes históricas en docs/FUENTES.md, no verificadas de nuevo. "
                           "No conoce costos reales de escalonar horarios ni eficacia de rutas; hay que medirlos."}
