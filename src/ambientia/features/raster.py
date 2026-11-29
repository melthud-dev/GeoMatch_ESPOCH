"""Lectura por ventana de WorldCover 2021 y Copernicus DEM GLO-30 y perfil de una zona (polígono).

Sin descargas de rásteres completos: lecturas HTTP por rangos sobre COG públicos de AWS.
Categóricos: vecino más próximo. Continuos: bilineal. NaN/0 = desconocido.
"""
from __future__ import annotations

import math
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.windows import from_bounds
from shapely import contains_xy

WC_URL = "https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/ESA_WorldCover_10m_2021_v200_{t}_Map.tif"
DEM_URL = "https://copernicus-dem-30m.s3.amazonaws.com/Copernicus_DSM_COG_10_{t}_DEM/Copernicus_DSM_COG_10_{t}_DEM.tif"
ENV = dict(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", CPL_VSIL_CURL_ALLOWED_EXTENSIONS=".tif,.vrt", GDAL_HTTP_MAX_RETRY="3",
           GDAL_HTTP_RETRY_DELAY="2", GDAL_HTTP_TIMEOUT="60", VSI_CACHE="TRUE", VSI_CACHE_SIZE="268435456",
           CPL_VSIL_CURL_CACHE_SIZE="268435456", GDAL_HTTP_MULTIPLEX="YES", GDAL_HTTP_VERSION="2")

# Escala común de la pendiente (m por celda): localidades (buffer 10 km, grilla 100x100) y zonas dibujadas usan la misma.
ESCALA_PENDIENTE_M = 200.0

# Paleta oficial ESA WorldCover (código -> (nombre, color))
WC_CLASES = {10: ("Árboles", "#006400"), 20: ("Matorral", "#ffbb22"), 30: ("Pastizal", "#ffff4c"), 40: ("Cultivo", "#f096ff"),
             50: ("Construido", "#fa0000"), 60: ("Suelo desnudo", "#b4b4b4"), 70: ("Nieve/hielo", "#f0f0f0"),
             80: ("Agua", "#0064c8"), 90: ("Humedal", "#0096a0"), 95: ("Manglar", "#00cf75"), 100: ("Musgo/liquen", "#fae6a0")}


def _ns(v, pos, neg):
    return pos if v >= 0 else neg


def wc_tile(lat0, lon0):
    return f"{_ns(lat0, 'N', 'S')}{abs(lat0):02d}{_ns(lon0, 'E', 'W')}{abs(lon0):03d}"


def dem_tile(lat0, lon0):
    return f"{_ns(lat0, 'N', 'S')}{abs(lat0):02d}_00_{_ns(lon0, 'E', 'W')}{abs(lon0):03d}_00"


class LecturaRemotaFallida(RuntimeError):
    """La lectura remota falló por un motivo transitorio (red, tiempo, servidor). NO equivale a «no hay dato»."""


def _tesela_inexistente(exc: Exception) -> bool:
    """GDAL informa una tesela ausente (404/403 sobre /vsicurl) con este texto; cualquier otra cosa es un fallo de lectura."""
    msg = str(exc).lower()
    return "does not exist in the file system" in msg or "not found" in msg or "404" in msg


def _leer_tesela(url, xs, ys, rows, cols, resampling, reintentos: int = 4):
    """Lee una ventana de una tesela remota. Devuelve None solo si la tesela NO existe; si falla la red, reintenta y, si persiste,
    lanza LecturaRemotaFallida (así un fallo transitorio nunca se guarda como «desconocido»)."""
    ultimo = None
    for k in range(reintentos):
        try:
            with rasterio.open(url) as s:
                w = from_bounds(xs[cols[0]], ys[rows[-1] + 1], xs[cols[-1] + 1], ys[rows[0]], s.transform)
                return s.read(1, window=w, out_shape=(len(rows), len(cols)), resampling=resampling)
        except rasterio.errors.RasterioIOError as e:
            if _tesela_inexistente(e):
                return None
            ultimo = e
            time.sleep(1.5 * (k + 1))
    raise LecturaRemotaFallida(f"lectura remota fallida tras {reintentos} intentos: {str(ultimo)[:140]}")


def read_grid(minx, miny, maxx, maxy, n, step, url_fn, tile_fn, resampling, dtype, fill):
    """Grilla n x n sobre el bbox, ensamblada desde las teselas que lo cruzan (fuera de tesela = fill)."""
    xs = np.linspace(minx, maxx, n + 1)
    ys = np.linspace(maxy, miny, n + 1)                      # de norte a sur
    grid = np.full((n, n), fill, dtype=dtype)
    la0, la1 = math.floor(miny / step) * step, math.floor(maxy / step) * step
    lo0, lo1 = math.floor(minx / step) * step, math.floor(maxx / step) * step
    xc, yc = (xs[:-1] + xs[1:]) / 2, (ys[:-1] + ys[1:]) / 2
    for tl in range(int(la0), int(la1) + 1, step):
        for tn in range(int(lo0), int(lo1) + 1, step):
            cols = np.where((xc >= tn) & (xc < tn + step))[0]
            rows = np.where((yc >= tl) & (yc < tl + step))[0]
            if len(cols) == 0 or len(rows) == 0:
                continue
            a = _leer_tesela(url_fn(tile_fn(tl, tn)), xs, ys, rows, cols, resampling)
            if a is not None:                                 # None = la tesela no existe (p. ej. océano): queda en fill = desconocido
                grid[rows[0]:rows[-1] + 1, cols[0]:cols[-1] + 1] = a
    return grid


