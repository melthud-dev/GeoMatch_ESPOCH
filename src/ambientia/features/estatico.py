"""Modo ESTÁTICO: perfil aproximado de una zona dibujada a partir de la base de localidades PRECARGADA.

No hace ninguna consulta a servicios de datos externos. Es una aproximación: cada localidad de la base
resume un buffer de 10 km a su alrededor, no la zona exacta que dibujó el usuario. Se usa:
  - las localidades cuyo punto cae DENTRO del polígono; si no hay ninguna,
  - las `k` más cercanas al centroide dentro de `radio_km` (se avisa en pantalla).
La media es simple sobre las localidades seleccionadas, ignorando faltantes (NaN = desconocido, nunca 0).
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from shapely import contains_xy


def _haversine_km(lat0, lon0, lat, lon):
    r = 6371.0088
    p0, p1 = np.radians(lat0), np.radians(lat)
    dl = np.radians(lon - lon0)
    dp = p1 - p0
    a = np.sin(dp / 2) ** 2 + np.cos(p0) * np.cos(p1) * np.sin(dl / 2) ** 2
    return 2 * r * np.arcsin(np.sqrt(a))


def zona_desde_base(poligono, perfiles: pd.DataFrame, columnas: list[str], k_vecinas: int = 5, radio_km: float = 50.0) -> dict:
    """Devuelve {'modo','sel','medias','n_validos','radio_km'}; modo ∈ {'dentro','cercanas','ninguna'}."""
    lon, lat = perfiles["lon"].to_numpy(float), perfiles["lat"].to_numpy(float)
    dentro = contains_xy(poligono, lon, lat)
    modo = "dentro"
    if dentro.sum() == 0:
        c = poligono.centroid
        d = _haversine_km(c.y, c.x, lat, lon)
        orden = np.argsort(d)[:k_vecinas]
        orden = orden[d[orden] <= radio_km]
        dentro = np.zeros(len(perfiles), bool)
        dentro[orden] = True
        modo = "cercanas" if dentro.any() else "ninguna"
    sel = perfiles[dentro].copy()
    cols = [c for c in columnas if c in sel.columns]
    medias = {c: (float(sel[c].mean()) if sel[c].notna().any() else None) for c in cols}
    n_validos = {c: int(sel[c].notna().sum()) for c in cols}
    return {"modo": modo, "sel": sel, "medias": medias, "n_validos": n_validos, "radio_km": radio_km}
