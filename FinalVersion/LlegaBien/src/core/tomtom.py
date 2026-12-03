"""Conexión con TomTom: cuánto se tarda en coche de una colonia a la empresa, según la hora.

Usa dos servicios de TomTom "Orbis" (los que incluye el plan gratis Freemium) con la misma clave:
  1. Geocoding API: convierte un lugar ("Las Joyas, León, Guanajuato") en coordenadas.
  2. Routing API (calculateRoute): calcula el tiempo de viaje para llegar a cierta hora.
La clave NO va en el código: se escribe únicamente en la ventana de Plan de acción.
"""
from datetime import date, timedelta

import requests

URL_LUGAR = "https://api.tomtom.com/maps/orbis/places/geocode"
URL_RUTA = "https://api.tomtom.com/maps/orbis/routing/calculateRoute/{origen}:{destino}/json"
CENTRO_LEON = (21.1250, -101.6860)   # (latitud, longitud): la búsqueda prefiere lugares cerca de León
ESPERA_MAXIMA = 15                   # segundos


# ---------- Funciones sin internet (se pueden probar con unittest) ----------
def proxima_fecha_laboral(hora: str, hoy: date) -> str:
    """Fecha y hora del próximo día hábil (lunes a viernes), a partir de mañana.
    TomTom pide la hora en formato "2026-11-20T06:30:00" (hora local de León)."""
    dia = hoy + timedelta(days=1)
    while dia.weekday() >= 5:          # 5 = sábado, 6 = domingo
        dia = dia + timedelta(days=1)
    return f"{dia.isoformat()}T{hora}:00"


def extraer_coordenadas(datos: dict) -> tuple:
    """Del JSON de Geocoding saca (latitud, longitud) del primer resultado.
    Ojo: TomTom Orbis manda las coordenadas al revés: [longitud, latitud]."""
    if not datos["results"]:
        raise ValueError("No se encontró el lugar")
    longitud, latitud = datos["results"][0]["position"]["coordinates"][:2]
    return latitud, longitud


def extraer_minutos(datos: dict) -> int:
    """Del JSON de Routing saca el tiempo de viaje en minutos."""
    segundos = datos["routes"][0]["summary"]["travelTimeInSeconds"]
    return round(segundos / 60)


# ---------- Funciones que sí usan internet ----------
def buscar_coordenadas(lugar: str, clave: str) -> tuple:
    """Pregunta a TomTom las coordenadas de un lugar de México."""
    respuesta = requests.get(
        URL_LUGAR,
        params={"query": lugar, "countryCodesIso2": "MX", "maxResults": 1,
                "position": f"{CENTRO_LEON[1]},{CENTRO_LEON[0]}"},     # aquí va longitud,latitud
        headers={"TomTom-Api-Key": clave, "TomTom-Api-Version": "2", "Attributes": "results"},
        timeout=ESPERA_MAXIMA,
    )
    respuesta.raise_for_status()      # 401/403 = clave mala, 429 = demasiadas consultas
    return extraer_coordenadas(respuesta.json())


def minutos_de_viaje(origen: tuple, destino: tuple, llegada: str, clave: str) -> int:
    """Minutos en coche de origen a destino para LLEGAR a la hora indicada (arriveAt),
    con el tráfico típico de esa hora (traffic=historical)."""
    respuesta = requests.get(
        URL_RUTA.format(origen=f"{origen[0]},{origen[1]}", destino=f"{destino[0]},{destino[1]}"),
        params={"key": clave, "apiVersion": 2, "arriveAt": llegada, "traffic": "historical"},
        timeout=ESPERA_MAXIMA,
    )
    respuesta.raise_for_status()
    return extraer_minutos(respuesta.json())


def comparar_horarios(colonia: str, direccion_empresa: str, horas: list, clave: str) -> list:
    """Para cada hora de entrada regresa (hora, minutos) de la colonia a la empresa.
    Hace 2 búsquedas de lugar + 1 ruta por hora (con 3 horas son 5 consultas)."""
    origen = buscar_coordenadas(f"{colonia}, León, Guanajuato", clave)
    destino = buscar_coordenadas(direccion_empresa, clave)
    hoy = date.today()
    resultados = []
    for hora in horas:
        llegada = proxima_fecha_laboral(hora, hoy)
        resultados.append((hora, minutos_de_viaje(origen, destino, llegada, clave)))
    return resultados
