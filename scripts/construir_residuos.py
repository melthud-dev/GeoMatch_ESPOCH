"""Residuos por localidad desde Climate TRACE (API v7, subsector solid-waste-disposal, año 2024): sitios documentados a ≤ 10 km.

1) Descarga (API pública, sin clave): datos/raw/climate_trace/solid-waste-disposal_<ISO3>_2024.json (respuesta original) + ficha con SHA-256.
2) waste_sites_10km = número de sitios documentados cuyo centroide está a ≤ 10 km (haversine) de la localidad.

Límite que se declara: Climate TRACE lista los sitios que ha DETECTADO/modelado; «0 sitios documentados» no prueba que no existan
residuos en el territorio (por eso la variable se llama «sitios documentados» y la cobertura del inventario es una limitación).
Licencia declarada por el reto: CC BY 4.0 con excepciones de terceros (https://climatetrace.org/terms).
"""
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from ambientia import red  # noqa: E402

API = "https://api.climatetrace.org/v7/sources"
PAISES = ["ARG", "COL", "CUB", "DOM", "ECU"]
ANIO = 2024
OUT = ROOT / "datos/processed/perfiles.csv"
DEST = ROOT / "datos/raw/climate_trace"
KM = 10.0


def descargar(iso: str) -> list:
    f = DEST / f"solid-waste-disposal_{iso}_{ANIO}.json"
    if f.exists():
        return json.loads(f.read_text(encoding="utf-8"))
    DEST.mkdir(parents=True, exist_ok=True)
    todos, off, lim = [], 0, 500
    while True:
        r = red.get(API, params={"subsectors": "solid-waste-disposal", "gadmId": iso, "year": ANIO, "limit": lim, "offset": off}, timeout=120)
        r.raise_for_status()
        lote = r.json()
        todos += lote
        if len(lote) < lim:
            break
        off += lim
    raw = json.dumps(todos, ensure_ascii=False).encode("utf-8")
    f.write_bytes(raw)
    f.with_suffix(".metadata.json").write_text(json.dumps({
        "source": "Climate TRACE API v7 /sources (subsector solid-waste-disposal)", "iso3": iso, "year": ANIO,
        "request": f"{API}?subsectors=solid-waste-disposal&gadmId={iso}&year={ANIO}&limit={lim}&offset=…",
        "downloaded_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "n_records": len(todos), "bytes": len(raw),
        "sha256": hashlib.sha256(raw).hexdigest(), "license": "CC BY 4.0 con excepciones de terceros (https://climatetrace.org/terms)",
        "processing": "ninguno (respuesta original concatenada por páginas)"}, ensure_ascii=False, indent=2), encoding="utf-8")
    return todos


def haversine_km(lat1, lon1, lat2, lon2):
    p1, p2 = np.radians(lat1), np.radians(lat2)
    a = np.sin((p2 - p1) / 2) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(np.radians(lon2 - lon1) / 2) ** 2
    return 12742.0 * np.arcsin(np.sqrt(a))


def main():
    sitios = []
    for iso in PAISES:
        s = descargar(iso)
        print(iso, len(s), "sitios")
        sitios += [(x["centroid"]["latitude"], x["centroid"]["longitude"]) for x in s if x.get("centroid")]
    sl, so = np.array([a for a, _ in sitios]), np.array([b for _, b in sitios])
    df = pd.read_csv(OUT)
    df["waste_sites_10km"] = [int((haversine_km(la, lo, sl, so) <= KM).sum()) for la, lo in zip(df["lat"], df["lon"])]
    tmp = OUT.with_suffix(".tmp")
    df.to_csv(tmp, index=False, encoding="utf-8")
    tmp.replace(OUT)
    ahora = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    meta_p = OUT.with_suffix(".metadata.json")
    meta = json.loads(meta_p.read_text(encoding="utf-8"))
    if "CLIMATE_TRACE" not in meta["source_id"]:
        meta["source_id"] += ",CLIMATE_TRACE"
    meta["variable_id"] += ",waste_sites"
    meta["processing"] += [f"[{ahora[:10]}] residuos: nº de sitios Climate TRACE v7 (solid-waste-disposal, {ANIO}) con centroide a ≤ {KM:.0f} km (haversine) de la localidad"]
    meta["sha256"] = hashlib.sha256(OUT.read_bytes()).hexdigest()
    meta["quality"]["missing_fraction"]["waste_sites_10km"] = 0.0
    meta["quality"]["notes"].append("waste_sites_10km cuenta sitios DOCUMENTADOS por Climate TRACE; 0 no prueba ausencia de residuos (inventario incompleto).")
    meta_p.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    reg = ROOT / "datos/derived/registro_derivados.csv"
    with reg.open("a", encoding="utf-8") as f:
        f.write(",".join(['"perfiles.csv (residuos Climate TRACE)"', "CLIMATE_TRACE", f"v7;{ANIO}", '"ver datos/raw/climate_trace/*.metadata.json"', ahora[:10],
                          "CC BY 4.0 (según el reto; excepciones de terceros)", "puntos", f"buffer {KM:.0f} km", "conteo", '"sitios a ≤10 km (haversine)"',
                          '"residuos"', meta["sha256"]]) + "\n")
    print("localidades con ≥1 sitio a ≤10 km:", int((df["waste_sites_10km"] > 0).sum()), "de", len(df), "; máx:", int(df["waste_sites_10km"].max()))


if __name__ == "__main__":
    main()
