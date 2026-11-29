"""Construye datos/processed/perfiles.csv para TODAS las localidades GeoNames de ARG, COL, CUB, DOM y ECU.

Fuentes (sin descargar rásteres completos; lecturas HTTP por rangos):
  - ESA WorldCover 2021 v200 (AWS)  -> tree_pct, crop_pct, grass_pct, urban_pct   (categórico: vecino más próximo)
  - Copernicus DEM GLO-30 (AWS)     -> elevation_m, slope_deg
  - NASA POWER climatología 1991-2020 (API, una consulta por celda MERRA-2 ~0,5°) ->
        precip_anual_mm, tmean_c, tmin_c, tmax_c, pet_mm (Hargreaves-Samani, estimada)
Columnas sin fuente incorporada (pdsi, hidrología, exposición, bosque, residuos) quedan NaN = desconocido.

Reanudable: guarda avances en datos/interim/ y reescribe perfiles.csv parcial tras cada lote.
Uso: python scripts/construir_perfiles.py --workers 16 [--limite N] [--min-pob 0]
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
import rasterio
from rasterio.enums import Resampling

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from ambientia.config import load_config  # noqa: E402
from ambientia.features import clima, raster  # noqa: E402

GEONAMES = ROOT / "datos/raw/kit_reto/datos/localidades_latam_caribe_geonames.csv"
OUT = ROOT / "datos/processed/perfiles.csv"
INTERIM = ROOT / "datos/interim"
CK_RASTER = INTERIM / "raster_checkpoint.csv"
CK_CLIMA = INTERIM / "clima_celdas.json"
ISO2_3 = {"AR": "ARG", "CO": "COL", "CU": "CUB", "DO": "DOM", "EC": "ECU"}
N = 200            # grilla WorldCover N x N sobre el buffer (~100 m a 10 km de radio)
N_DEM = 100        # grilla del DEM (~200 m): misma escala de pendiente que las zonas dibujadas (raster.ESCALA_PENDIENTE_M)


def circulo(n):
    c = (np.arange(n) + 0.5) / n * 2 - 1
    xx, yy = np.meshgrid(c, c)
    return xx ** 2 + yy ** 2 <= 1.0


MASK = circulo(N)
MASK_DEM = circulo(N_DEM)


def perfil_raster(lat, lon, km):
    dlat = km / 111.0
    dlon = km / (111.0 * math.cos(math.radians(lat)))
    box = (lon - dlon, lat - dlat, lon + dlon, lat + dlat)
    out = {}
    with rasterio.Env(**raster.ENV):
        wc = raster.read_grid(*box, N, 3, lambda t: raster.WC_URL.format(t=t), raster.wc_tile, Resampling.nearest, "uint8", 0)
        v = wc[MASK]
        v = v[v != 0]
        out["wc_valid_frac"] = round(v.size / MASK.sum(), 3)
        if v.size > 0.5 * MASK.sum():
            f = lambda cls: 100.0 * np.isin(v, cls).sum() / v.size
            out.update(tree_pct=f([10]), grass_pct=f([20, 30]), crop_pct=f([40]), urban_pct=f([50]))
        dem = raster.read_grid(*box, N_DEM, 1, lambda t: raster.DEM_URL.format(t=t), raster.dem_tile, Resampling.bilinear, "float32", np.nan)
        ok = MASK_DEM & np.isfinite(dem)
        out["dem_valid_frac"] = round(float(ok.sum() / MASK_DEM.sum()), 3)
        if ok.sum() > 0.5 * MASK_DEM.sum():
            px = 2 * km * 1000.0 / N_DEM
            gy, gx = np.gradient(np.where(np.isfinite(dem), dem, np.nanmean(dem)), px)
            slope = np.degrees(np.arctan(np.hypot(gx, gy)))
            out.update(elevation_m=float(dem[ok].mean()), slope_deg=float(slope[ok].mean()))
    return out


def sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def cargar_clima_celdas(g, workers):
    cache = json.loads(CK_CLIMA.read_text(encoding="utf-8")) if CK_CLIMA.exists() else {}
    celdas = sorted({clima.celda(a, b) for a, b in zip(g.latitud, g.longitud)})
    faltan = [c for c in celdas if f"{c[0]},{c[1]}" not in cache or "error" in cache[f"{c[0]},{c[1]}"]]
    print(f"clima NASA POWER: {len(celdas)} celdas, {len(faltan)} por consultar", flush=True)

    def uno(c):
        try:
            r = clima.punto(*c)
            return c, {"anual": r["anual"], "elev": r["elevacion_celda_m"]}
        except Exception as e:  # noqa: BLE001
            return c, {"error": str(e)[:100]}

    t0 = time.time()
    with ThreadPoolExecutor(min(workers, 6)) as ex:            # POWER: pocas conexiones simultáneas
        for k, fut in enumerate(as_completed([ex.submit(uno, c) for c in faltan]), 1):
            c, v = fut.result()
            cache[f"{c[0]},{c[1]}"] = v
            if k % 25 == 0 or k == len(faltan):
                CK_CLIMA.write_text(json.dumps(cache), encoding="utf-8")
                print(f"  clima {k}/{len(faltan)}  {time.time() - t0:.0f}s", flush=True)
    return cache


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--min-pob", type=int, default=0, help="0 = todas las localidades (incluye población desconocida)")
    ap.add_argument("--limite", type=int, default=0, help="procesar solo las N primeras (prueba)")
    ap.add_argument("--workers", type=int, default=16)
    ap.add_argument("--radio-km", type=float, default=None)
    ap.add_argument("--lote", type=int, default=150)
    a = ap.parse_args()
    cfg = load_config()
    km = a.radio_km or cfg["unidad"]["radio_km"]
    INTERIM.mkdir(parents=True, exist_ok=True)

    g = pd.read_csv(GEONAMES)
    g = g[g.pais_iso2.isin(ISO2_3) & (g.poblacion_geonames >= a.min_pob)]
    g = g.sort_values(["poblacion_geonames", "nombre"], ascending=[False, True]).reset_index(drop=True)
    if a.limite:
        g = g.head(a.limite)
    g["id"] = "GN" + g.geonameid.astype(str)
    cols = [c for d in cfg["dimensiones"].values() for c in d["columnas"]]
    print(f"{len(g)} localidades; radio {km} km; {a.workers} hilos", flush=True)

    clima_cache = cargar_clima_celdas(g, a.workers)

    hechos = pd.read_csv(CK_RASTER).set_index("id") if CK_RASTER.exists() else pd.DataFrame()
    pend = g[~g.id.isin(hechos.index)] if len(hechos) else g
    print(f"rásteres: {len(hechos)} ya calculadas, {len(pend)} pendientes", flush=True)

    def tarea(r):
        try:
            d = perfil_raster(r.latitud, r.longitud, km)
        except Exception as e:  # noqa: BLE001
            d = {"error": str(e)[:120]}
        d["id"] = r.id
        return d

    def escribir_perfiles(res_df):
        rows = []
        for r in g.itertuples():
            d = res_df.loc[r.id].to_dict() if r.id in res_df.index else None
            if d is None:
                continue
            c = clima.celda(r.latitud, r.longitud)
            cv = clima_cache.get(f"{c[0]},{c[1]}", {})
            an = cv.get("anual", {})
            row = {"id": r.id, "nombre": r.nombre, "iso3": ISO2_3[r.pais_iso2], "lat": r.latitud, "lon": r.longitud,
                   "poblacion_geonames": r.poblacion_geonames}
            row.update({k: d.get(k, np.nan) for k in cols})
            row.update({k: an.get(k, np.nan) for k in ("precip_anual_mm", "tmean_c", "tmin_c", "tmax_c", "pet_mm")})
            row.update(clima_celda_elev_m=cv.get("elev", np.nan), wc_valid_frac=d.get("wc_valid_frac", np.nan),
                       dem_valid_frac=d.get("dem_valid_frac", np.nan), error=d.get("error", ""), sintetico=False)
            rows.append(row)
        df = pd.DataFrame(rows).round(4)
        tmp = OUT.with_suffix(".tmp")
        df.to_csv(tmp, index=False, encoding="utf-8")
        tmp.replace(OUT)
        return df

    OUT.parent.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    res = hechos.copy()
    for i in range(0, len(pend), a.lote):
        lote = pend.iloc[i:i + a.lote]
        with ThreadPoolExecutor(a.workers) as ex:
            nuevos = [f.result() for f in as_completed([ex.submit(tarea, r) for r in lote.itertuples()])]
        nd = pd.DataFrame(nuevos).set_index("id")
        res = pd.concat([res, nd])
        res.reset_index().to_csv(CK_RASTER, index=False, encoding="utf-8")
        escribir_perfiles(res)
        print(f"{min(i + a.lote, len(pend))}/{len(pend)}  {time.time() - t0:.0f}s  (perfiles.csv actualizado)", flush=True)
    df = escribir_perfiles(res)

    # ---- trazabilidad ----
    ahora = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    miss = {c: round(float(df[c].isna().mean()), 3) for c in cols}
    meta = {
        "dataset_id": "LATAM5_perfiles_wc2021_copdem30_power_buffer10km",
        "country_iso3": "ARG,COL,CUB,DOM,ECU",
        "variable_id": "land_cover,elevation,slope,precip_monthly,tmean,tmin,tmax,pet",
        "source_id": "ESA_WORLDCOVER_2021,COP_DEM_GLO30,NASA_POWER,GEONAMES_CITIES500",
        "product_name": "Perfil territorial por buffer circular alrededor de localidades GeoNames",
        "version": "WorldCover v200 (2021); Copernicus DEM GLO-30; NASA POWER climatología 1991-2020; GeoNames kit del reto 2026-11-22",
        "downloaded_at": ahora,
        "temporal_coverage": {"start": "1991-01-01", "end": "2021-12-31"},
        "spatial_resolution": f"buffer circular {km} km (grilla {N}x{N}); clima por celda MERRA-2 ~0.5x0.625 grados",
        "temporal_resolution": "estático / climatología mensual",
        "units": "% (cobertura), m, grados, mm/año, °C",
        "crs": "EPSG:4326",
        "license": "VERIFY_AT_DOWNLOAD (WorldCover CC BY 4.0 según catálogo; verificar Copernicus DEM y términos NASA POWER)",
        "redistribution_allowed": None,
        "original_url": "https://esa-worldcover.s3.eu-central-1.amazonaws.com/ ; https://copernicus-dem-30m.s3.amazonaws.com/ ; https://power.larc.nasa.gov/api/temporal/climatology/point",
        "sha256": sha256(OUT),
        "processing_level": "derived",
        "processing": [
            f"todas las localidades GeoNames de ARG/COL/CUB/DOM/ECU con población >= {a.min_pob} (población 0 = desconocida)",
            "rásteres leídos por ventana HTTP; WorldCover vecino más próximo; DEM bilineal; porcentajes sobre píxeles válidos dentro del círculo",
            "clima NASA POWER 1991-2020 de la celda que contiene la localidad; precip anual = suma mensual; tmax/tmin = media de los 12 meses",
            "pet_mm estimada con Hargreaves-Samani (no es dato de la fuente)",
            "ocean/sin tesela/sin valor => NaN (desconocido)",
        ],
        "parents": ["datos/raw/kit_reto/datos/localidades_latam_caribe_geonames.csv"],
        "quality": {"status": "unreviewed", "missing_fraction": miss, "range_checks": [], "notes": [
            "El clima es regional (celda ~50 km): varias localidades comparten el mismo valor y la elevación de la celda difiere de la del lugar.",
            "pdsi, hidrología, exposición, pérdida de bosque y residuos quedan NaN."]},
        "citation": "ESA WorldCover 2021 v200; Copernicus DEM GLO-30; NASA POWER (MERRA-2); GeoNames (CC BY 4.0).",
        "notes": ["Generado por scripts/construir_perfiles.py"],
    }
    OUT.with_suffix(".metadata.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    reg = ROOT / "datos/derived/registro_derivados.csv"
    linea = ",".join(['"perfiles.csv"', "ESA_WORLDCOVER_2021;COP_DEM_GLO30;NASA_POWER;GEONAMES", "v200;GLO-30;1991-2020;2026-11-22",
                      '"ver metadata"', ahora[:10], "VERIFICAR", "1991-2021", f"buffer {km} km", "buffer circular",
                      '"ventana HTTP + clima por celda; ver metadata"', '"pdsi, hidrologia, exposicion, bosque, residuos"', meta["sha256"]])
    with reg.open("a", encoding="utf-8") as f:
        f.write(linea + "\n")
    print(f"listo -> {OUT} ({len(df)} localidades, {time.time() - t0:.0f}s)\nfaltantes: {miss}", flush=True)


if __name__ == "__main__":
    main()
