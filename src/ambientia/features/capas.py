"""Análisis por capas de una zona dibujada (polígono lon/lat, EPSG:4326).

Capas: terreno (WorldCover + Copernicus DEM), suelo (SoilGrids 2.0, 0-5 cm), bosque (Hansen GFC),
agua (JRC Global Surface Water) y atmósfera (NASA POWER). Cada capa es independiente: si una falla,
las demás siguen y el error queda registrado (nunca se rellena con 0).

Todas las lecturas son por ventana/subconjunto (no se descargan rásteres completos).
"""
from __future__ import annotations

import io
import math
import time
from concurrent.futures import ThreadPoolExecutor, as_completed, wait

import numpy as np
import rasterio
import requests
from rasterio.enums import Resampling
from rasterio.io import MemoryFile
from shapely import contains_xy

from ambientia import errores, red

from . import caudal, clima, raster

CAPA_NOMBRE = {"terreno": "terreno", "suelo": "suelo · ISRIC", "bosque": "bosque · Hansen", "agua": "agua · JRC", "atmosfera": "atmósfera · NASA POWER", "caudal": "caudal · Open-Meteo"}

HANSEN_URL = "https://storage.googleapis.com/earthenginepartners-hansen/GFC-2025-v1.13/Hansen_GFC-2025-v1.13_{v}_{t}.tif"
JRC_URL = "https://storage.googleapis.com/global-surface-water/downloads2021/occurrence/occurrence_{t}v1_4_2021.tif"
WCS_URL = "https://maps.isric.org/mapserv"
MAX_LADO_KM_RASTER_SIN_OVERVIEW = 80      # Hansen/JRC no tienen overviews: se limita el tamaño para no leer de más
MAX_GRADOS_WCS = 1.5

# SoilGrids 2.0 (documentación ISRIC): valor almacenado / factor = unidad convencional
SUELO_VARS = {"clay": ("Arcilla", 10.0, "%"), "sand": ("Arena", 10.0, "%"), "silt": ("Limo", 10.0, "%"),
              "soc": ("Carbono orgánico", 10.0, "g/kg"), "phh2o": ("pH en agua", 10.0, "pH")}


def _hansen_tile(tl, tn):
    top = tl + 10
    return f"{abs(top):02d}{'N' if top >= 0 else 'S'}_{abs(tn):03d}{'E' if tn >= 0 else 'W'}"


def _jrc_tile(tl, tn):
    top = tl + 10
    return f"{abs(tn)}{'E' if tn >= 0 else 'W'}_{abs(top)}{'N' if top >= 0 else 'S'}"


def _geom(poligono, n):
    minx, miny, maxx, maxy = poligono.bounds
    clat = (miny + maxy) / 2
    ancho_m = (maxx - minx) * 111320 * math.cos(math.radians(clat))
    alto_m = (maxy - miny) * 110574
    xs = minx + (np.arange(n) + 0.5) / n * (maxx - minx)
    ys = maxy - (np.arange(n) + 0.5) / n * (maxy - miny)
    X, Y = np.meshgrid(xs, ys)
    return (minx, miny, maxx, maxy), ancho_m, alto_m, contains_xy(poligono, X, Y)


def _lado_km(poligono):
    minx, miny, maxx, maxy = poligono.bounds
    clat = (miny + maxy) / 2
    return max((maxx - minx) * 111.32 * math.cos(math.radians(clat)), (maxy - miny) * 110.574)


