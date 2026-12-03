"""Presentación humana de evidencia calculada, independiente de la redacción de IA."""
from src.core.logic import formato_pesos


def evidence_text(evidence):
    parts = []
    for item in evidence:
        name, result = item["herramienta"], item["resultado"]
        if isinstance(result, dict) and result.get("aviso"):
            parts.append(result["aviso"])
        elif name == "resumen":
            parts.append(f"Plantilla consultada: {result['total']} personas. Riesgo alto: {result['ALTO']}, "
                         f"medio: {result['MEDIO']}, bajo: {result['BAJO']}. "
                         f"Riesgo alto: {result['porcentajes_riesgo']['ALTO']} %. "
                         f"Traslado promedio: {result['minutos_promedio']} min. Retardos mensuales: {result['retardos_total_mes']}.\n" +
                         result["nota"] + "\n" + "\n".join(result["avisos"]))
        elif name == "colonias":
            parts.append("Colonia | Personas | Riesgo alto | Min promedio\n" + "\n".join(
                f"{c['colonia']} | {c['total']} | {c['alto']} | {c['minutos_promedio']}" for c in result))
        elif name == "horarios":
            parts.append("Entrada | Personas | Retardos mensuales | Promedio/persona\n" + "\n".join(
                f"{h['hora']} | {h['trabajadores']} | {h['retardos_total']} | {h['retardos_promedio']}" for h in result))
        elif name == "economia":
            r, s = result["resultado"], result["supuestos"]
            parts.append(f"Estimación anual: {formato_pesos(r['costo_total'])} MXN por rotación total; "
                         f"{formato_pesos(r['costo_traslado'])} MXN atribuidos hipotéticamente al traslado.\n"
                         f"Supuestos: {s['empleados']} empleados, {s['rotacion_mensual_porcentaje']} % de rotación mensual, "
                         f"{formato_pesos(s['costo_por_salida'])} MXN por salida y proporción por traslado {s['proporcion_traslado']}.\n" +
                         result["nota"] + "\n" + result["fuente"])
        elif name == "simular":
            parts.append(f"Simulación de reducción de {result['reduccion_minutos']} min: "
                         f"promedio {result['minutos_promedio_antes']} a {result['minutos_promedio_despues']} min; "
                         f"riesgo alto {result['antes']['ALTO']} a {result['despues']['ALTO']}. " + result["limite"])
        elif name == "ruta":
            if result.get("tipo") == "Sin datos":
                parts.append(result["nota"])
            else:
                parts.append(f"Ruta hipotética en {result['colonia']}: {formato_pesos(result['mensual'])} MXN/mes; "
                             f"{formato_pesos(result['anual'])} MXN/año. "
                             f"Para cubrir el costo: evitar {result['renuncias_a_evitar']} salidas/año.\n" + result["nota"])
        elif name == "negocio":
            parts.append(f"Propuesta: {formato_pesos(result['precio_mxn_trabajador_mes'])} MXN por trabajador/mes. "
                         f"Plantilla: {result['plantilla_csv']}; mensualidad: {formato_pesos(result['costos']['mensual'])} MXN.\n" + result["nota"])
        elif name == "ayuda":
            parts.append("Funciones: " + ", ".join(result["funciones"]) + ".\n" + result["limites"])
        elif name == "reporte":
            parts.append(result["reporte"])
    return "\n\n".join(parts)
