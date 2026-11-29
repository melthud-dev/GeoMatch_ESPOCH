"""Acceso a datos para la predicción por fecha: serie diaria histórica (NASA POWER) con almacén local, y pronóstico numérico.

Almacén local (`datos/derived/series_diarias/`): una serie diaria 1991–2024 por celda MERRA-2 (~0,5° x 0,625°).
  - Modo ESTÁTICO: solo lee el almacén; si falta la celda, lo dice (no inventa nada).
  - Modo DINÁMICO: usa el almacén si la celda existe (los datos históricos no cambian) y, si no, la descarga y la guarda.
    Si la descarga falla (sin red, certificado, tiempo), se avisa y se recurre al almacén si hubiera algo.
Pronóstico numérico (Open-Meteo): solo dinámico y solo hasta 16 días; es un modelo físico determinista (sin probabilidades).
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from ambientia import red

ROOT = Path(__file__).resolve().parents[3]
SERIES_DIR = ROOT / "datos" / "derived" / "series_diarias"
Y0, Y1 = 1991, 2024
URL_DIARIO = "https://power.larc.nasa.gov/api/temporal/daily/point"
URL_NWP = "https://api.open-meteo.com/v1/forecast"
VARIABLES = {  # columna interna -> (parámetro POWER, nombre legible, unidad)
    "tmean_c": ("T2M", "Temperatura media", "°C"), "tmax_c": ("T2M_MAX", "Temperatura máxima", "°C"),
    "tmin_c": ("T2M_MIN", "Temperatura mínima", "°C"), "precip_mm": ("PRECTOTCORR", "Precipitación diaria", "mm/día"),
    "rad_mj": ("ALLSKY_SFC_SW_DWN", "Radiación solar", "MJ/m²/día")}
NWP_PARAMS = {"tmean_c": "temperature_2m_mean", "tmax_c": "temperature_2m_max", "tmin_c": "temperature_2m_min",
              "precip_mm": "precipitation_sum", "rad_mj": "shortwave_radiation_sum"}
HORIZONTE_NWP_DIAS = 16


class SinDatos(Exception):
    """No hay serie histórica disponible para la celda (ni almacenada ni descargable en este momento)."""


def ruta_celda(celda: tuple) -> Path:
    return SERIES_DIR / f"{celda[0]:+.3f}_{celda[1]:+.3f}.npz"


def celdas_almacenadas() -> set:
    if not SERIES_DIR.exists():
        return set()
    return {tuple(float(x) for x in p.stem.split("_")) for p in SERIES_DIR.glob("*.npz")}


def guardar_local(celda: tuple, df: pd.DataFrame, meta: dict | None = None) -> None:
    SERIES_DIR.mkdir(parents=True, exist_ok=True)
    m = {"celda": list(celda), "periodo": f"{Y0}-{Y1}", "fuente": "NASA POWER daily (MERRA-2)", "descargado_utc":
         datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), **(meta or {})}
    datos = {c: df[c].to_numpy("float32") for c in VARIABLES if c in df}
    np.savez_compressed(ruta_celda(celda), fechas=df.index.strftime("%Y%m%d").astype("int32"), meta=json.dumps(m), **datos)


def leer_local(celda: tuple) -> pd.DataFrame | None:
    p = ruta_celda(celda)
    if not p.exists():
        return None
    z = np.load(p, allow_pickle=False)
    df = pd.DataFrame({c: z[c].astype(float) for c in VARIABLES if c in z.files},
                      index=pd.to_datetime(z["fechas"].astype(str), format="%Y%m%d"))
    df.attrs["meta"] = json.loads(str(z["meta"]))
    return df


def descargar(celda: tuple, y0: int = Y0, y1: int = Y1) -> pd.DataFrame:
    """Serie diaria de NASA POWER de la celda. Los -999 (valor de relleno de la fuente) pasan a NaN."""
    r = red.get(URL_DIARIO, params={"parameters": ",".join(v[0] for v in VARIABLES.values()), "community": "AG",
                                    "latitude": celda[0], "longitude": celda[1], "start": f"{y0}0101", "end": f"{y1}1231",
                                    "format": "JSON"}, timeout=120)
    r.raise_for_status()
    p = r.json()["properties"]["parameter"]
    fechas = pd.to_datetime(list(p["T2M"]), format="%Y%m%d")
    df = pd.DataFrame({col: np.array([p[par][k] for k in p["T2M"]], dtype=float) for col, (par, _, _) in VARIABLES.items()}, index=fechas)
    df = df.where(df > -900)
    return df


def serie_celda(celda: tuple, modo: str, guardar: bool = True) -> tuple[pd.DataFrame, str]:
    """(serie, origen). origen ∈ {'almacén local', 'descarga', 'almacén local (la descarga falló)'}."""
    local = leer_local(celda)
    if modo == "estatico":
        if local is None:
            raise SinDatos(f"La celda {celda} no está en el almacén local (modo estático): construye el almacén o usa datos dinámicos.")
        return local, "almacén local"
    if local is not None:
        return local, "almacén local"
    try:
        df = descargar(celda)
    except Exception as e:  # noqa: BLE001
        raise SinDatos(f"No se pudo descargar la celda {celda} ({red.ESTADOS.get(red.clasificar(e), 'error')}) y no hay copia local.") from e
    if guardar:
        guardar_local(celda, df)
    return df, "descarga"


def serie_lugar(celdas: list, modo: str, on_progreso=None) -> tuple[pd.DataFrame, dict]:
    """Serie diaria de un lugar = promedio de las celdas dadas (1 celda en una ciudad, hasta 9 en una zona)."""
    series, origenes = [], []
    for i, c in enumerate(celdas, 1):
        df, o = serie_celda(c, modo)
        series.append(df)
        origenes.append(o)
        if on_progreso:
            on_progreso(i / len(celdas), f"serie histórica: celda {i} de {len(celdas)} ({o})")
    df = series[0] if len(series) == 1 else pd.concat(series).groupby(level=0).mean()
    info = {"celdas": [list(c) for c in celdas], "origenes": origenes, "periodo": f"{df.index.min():%Y-%m-%d} a {df.index.max():%Y-%m-%d}",
            "n_dias": int(len(df)), "faltantes": {c: float(df[c].isna().mean()) for c in df.columns}}
    return df, info


def pronostico_nwp(lat: float, lon: float, f0, f1) -> pd.DataFrame:
    """Pronóstico numérico diario (Open-Meteo, 'best match' de modelos operativos). Máx. 16 días hacia adelante."""
    f0, f1 = pd.Timestamp(f0), pd.Timestamp(f1)
    hoy = pd.Timestamp.now(tz="UTC").tz_localize(None).normalize()
    if (f1 - hoy).days > HORIZONTE_NWP_DIAS - 1:
        raise ValueError(f"El pronóstico numérico solo cubre {HORIZONTE_NWP_DIAS} días desde hoy.")
    r = red.get(URL_NWP, params={"latitude": round(lat, 3), "longitude": round(lon, 3), "timezone": "UTC",
                                 "daily": ",".join(NWP_PARAMS.values()), "start_date": f0.strftime("%Y-%m-%d"),
                                 "end_date": f1.strftime("%Y-%m-%d")}, timeout=60)
    r.raise_for_status()
    d = r.json()["daily"]
    return pd.DataFrame({col: d[par] for col, par in NWP_PARAMS.items()}, index=pd.to_datetime(d["time"]))