# ------------------------------------------------------------------ bosque
def bosque(poligono, n_max: int = 700, solo_perdida: bool = False) -> dict:
    """Cobertura arbórea 2000 y pérdida 2001-2025 (Hansen GFC v1.13). Pérdida de cobertura ≠ deforestación permanente."""
    if _lado_km(poligono) > MAX_LADO_KM_RASTER_SIN_OVERVIEW:
        raise ValueError(f"Zona demasiado grande para Hansen (>{MAX_LADO_KM_RASTER_SIN_OVERVIEW} km de lado); dibuja una más chica.")
    minx, miny, maxx, maxy = poligono.bounds
    clat = (miny + maxy) / 2
    ancho_m = (maxx - minx) * 111320 * math.cos(math.radians(clat))
    alto_m = (maxy - miny) * 110574
    n = int(np.clip(max(ancho_m, alto_m) / 30, 80, n_max))
    box, ancho_m, alto_m, mask = _geom(poligono, n)
    if mask.sum() < 10:
        raise ValueError("Zona demasiado pequeña para muestrear.")
    with rasterio.Env(**raster.ENV):
        # solo_perdida: no se lee treecover2000 (la mitad de los bytes); se usa para el cálculo masivo por localidad
        cover = (np.zeros((n, n), "uint8") if solo_perdida else
                 raster.read_grid(*box, n, 10, lambda t: HANSEN_URL.format(v="treecover2000", t=t), _hansen_tile,
                                  Resampling.nearest, "uint8", 255))
        loss = raster.read_grid(*box, n, 10, lambda t: HANSEN_URL.format(v="lossyear", t=t), _hansen_tile,
                                Resampling.nearest, "uint8", 255)
    valido = mask & (cover != 255) & (loss != 255)
    if valido.sum() < 0.5 * mask.sum():
        raise ValueError("Sin cobertura Hansen suficiente en la zona (océano o fuera de teselas).")
    ha_px = (ancho_m / n) * (alto_m / n) / 1e4
    c, l = cover[valido], loss[valido]
    por_anio = {2000 + int(y): float((l == y).sum() * ha_px) for y in np.unique(l) if int(y) > 0}
    return {"cobertura_arborea_2000_pct": float(c.mean()), "area_con_arboles_2000_pct": float((c >= 30).mean() * 100),
            "perdida_pct": float((l > 0).mean() * 100), "perdida_ha": float((l > 0).sum() * ha_px), "perdida_por_anio_ha": por_anio,
            "valida_frac": round(float(valido.sum() / mask.sum()), 3),
            "fuente": "Hansen/UMD/Google/USGS/NASA GFC v1.13 (30 m). Año de pérdida = 2000 + valor (convención de Hansen)."}


# ------------------------------------------------------------------ agua
def agua(poligono, n_max: int = 700) -> dict:
    """Ocurrencia de agua superficial 1984-2021 (JRC GSW v1.4): % de observaciones con agua."""
    if _lado_km(poligono) > MAX_LADO_KM_RASTER_SIN_OVERVIEW:
        raise ValueError(f"Zona demasiado grande para JRC (>{MAX_LADO_KM_RASTER_SIN_OVERVIEW} km de lado); dibuja una más chica.")
    minx, miny, maxx, maxy = poligono.bounds
    clat = (miny + maxy) / 2
    n = int(np.clip(max((maxx - minx) * 111320 * math.cos(math.radians(clat)), (maxy - miny) * 110574) / 30, 80, n_max))
    box, ancho_m, alto_m, mask = _geom(poligono, n)
    with rasterio.Env(**raster.ENV):
        occ = raster.read_grid(*box, n, 10, lambda t: JRC_URL.format(t=t), _jrc_tile, Resampling.nearest, "uint8", 255)
    valido = mask & (occ <= 100)
    if valido.sum() < 0.5 * mask.sum():
        raise ValueError("Sin datos JRC suficientes en la zona.")
    o = occ[valido].astype(float)
    ha_px = (ancho_m / n) * (alto_m / n) / 1e4
    return {"ocurrencia_media_pct": float(o.mean()), "con_agua_alguna_vez_pct": float((o > 0).mean() * 100),
            "agua_frecuente_pct": float((o >= 50).mean() * 100), "agua_permanente_ha": float((o >= 90).sum() * ha_px),
            "valida_frac": round(float(valido.sum() / mask.sum()), 3),
            "fuente": "JRC Global Surface Water v1.4 (occurrence 1984-2021, 30 m). Es histórica: no mide caudal, calidad ni riesgo de inundación."}


