"""Disimilitud tipo Gower con pesos y reponderación por faltantes (NaN = desconocido)."""
import numpy as np


def gower_distance(a: np.ndarray, b: np.ndarray, weights: np.ndarray, ranges: np.ndarray):
    """Distancia ponderada entre dos perfiles.

    Devuelve (distancia, cobertura). Las variables con NaN en a o b se excluyen
    y los pesos restantes se renormalizan; cobertura = peso disponible / peso total.
    """
    valid = ~(np.isnan(a) | np.isnan(b))
    w_total = weights.sum()
    w_valid = weights[valid].sum()
    if w_valid == 0:
        return np.nan, 0.0
    d = np.abs(a[valid] - b[valid]) / ranges[valid]
    return float((weights[valid] * d).sum() / w_valid), float(w_valid / w_total)
