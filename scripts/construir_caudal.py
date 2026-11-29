"""Caudal de río por localidad (GloFAS v4 vía Open-Meteo Flood API). REANUDABLE y respetuoso con el límite gratuito.

Una consulta por celda de 0,05° y ventana (4 ventanas de 14 días de 2021 → 4 llamadas por celda; 3.177 celdas ≈ 12.700 llamadas). El uso gratuito
permite < 10.000 llamadas/día, así que el trabajo se reparte en varios días: `--max-llamadas` (por defecto 8000) detiene la corrida con margen.
Si la API responde 429 la corrida PARA (no se insiste). El avance queda en datos/interim/caudal_checkpoint.csv y se puede reanudar.

  python scripts/construir_caudal.py                       # consulta (reanuda) hasta el cupo del día
  python scripts/construir_caudal.py --solo-ensamblar      # vuelca lo ya consultado a perfiles.csv (celdas pendientes = desconocido)
Atribución: datos de caudal © GloFAS/Copernicus (CEMS) a través de Open-Meteo, CC BY 4.0 (https://open-meteo.com/en/terms).
"""
import argparse
import hashlib
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from ambientia import errores  # noqa: E402
from ambientia.features import caudal  # noqa: E402

OUT = ROOT / "datos/processed/perfiles.csv"
CK = ROOT / "datos/interim/caudal_checkpoint.csv"
COLS = ["river_discharge_m3s", "river_discharge_cv"]


class LimiteAlcanzado(Exception):
    pass


API = "Open-Meteo Flood API (flood-api.open-meteo.com)"
AVISOS = {
    "limite": f"⚠️ La {API} alcanzó su límite de uso gratuito (HTTP 429: demasiadas llamadas). No es un error del programa: vuelve a ejecutar el mismo comando "
              "mañana (o más tarde); retoma desde donde quedó.",
    "sin_conexion": f"📡 No hay conexión con la {API}. Revisa tu internet o VPN y vuelve a ejecutar el mismo comando; retoma desde donde quedó.",
    "timeout": f"⏱️ La {API} tardó demasiado en responder. Vuelve a intentarlo en unos minutos; retoma desde donde quedó.",
    "servicio_caido": f"🛠️ La {API} respondió con un error de su lado (no es tu equipo). Vuelve a intentarlo más tarde; retoma desde donde quedó.",
    "certificado": f"🔒 No se pudo verificar el certificado de seguridad de la {API}. Prueba sin VPN/proxy corporativo o vuelve a intentarlo más tarde.",
    "otro": f"❌ La {API} falló por un motivo inesperado. Vuelve a intentarlo; si se repite, revisa el detalle técnico de arriba.",
}


def celdas_pendientes(perf: pd.DataFrame) -> list[tuple[float, float]]:
    todas = sorted({caudal.celda(a, b) for a, b in zip(perf["lat"], perf["lon"])})
    hechas = set()
    if CK.exists():
        ck = pd.read_csv(CK)
        hechas = set(zip(ck["lat"].round(2), ck["lon"].round(2)))
    return [c for c in todas if c not in hechas]


def una_celda(c):
    try:
        r = caudal.muestreo_estacional(*c)
    except requests.HTTPError as e:
        if e.response is not None and e.response.status_code == 429:
            raise LimiteAlcanzado from e
        return {"lat": c[0], "lon": c[1], "error": errores.clase(e), "detalle": errores.limpiar_texto(f"{type(e).__name__}: {e}", 160)}
    except Exception as e:  # noqa: BLE001
        return {"lat": c[0], "lon": c[1], "error": errores.clase(e), "detalle": errores.limpiar_texto(f"{type(e).__name__}: {e}", 160)}
    w = r["ventanas_m3s"]
    return {"lat": c[0], "lon": c[1], "w1": w[0], "w2": w[1], "w3": w[2], "w4": w[3], "error": ""}


