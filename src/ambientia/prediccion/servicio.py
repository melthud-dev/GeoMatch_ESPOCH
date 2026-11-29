"""Orquesta la predicción por fecha: serie histórica -> estadística -> validación -> (pronóstico numérico). Sin Streamlit.

Reglas de honestidad que aplica:
  - Si la fecha objetivo cae dentro de la serie histórica (p. ej. 2019-04-03), el año objetivo se EXCLUYE de la estimación:
    el resultado es un hindcast fuera de muestra y se puede comparar con lo observado sin trampa.
  - La validación se cachea en disco por (celdas, variable, parámetros).
  - Si un servicio externo falla, el cálculo continúa con lo que haya (almacén local) y el aviso queda en `avisos`.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from . import estadistica as est
from . import fuentes
from . import validacion as val

ROOT = Path(__file__).resolve().parents[3]
CACHE_VALIDACION = ROOT / "datos" / "interim" / "validacion_cache"
VERSION_METODO = "1"       # súbela si cambia el método: invalida la caché de validación


def _clave(celdas, var, w, n, paso) -> str:
    return hashlib.sha1(json.dumps([sorted(map(list, celdas)), var, w, n, paso, VERSION_METODO]).encode()).hexdigest()[:20]


def validar_variable(celdas, var, M, anios, w=7, n_val=12, paso=10, cache_dir: Path | None = CACHE_VALIDACION) -> dict:
    f = None
    if cache_dir is not None:
        cache_dir.mkdir(parents=True, exist_ok=True)
        f = cache_dir / f"{_clave(celdas, var, w, n_val, paso)}.json"
        if f.exists():
            return json.loads(f.read_text(encoding="utf-8"))
    v = val.hindcast_precip(M, anios, w, n_val, paso) if var == "precip_mm" else val.hindcast_continua(M, anios, var, w, n_val, paso)
    if f is not None:
        f.write_text(json.dumps(v, default=float), encoding="utf-8")
    return v


def calcular(lugar: dict, fechas, variables: list, modo: str, on_progreso=None, hoy=None, validar: bool = True, nwp: bool = True,
             w: int = 7, n_val: int = 12, paso: int = 10, caidos: frozenset | set = frozenset(), cache_dir=CACHE_VALIDACION) -> dict:
    """lugar = {tipo: 'locality'|'drawn_zone', nombre, lat, lon, celdas: [(lat, lon), ...]}. modo ∈ {'dinamico','estatico'}."""
    hoy = pd.Timestamp(hoy).normalize() if hoy is not None else pd.Timestamp.now().normalize()
    fechas = sorted({pd.Timestamp(f).normalize() for f in fechas})
    cb = on_progreso or (lambda f, t="": None)
    modo_datos = "estatico" if (modo == "estatico" or "power" in caidos) else "dinamico"
    res = {"lugar": lugar, "fechas": fechas, "hoy": hoy, "modo_pedido": modo, "modo_datos": modo_datos, "avisos": [],
           "variables": {}, "nwp": None, "nwp_error": None}
    if modo == "dinamico" and "power" in caidos:
        res["avisos"].append("NASA POWER no responde: se usa el almacén local de series históricas.")

    # --- 1) serie histórica ---
    serie, info = fuentes.serie_lugar([tuple(c) for c in lugar["celdas"]], modo_datos, on_progreso=lambda f, t="": cb(("serie", f), t))
    res["fuente"] = info
    res["serie_hasta"] = serie.index.max()

    # --- 2) estadística por variable y fecha ---
    for k, var in enumerate(variables):
        anios, M = est.matriz_anual(serie[var])
        por_fecha = {}
        for f in fechas:
            c = est.indice_calendario(f)
            excl = int(f.year) if int(f.year) in set(anios) else None          # año objetivo dentro de la serie -> fuera de la estimación
            try:
                if var == "precip_mm":
                    r = est.expectativa_precip(M, anios, c, w, excluir=excl)
                else:
                    r = est.expectativa_continua(M, anios, c, int(f.year), w, con_tendencia=var in est.CON_TENDENCIA, excluir=excl)
            except ValueError as e:
                res["avisos"].append(f"{fuentes.VARIABLES[var][1]} {f:%Y-%m-%d}: {e}")
                continue
            obs = serie.at[f, var] if f in serie.index else np.nan
            por_fecha[f] = {"res": r, "observado": float(obs) if np.isfinite(obs) else None, "anio_excluido": excl,
                            "lead_dias": int((f - hoy).days)}
        res["variables"][var] = {"por_fecha": por_fecha, "validacion": None, "anios": anios, "M": M}
        cb(("estadistica", (k + 1) / len(variables)), f"estadística de {fuentes.VARIABLES[var][1].lower()}")

    # --- 3) validación fuera de muestra (cacheada) ---
    if validar:
        for k, var in enumerate(variables):
            d = res["variables"][var]
            try:
                d["validacion"] = validar_variable(lugar["celdas"], var, d["M"], d["anios"], w, n_val, paso, cache_dir)
            except Exception as e:  # noqa: BLE001
                res["avisos"].append(f"Validación de {fuentes.VARIABLES[var][1].lower()} no disponible: {e}")
            cb(("validacion", (k + 1) / len(variables)), f"validación de {fuentes.VARIABLES[var][1].lower()}")

    # --- 4) pronóstico numérico (físico): solo dinámico y solo dentro de 16 días ---
    dentro = [f for f in fechas if 0 <= (f - hoy).days < fuentes.HORIZONTE_NWP_DIAS]
    if nwp and dentro:
        if modo_datos == "estatico" or "openmeteo" in caidos or modo == "estatico":
            res["nwp_error"] = "Sin conexión al servicio de pronóstico: solo hay expectativa climática (histórico)."
        else:
            try:
                res["nwp"] = fuentes.pronostico_nwp(lugar["lat"], lugar["lon"], min(dentro), max(dentro))
            except Exception as e:  # noqa: BLE001
                res["nwp_error"] = f"No se pudo obtener el pronóstico numérico: {str(e)[:120]}"
        cb(("nwp", 1.0), "pronóstico físico")
    return res