# ------------------------------------------------------------------ suelo
def textura_usda(arena: float, arcilla: float) -> str:
    """Clase textural USDA a partir de arena y arcilla (%) medias. Aproximación sobre medias de la zona."""
    limo = 100.0 - arena - arcilla
    if limo + 1.5 * arcilla < 15:
        return "Arenoso"
    if limo + 1.5 * arcilla >= 15 and limo + 2 * arcilla < 30:
        return "Areno franco"
    if (7 <= arcilla < 20 and arena > 52 and limo + 2 * arcilla >= 30) or (arcilla < 7 and limo < 50 and limo + 2 * arcilla >= 30):
        return "Franco arenoso"
    if 7 <= arcilla < 27 and 28 <= limo < 50 and arena <= 52:
        return "Franco"
    if (limo >= 50 and 12 <= arcilla < 27) or (50 <= limo < 80 and arcilla < 12):
        return "Franco limoso"
    if limo >= 80 and arcilla < 12:
        return "Limoso"
    if 20 <= arcilla < 35 and limo < 28 and arena > 45:
        return "Franco arcillo arenoso"
    if 27 <= arcilla < 40 and 20 < arena <= 45:
        return "Franco arcilloso"
    if 27 <= arcilla < 40 and arena <= 20:
        return "Franco arcillo limoso"
    if arcilla >= 35 and arena > 45:
        return "Arcillo arenoso"
    if arcilla >= 40 and limo >= 40:
        return "Arcillo limoso"
    if arcilla >= 40 and arena <= 45 and limo < 40:
        return "Arcilloso"
    return "Sin clasificar"


def _wcs(var: str, bbox, prof="0-5cm", est="mean", reintentos=3):
    x0, y0, x1, y1 = bbox
    q = (f"map=/map/{var}.map&SERVICE=WCS&VERSION=2.0.1&REQUEST=GetCoverage&COVERAGEID={var}_{prof}_{est}&FORMAT=image/tiff"
         f"&SUBSET=long({x0:.5f},{x1:.5f})&SUBSET=lat({y0:.5f},{y1:.5f})"
         "&SUBSETTINGCRS=http://www.opengis.net/def/crs/EPSG/0/4326&OUTPUTCRS=http://www.opengis.net/def/crs/EPSG/0/4326")
    for k in range(reintentos):
        try:
            r = red.get(f"{WCS_URL}?{q}", timeout=90)
            if r.status_code == 200 and "tiff" in r.headers.get("content-type", ""):
                return r.content
            err = f"HTTP {r.status_code}: {r.text[:120]}"
        except requests.RequestException as e:
            err = str(e)[:120]
        time.sleep(2 * (k + 1))
    raise RuntimeError(f"SoilGrids WCS no respondió para {var}: {err}")


