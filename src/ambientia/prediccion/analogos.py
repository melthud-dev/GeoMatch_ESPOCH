"""Análogos climáticos por fecha: ¿a qué lugares ACTUALES se parecerá el clima esperado de un lugar en el año X? Sin Streamlit.

Método (explícito y limitado):
  1. De la serie diaria histórica (NASA POWER/MERRA-2) se calcula, año por año, la temperatura media/máxima/mínima y la precipitación
     anual (solo años casi completos).
  2. Se ajusta una tendencia lineal robusta (Theil–Sen, Sen 1968; intervalo al 90 %) a cada variable.
  3. El cambio esperado respecto a las normales de la base (1991–2020, centro 2005,5) es  Δ = pendiente × (año − 2005,5).
     La temperatura siempre lleva su Δ (la tendencia observada es robusta); la precipitación solo si su intervalo al 90 % excluye 0.
  4. El perfil del lugar (valores de la base) se desplaza por esos Δ y se compara, con el mismo motor de afinidad, contra los perfiles
     ACTUALES de las demás localidades. La ET0 (derivada de las temperaturas) se marca desconocida en el perfil desplazado.

Qué NO es: no es una proyección climática con modelos globales (CMIP6/IPCC), no incluye escenarios de emisiones ni cambios de
circulación. Extrapola la tendencia de ~35 años: a más de ~30 años de los datos es poco fiable. Un «escenario» de calentamiento
adicional es un ejercicio de sensibilidad definido por la persona, no una estimación del sistema.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import stats

from . import estadistica as est

ANIO_REF_NORMALES = 2005.5          # centro de 1991–2020 (periodo de las normales de la base)
MIN_DIAS_ANIO = 330                 # un año cuenta si tiene al menos estos días con dato (de 365)
VARS = {"tmean_c": "tmean_c", "tmax_c": "tmax_c", "tmin_c": "tmin_c", "precip_mm": "precip_anual_mm"}   # serie diaria -> columna de la base


def _anuales(serie: pd.Series, suma: bool) -> tuple[np.ndarray, np.ndarray]:
    anios, M = est.matriz_anual(serie)
    n = np.isfinite(M).sum(axis=1)
    v = np.nanmean(M, axis=1) * (est.CAL if suma else 1.0)
    ok = n >= MIN_DIAS_ANIO
    return anios[ok].astype(float), v[ok]


def tendencias(serie: pd.DataFrame) -> dict:
    """{variable: {pendiente_anio, ic90, n_anios, significativa, anios}} sobre valores anuales."""
    out = {}
    for var in VARS:
        if var not in serie:
            continue
        x, y = _anuales(serie[var], suma=var == "precip_mm")
        if len(x) < 15:
            continue
        pend, _, lo, hi = stats.theilslopes(y, x, alpha=0.90)
        out[var] = {"pendiente_anio": float(pend), "ic90": (float(lo), float(hi)), "n_anios": int(len(x)),
                    "significativa": bool(lo > 0 or hi < 0), "ultimo_anio": int(x.max())}
    return out


def deltas(tend: dict, anio: int, extra_dt: float = 0.0) -> dict:
    """Cambios por columna de la base para el año objetivo. `extra_dt` = calentamiento adicional de ESCENARIO (°C)."""
    dy = float(anio) - ANIO_REF_NORMALES
    d, info = {}, {}
    for var, col in VARS.items():
        t = tend.get(var)
        if t is None:
            continue
        aplica = var != "precip_mm" or t["significativa"]
        d[col] = t["pendiente_anio"] * dy if aplica else 0.0
        info[col] = {"delta": d[col], "ic90": (t["ic90"][0] * dy, t["ic90"][1] * dy), "aplicada": aplica,
                     "pendiente_decada": t["pendiente_anio"] * 10, "n_anios": t["n_anios"]}
    if extra_dt:
        for c in ("tmean_c", "tmax_c", "tmin_c"):
            d[c] = d.get(c, 0.0) + extra_dt
            info.setdefault(c, {"delta": 0.0, "ic90": (0.0, 0.0), "aplicada": True, "pendiente_decada": 0.0, "n_anios": 0})["delta"] = d[c]
    return {"delta": d, "info": info, "anios_extrapolados": max(0, int(anio) - max((t["ultimo_anio"] for t in tend.values()), default=int(anio)))}


def perfil_desplazado(fila: dict, delta: dict) -> dict:
    """Copia del perfil con los Δ aplicados. Lo derivado de la temperatura (ET0) queda desconocido (NaN), nunca 0."""
    p = dict(fila)
    cambio_temp = False
    for col, dv in delta.items():
        if col in p and p[col] is not None and not pd.isna(p[col]) and dv:
            p[col] = float(p[col]) + dv
            cambio_temp |= col.startswith("t") and col.endswith("_c")
    if cambio_temp:
        p["pet_mm"] = np.nan
    if "precip_anual_mm" in p and not pd.isna(p.get("precip_anual_mm", np.nan)):
        p["precip_anual_mm"] = max(0.0, float(p["precip_anual_mm"]))
    return p
