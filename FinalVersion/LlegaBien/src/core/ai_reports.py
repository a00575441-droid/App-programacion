"""Reportes deterministas, visibles y exportables sin conexión."""
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from xml.sax.saxutils import escape

from src.core import logic as L
from src.core import datos_referencia as R


@dataclass
class Report:
    title: str
    sections: list

    @property
    def text(self):
        parts = [self.title]
        for heading, content in self.sections:
            parts.extend(["", heading.upper()])
            if isinstance(content, list):
                parts.extend(" | ".join(map(str, row)) for row in content)
            else:
                parts.append(content)
        return "\n".join(parts)

    def export(self, path):
        path = Path(path)
        if path.suffix.lower() in (".txt", ".md"):
            path.write_text(self.text, encoding="utf-8")
            return
        if path.suffix.lower() != ".pdf":
            raise ValueError("Elige PDF, TXT o Markdown.")
        from reportlab.lib import colors
        from reportlab.lib.enums import TA_LEFT
        from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
        from reportlab.lib.pagesizes import A4
        from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, LongTable, TableStyle

        styles = getSampleStyleSheet()
        styles.add(ParagraphStyle(name="BodyLB", fontName="Helvetica", fontSize=10, leading=15,
                                 spaceAfter=7, alignment=TA_LEFT, textColor=colors.HexColor("#14213D")))
        styles["Title"].textColor = colors.HexColor("#01847D")
        styles["Heading2"].textColor = colors.HexColor("#016A64")
        story = [Paragraph(escape(self.title), styles["Title"]), Spacer(1, 12)]

        def paragraph(text):
            return Paragraph(escape(str(text)).replace("\n", "<br/>"), styles["BodyLB"])

        for heading, content in self.sections:
            story.append(Paragraph(escape(heading), styles["Heading2"]))
            if isinstance(content, list):
                table = LongTable([[paragraph(c) for c in row] for row in content],
                                  colWidths=[(A4[0] - 88) / len(content[0])] * len(content[0]), repeatRows=1)
                table.setStyle(TableStyle([
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E2F2EF")),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F0F3F2")]),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 7), ("RIGHTPADDING", (0, 0), (-1, -1), 7),
                    ("TOPPADDING", (0, 0), (-1, -1), 7), ("BOTTOMPADDING", (0, 0), (-1, -1), 7)]))
                story.append(table)
            else:
                story.extend(paragraph(line) for line in content.split("\n") if line)
            story.append(Spacer(1, 9))

        def footer(canvas, doc):
            canvas.setFont("Helvetica", 8)
            canvas.setFillColor(colors.HexColor("#56605E"))
            canvas.drawString(44, 25, "LlegaBien | Diagnóstico de movilidad | Estimaciones sujetas a validación")
            canvas.drawRightString(A4[0] - 44, 25, str(doc.page))

        SimpleDocTemplate(str(path), pagesize=A4, rightMargin=44, leftMargin=44,
                          topMargin=40, bottomMargin=45, title=self.title,
                          author="LlegaBien").build(story, onFirstPage=footer, onLaterPages=footer)