def suelo(poligono, profundidad="0-5cm") -> dict:
    """Propiedades del suelo a 250 m (SoilGrids 2.0, media predicha) dentro de la zona.
    El valor 0 se trata como SIN DATO (celdas fuera de la máscara de suelo: urbano, agua, etc.); es una inferencia,
    la documentación consultada no define el nodata del WCS."""
    minx, miny, maxx, maxy = poligono.bounds
    pad = 0.003                                                       # ~1 celda de 250 m para cubrir bordes
    bbox = (minx - pad, miny - pad, maxx + pad, maxy + pad)
    if (bbox[2] - bbox[0]) > MAX_GRADOS_WCS or (bbox[3] - bbox[1]) > MAX_GRADOS_WCS:
        raise ValueError(f"Zona demasiado grande para SoilGrids WCS (>{MAX_GRADOS_WCS}°); dibuja una más chica.")
    res, grids = {}, {}
    with ThreadPoolExecutor(5) as ex:
        futs = {ex.submit(_wcs, v, bbox, profundidad): v for v in SUELO_VARS}
        for f in as_completed(futs):
            v = futs[f]
            with MemoryFile(f.result()) as mf, mf.open() as s:
                a = s.read(1).astype(float)
                tr = s.transform
            grids[v] = (a, tr)
    for v, (a, tr) in grids.items():
        h, w = a.shape
        xs = tr.c + (np.arange(w) + 0.5) * tr.a
        ys = tr.f + (np.arange(h) + 0.5) * tr.e
        X, Y = np.meshgrid(xs, ys)
        m = contains_xy(poligono, X, Y) & (a != 0)
        nom, fac, unidad = SUELO_VARS[v]
        if m.sum() < 3:
            res[v] = {"nombre": nom, "unidad": unidad, "media": None, "p5": None, "p95": None, "valida_frac": 0.0}
            continue
        val = a[m] / fac
        tot = contains_xy(poligono, X, Y).sum()
        res[v] = {"nombre": nom, "unidad": unidad, "media": float(val.mean()), "p5": float(np.percentile(val, 5)),
                  "p95": float(np.percentile(val, 95)), "valida_frac": round(float(m.sum() / max(tot, 1)), 3)}
    if all(res[v]["media"] is None for v in res):
        raise ValueError("SoilGrids no tiene datos de suelo en esta zona (probablemente urbana, agua o roca).")
    tex = None
    if res["sand"]["media"] is not None and res["clay"]["media"] is not None:
        tex = textura_usda(res["sand"]["media"], res["clay"]["media"])
    return {"props": res, "textura_usda": tex, "profundidad": profundidad,
            "fuente": "SoilGrids 2.0 (ISRIC, 250 m, media predicha, 0-5 cm). Modelo estadístico con incertidumbre; "
                      "no sustituye análisis de laboratorio. Celdas no-suelo (urbano, agua, hielo) sin dato."}


# ------------------------------------------------------------------ suelo en profundidad
PROFUNDIDADES = ["0-5cm", "5-15cm", "15-30cm", "30-60cm", "60-100cm", "100-200cm"]      # intervalos estándar de SoilGrids (cm)
LIMITES_CM = [0, 5, 15, 30, 60, 100, 200]


def _tiff_a_array(contenido: bytes):
    with MemoryFile(contenido) as mf, mf.open() as s:
        return s.read(1).astype(float), s.transform


def suelo_perfil(poligono, props=("clay", "sand", "soc", "phh2o"), profundidades=PROFUNDIDADES, workers: int = 4,
                 on_progreso=None) -> dict:
    """Propiedades del suelo por intervalo de profundidad (SoilGrids 2.0, media predicha) sobre el bbox de la zona.
    Devuelve grillas {prop: {profundidad: array}} en unidades convencionales; el valor 0 se trata como sin dato (NaN)."""
    minx, miny, maxx, maxy = poligono.bounds
    pad = 0.003
    bbox = (minx - pad, miny - pad, maxx + pad, maxy + pad)
    if (bbox[2] - bbox[0]) > MAX_GRADOS_WCS or (bbox[3] - bbox[1]) > MAX_GRADOS_WCS:
        raise ValueError(f"Zona demasiado grande para SoilGrids WCS (>{MAX_GRADOS_WCS}°); dibuja una más chica.")
    combos = [(v, d) for v in props for d in profundidades]
    crudos = {}
    with ThreadPoolExecutor(workers) as ex:
        futs = {ex.submit(_wcs, v, bbox, d): (v, d) for v, d in combos}
        for f in as_completed(futs):
            crudos[futs[f]] = _tiff_a_array(f.result())
            if on_progreso:
                on_progreso(len(crudos) / len(combos), f"suelo por profundidad: {len(crudos)} de {len(combos)} capas")
    grids, tr = {v: {} for v in props}, None
    for (v, d), (a, tr) in crudos.items():
        a = a.copy()
        a[a == 0] = np.nan
        grids[v][d] = a / SUELO_VARS[v][1]
    if all(np.isnan(a).all() for g in grids.values() for a in g.values()):
        raise ValueError("SoilGrids no tiene datos de suelo en esta zona (urbana, agua o roca).")
    return {"grids": grids, "transform": tr, "shape": next(iter(crudos.values()))[0].shape, "profundidades": list(profundidades),
            "unidades": {v: SUELO_VARS[v][2] for v in props}, "nombres": {v: SUELO_VARS[v][0] for v in props},
            "fuente": "SoilGrids 2.0 (ISRIC, 250 m, media predicha por intervalo de profundidad). Modelo con incertidumbre; "
                      "el 0 se trató como «sin dato» (inferencia)."}


