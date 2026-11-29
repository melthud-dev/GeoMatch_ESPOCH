"""Natural Earth 1:110m admin-0 (países): mapa base de la conexión continental. Dominio público (según el reto y el sitio de la fuente).
Original sin alterar: datos/raw/naturalearth/ne_110m_admin_0_countries.zip (+ ficha con SHA-256). Derivado: GeoJSON liviano solo con el
nombre y el ISO3 de cada país, para dibujar contornos: datos/derived/naturalearth_paises_110m.geojson (registrado en registro_derivados.csv)."""
import hashlib, json, sys
from datetime import datetime, timezone
from pathlib import Path

import geopandas as gpd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from ambientia import red  # noqa: E402

URL = "https://naciscdn.org/naturalearth/110m/cultural/ne_110m_admin_0_countries.zip"
RAW = ROOT / "datos/raw/naturalearth/ne_110m_admin_0_countries.zip"
OUT = ROOT / "datos/derived/naturalearth_paises_110m.geojson"

RAW.parent.mkdir(parents=True, exist_ok=True)
if not RAW.exists():
    r = red.get(URL, timeout=120)
    r.raise_for_status()
    RAW.write_bytes(r.content)
    RAW.with_suffix(".metadata.json").write_text(json.dumps({
        "source": "Natural Earth 1:110m Cultural Vectors, Admin 0 – Countries", "download_url": URL, "page": "https://www.naturalearthdata.com/downloads/110m-cultural-vectors/110m-admin-0-countries/",
        "downloaded_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "bytes": RAW.stat().st_size, "sha256": hashlib.sha256(r.content).hexdigest(),
        "license": "Dominio público (Natural Earth)", "processing": "ninguno (original)"}, ensure_ascii=False, indent=2), encoding="utf-8")
g = gpd.read_file(f"zip://{RAW.as_posix()}")
col = "ADM0_A3" if "ADM0_A3" in g.columns else g.columns[0]
nombre = "NAME_ES" if "NAME_ES" in g.columns else "NAME"
d = g[[col, nombre, "geometry"]].rename(columns={col: "iso3", nombre: "nombre"})
# SOUTH SUDAN-style códigos propios de Natural Earth distintos del ISO en casos puntuales: aquí solo importan ARG, COL, CUB, DOM (DOM) y ECU
OUT.parent.mkdir(parents=True, exist_ok=True)
d.to_file(OUT, driver="GeoJSON")
reg = ROOT / "datos/derived/registro_derivados.csv"
with reg.open("a", encoding="utf-8") as f:
    f.write(",".join(['"naturalearth_paises_110m.geojson"', "NATURAL_EARTH_110M", "110m", '"ver datos/raw/naturalearth/*.metadata.json"', datetime.now(timezone.utc).strftime("%Y-%m-%d"),
                      "Dominio público", "1:110m", "n/a", "n/a", '"solo columnas iso3,nombre,geometría"', '"mapa base"', hashlib.sha256(OUT.read_bytes()).hexdigest()]) + "\n")
print(len(d), "países;", sorted(set(d.iso3) & {"ARG", "COL", "CUB", "DOM", "ECU"}), round(OUT.stat().st_size / 1e6, 2), "MB")