def build_report(analytics, colonia=None, medio=None, hora_entrada=None, reduccion_minutos=None,
                 empleados=None, rotacion_mensual=None, costo_por_salida=None,
                 proporcion_traslado=None, costo_ruta_mensual=None):
    r = analytics.resumen(colonia, medio, hora_entrada)
    scope = {"colonia": colonia, "medio": medio, "hora_entrada": hora_entrada}
    # Para que todas las tablas y estimaciones tengan el mismo universo filtrado.
    from copy import copy
    a = copy(analytics)
    a.rows = analytics.filtrar(**scope)
    economic_inputs = {"empleados": empleados, "rotacion_mensual": rotacion_mensual,
                       "costo_por_salida": costo_por_salida, "proporcion_traslado": proporcion_traslado}
    colonias, horarios, eco = a.colonias(), a.horarios(), a.economia(**economic_inputs)
    resumen = (f"Se analizaron {r['total']} registros válidos: {r['ALTO']} en riesgo alto "
               f"({r['porcentajes_riesgo']['ALTO']} %). Tiempo promedio: {r['minutos_promedio']} minutos. "
               "Estos indicadores describen la encuesta, no prueban causas de renuncia.") if r["total"] else "No hay registros válidos para este alcance. No se puede emitir un diagnóstico."
    alcance = ", ".join(f"{k}: {v}" for k, v in scope.items() if v) or "Toda la plantilla CSV"
    sections = [
        ("Resumen ejecutivo", resumen + f"\nAlcance: {alcance}. Generado localmente: " + datetime.now().astimezone().isoformat(timespec="minutes")),
        ("Datos observados y calidad", r["nota"] + "\nArchivos y filas válidas antes de filtros: " + str(r["fuentes_csv"]) + "\n" + "\n".join(r["avisos"])),
        ("Indicadores principales - cálculos Python", [["Indicador", "Resultado"],
            ["Total de trabajadores", r["total"]], ["Riesgo alto", f"{r['ALTO']} ({r['porcentajes_riesgo']['ALTO']} %)"],
            ["Riesgo medio", r["MEDIO"]], ["Riesgo bajo", r["BAJO"]],
            ["Traslado promedio (min)", r["minutos_promedio"] if r["total"] else "Sin datos"],
            ["Traslados de 60 min o más", f"{r['porcentaje_largos']} %"], ["Retardos mensuales totales", r["retardos_total_mes"]]]),
        ("Tabla de colonias", [["Colonia", "Personas", "Riesgo alto", "Min promedio"]] +
             [[c["colonia"], c["total"], c["alto"], c["minutos_promedio"]] for c in colonias]),
        ("Horarios y retardos mensuales", [["Entrada", "Personas", "Total retardos", "Promedio/persona"]] +
             [[h["hora"], h["trabajadores"], h["retardos_total"], h["retardos_promedio"]] for h in horarios]),
        ("Identificación de riesgos", "\n".join(L.generar_alertas(r["porcentaje_largos"], [(c["colonia"], c["alto"]) for c in colonias])) or "Sin alertas por umbrales del equipo; esto no garantiza ausencia de riesgos."),
        ("Análisis económico - estimación", (f"Costo anual total estimado de rotación: {L.formato_pesos(eco['resultado']['costo_total'])} MXN. "
             f"Parte atribuida hipotéticamente al traslado: {L.formato_pesos(eco['resultado']['costo_traslado'])} MXN.\n"
             f"Supuestos: {eco['supuestos']}.\n{eco['nota']}") if r["total"] else "Faltan trabajadores y parámetros de empresa para estimar costos."),
    ]
    if r["total"]:
        reduction = 15 if reduccion_minutos is None else reduccion_minutos
        sim = a.simular(reduction)
        sections.append(("Comparación de escenarios - simulación hipotética",
                         f"Reducir {reduction} minutos por trayecto: promedio {sim['minutos_promedio_antes']} a "
                         f"{sim['minutos_promedio_despues']} min; riesgo alto {sim['antes']['ALTO']} a {sim['despues']['ALTO']}. " + sim["limite"]))
        if colonias:
            ruta = a.ruta(colonias[0]["colonia"], costo_ruta_mensual=costo_ruta_mensual, **economic_inputs)
            sections.append(("Transporte frente a horarios escalonados",
                             f"Ruta en {ruta['colonia']}: {L.formato_pesos(ruta['mensual'])} MXN/mes estimados; "
                             f"requiere evitar {ruta['renuncias_a_evitar']} renuncias/año para cubrirse.\n{ruta['nota']}\n"
                             "Horarios escalonados: faltan costo operativo, restricciones de turnos y ahorro medido. "
                             "No se puede afirmar qué opción es más rentable con estos datos."))
        sections.append(("Recomendaciones locales basadas en indicadores",
                         (f"Priorizar entrevistas y un piloto en {colonias[0]['colonia']} por su conteo de riesgo alto. " if colonias and colonias[0]["alto"] else "Revisar necesidades por colonia. ") +
                         "Comparar el total y el promedio de retardos antes de elegir un turno. "
                         "Solicitar cotización de ruta y medir tiempos y asistencia antes/después de un piloto de horarios. "
                         "Validar los supuestos con RH; no son recomendaciones generadas por IA."))
    sections.extend([
        ("Conclusiones y datos faltantes", "Los CSV permiten describir riesgo y traslados. Para decidir inversiones faltan "
         "rotación real, entrevistas de salida, cotización, ocupación y eficacia del piloto. "
         "Las simulaciones no modifican datos ni garantizan ahorros."),
        ("Fuentes y supuestos utilizados", "CSV locales (ejemplo ficticio y captura del usuario). "
         "Funciones F1-F8 en src/core/logic.py. Reglas de riesgo: " + str(L.REGLA_RIESGO) + "\n" +
         eco["fuente"] + "\n" + R.FUENTE_TRANSPORTE +
         "\nReferencias históricas del proyecto: src/core/datos_referencia.py y docs/FUENTES.md; no verificadas en vivo. "
         "Rotación mensual de ejemplo y proporción por traslado: supuestos del equipo, no observaciones.")])
    return Report("LlegaBien | Reporte de diagnóstico de movilidad", sections)
