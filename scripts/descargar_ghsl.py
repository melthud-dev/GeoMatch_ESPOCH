"""Descarga las TESELAS (no el mundo entero) de GHS POP y GHS BUILT S (R2023A, época 2020, 1 km, Mollweide ESRI:54009) que cubren las
localidades de la base. Originales sin alterar en datos/raw/ghsl/<producto>/, con ficha .metadata.json (fuente, URL, fecha, SHA-256).

Fuente: JRC Open Data (https://jeodpp.jrc.ec.europa.eu/ftp/jrc-opendata/GHSL/), licencia declarada por el repositorio del reto: CC BY 4.0.
Cada tesela pesa ~1,5 MB; el mundo entero serían 322 MB (POP) + 153 MB (BUILT S).
"""
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from pyproj import Transformer

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from ambientia import red  # noqa: E402

BASE = "https://jeodpp.jrc.ec.europa.eu/ftp/jrc-opendata/GHSL/"
PRODUCTOS = {
    "GHS_POP": "GHS_POP_GLOBE_R2023A/GHS_POP_E2020_GLOBE_R2023A_54009_1000/V1-0/tiles/GHS_POP_E2020_GLOBE_R2023A_54009_1000_V1_0_R{r}_C{c}.zip",
    "GHS_BUILT_S": "GHS_BUILT_S_GLOBE_R2023A/GHS_BUILT_S_E2020_GLOBE_R2023A_54009_1000/V1-0/tiles/GHS_BUILT_S_E2020_GLOBE_R2023A_54009_1000_V1_0_R{r}_C{c}.zip",
}
X0, Y0, LADO = -18_041_000.0, 9_000_000.0, 1_000_000.0      # rejilla de teselas de 1000 km (se verifica con el primer GeoTIFF)


def teselas(perfiles: pd.DataFrame, margen_km: float = 15.0) -> list[tuple[int, int]]:
    t = Transformer.from_crs("EPSG:4326", "ESRI:54009", always_xy=True)
    out = set()
    for dlat, dlon in ((0, 0), (margen_km / 111, 0), (-margen_km / 111, 0), (0, margen_km / 111), (0, -margen_km / 111)):
        x, y = t.transform(perfiles["lon"].to_numpy() + dlon, perfiles["lat"].to_numpy() + dlat)
        out |= set(zip((np.floor((y * 0 + Y0 - y) / LADO) + 1).astype(int), (np.floor((x - X0) / LADO) + 1).astype(int)))
    return sorted((int(r), int(c)) for r, c in out)


def main():
    perf = pd.read_csv(ROOT / "datos/processed/perfiles.csv", usecols=["lat", "lon"])
    tt = teselas(perf)
    print(len(tt), "teselas necesarias:", tt)
    for prod, plantilla in PRODUCTOS.items():
        dest = ROOT / "datos" / "raw" / "ghsl" / prod
        dest.mkdir(parents=True, exist_ok=True)
        for r, c in tt:
            url = BASE + plantilla.format(r=r, c=c)
            f = dest / Path(url).name
            if f.exists():
                continue
            resp = red.get(url, timeout=180)
            if resp.status_code == 404:                 # tesela sin tierra (océano): no existe, no es un error
                print(prod, r, c, "no existe (sin tierra)")
                continue
            resp.raise_for_status()
            f.write_bytes(resp.content)
            ficha = {"source": f"GHSL {prod} R2023A, época 2020, 1 km, Mollweide (ESRI:54009)", "download_url": url, "tile": {"row": r, "col": c},
                     "downloaded_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "bytes": len(resp.content),
                     "sha256": hashlib.sha256(resp.content).hexdigest(), "license": "CC BY 4.0 (según fuentes.csv del reto; revisar copyright.txt del JRC)",
                     "attribution": "European Commission, Joint Research Centre (JRC)", "processing": "ninguno (original)"}
            f.with_suffix(".metadata.json").write_text(json.dumps(ficha, ensure_ascii=False, indent=2), encoding="utf-8")
            print(prod, r, c, round(len(resp.content) / 1e6, 2), "MB")


if __name__ == "__main__":
    main()
