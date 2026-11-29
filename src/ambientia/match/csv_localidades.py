"""Importación de localidades propias (CSV abierto) para sumarlas a la base de la sesión. Sin Streamlit.

Columnas: obligatorias `nombre`, `lat`, `lon`; opcionales `iso3` (por defecto «CSV») y cualquier columna del perfil
(precip_anual_mm, tmean_c, elevation_m, tree_pct, …). Lo que no venga queda DESCONOCIDO (NaN), nunca 0; se puede completar
con datos en vivo (ambientia.features.localidad).
"""
from __future__ import annotations

import io

import numpy as np
import pandas as pd

OBLIGATORIAS = ["nombre", "lat", "lon"]
MAX_FILAS = 500


class CsvInvalido(ValueError):
    pass


def leer(contenido: bytes, columnas_perfil: list[str]) -> tuple[pd.DataFrame, list[str]]:
    """Devuelve (DataFrame normalizado, avisos). Lanza CsvInvalido con un mensaje claro si no sirve."""
    avisos = []
    try:
        df = pd.read_csv(io.BytesIO(contenido), sep=None, engine="python", encoding="utf-8-sig")
    except Exception as e:  # noqa: BLE001
        raise CsvInvalido(f"No se pudo leer el archivo como CSV: {str(e)[:100]}") from e
    df.columns = [str(c).strip().lower().replace("latitud", "lat").replace("longitud", "lon").replace("name", "nombre") for c in df.columns]
    faltan = [c for c in OBLIGATORIAS if c not in df.columns]
    if faltan:
        raise CsvInvalido("Faltan columnas obligatorias: " + ", ".join(faltan) + ". Usa al menos: nombre, lat, lon.")
    if len(df) == 0:
        raise CsvInvalido("El archivo no tiene filas.")
    if len(df) > MAX_FILAS:
        avisos.append(f"Se usan solo las primeras {MAX_FILAS} filas.")
        df = df.head(MAX_FILAS)
    df["lat"], df["lon"] = pd.to_numeric(df["lat"], errors="coerce"), pd.to_numeric(df["lon"], errors="coerce")
    malas = df["lat"].isna() | df["lon"].isna() | ~df["lat"].between(-90, 90) | ~df["lon"].between(-180, 180)
    if malas.any():
        avisos.append(f"{int(malas.sum())} fila(s) con coordenadas inválidas se descartaron.")
        df = df[~malas]
    if df.empty:
        raise CsvInvalido("Ninguna fila tiene coordenadas válidas.")
    df = df.reset_index(drop=True)
    df["id"] = [f"CSV{i + 1:03d}" for i in range(len(df))]
    df["nombre"] = df["nombre"].astype(str).str.strip()
    df["iso3"] = df["iso3"].astype(str).str.upper().str[:3] if "iso3" in df else "CSV"
    for c in columnas_perfil:
        df[c] = pd.to_numeric(df[c], errors="coerce") if c in df else np.nan
    df["fuente_csv"] = True
    conocidas = [c for c in columnas_perfil if df[c].notna().any()]
    if not conocidas:
        avisos.append("Ninguna columna ambiental viene en el CSV: las localidades comparan como DESCONOCIDAS. Usa «Completar con datos en vivo».")
    return df[["id", "nombre", "iso3", "lat", "lon", *columnas_perfil, "fuente_csv"]], avisos


def unir(base: pd.DataFrame, extra: pd.DataFrame | None) -> pd.DataFrame:
    """Base + localidades del CSV (las del CSV nunca pisan ids existentes)."""
    if extra is None or extra.empty:
        return base
    return pd.concat([base, extra[~extra["id"].isin(base["id"])]], ignore_index=True)
