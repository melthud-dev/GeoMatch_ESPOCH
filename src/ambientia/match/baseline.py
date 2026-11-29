"""Línea base: distancia euclídea sobre variables z-normalizadas, sin pesos."""
import numpy as np
import pandas as pd


def euclidean_z_ranking(profiles: pd.DataFrame, origin_id, top_k: int = 5) -> pd.Series:
    z = (profiles - profiles.mean()) / profiles.std(ddof=0)
    z = z.fillna(0)  # SOLO en la baseline, para documentar su debilidad frente al método principal
    d = np.sqrt(((z - z.loc[origin_id]) ** 2).sum(axis=1))
    return d.drop(origin_id).nsmallest(top_k)
