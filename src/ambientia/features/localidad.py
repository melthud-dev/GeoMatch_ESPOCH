"""Perfil completo de UNA localidad (buffer circular de 10 km) con datos en vivo. Sin Streamlit.

Usa las mismas definiciones que la base precargada y que el análisis de zona (mismos módulos): terreno (WorldCover + Copernicus
DEM), clima (NASA POWER 1991–2020), suelo (SoilGrids 0–5 cm), pérdida de bosque (Hansen) y agua (JRC). Cada capa es independiente:
si una falla queda DESCONOCIDA (NaN) y se registra el motivo; nunca se rellena con 0.
"""
from __future__ import annotations

import math
import time

import numpy as np
import rasterio
from rasterio.enums import Resampling
from shapely.affinity import scale
from shapely.geometry import Point

from ambientia import errores as errores_
from ambientia.features import capas, clima, raster

N_WC, N_DEM = 200, 100            # misma resolución de muestreo que scripts/construir_perfiles.py


def circulo(lat: float, lon: float, km: float = 10.0):
    return scale(Point(lon, lat).buffer(1.0, 32), xfact=km / (111.0 * math.cos(math.radians(lat))), yfact=km / 111.0)


def _mascara(n):
    c = (np.arange(n) + 0.5) / n * 2 - 1
    xx, yy = np.meshgrid(c, c)
    return xx ** 2 + yy ** 2 <= 1.0


def terreno(lat: float, lon: float, km: float = 10.0) -> dict:
    dlat, dlon = km / 111.0, km / (111.0 * math.cos(math.radians(lat)))
    box = (lon - dlon, lat - dlat, lon + dlon, lat + dlat)
    out, mw, md = {}, _mascara(N_WC), _mascara(N_DEM)
    with rasterio.Env(**raster.ENV):
        wc = raster.read_grid(*box, N_WC, 3, lambda t: raster.WC_URL.format(t=t), raster.wc_tile, Resampling.nearest, "uint8", 0)
        v = wc[mw]
        v = v[v != 0]
        if v.size > 0.5 * mw.sum():
            pc = lambda cls: 100.0 * np.isin(v, cls).sum() / v.size
            out.update(tree_pct=pc([10]), grass_pct=pc([20, 30]), crop_pct=pc([40]), urban_pct=pc([50]))
        dem = raster.read_grid(*box, N_DEM, 1, lambda t: raster.DEM_URL.format(t=t), raster.dem_tile, Resampling.bilinear, "float32", np.nan)
        ok = md & np.isfinite(dem)
        if ok.sum() > 0.5 * md.sum():
            gy, gx = np.gradient(np.where(np.isfinite(dem), dem, np.nanmean(dem)), 2 * km * 1000.0 / N_DEM)
            out.update(elevation_m=float(dem[ok].mean()), slope_deg=float(np.degrees(np.arctan(np.hypot(gx, gy)))[ok].mean()))
    return out


def perfil_localidad(lat: float, lon: float, km: float = 10.0, on_progreso=None) -> tuple[dict, dict]:
    """(columnas del perfil, errores por capa). on_progreso(fracción 0–1, texto)."""
    poly = circulo(lat, lon, km)
    capas_ = [("terreno", lambda: terreno(lat, lon, km)),
              ("clima", lambda: {k: v for k, v in clima.punto(lat, lon)["anual"].items()
                                 if k in ("precip_anual_mm", "tmean_c", "tmin_c", "tmax_c", "pet_mm")}),
              ("suelo", lambda: {c: capas.suelo(poly)["props"][v]["media"] for c, v in
                                 (("soil_clay_pct", "clay"), ("soil_sand_pct", "sand"), ("soil_soc_gkg", "soc"), ("soil_ph", "phh2o"))}),
              ("bosque", lambda: {"forest_loss_pct": capas.bosque(poly, n_max=200, solo_perdida=True)["perdida_pct"]}),
              ("agua", lambda: {"surface_water_pct": capas.agua(poly, n_max=200)["ocurrencia_media_pct"]})]
    perfil, errores = {}, {}
    for i, (nombre, fn) in enumerate(capas_):
        try:
            perfil.update({k: v for k, v in fn().items() if v is not None})
        except Exception as e:  # noqa: BLE001  una capa no debe tumbar a las demás
            errores[nombre] = errores_.amable(e, nombre)
        if on_progreso:
            on_progreso((i + 1) / len(capas_), f"{nombre} {'✅' if nombre not in errores else '❌'}")
    return perfil, errores
