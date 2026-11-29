"""Climatología 1991–2020 de NASA POWER (MERRA-2) por punto o por zona.

Fuente: NASA POWER Climatology API (https://power.larc.nasa.gov/docs/services/api/temporal/climatology/).
Resolución nativa ~0,5° lat x 0,625° lon (~50 km): describe el clima REGIONAL de la celda, no el de la
localidad; en terreno montañoso la elevación de la celda difiere de la del lugar (se reporta).
Es reanálisis, no observación (CLAUDE.md, regla 11). Se envían coordenadas a power.larc.nasa.gov.

Unidades (definiciones oficiales de la API de parámetros de POWER):
  T2M, T2M_MAX, T2M_MIN, T2MDEW: °C | PRECTOTCORR: mm/día | WS10M: m/s | RH2M, CLOUD_AMT: % |
  ALLSKY_SFC_SW_DWN: MJ/m²/día (irradiancia horizontal global) | PS: kPa | QV2M: g/kg |
  WD10M: grados (la convención —desde/hacia— no está documentada en la definición de la fuente).

Misma fuente y periodo para localidades y para zonas dibujadas: la comparación es consistente.
"""
from __future__ import annotations

import math
import time

import numpy as np
import pandas as pd
import requests

from ambientia import red

URL = "https://power.larc.nasa.gov/api/temporal/climatology/point"
PARAMS = "T2M,T2M_MAX,T2M_MIN,PRECTOTCORR,WS10M,RH2M,ALLSKY_SFC_SW_DWN,PS,WD10M,CLOUD_AMT,T2MDEW,QV2M"
MESES = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]
DIAS = [31, 28.25, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
DIA_JULIANO_MEDIO = [17, 47, 75, 105, 135, 162, 198, 228, 258, 288, 318, 344]   # FAO-56, día medio del mes
PERIODO = "1991-2020"
GRID_LAT, GRID_LON = 0.5, 0.625


def celda(lat: float, lon: float) -> tuple[float, float]:
    """Centro de la celda MERRA-2 que contiene el punto (consultas por celda: sin duplicados)."""
    return round(round(lat / GRID_LAT) * GRID_LAT, 4), round(round(lon / GRID_LON) * GRID_LON, 4)


def _ra_mm_dia(lat_deg: float, j: int) -> float:
    """Radiación extraterrestre diaria (mm/día equivalentes), FAO-56 ec. 21."""
    phi = math.radians(lat_deg)
    dr = 1 + 0.033 * math.cos(2 * math.pi * j / 365)
    d = 0.409 * math.sin(2 * math.pi * j / 365 - 1.39)
    x = max(-1.0, min(1.0, -math.tan(phi) * math.tan(d)))
    ws = math.acos(x)
    ra_mj = (24 * 60 / math.pi) * 0.0820 * dr * (ws * math.sin(phi) * math.sin(d) + math.cos(phi) * math.cos(d) * math.sin(ws))
    return ra_mj * 0.408


def _et0_hargreaves(lat, tmean, tmax, tmin):
    """ET0 anual (mm) por Hargreaves-Samani a partir de los 12 valores mensuales. Es una ESTIMACIÓN."""
    tot = 0.0
    for m in range(12):
        rng = max(tmax[m] - tmin[m], 0.0)
        tot += 0.0023 * _ra_mm_dia(lat, DIA_JULIANO_MEDIO[m]) * (tmean[m] + 17.8) * math.sqrt(rng) * DIAS[m]
    return tot


def _dir_media(direccion, velocidad):
    """Dirección media (°) por promedio vectorial ponderado por velocidad. Misma convención que la fuente."""
    ok = ~np.isnan(direccion) & ~np.isnan(velocidad)
    if not ok.any():
        return float("nan")
    r = np.radians(direccion[ok])
    return float((math.degrees(math.atan2((np.sin(r) * velocidad[ok]).sum(), (np.cos(r) * velocidad[ok]).sum()))) % 360)


def punto(lat: float, lon: float, reintentos: int = 3) -> dict:
    """Climatología de la celda que contiene (lat, lon)."""
    clat, clon = celda(lat, lon)
    j = None
    for k in range(reintentos):
        try:
            r = red.get(URL, params={"start": 1991, "end": 2020, "latitude": clat, "longitude": clon, "community": "ag",
                                     "parameters": PARAMS, "format": "json"}, timeout=60)
            if r.status_code == 429:
                time.sleep(3 * (k + 1))
                continue
            r.raise_for_status()
            j = r.json()
            break
        except requests.RequestException:
            if k == reintentos - 1:
                raise
            time.sleep(2 * (k + 1))
    if j is None:
        raise RuntimeError("NASA POWER no respondió tras los reintentos (límite de peticiones HTTP 429)")
    p = j["properties"]["parameter"]

    def mes(nombre):
        if nombre not in p:
            return np.full(12, np.nan)
        a = np.array([p[nombre][m] for m in MESES], dtype=float)
        a[a < -900] = np.nan                                  # -999 = valor de relleno de la fuente
        return a

    t, tx, tn, pr, ws, rh = (mes(x) for x in ("T2M", "T2M_MAX", "T2M_MIN", "PRECTOTCORR", "WS10M", "RH2M"))
    sw, ps, wd, nub, rocio, qv = (mes(x) for x in ("ALLSKY_SFC_SW_DWN", "PS", "WD10M", "CLOUD_AMT", "T2MDEW", "QV2M"))
    if any(np.isnan(a).any() for a in (t, tx, tn, pr)):
        raise ValueError("NASA POWER devolvió valores de relleno (-999) para esta celda")
    dias = np.array(DIAS)
    media = lambda a: float(np.nanmean(a)) if not np.isnan(a).all() else float("nan")
    return {
        "mensual": pd.DataFrame({"t_media_c": t, "t_max_c": tx, "t_min_c": tn, "precip_mm": pr * dias, "viento_ms": ws,
                                 "dir_viento_deg": wd, "hr_pct": rh, "radiacion_mj_m2_dia": sw, "presion_kpa": ps,
                                 "nubosidad_pct": nub, "t_rocio_c": rocio, "humedad_esp_gkg": qv}, index=range(1, 13)),
        "anual": {"precip_anual_mm": float((pr * dias).sum()), "tmean_c": float(t.mean()), "tmax_c": float(tx.mean()),
                  "tmin_c": float(tn.mean()), "pet_mm": float(_et0_hargreaves(clat, t, tx, tn)),
                  "viento_ms": media(ws), "dir_viento_deg": _dir_media(wd, ws), "hr_pct": media(rh),
                  "radiacion_mj_m2_dia": media(sw), "presion_kpa": media(ps), "nubosidad_pct": media(nub),
                  "t_rocio_c": media(rocio), "humedad_esp_gkg": media(qv)},
        "celda": (clat, clon), "elevacion_celda_m": j["geometry"]["coordinates"][2], "periodo": PERIODO,
        "fuente": "NASA POWER (MERRA-2), climatología 1991–2020",
    }


def celdas_en(poligono, max_puntos: int = 9) -> list:
    """Centros de celda MERRA-2 dentro del polígono (máx. `max_puntos`, submuestreo uniforme); si ninguno, la del centroide."""
    minx, miny, maxx, maxy = poligono.bounds
    from shapely.geometry import Point
    celdas = []
    la = math.ceil(miny / GRID_LAT) * GRID_LAT
    while la <= maxy:
        lo = math.ceil(minx / GRID_LON) * GRID_LON
        while lo <= maxx:
            if poligono.contains(Point(lo, la)):
                celdas.append((round(la, 4), round(lo, 4)))
            lo += GRID_LON
        la += GRID_LAT
    if not celdas:
        c = poligono.centroid
        celdas = [celda(c.y, c.x)]
    if len(celdas) > max_puntos:                       # submuestreo uniforme
        idx = np.linspace(0, len(celdas) - 1, max_puntos).round().astype(int)
        celdas = [celdas[i] for i in sorted(set(idx))]
    return celdas


def zona(poligono, max_puntos: int = 9, on_progreso=None) -> dict:
    """Climatología de una zona libre: promedio de las celdas MERRA-2 cuyo centro cae dentro del polígono
    (o la celda del centroide si la zona es más chica que una celda). No depende de ninguna localidad."""
    celdas = celdas_en(poligono, max_puntos)
    res = []
    for i, (a, b) in enumerate(celdas, 1):
        res.append(punto(a, b))
        if on_progreso:
            on_progreso(i / len(celdas), f"clima: celda {i} de {len(celdas)}")
    mensual = sum(r["mensual"] for r in res) / len(res)
    anual = {k: float(np.nanmean([r["anual"][k] for r in res])) for k in res[0]["anual"]}
    return {"mensual": mensual, "anual": anual, "celdas": celdas, "n_celdas": len(celdas), "periodo": PERIODO,
            "elevacion_celda_m": float(np.mean([r["elevacion_celda_m"] for r in res])),
            "fuente": "NASA POWER (MERRA-2), climatología 1991–2020"}
