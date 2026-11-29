"""Simulador de escenarios (propuesta del equipo): ¿cómo cambia la afinidad si los candidatos reciben un cambio climático
o una expansión urbana? Aplica deltas a los CANDIDATOS (el origen no se toca) y devuelve una copia de la base.

Reglas (las del equipo, sobre nuestras columnas):
  ΔP (%)     precipitación anual × (1 + ΔP/100)
  ΔT (°C)    se suma a la temperatura media, mínima y máxima
  ΔUrb (pts) la huella urbana sube ΔUrb puntos y la cobertura arbórea baja ΔUrb puntos (la expansión urbana consume vegetación)
  ΔQ (%)     caudal medio del río × (1 + ΔQ/100)  (hidrología)
  ΔAgua (pts) ocurrencia de agua superficial + ΔAgua puntos (nunca por debajo de 0 ni por encima de 100)
Es un ejercicio de SENSIBILIDAD, no una proyección: no usa modelos climáticos ni de crecimiento urbano.
"""
from __future__ import annotations

import pandas as pd


def hay_escenario(dp_pct: float = 0, dt: float = 0, durb: float = 0, dq_pct: float = 0, dagua: float = 0) -> bool:
    return bool(dp_pct or dt or durb or dq_pct or dagua)


def aplicar(perfiles: pd.DataFrame, dp_pct: float = 0.0, dt: float = 0.0, durb: float = 0.0, excluir_ids=(),
            dq_pct: float = 0.0, dagua: float = 0.0) -> pd.DataFrame:
    df = perfiles.copy()
    if not hay_escenario(dp_pct, dt, durb, dq_pct, dagua):
        return df
    m = ~df["id"].isin(list(excluir_ids))
    if dp_pct and "precip_anual_mm" in df:
        df.loc[m, "precip_anual_mm"] = (df.loc[m, "precip_anual_mm"] * (1 + dp_pct / 100.0)).clip(lower=80)
    if dt:
        for c in ("tmean_c", "tmin_c", "tmax_c"):
            if c in df:
                df.loc[m, c] = df.loc[m, c] + dt
    if durb:
        if "urban_pct" in df:
            df.loc[m, "urban_pct"] = (df.loc[m, "urban_pct"] + durb).clip(0, 100)
        if "tree_pct" in df:
            df.loc[m, "tree_pct"] = (df.loc[m, "tree_pct"] - durb).clip(lower=0)
    if dq_pct and "river_discharge_m3s" in df:
        df.loc[m, "river_discharge_m3s"] = (df.loc[m, "river_discharge_m3s"] * (1 + dq_pct / 100.0)).clip(lower=0)
    if dagua and "surface_water_pct" in df:
        df.loc[m, "surface_water_pct"] = (df.loc[m, "surface_water_pct"] + dagua).clip(0, 100)
    return df
