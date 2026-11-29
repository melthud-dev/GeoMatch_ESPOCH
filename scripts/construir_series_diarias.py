"""Construye el ALMACÉN ESTÁTICO de series diarias históricas (NASA POWER, 1991-2024) para cada celda MERRA-2 usada por la base.

Resultado: datos/derived/series_diarias/<lat>_<lon>.npz (una serie diaria de 5 variables por celda; ~100-200 KB comprimida).
Sirve a la predicción por fecha en modo ESTÁTICO y como respaldo cuando no hay conexión.

Reanudable (se saltan las celdas ya guardadas). Tamaño de transferencia estimado: ~1 MB por celda (JSON) -> ~800 MB en total
para ~804 celdas; concurrencia baja (3) por cortesía con el servicio público.

  python scripts/construir_series_diarias.py [--workers 3] [--limite N]
"""
import argparse
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from ambientia.features import clima  # noqa: E402
from ambientia.prediccion import fuentes  # noqa: E402


def celdas_de_la_base():
    pf = pd.read_csv(ROOT / "datos/processed/perfiles.csv", usecols=["lat", "lon", "poblacion_geonames"])
    pf["celda"] = [clima.celda(a, b) for a, b in zip(pf.lat, pf.lon)]
    return list(pf.groupby("celda")["poblacion_geonames"].sum().sort_values(ascending=False).index)      # primero las celdas más pobladas


def una(celda):
    for intento in range(4):
        try:
            df = fuentes.descargar(celda)
            fuentes.guardar_local(celda, df)
            return celda, None
        except Exception as e:  # noqa: BLE001
            err = str(e)[:90]
            time.sleep(4 * (intento + 1))
    return celda, err


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--limite", type=int, default=0)
    a = ap.parse_args()
    todas = celdas_de_la_base()
    hechas = fuentes.celdas_almacenadas()
    pend = [c for c in todas if tuple(c) not in hechas]
    if a.limite:
        pend = pend[:a.limite]
    print(f"{len(todas)} celdas en la base; {len(hechas)} ya guardadas; {len(pend)} pendientes ({a.workers} conexiones)", flush=True)
    t0, fallos = time.time(), []
    with ThreadPoolExecutor(a.workers) as ex:
        for i, f in enumerate(as_completed([ex.submit(una, c) for c in pend]), 1):
            c, err = f.result()
            if err:
                fallos.append((c, err))
            if i % 10 == 0 or i == len(pend):
                print(f"  {i}/{len(pend)}  {time.time() - t0:.0f}s  fallos: {len(fallos)}", flush=True)
    (ROOT / "datos/derived/series_diarias").mkdir(parents=True, exist_ok=True)
    (ROOT / "datos/derived/series_diarias/_fallos.json").write_text(json.dumps([[list(c), e] for c, e in fallos]), encoding="utf-8")
    print(f"listo: {len(fuentes.celdas_almacenadas())} celdas en el almacén; {len(fallos)} fallos (ver _fallos.json)", flush=True)


if __name__ == "__main__":
    main()
