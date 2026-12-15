"""Coordenadas y tiempos de viaje entre puntos.

Con clave de OpenRouteService se usan direcciones y tiempos reales por carretera.
Sin clave solo se aceptan coordenadas y el tiempo se estima en línea recta.
"""

import json
import math
import re
from pathlib import Path

import requests

API = "https://api.heigit.org"  # antes api.openrouteservice.org, retirada en 2026
MAX_ELEMENTOS_MATRIZ = 3500  # límite del plan gratuito de ORS por petición
CACHE = Path(__file__).parent / "geocache.json"
_COORDENADAS = re.compile(r"^\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*$")


def _leer_cache() -> dict:
    if CACHE.exists():
        return json.loads(CACHE.read_text(encoding="utf-8"))
    return {}


def geocodificar(
    texto: str, api_key: str, pais: str = "", cerca: tuple[float, float] | None = None
) -> tuple[float, float, str]:
    """Devuelve (lat, lon, dirección encontrada) de una dirección o de un texto «lat, lon».

    Con `cerca` se prefieren los resultados próximos a ese punto, para no confundir
    calles con el mismo nombre en otros pueblos.
    """
    m = _COORDENADAS.match(texto)
    if m:
        return float(m[1]), float(m[2]), "Coordenadas"

    clave = f"{pais.upper()}|{texto.strip().lower()}"
    cache = _leer_cache()
    if len(cache.get(clave, [])) == 3:
        lat, lon, etiqueta = cache[clave]
        return lat, lon, etiqueta

    if not api_key:
        raise ValueError(
            f"Para buscar la dirección «{texto}» hace falta la clave de OpenRouteService. "
            "También puedes escribir sus coordenadas como «lat, lon»."
        )

    params = {"api_key": api_key, "text": texto, "size": 1}
    if pais:
        params["boundary.country"] = pais
    if cerca:
        params["focus.point.lat"], params["focus.point.lon"] = cerca
    r = requests.get(f"{API}/pelias/v1/search", params=params, timeout=20)
    if r.status_code != 200:
        raise RuntimeError(f"OpenRouteService respondió {r.status_code} al buscar «{texto}»: {r.text[:300]}")
    resultados = r.json().get("features") or []
    if not resultados:
        raise ValueError(f"No se ha encontrado la dirección «{texto}».")

    lon, lat = resultados[0]["geometry"]["coordinates"]
    etiqueta = resultados[0]["properties"].get("label", "")
    cache[clave] = [lat, lon, etiqueta]
    CACHE.write_text(json.dumps(cache, ensure_ascii=False, indent=1), encoding="utf-8")
    return lat, lon, etiqueta


def matriz_carretera(puntos: list[tuple[float, float]], nombres: list[str], api_key: str) -> list[list[int]]:
    """Minutos de viaje en coche entre cada par de puntos, según OpenRouteService."""
    n = len(puntos)
    if n > MAX_ELEMENTOS_MATRIZ:
        raise ValueError(f"Demasiados puntos ({n}) para el plan gratuito de OpenRouteService.")

    ubicaciones = [[lon, lat] for lat, lon in puntos]
    filas_por_peticion = max(1, MAX_ELEMENTOS_MATRIZ // n)
    matriz = []
    for inicio in range(0, n, filas_por_peticion):
        origenes = list(range(inicio, min(inicio + filas_por_peticion, n)))
        r = requests.post(
            f"{API}/openrouteservice/v2/matrix/driving-car",
            json={"locations": ubicaciones, "sources": origenes, "metrics": ["duration"]},
            headers={"Authorization": api_key},
            timeout=60,
        )
        if r.status_code != 200:
            raise RuntimeError(f"OpenRouteService respondió {r.status_code} al calcular tiempos: {r.text[:300]}")
        for i, fila in zip(origenes, r.json()["durations"]):
            for j, segundos in enumerate(fila):
                if segundos is None:
                    raise ValueError(f"No hay ruta por carretera entre «{nombres[i]}» y «{nombres[j]}».")
            matriz.append([round(s / 60) for s in fila])
    return matriz


def matriz_linea_recta(puntos: list[tuple[float, float]], velocidad_kmh: float) -> list[list[int]]:
    """Minutos de viaje estimados en línea recta a una velocidad media."""

    def minutos(a, b):
        lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
        h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
        km = 2 * 6371 * math.asin(math.sqrt(h))
        return round(km / velocidad_kmh * 60)

    return [[minutos(a, b) for b in puntos] for a in puntos]