def perfil_zona(poligono, n_max: int = 400, n_min: int = 120) -> dict:
    """Perfil de un polígono (shapely, lon/lat EPSG:4326). Devuelve columnas del perfil + grillas para 3D."""
    minx, miny, maxx, maxy = poligono.bounds
    clat = (miny + maxy) / 2
    ancho_m = (maxx - minx) * 111320 * math.cos(math.radians(clat))
    alto_m = (maxy - miny) * 110574
    # evitar bbox degenerado
    if ancho_m < 200 or alto_m < 200:
        raise ValueError("La zona es demasiado pequeña (menos de 200 m de lado).")
    n = int(np.clip(max(ancho_m, alto_m) / 60, n_min, n_max))
    px, py = ancho_m / n, alto_m / n

    xs = minx + (np.arange(n) + 0.5) / n * (maxx - minx)
    ys = maxy - (np.arange(n) + 0.5) / n * (maxy - miny)
    X, Y = np.meshgrid(xs, ys)
    mask = contains_xy(poligono, X, Y)
    if mask.sum() < 10:
        raise ValueError("La zona contiene muy pocos puntos de muestreo; dibuja una zona más grande.")

    out: dict = {}
    def _wc():
        with rasterio.Env(**ENV):
            return read_grid(minx, miny, maxx, maxy, n, 3, lambda t: WC_URL.format(t=t), wc_tile, Resampling.nearest, "uint8", 0)

    def _dem():
        with rasterio.Env(**ENV):
            return read_grid(minx, miny, maxx, maxy, n, 1, lambda t: DEM_URL.format(t=t), dem_tile, Resampling.bilinear,
                             "float32", np.nan)

    n_s = int(np.clip(max(ancho_m, alto_m) / ESCALA_PENDIENTE_M, 30, 400))
    px_s, py_s = ancho_m / n_s, alto_m / n_s

    def _dem_s():
        with rasterio.Env(**ENV):
            return read_grid(minx, miny, maxx, maxy, n_s, 1, lambda t: DEM_URL.format(t=t), dem_tile, Resampling.bilinear,
                             "float32", np.nan)

    with ThreadPoolExecutor(3) as ex:                         # las capas se leen en paralelo
        fw, fd, fs = ex.submit(_wc), ex.submit(_dem), ex.submit(_dem_s)
        wc, dem, dem_s = fw.result(), fd.result(), fs.result()

    v = wc[mask]
    v = v[v != 0]
    out["wc_valid_frac"] = round(v.size / mask.sum(), 3)
    if v.size > 0.5 * mask.sum():
        f = lambda cls: 100.0 * np.isin(v, cls).sum() / v.size
        out.update(tree_pct=f([10]), grass_pct=f([20, 30]), crop_pct=f([40]), urban_pct=f([50]))
        out["clases_pct"] = {int(c): float(100.0 * (v == c).sum() / v.size) for c in np.unique(v)}
    ok = mask & np.isfinite(dem)
    out["dem_valid_frac"] = round(float(ok.sum() / mask.sum()), 3)
    if ok.sum() > 0.5 * mask.sum():
        # pendiente a escala común (~200 m): comparable con la de las localidades
        xs_s = minx + (np.arange(n_s) + 0.5) / n_s * (maxx - minx)
        ys_s = maxy - (np.arange(n_s) + 0.5) / n_s * (maxy - miny)
        Xs, Ys = np.meshgrid(xs_s, ys_s)
        mask_s = contains_xy(poligono, Xs, Ys)
        ok_s = mask_s & np.isfinite(dem_s)
        rell = np.where(np.isfinite(dem_s), dem_s, float(np.nanmean(dem_s)))
        gy, gx = np.gradient(rell, py_s, px_s)
        slope = np.degrees(np.arctan(np.hypot(gx, gy)))
        pend = float(slope[ok_s].mean()) if ok_s.sum() >= 5 else float("nan")
        out.update(elevation_m=float(dem[ok].mean()), slope_deg=pend,
                   elev_min=float(dem[ok].min()), elev_max=float(dem[ok].max()),
                   elev_p5=float(np.percentile(dem[ok], 5)), elev_p95=float(np.percentile(dem[ok], 95)))
    out["grids"] = {"dem": dem, "wc": wc, "mask": mask, "xs": xs, "ys": ys, "px_m": px, "py_m": py}
    return out
