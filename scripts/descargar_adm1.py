"""Descarga los límites administrativos de nivel 1 (ADM1) de geoBoundaries (gbOpen, geometría simplificada) para los 5 países.

Guarda el original sin alterar en datos/raw/geoboundaries/{ISO3}_ADM1.geojson y una ficha .metadata.json con fuente, versión,
URL, fecha, licencia declarada por la API y SHA-256 (CLAUDE.md, flujo obligatorio). La licencia se copia de la respuesta de la API;
no se asume.
"""
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from ambientia import red  # noqa: E402

DEST = ROOT / "datos" / "raw" / "geoboundaries"
API = "https://www.geoboundaries.org/api/current/gbOpen/{iso}/ADM1/"


def main():
    DEST.mkdir(parents=True, exist_ok=True)
    for iso in ("ARG", "COL", "CUB", "DOM", "ECU"):
        meta = red.get(API.format(iso=iso), timeout=60).json()
        meta = meta[0] if isinstance(meta, list) else meta
        url = meta["simplifiedGeometryGeoJSON"]
        r = red.get(url, timeout=180)
        r.raise_for_status()
        gj = r.json()
        assert gj.get("features"), f"{iso}: sin geometrías"
        f = DEST / f"{iso}_ADM1.geojson"
        f.write_bytes(r.content)
        ficha = {"source": "geoBoundaries gbOpen", "iso3": iso, "level": "ADM1", "api_url": API.format(iso=iso), "download_url": url,
                 "downloaded_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "n_features": len(gj["features"]),
                 "bytes": len(r.content), "sha256": hashlib.sha256(r.content).hexdigest(),
                 "license": meta.get("boundaryLicense"), "license_detail": meta.get("licenseDetail"), "license_source": meta.get("licenseSource"),
                 "build_date": meta.get("buildDate"), "boundary_source": meta.get("boundarySource"), "boundary_year": meta.get("boundaryYearRepresented"),
                 "processing": "ninguno (original simplificado del proveedor)"}
        (DEST / f"{iso}_ADM1.metadata.json").write_text(json.dumps(ficha, ensure_ascii=False, indent=2), encoding="utf-8")
        print(iso, len(gj["features"]), "regiones", round(len(r.content) / 1e6, 2), "MB", "licencia:", ficha["license"])


if __name__ == "__main__":
    main()
