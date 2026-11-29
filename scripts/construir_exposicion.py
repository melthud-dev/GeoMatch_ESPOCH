"""Exposición humana por localidad desde GHSL R2023A (época 2020, 1 km, Mollweide): densidad de población y % construido.

Entradas: teselas en datos/raw/ghsl/ (scripts/descargar_ghsl.py). Para cada localidad se toma el MISMO buffer circular de 10 km que el
resto del perfil, se proyecta a ESRI:54009 y se promedian las celdas cuyo centro cae dentro:
  - pop_density_km2 = media de GHS_POP (personas por celda de 1 km²)  → personas/km²
  - built_pct       = media de GHS_BUILT_S (m² construidos por celda de 1 km²) / 10^6 × 100
Celdas sin dato (nodata) no cuentan; si faltan >50 % de las celdas del buffer el valor queda desconocido (NaN), nunca 0.
Actualiza datos/processed/perfiles.csv, su ficha .metadata.json y datos/derived/registro_derivados.csv.
"""
import hashlib
import json
import math
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import rasterio
from pyproj import Transformer
from shapely import contains_xy
from shapely.geometry import Polygon

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "datos/processed/perfiles.csv"
KM = 10.0
PRODUCTOS = {"GHS_POP": "pop_density_km2", "GHS_BUILT_S": "built_pct"}
X0, Y0, LADO = -18_041_000.0, 9_000_000.0, 1_000_000.0
T = Transformer.from_crs("EPSG:4326", "ESRI:54009", always_xy=True)


def cargar_teselas(prod: str) -> dict:
    out = {}
    for z in sorted((ROOT / "datos/raw/ghsl" / prod).glob("*.zip")):
        r, c = (int(x[1:]) for x in z.stem.split("_")[-2:])
        with zipfile.ZipFile(z) as zf:
            nom = next(n for n in zf.namelist() if n.lower().endswith(".tif"))
        with rasterio.open(f"/vsizip/{z.as_posix()}/{nom}") as s:
            a = s.read(1).astype("float64")
            if s.nodata is not None:
                a[a == s.nodata] = np.nan
            out[(r, c)] = (a, s.transform, s.crs)
    return out


def buffer_mollweide(lat: float, lon: float, km: float = KM) -> Polygon:
    ang = np.linspace(0, 2 * math.pi, 72, endpoint=False)
    lats = lat + (km / 111.0) * np.sin(ang)
    lons = lon + (km / (111.0 * math.cos(math.radians(lat)))) * np.cos(ang)
    x, y = T.transform(lons, lats)
    return Polygon(zip(x, y))


def valor(teselas: dict, lat: float, lon: float) -> float:
    poly = buffer_mollweide(lat, lon)
    x0, y0, x1, y1 = poly.bounds
    vals, n_celdas = [], 0
    for r in range(int((Y0 - y1) // LADO) + 1, int((Y0 - y0) // LADO) + 2):
        for c in range(int((x0 - X0) // LADO) + 1, int((x1 - X0) // LADO) + 2):
            t = teselas.get((r, c))
            if t is None:
                continue
            a, tr, _ = t
            h, w = a.shape
            cols = np.arange(max(0, int((x0 - tr.c) // tr.a)), min(w, int((x1 - tr.c) // tr.a) + 1))
            rows = np.arange(max(0, int((y1 - tr.f) // tr.e)), min(h, int((y0 - tr.f) // tr.e) + 1))
            if len(cols) == 0 or len(rows) == 0:
                continue
            X, Y = np.meshgrid(tr.c + (cols + 0.5) * tr.a, tr.f + (rows + 0.5) * tr.e)
            m = contains_xy(poly, X, Y)
            n_celdas += int(m.sum())
            sub = a[np.ix_(rows, cols)][m]
            vals.append(sub)
    if not vals:
        return np.nan
    v = np.concatenate(vals)
    ok = np.isfinite(v)
    return float(v[ok].mean()) if ok.sum() >= 0.5 * max(len(v), 1) and ok.sum() >= 3 else np.nan


def main():
    df = pd.read_csv(OUT)
    ahora = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    for prod, col in PRODUCTOS.items():
        t = cargar_teselas(prod)
        print(prod, len(t), "teselas cargadas")
        v = np.array([valor(t, la, lo) for la, lo in zip(df["lat"], df["lon"])])
        df[col] = v / 1e6 * 100.0 if prod == "GHS_BUILT_S" else v
    tmp = OUT.with_suffix(".tmp")
    df.to_csv(tmp, index=False, encoding="utf-8")
    tmp.replace(OUT)
    meta_p = OUT.with_suffix(".metadata.json")
    meta = json.loads(meta_p.read_text(encoding="utf-8"))
    for s in ("GHS_POP_R2023A", "GHS_BUILT_S_R2023A"):
        if s not in meta["source_id"]:
            meta["source_id"] += f",{s}"
    meta["variable_id"] += ",pop_density,built_up_pct"
    meta["processing"] += [f"[{ahora[:10]}] exposición humana por localidad: GHS POP y GHS BUILT S R2023A (E2020, 1 km, ESRI:54009); media de las celdas "
                           f"cuyo centro cae en el buffer geodésico de {KM:.0f} km proyectado; nodata excluido; >50 % faltante = desconocido"]
    meta["sha256"] = hashlib.sha256(OUT.read_bytes()).hexdigest()
    meta["quality"]["missing_fraction"].update({c: round(float(df[c].isna().mean()), 3) for c in PRODUCTOS.values()})
    meta_p.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    reg = ROOT / "datos/derived/registro_derivados.csv"
    with reg.open("a", encoding="utf-8") as f:
        f.write(",".join(['"perfiles.csv (exposición GHSL)"', "GHS_POP_R2023A;GHS_BUILT_S_R2023A", "R2023A;R2023A", '"ver datos/raw/ghsl/**/*.metadata.json"',
                          ahora[:10], "CC BY 4.0 (según el reto)", "1 km", f"buffer {KM:.0f} km", "buffer circular", '"media de celdas dentro del buffer"',
                          '"exposicion"', meta["sha256"]]) + "\n")
    print({c: (round(float(df[c].isna().mean()), 3), round(float(df[c].median()), 2)) for c in PRODUCTOS.values()})
    print(df[df["nombre"].isin(["Quito", "Bogotá", "Buenos Aires", "La Habana", "Santo Domingo"])][["nombre", "pop_density_km2", "built_pct"]])


if __name__ == "__main__":
    main()
