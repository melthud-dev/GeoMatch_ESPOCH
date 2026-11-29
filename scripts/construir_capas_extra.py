"""Capas EXTRA por localidad (buffer circular de 10 km): suelo, pérdida de bosque y agua superficial.

  - Suelo (SoilGrids 2.0, 0-5 cm, media): soil_clay_pct, soil_sand_pct, soil_soc_gkg, soil_ph.
    Se pide al WCS de ISRIC por BLOQUES de 1° (≈4x menos peticiones que una por localidad) y se recorta el buffer
    de cada localidad del bloque. Concurrencia baja a propósito (servicio público). Valor 0 = sin dato (inferencia).
  - Pérdida de bosque (Hansen GFC v1.13, lossyear): forest_loss_pct = % de píxeles con pérdida 2001-2025.
  - Agua superficial (JRC GSW v1.4): surface_water_pct = ocurrencia media (%).
Misma definición que el análisis de la zona dibujada (src/ambientia/features/capas.py).

Reanudable: avances en datos/interim/capas_extra_checkpoint.csv.
  python scripts/construir_capas_extra.py --workers 12            # calcula (no toca perfiles.csv)
  python scripts/construir_capas_extra.py --solo-ensamblar        # añade las columnas a perfiles.csv (con el otro proceso detenido)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from rasterio.io import MemoryFile
from shapely import contains_xy
from shapely.affinity import scale
from shapely.geometry import Point

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from ambientia.features import capas  # noqa: E402

GEONAMES = ROOT / "datos/raw/kit_reto/datos/localidades_latam_caribe_geonames.csv"
OUT = ROOT / "datos/processed/perfiles.csv"
CK = ROOT / "datos/interim/capas_extra_checkpoint.csv"
ISO2_3 = {"AR": "ARG", "CO": "COL", "CU": "CUB", "DO": "DOM", "EC": "ECU"}
KM = 10.0
SOIL_COLS = {"clay": "soil_clay_pct", "sand": "soil_sand_pct", "soc": "soil_soc_gkg", "phh2o": "soil_ph"}
EXTRA_COLS = list(SOIL_COLS.values()) + ["forest_loss_pct", "surface_water_pct"]


def circulo(lat, lon, km=KM):
    dlat = km / 111.0
    dlon = km / (111.0 * math.cos(math.radians(lat)))
    return scale(Point(lon, lat).buffer(1.0, 32), xfact=dlon, yfact=dlat)


def _bloque_suelo(bloque, locs):
    """Pide 4 propiedades del bloque (1,2° de lado) y devuelve {id: {col: valor}} para sus localidades."""
    lat0, lon0 = bloque
    bbox = (lon0 - 0.1, lat0 - 0.1, lon0 + 1.1, lat0 + 1.1)
    grids = {}
    for v in SOIL_COLS:                                   # secuencial dentro del bloque: poca carga por conexión
        with MemoryFile(capas._wcs(v, bbox)) as mf, mf.open() as s:
            grids[v] = (s.read(1).astype(float), s.transform)
    out = {}
    for r in locs.itertuples():
        poly = circulo(r.latitud, r.longitud)
        fila = {}
        for v, col in SOIL_COLS.items():
            a, tr = grids[v]
            h, w = a.shape
            X, Y = np.meshgrid(tr.c + (np.arange(w) + 0.5) * tr.a, tr.f + (np.arange(h) + 0.5) * tr.e)
            m = contains_xy(poly, X, Y) & (a != 0)
            fila[col] = float(a[m].mean() / capas.SUELO_VARS[v][1]) if m.sum() >= 3 else np.nan
        out[r.id] = fila
    return out


def _bosque_agua(r):
    poly = circulo(r.latitud, r.longitud)
    d = {"id": r.id, "forest_loss_pct": np.nan, "surface_water_pct": np.nan, "error": ""}
    errs = []
    try:
        d["forest_loss_pct"] = capas.bosque(poly, n_max=200, solo_perdida=True)["perdida_pct"]
    except Exception as e:  # noqa: BLE001
        errs.append(f"bosque: {str(e)[:80]}")
    try:
        d["surface_water_pct"] = capas.agua(poly, n_max=200)["ocurrencia_media_pct"]
    except Exception as e:  # noqa: BLE001
        errs.append(f"agua: {str(e)[:80]}")
    d["error"] = " | ".join(errs)
    return d


def ensamblar():
    df = pd.read_csv(OUT)
    ck = pd.read_csv(CK).drop_duplicates("id", keep="last").set_index("id")
    for c in EXTRA_COLS:
        df[c] = df["id"].map(ck[c]) if c in ck else np.nan
    tmp = OUT.with_suffix(".tmp")
    df.to_csv(tmp, index=False, encoding="utf-8")
    tmp.replace(OUT)
    # trazabilidad
    meta_p = OUT.with_suffix(".metadata.json")
    meta = json.loads(meta_p.read_text(encoding="utf-8"))
    ahora = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    meta["source_id"] += ",SOILGRIDS,HANSEN_GFC,JRC_GSW"
    meta["variable_id"] += ",soil_clay,soil_sand,soil_organic_carbon,soil_ph,forest_loss,surface_water"
    meta["processing"] += [
        f"[{ahora[:10]}] capas extra por localidad: SoilGrids 2.0 0-5 cm (WCS por bloques de 1°, 0 = sin dato, conversión ÷10), "
        "Hansen GFC v1.13 lossyear (% píxeles con pérdida 2001-2025, grilla 200x200), JRC GSW v1.4 (ocurrencia media, grilla 200x200)"]
    meta["sha256"] = hashlib.sha256(OUT.read_bytes()).hexdigest()
    meta["quality"]["missing_fraction"].update({c: round(float(df[c].isna().mean()), 3) for c in EXTRA_COLS})
    meta["quality"]["notes"].append("Suelo/bosque/agua por localidad: definidos igual que en el análisis de zona dibujada.")
    meta_p.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    reg = ROOT / "datos/derived/registro_derivados.csv"
    with reg.open("a", encoding="utf-8") as f:
        f.write(",".join(['"perfiles.csv (capas extra)"', "SOILGRIDS;HANSEN_GFC;JRC_GSW", "2.0;v1.13;v1.4", '"ver metadata"', ahora[:10],
                          "VERIFICAR", "varios", f"buffer {KM:.0f} km", "buffer circular", '"WCS por bloques + ventanas; ver metadata"',
                          '"hidrologia (runoff), exposicion, residuos, pdsi"', meta["sha256"]]) + "\n")
    print(f"ensamblado -> {OUT}; faltantes:", {c: round(float(df[c].isna().mean()), 3) for c in EXTRA_COLS})


def reintentar_suelo(a):
    """Reintenta SOLO el suelo de las localidades cuyo checkpoint registra un error de SoilGrids (servicio saturado/caído).
    Conexiones bajas y avances cada 10 bloques; lo que siga fallando conserva su error (nunca se rellena con 0)."""
    g = pd.read_csv(GEONAMES)
    g = g[g.pais_iso2.isin(ISO2_3)].copy()
    g["id"] = "GN" + g.geonameid.astype(str)
    ck = pd.read_csv(CK).set_index("id")
    mal = set(ck.index[ck["error"].fillna("").str.contains("SoilGrids")])
    pend = g[g.id.isin(mal)].copy()
    pend = pend.assign(b_lat=np.floor(pend.latitud).astype(int), b_lon=np.floor(pend.longitud).astype(int))
    bloques = {k: v for k, v in pend.groupby(["b_lat", "b_lon"])}
    print(f"{len(mal)} localidades con error de suelo en {len(bloques)} bloques de 1° ({a.workers_suelo} conexiones)", flush=True)
    t0 = time.time()

    def intento(k, v):
        for n in range(3):
            try:
                return _bloque_suelo(k, v)
            except Exception as e:  # noqa: BLE001
                err = str(e)[:90]
                time.sleep(6 * (n + 1))
        raise RuntimeError(err)

    def guardar():
        tmp = CK.with_suffix(".tmp")
        ck.reset_index().to_csv(tmp, index=False, encoding="utf-8")
        tmp.replace(CK)

    bien = 0
    with ThreadPoolExecutor(a.workers_suelo) as ex:
        futs = {ex.submit(intento, k, v): k for k, v in bloques.items()}
        for i, f in enumerate(as_completed(futs), 1):
            k = futs[f]
            try:
                for id_, fila in f.result().items():
                    for col, val in fila.items():
                        ck.at[id_, col] = val
                    resto = [x for x in str(ck.at[id_, "error"]).split(" | ") if x and x != "nan" and not x.startswith("SoilGrids")]
                    ck.at[id_, "error"] = " | ".join(resto) if resto else np.nan
                bien += 1
            except Exception:  # noqa: BLE001  el bloque conserva su error y se podrá reintentar
                pass
            if i % 10 == 0 or i == len(bloques):
                guardar()
                print(f"  suelo {i}/{len(bloques)}  {time.time() - t0:.0f}s  bloques recuperados: {bien}", flush=True)
    guardar()
    quedan = int(ck["error"].fillna("").str.contains("SoilGrids").sum())
    print(f"listo: bloques recuperados {bien} de {len(bloques)}; localidades que aún tienen error de suelo: {quedan}. "
          "Ejecuta --solo-ensamblar para pasar los valores a perfiles.csv.", flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=12)
    ap.add_argument("--workers-suelo", type=int, default=2)
    ap.add_argument("--limite", type=int, default=0)
    ap.add_argument("--solo-ensamblar", action="store_true")
    ap.add_argument("--reintentar-errores", action="store_true", help="reintenta solo el suelo de las localidades con error registrado")
    a = ap.parse_args()
    if a.solo_ensamblar:
        return ensamblar()
    if a.reintentar_errores:
        return reintentar_suelo(a)

    g = pd.read_csv(GEONAMES)
    g = g[g.pais_iso2.isin(ISO2_3)].sort_values(["poblacion_geonames", "nombre"], ascending=[False, True]).reset_index(drop=True)
    if a.limite:
        g = g.head(a.limite)
    g["id"] = "GN" + g.geonameid.astype(str)
    CK.parent.mkdir(parents=True, exist_ok=True)
    hechos = pd.read_csv(CK) if CK.exists() else pd.DataFrame(columns=["id"] + EXTRA_COLS + ["error"])
    ya = set(hechos.id)
    pend = g[~g.id.isin(ya)]
    print(f"{len(g)} localidades; {len(ya)} ya calculadas; {len(pend)} pendientes", flush=True)
    filas = {}                                           # id -> dict parcial (suelo / bosque+agua)
    t0 = time.time()

    # ---- A) suelo por bloques ----
    pend = pend.assign(b_lat=np.floor(pend.latitud).astype(int), b_lon=np.floor(pend.longitud).astype(int))
    bloques = {k: v for k, v in pend.groupby(["b_lat", "b_lon"])}
    print(f"suelo: {len(bloques)} bloques de 1° ({a.workers_suelo} conexiones)", flush=True)
    with ThreadPoolExecutor(a.workers_suelo) as ex:
        futs = {ex.submit(_bloque_suelo, k, v): k for k, v in bloques.items()}
        for i, f in enumerate(as_completed(futs), 1):
            try:
                for id_, fila in f.result().items():
                    filas.setdefault(id_, {}).update(fila)
            except Exception as e:  # noqa: BLE001
                for id_ in bloques[futs[f]].id:
                    filas.setdefault(id_, {})["error_suelo"] = str(e)[:80]
            if i % 10 == 0 or i == len(bloques):
                print(f"  suelo {i}/{len(bloques)}  {time.time() - t0:.0f}s", flush=True)

    # ---- B) bosque + agua por localidad, con checkpoint por lotes ----
    lote = 200
    for i in range(0, len(pend), lote):
        sub = pend.iloc[i:i + lote]
        with ThreadPoolExecutor(a.workers) as ex:
            res = [f.result() for f in as_completed([ex.submit(_bosque_agua, r) for r in sub.itertuples()])]
        nuevas = []
        for d in res:
            f = filas.get(d["id"], {})
            fila = {"id": d["id"], **{c: f.get(c, np.nan) for c in SOIL_COLS.values()},
                    "forest_loss_pct": d["forest_loss_pct"], "surface_water_pct": d["surface_water_pct"],
                    "error": " | ".join(x for x in (f.get("error_suelo", ""), d["error"]) if x)}
            nuevas.append(fila)
        hechos = pd.concat([hechos, pd.DataFrame(nuevas)], ignore_index=True)
        hechos.to_csv(CK, index=False, encoding="utf-8")
        print(f"bosque/agua {min(i + lote, len(pend))}/{len(pend)}  {time.time() - t0:.0f}s (checkpoint guardado)", flush=True)
    print("listo: cálculo terminado. Ejecuta --solo-ensamblar cuando el otro proceso (construir_perfiles) haya terminado.", flush=True)


if __name__ == "__main__":
    main()
