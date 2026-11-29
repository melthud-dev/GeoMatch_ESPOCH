"""Repara las celdas de clima NASA POWER que fallaron (límite de peticiones) y rellena perfiles.csv.

Uso (con construir_perfiles.py detenido, para no pisar perfiles.csv):
    python scripts/reparar_clima.py
Pide de nuevo SOLO las celdas con error, con 2 conexiones y pausas; luego completa las columnas de clima de las
localidades que las tienen en NaN. No sobrescribe valores ya existentes.
"""
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from ambientia.features import clima  # noqa: E402

CK = ROOT / "datos/interim/clima_celdas.json"
OUT = ROOT / "datos/processed/perfiles.csv"
COLS = ("precip_anual_mm", "tmean_c", "tmin_c", "tmax_c", "pet_mm")


def main():
    cache = json.loads(CK.read_text(encoding="utf-8"))
    malas = [k for k, v in cache.items() if "error" in v]
    print(f"{len(cache)} celdas en caché; {len(malas)} con error", flush=True)

    def uno(k):
        lat, lon = (float(x) for x in k.split(","))
        for intento in range(4):
            try:
                r = clima.punto(lat, lon)
                return k, {"anual": r["anual"], "elev": r["elevacion_celda_m"]}
            except Exception as e:  # noqa: BLE001
                err = str(e)[:100]
                time.sleep(5 * (intento + 1))
        return k, {"error": err}

    with ThreadPoolExecutor(2) as ex:
        for i, f in enumerate(as_completed([ex.submit(uno, k) for k in malas]), 1):
            k, v = f.result()
            cache[k] = v
            print(f"  {i}/{len(malas)} {k} {'OK' if 'error' not in v else 'ERROR ' + v['error']}", flush=True)
    CK.write_text(json.dumps(cache), encoding="utf-8")

    df = pd.read_csv(OUT)
    n0 = int(df["precip_anual_mm"].isna().sum())
    for idx in df.index[df["precip_anual_mm"].isna()]:
        c = clima.celda(df.at[idx, "lat"], df.at[idx, "lon"])
        v = cache.get(f"{c[0]},{c[1]}", {})
        if "anual" in v:
            for col in COLS:
                df.at[idx, col] = v["anual"][col]
            df.at[idx, "clima_celda_elev_m"] = v["elev"]
    tmp = OUT.with_suffix(".tmp")
    df.to_csv(tmp, index=False, encoding="utf-8")
    tmp.replace(OUT)
    quedan = [k for k, v in cache.items() if "error" in v]
    print(f"localidades sin clima: {n0} -> {int(df['precip_anual_mm'].isna().sum())}; celdas aún con error: {len(quedan)}")


if __name__ == "__main__":
    main()