def consultar(max_llamadas: int, workers: int):
    perf = pd.read_csv(OUT, usecols=["lat", "lon"])
    pend = celdas_pendientes(perf)
    n_celdas = max(0, min(len(pend), max_llamadas // len(caudal.INICIOS)))
    print(f"{len(pend)} celdas pendientes; esta corrida consulta hasta {n_celdas} (≈{n_celdas * len(caudal.INICIOS)} llamadas)")
    CK.parent.mkdir(parents=True, exist_ok=True)
    nuevo = not CK.exists()
    t0, hechas, n_err, tipos, ejemplo = time.time(), 0, 0, {}, ""
    limite = False
    with ThreadPoolExecutor(workers) as ex, CK.open("a", encoding="utf-8") as f:
        if nuevo:
            f.write("lat,lon,w1,w2,w3,w4,error\n")
        futs = [ex.submit(una_celda, c) for c in pend[:n_celdas]]
        try:
            for fu in as_completed(futs):
                r = fu.result()
                if r["error"]:
                    n_err += 1
                    tipos[r["error"]] = tipos.get(r["error"], 0) + 1
                    ejemplo = r.get("detalle", ejemplo)
                    if n_err >= 25 and hechas == 0:        # nada funciona: no se insiste con miles de llamadas
                        for g in futs:
                            g.cancel()
                        break
                    continue                           # las celdas con error NO se marcan como hechas: se reintentan
                f.write(f'{r["lat"]},{r["lon"]},{r["w1"]},{r["w2"]},{r["w3"]},{r["w4"]},\n')
                f.flush()
                hechas += 1
                if hechas % 100 == 0:
                    print(f"  {hechas}/{n_celdas} celdas · {int(time.time() - t0)} s · errores {n_err}", flush=True)
        except LimiteAlcanzado:
            limite = True
            for fu in futs:
                fu.cancel()
    print(f"hechas {hechas}, con error {n_err}; quedan {len(pend) - hechas} celdas")
    if limite:
        print(AVISOS["limite"])
    elif tipos:
        tipo = max(tipos, key=tipos.get)
        print(AVISOS.get(tipo, AVISOS["otro"]))
        if ejemplo:
            print(f"   detalle técnico: {ejemplo}")
        if hechas == 0:
            print("   No se guardó nada nuevo en esta corrida.")
            sys.exit(1)
    if len(pend) - hechas > 0:
        print("Para continuar: python scripts/construir_caudal.py")


def ensamblar():
    df = pd.read_csv(OUT)
    ck = pd.read_csv(CK).drop_duplicates(["lat", "lon"], keep="last")
    res = {}
    for r in ck.itertuples():
        res[(round(r.lat, 2), round(r.lon, 2))] = caudal.resumen_ventanas([r.w1, r.w2, r.w3, r.w4])
    filas = [res.get(caudal.celda(a, b), {}) for a, b in zip(df["lat"], df["lon"])]
    for c in COLS:
        df[c] = [x.get(c, np.nan) for x in filas]
    tmp = OUT.with_suffix(".tmp")
    df.to_csv(tmp, index=False, encoding="utf-8")
    tmp.replace(OUT)
    ahora = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    meta_p = OUT.with_suffix(".metadata.json")
    meta = json.loads(meta_p.read_text(encoding="utf-8"))
    if "OPEN_METEO_FLOOD_GLOFAS" not in meta["source_id"]:
        meta["source_id"] += ",OPEN_METEO_FLOOD_GLOFAS"
        meta["variable_id"] += ",river_discharge,river_discharge_cv"
    meta["processing"] += [f"[{ahora[:10]}] caudal de río: GloFAS v4 vía Open-Meteo Flood API, celda 0,05° de la localidad, 4 ventanas de 14 días de "
                           f"{caudal.ANIO_MUESTRA} (feb, may, ago, nov); media (m³/s) y coeficiente de variación entre ventanas; <3 ventanas válidas = desconocido"]
    meta["sha256"] = hashlib.sha256(OUT.read_bytes()).hexdigest()
    meta["quality"]["missing_fraction"].update({c: round(float(df[c].isna().mean()), 3) for c in COLS})
    meta["quality"]["notes"].append("Caudal: valor modelado de la celda de ~5 km, no de la localidad ni de una estación; puede no coincidir con el río cercano.")
    meta_p.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    reg = ROOT / "datos/derived/registro_derivados.csv"
    with reg.open("a", encoding="utf-8") as f:
        f.write(",".join(['"perfiles.csv (caudal GloFAS)"', "OPEN_METEO_FLOOD_GLOFAS", "GloFAS v4", '"https://flood-api.open-meteo.com/v1/flood"', ahora[:10],
                          "CC BY 4.0 (Open-Meteo; uso no comercial)", "0.05°", "celda 5 km", "4 ventanas de 14 días", '"media y CV entre ventanas"',
                          '"hidrologia"', meta["sha256"]]) + "\n")
    print({c: (round(float(df[c].isna().mean()), 3), None if df[c].notna().sum() == 0 else round(float(df[c].median()), 2)) for c in COLS})


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-llamadas", type=int, default=8000)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--solo-ensamblar", action="store_true")
    a = ap.parse_args()
    if not a.solo_ensamblar:
        consultar(a.max_llamadas, a.workers)
    if CK.exists():
        ensamblar()
