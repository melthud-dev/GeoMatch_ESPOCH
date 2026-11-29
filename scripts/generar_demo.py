"""Genera datos SINTÉTICOS de demostración (datos/processed/perfiles_demo.csv).

NO son datos reales ni representan comunidades reales: sirven solo para probar el flujo
de la app mientras no estén descargadas las fuentes. Los perfiles reales usarán el mismo
contrato de columnas (ver config/config.yaml -> perfil).
"""
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "datos" / "processed" / "perfiles_demo.csv"

# país: (lat_min, lat_max, lon_min, lon_max, elevación_típica_m, humedad_base 0-1)
PAISES = {
    "ARG": (-50, -22, -72, -55, 600, 0.35),
    "COL": (0, 11, -78, -67, 1200, 0.80),
    "CUB": (20, 23, -85, -74, 80, 0.55),
    "DOM": (18, 19.9, -71.5, -68.4, 300, 0.60),
    "ECU": (-4.5, 1, -80, -77, 1800, 0.70),
}
N_POR_PAIS = 60


def generar(seed: int = 7) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    filas = []
    for iso, (la0, la1, lo0, lo1, elev_t, hum) in PAISES.items():
        for i in range(1, N_POR_PAIS + 1):
            lat, lon = rng.uniform(la0, la1), rng.uniform(lo0, lo1)
            elev = float(rng.gamma(2.0, elev_t / 2))
            h = np.clip(hum + rng.normal(0, 0.15), 0.05, 1)
            tmean = 27 - 0.0065 * elev - 0.18 * abs(lat) + rng.normal(0, 1)
            precip = 250 + 3200 * h + rng.normal(0, 150)
            pet = 1900 - 90 * (27 - tmean) * 0.4 - 500 * h + rng.normal(0, 80)
            tree = np.clip(h * 70 + rng.normal(0, 12), 0, 95)
            crop = np.clip(rng.normal(25, 12) * (1.2 - h * 0.5), 0, 80)
            urban = float(np.clip(rng.gamma(1.2, 3), 0, 60))
            grass = max(0.0, 100 - tree - crop - urban)
            fila = {
                "id": f"{iso}-{i:03d}", "nombre": f"Comunidad demo {iso}-{i:03d}",
                "iso3": iso, "lat": round(lat, 4), "lon": round(lon, 4),
                "precip_anual_mm": max(precip, 80), "tmean_c": tmean,
                "tmin_c": tmean - rng.uniform(5, 9), "tmax_c": tmean + rng.uniform(5, 9),
                "pet_mm": max(pet, 300), "pdsi": rng.normal(0, 1.5) + (h - 0.5) * 2,
                "elevation_m": elev, "slope_deg": float(np.clip(elev / 250 + rng.gamma(2, 1.2), 0, 45)),
                "runoff_mm": max(precip * (0.15 + 0.5 * h) + rng.normal(0, 40), 0),
                "surface_water_pct": float(np.clip(rng.gamma(1.5, 1.5) * (0.5 + h), 0, 40)),
                "tree_pct": tree, "crop_pct": crop, "grass_pct": grass, "urban_pct": urban,
                "pop_density_km2": float(rng.lognormal(3 + urban / 15, 1.2)),
                "built_pct": float(np.clip(urban * rng.uniform(0.5, 1.2), 0, 100)),
                "forest_loss_pct": float(np.clip(rng.gamma(1.3, 2) * (tree / 50), 0, 30)),
                "waste_sites_10km": float(rng.poisson(1.5)),
            }
            filas.append(fila)
    df = pd.DataFrame(filas)
    cols = [c for c in df.columns if c not in ("id", "nombre", "iso3", "lat", "lon")]
    # Faltantes realistas: residuos casi siempre desconocido; resto ~4 %
    mask = rng.random((len(df), len(cols))) < 0.04
    df[cols] = df[cols].mask(mask)
    df.loc[rng.random(len(df)) < 0.70, "waste_sites_10km"] = np.nan
    df.loc[df["iso3"].isin(["CUB", "DOM"]) & (rng.random(len(df)) < 0.5), "forest_loss_pct"] = np.nan
    df["sintetico"] = True
    return df.round(3)


if __name__ == "__main__":
    OUT.parent.mkdir(parents=True, exist_ok=True)
    d = generar()
    d.to_csv(OUT, index=False, encoding="utf-8")
    print(f"{len(d)} comunidades sintéticas -> {OUT}")