def caudal_zona(poligono) -> dict:
    """Caudal del río en el centroide de la zona (GloFAS v4 vía Open-Meteo): 4 ventanas de 14 días → media y variabilidad estacional."""
    c = poligono.centroid
    r = caudal.muestreo_estacional(c.y, c.x)
    return {**r, "lat": c.y, "lon": c.x, "celda": caudal.celda(c.y, c.x), "anio": caudal.ANIO_MUESTRA,
            "fuente": "GloFAS v4 (reanálisis de caudal) vía Open-Meteo Flood API, rejilla 0,05° (~5 km); CC BY 4.0. Valor modelado de la celda, no una medición."}


# ------------------------------------------------------------------ orquestador
def analizar(poligono, on_listo=None, workers: int = 5, omitir: set | None = None, on_tick=None) -> dict:
    """Ejecuta todas las capas en paralelo. Devuelve {capa: {ok, datos|error, seg}}.

    on_listo(capa, resultado): se llama (en el hilo que invoca) cuando termina cada capa.
    on_tick(fracciones: dict, hechas: int, total: int): se llama cada ~0.4 s con la fracción 0–1 de cada capa
      (las capas sin sub-progreso pasan de 0 a 1 al terminar: el porcentaje es honesto, no una animación).
    omitir: servicios sin respuesta (claves de red.SERVICIOS): sus capas fallan al instante en vez de esperar un tiempo agotado.
    """
    estado = {"terreno": 0.0, "suelo": 0.0, "bosque": 0.0, "agua": 0.0, "atmosfera": 0.0, "caudal": 0.0}
    tareas = {"terreno": raster.perfil_zona, "suelo": suelo, "bosque": bosque, "agua": agua, "caudal": caudal_zona,
              "atmosfera": lambda p: clima.zona(p, on_progreso=lambda f, _t="": estado.__setitem__("atmosfera", min(float(f), 0.99)))}
    out = {}
    omitir = omitir or set()

    def correr(nombre):
        t0 = time.time()
        if red.CAPA_A_SERVICIO.get(nombre) in omitir:      # servicio sin respuesta: no se espera un tiempo de espera completo
            estado[nombre] = 1.0
            return nombre, {"ok": False, "error": "Sin conexión con el servicio de esta capa (se usan datos precargados).",
                            "seg": 0.0, "sin_servicio": True}
        try:
            r = {"ok": True, "datos": tareas[nombre](poligono), "seg": round(time.time() - t0, 1)}
        except Exception as e:  # noqa: BLE001  una capa no debe tumbar a las demás
            r = {"ok": False, "error": errores.amable(e, CAPA_NOMBRE.get(nombre)), "error_tecnico": errores.limpiar_texto(f"{type(e).__name__}: {e}", 300),
                 "seg": round(time.time() - t0, 1), "sin_servicio": errores.es_de_conectividad(e)}
        estado[nombre] = 1.0
        return nombre, r

    with ThreadPoolExecutor(workers) as ex:
        pendientes = {ex.submit(correr, n) for n in tareas}
        while pendientes:
            hechos, pendientes = wait(pendientes, timeout=0.4)
            for f in hechos:
                nombre, r = f.result()
                out[nombre] = r
                if on_listo:
                    on_listo(nombre, r)
            if on_tick:
                on_tick(dict(estado), len(out), len(tareas))
    return out
