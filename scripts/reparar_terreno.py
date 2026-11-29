"""Repara el relieve/cobertura de las localidades cuya lectura remota falló (quedaron en NaN con dem_valid_frac = 0).

Vuelve a calcular SOLO esas localidades con la lectura corregida (reintentos; un fallo de red ya no se guarda como «sin dato»).
Las que sigan en NaN tras reparar son costeras/oceánicas de verdad (menos de la mitad del buffer es tierra) o quedan con `error`.

Uso (con construir_perfiles.py detenido): python scripts/reparar_terreno.py [--workers 6]
"""
import argparse
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))
from construir_perfiles import perfil_raster  # noqa: E402

OUT = ROOT / "datos/processed/perfiles.csv"
CK = ROOT / "datos/interim/raster_checkpoint.csv"
COLS = ["tree_pct", "crop_pct", "grass_pct", "urban_pct", "elevation_m", "slope_deg", "wc_valid_frac", "dem_valid_frac"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=6)
    a = ap.parse_args()
    df = pd.read_csv(OUT)
    mal = df[df["elevation_m"].isna() | df["tree_pct"].isna()]
    print(f"{len(mal)} localidades con relieve o cobertura sin dato; recalculando con la lectura corregida", flush=True)

    def uno(r):
        try:
            return r.id, perfil_raster(r.lat, r.lon, 10.0), ""
        except Exception as e:  # noqa: BLE001
            return r.id, {}, f"{type(e).__name__}: {str(e)[:100]}"

    t0, nuevos = time.time(), {}
    with ThreadPoolExecutor(a.workers) as ex:
        for i, f in enumerate(as_completed([ex.submit(uno, r) for r in mal.itertuples()]), 1):
            id_, d, err = f.result()
            nuevos[id_] = (d, err)
            if i % 25 == 0 or i == len(mal):
                print(f"  {i}/{len(mal)}  {time.time() - t0:.0f}s", flush=True)
    df["error"] = df["error"].astype("object")                 # columna vacía = float64 por defecto; aquí guardará texto
    idx = df.set_index("id")
    ok = 0
    for id_, (d, err) in nuevos.items():
        for c in COLS:
            if c in d:
                idx.at[id_, c] = d[c]
        idx.at[id_, "error"] = err
        ok += int(pd.notna(idx.at[id_, "elevation_m"]))
    df = idx.reset_index()
    tmp = OUT.with_suffix(".tmp")
    df.to_csv(tmp, index=False, encoding="utf-8")
    tmp.replace(OUT)
    if CK.exists():                                              # el checkpoint refleja lo reparado
        ck = pd.read_csv(CK).set_index("id")
        ck["error"] = ck["error"].astype("object") if "error" in ck else ck.get("error")
        for id_, (d, _) in nuevos.items():
            for c in COLS:
                if c in d and id_ in ck.index:
                    ck.at[id_, c] = d[c]
        ck.reset_index().to_csv(CK, index=False, encoding="utf-8")
    quedan = int(df["elevation_m"].isna().sum())
    con_err = int((df["error"].fillna("") != "").sum())
    print(f"reparadas con relieve: {ok} de {len(mal)}; siguen sin relieve: {quedan} (con error de lectura: {con_err}; el resto es costa/océano)")


if __name__ == "__main__":
    main()
