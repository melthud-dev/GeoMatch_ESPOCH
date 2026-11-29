"""Caudal de río (m³/s) del reanálisis GloFAS v4 vía Open-Meteo Flood API. Sin Streamlit.

Fuente: https://flood-api.open-meteo.com/v1/flood · rejilla 0,05° (~5 km) · diario desde 1984 · datos CC BY 4.0 (atribución a Open-Meteo/GloFAS).
Uso gratuito NO comercial: < 10.000 llamadas/día, 600/min; una consulta de más de 2 semanas cuenta como varias llamadas.

Por eso hay dos modos:
  - `muestreo_estacional`: 4 ventanas de 14 días (1 llamada cada una) repartidas en el año → media y variabilidad estacional de la celda.
    Se usa BAJO DEMANDA (casilla «Incluir caudal» de Geo-Match): solo para el origen y las candidatas que mejor coinciden, con memoria en disco.
  - `regimen_anual`: un año completo (más llamadas) → 12 medias mensuales; solo para UNA zona dibujada, a demanda.
Limitaciones que se declaran: a 5 km la celda puede no coincidir con el río cercano a la localidad (la propia documentación lo advierte);
el valor describe el caudal modelado de la celda, no de la localidad ni medido en una estación.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import numpy as np
import pandas as pd

from ambientia import red

MEMORIA = Path(__file__).resolve().parents[3] / "datos" / "interim" / "caudal_checkpoint.csv"   # memoria de celdas ya consultadas (lat,lon,w1..w4)

URL = "https://flood-api.open-meteo.com/v1/flood"
PASO = 0.05                                   # rejilla de la API (°)
ANIO_MUESTRA = 2021
INICIOS = ("02-01", "05-01", "08-01", "11-01")  # 4 ventanas de 14 días: una por trimestre
DIAS = 14


def celda(lat: float, lon: float) -> tuple[float, float]:
    """Centro de la celda de 0,05° que contiene el punto (clave para no repetir consultas)."""
    return round(round(lat / PASO) * PASO, 2), round(round(lon / PASO) * PASO, 2)


def ventana(lat: float, lon: float, inicio: str, fin: str, timeout: float = 60) -> np.ndarray:
    """Caudal diario (m³/s) entre dos fechas ISO. Lanza requests.HTTPError (429 = límite alcanzado: parar, no reintentar en bucle)."""
    r = red.get(URL, params={"latitude": lat, "longitude": lon, "daily": "river_discharge", "start_date": inicio, "end_date": fin}, timeout=timeout)
    r.raise_for_status()
    v = r.json().get("daily", {}).get("river_discharge", [])
    return np.array([np.nan if x is None else float(x) for x in v], float)


def resumen_ventanas(medias: list[float]) -> dict:
    """De las medias de cada ventana → caudal medio (m³/s) y coeficiente de variación estacional. Menos de 3 ventanas válidas = desconocido."""
    m = np.array([x for x in medias if x is not None and np.isfinite(x)], float)
    if len(m) < 3:
        return {"river_discharge_m3s": np.nan, "river_discharge_cv": np.nan, "n_ventanas": int(len(m))}
    media = float(m.mean())
    return {"river_discharge_m3s": media, "river_discharge_cv": float(m.std(ddof=0) / media) if media > 0 else np.nan, "n_ventanas": int(len(m))}


def muestreo_estacional(lat: float, lon: float, anio: int = ANIO_MUESTRA) -> dict:
    medias = []
    for ini in INICIOS:
        d0 = pd.Timestamp(f"{anio}-{ini}")
        v = ventana(lat, lon, d0.strftime("%Y-%m-%d"), (d0 + pd.Timedelta(days=DIAS - 1)).strftime("%Y-%m-%d"))
        medias.append(float(np.nanmean(v)) if np.isfinite(v).any() else np.nan)
    return {**resumen_ventanas(medias), "ventanas_m3s": medias}


def regimen_anual(lat: float, lon: float, anio: int = ANIO_MUESTRA) -> dict:
    """Caudal diario de un año completo → medias mensuales (m³/s), media anual y variabilidad. Más llamadas: usar solo a demanda."""
    v = ventana(lat, lon, f"{anio}-01-01", f"{anio}-12-31", timeout=90)
    idx = pd.date_range(f"{anio}-01-01", periods=len(v), freq="D")
    s = pd.Series(v, index=idx)
    mensual = s.groupby(s.index.month).mean().reindex(range(1, 13))
    media = float(s.mean()) if s.notna().any() else np.nan
    return {"mensual_m3s": [None if not np.isfinite(x) else float(x) for x in mensual], "media_m3s": media,
            "cv_diario": float(s.std() / media) if media and media > 0 else np.nan, "max_m3s": float(s.max()) if s.notna().any() else np.nan,
            "min_m3s": float(s.min()) if s.notna().any() else np.nan, "celda": celda(lat, lon), "anio": anio, "n_dias": int(s.notna().sum())}


# ------------------------------------------------------------------ bajo demanda, con memoria
def leer_memoria(ruta: Path | None = None) -> dict:
    """{(lat, lon): [w1, w2, w3, w4]} de las celdas ya consultadas (no se repite una llamada que ya se hizo)."""
    ruta = ruta or MEMORIA
    if not ruta.exists():
        return {}
    df = pd.read_csv(ruta).drop_duplicates(["lat", "lon"], keep="last")
    return {(round(r.lat, 2), round(r.lon, 2)): [r.w1, r.w2, r.w3, r.w4] for r in df.itertuples()}


def consultar_celdas(celdas, on_progreso=None, workers: int = 4, ruta: Path | None = None) -> dict:
    """Consulta (en paralelo) solo las celdas que NO están en la memoria y las guarda. Devuelve
    {"valores": {celda: resumen}, "nuevas": n, "de_memoria": n, "fallidas": [celdas], "error": excepción_o_None}.
    Si la API falla (límite, red, servicio) se detiene sin insistir y devuelve lo que sí se obtuvo; quien llama muestra el aviso."""
    ruta = ruta or MEMORIA
    celdas = sorted(set(celdas))
    mem = leer_memoria(ruta)
    pend = [c for c in celdas if c not in mem]
    out = {"nuevas": 0, "de_memoria": len(celdas) - len(pend), "fallidas": [], "error": None}
    if pend:
        ruta.parent.mkdir(parents=True, exist_ok=True)
        nuevo = not ruta.exists()
        with ThreadPoolExecutor(workers) as ex, ruta.open("a", encoding="utf-8") as f:
            if nuevo:
                f.write("lat,lon,w1,w2,w3,w4,error\n")
            futs = {ex.submit(muestreo_estacional, *c): c for c in pend}
            for i, fu in enumerate(as_completed(futs), 1):
                c = futs[fu]
                try:
                    w = fu.result()["ventanas_m3s"]
                except Exception as e:  # noqa: BLE001  (429, red, servicio): se para y se avisa
                    out["error"] = out["error"] or e
                    out["fallidas"].append(c)
                    if len(out["fallidas"]) >= 5:                         # no se insiste con decenas de llamadas si algo falla
                        for g in futs:
                            g.cancel()
                        break
                    continue
                f.write(f"{c[0]},{c[1]},{w[0]},{w[1]},{w[2]},{w[3]},\n")
                f.flush()
                mem[c] = w
                out["nuevas"] += 1
                if on_progreso:
                    on_progreso(i / len(pend), f"{i} de {len(pend)} celdas")
        out["fallidas"] += [c for c in pend if c not in mem and c not in out["fallidas"]]
    out["valores"] = {c: resumen_ventanas(mem[c]) for c in celdas if c in mem}
    return out
