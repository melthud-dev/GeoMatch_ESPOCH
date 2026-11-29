"""Carga de localidades GeoNames del kit (CSV de 32.871 localidades)."""
from pathlib import Path

import pandas as pd


def load_localities(path: Path, countries: list[str] | None = None) -> pd.DataFrame:
    df = pd.read_csv(path)
    # TODO: normalizar nombres de columnas según el CSV del kit.
    if countries is not None and "country_code" in df.columns:
        df = df[df["country_code"].isin(countries)]
    return df.reset_index(drop=True)
