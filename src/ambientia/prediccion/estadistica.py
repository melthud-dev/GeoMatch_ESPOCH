"""Estadística de la expectativa climática para una fecha. Funciones PURAS (sin red ni disco), testeables.

Qué se calcula (y qué NO es):
  Es una **expectativa climática condicional** («qué valores son típicos en torno a esa fecha del año»), NO un pronóstico
  meteorológico. Se construye con los valores históricos de los mismos días del año (ventana ± `semiancho` días) de todos
  los años disponibles, corregidos por la tendencia lineal de largo plazo cuando procede.

Métodos:
  - Ventana estacional: valores en [fecha − w, fecha + w] de cada año (calendario de 365 días; el 29 feb se omite).
  - Variables continuas (temperaturas, radiación): cuantiles empíricos de la muestra de la ventana; en temperaturas se
    corrige cada valor por la tendencia (pendiente de Theil–Sen sobre las medias anuales de la ventana) llevándolo al año objetivo.
  - Precipitación diaria: modelo de dos partes (Wilks, 2011): P(día húmedo ≥ umbral) empírica con intervalo de Wilson, y
    exceso de la cantidad sobre el umbral en días húmedos ~ Gamma (máxima verosimilitud, localización 0). Cuantiles y excedencias de la mezcla.
Referencias metodológicas estándar: Sen (1968, JASA 63) para la pendiente robusta; Wilks (2011) «Statistical Methods in the
Atmospheric Sciences» para el modelo húmedo/seco-Gamma; WMO-No. 1203 (2017) para el uso de normales y ventanas climáticas.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import stats

NIVELES = (0.05, 0.10, 0.25, 0.50, 0.75, 0.90, 0.95)
CAL = 365
_ACUM = np.concatenate([[0], np.cumsum([31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30])])
UMBRAL_HUMEDO_MM = 1.0
CON_TENDENCIA = {"tmean_c", "tmax_c", "tmin_c"}          # radiación y precipitación: sin corrección de tendencia
MAX_EXTRAPOLACION_ANIOS = 30


# ------------------------------------------------------------------ calendario y matrices
def indice_calendario(fecha) -> int:
    """Índice 0..364 del día en un año no bisiesto (29 feb se trata como 28 feb)."""
    f = pd.Timestamp(fecha)
    d = 28 if (f.month == 2 and f.day == 29) else f.day
    return int(_ACUM[f.month - 1] + d - 1)


def matriz_anual(serie: pd.Series) -> tuple[np.ndarray, np.ndarray]:
    """Serie diaria (índice de fechas) -> (años, M[años, 365]) con NaN donde falta dato. Se omite el 29 feb."""
    s = serie
    idx = pd.DatetimeIndex(s.index)
    ok = ~((idx.month == 2) & (idx.day == 29))
    s, idx = s[ok], idx[ok]
    doy = _ACUM[idx.month - 1] + np.minimum(idx.day, np.where(idx.month == 2, 28, 31)) - 1
    anios = np.unique(idx.year)
    M = np.full((len(anios), CAL), np.nan)
    M[np.searchsorted(anios, idx.year), doy] = s.to_numpy(float)
    return anios, M


def _ventana(M: np.ndarray, c: int, w: int) -> np.ndarray:
    return M[:, (np.arange(c - w, c + w + 1)) % CAL]


# ------------------------------------------------------------------ tendencia
def tendencia(M: np.ndarray, anios: np.ndarray, c: int, w: int = 7, min_anios: int = 15) -> dict | None:
    """Pendiente de Theil–Sen (por año) de las medias anuales de la ventana, con intervalo de confianza al 90 %."""
    ym = np.nanmean(_ventana(M, c, w), axis=1)
    ok = np.isfinite(ym)
    if ok.sum() < min_anios:
        return None
    pend, _, lo, hi = stats.theilslopes(ym[ok], anios[ok], alpha=0.90)
    return {"pendiente_anio": float(pend), "ic90": (float(lo), float(hi)), "n_anios": int(ok.sum())}


# ------------------------------------------------------------------ variables continuas
def expectativa_continua(M, anios, c, anio_obj, w=7, con_tendencia=True, excluir=None, min_anios=15) -> dict:
    """Cuantiles de la distribución esperada del valor diario en torno al día `c` del año `anio_obj`."""
    keep = np.ones(len(anios), bool) if excluir is None else anios != excluir
    A, Mk = anios[keep], M[keep]
    V = _ventana(Mk, c, w)
    if np.isfinite(V).any(axis=1).sum() < min_anios:
        raise ValueError(f"Hay menos de {min_anios} años con datos para esta fecha: no se puede estimar la distribución.")
    tend = tendencia(Mk, A, c, w, min_anios) if con_tendencia else None
    extrap = int(anio_obj - A.max())
    adj = V
    if tend is not None:
        adj = V + tend["pendiente_anio"] * (anio_obj - A[:, None])
    flat = adj[np.isfinite(adj)]
    q = np.quantile(flat, NIVELES)
    return {"n": int(flat.size), "n_anios": int(np.isfinite(V).any(axis=1).sum()), "media": float(flat.mean()),
            "std": float(flat.std(ddof=1)), "cuantiles": {f"p{int(n * 100):02d}": float(v) for n, v in zip(NIVELES, q)},
            "tendencia": tend, "tendencia_aplicada": tend is not None, "anios_extrapolacion": max(extrap, 0),
            "ventana_dias": 2 * w + 1, "valores": flat, "anio_min": int(A.min()), "anio_max": int(A.max())}


# ------------------------------------------------------------------ precipitación
def wilson(k: int, n: int, z: float = 1.645) -> tuple[float, float]:
    """Intervalo de Wilson al 90 % para una proporción."""
    if n == 0:
        return (float("nan"), float("nan"))
    p = k / n
    den = 1 + z * z / n
    centro = (p + z * z / (2 * n)) / den
    mitad = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return float(max(0.0, centro - mitad)), float(min(1.0, centro + mitad))


def expectativa_precip(M, anios, c, w=7, excluir=None, umbral=UMBRAL_HUMEDO_MM, min_anios=15) -> dict:
    """Modelo húmedo/seco + Gamma para la precipitación diaria (mm/día) en torno al día `c`."""
    keep = np.ones(len(anios), bool) if excluir is None else anios != excluir
    V = _ventana(M[keep], c, w)
    if np.isfinite(V).any(axis=1).sum() < min_anios:
        raise ValueError(f"Hay menos de {min_anios} años con datos para esta fecha.")
    flat = V[np.isfinite(V)]
    humedo = flat >= umbral
    n, k = int(flat.size), int(humedo.sum())
    p = k / n
    cant = flat[humedo]
    out = {"n": n, "n_humedos": k, "p_humedo": p, "p_humedo_ic90": wilson(k, n), "umbral_mm": umbral, "ventana_dias": 2 * w + 1}
    exc = cant - umbral                                  # los días húmedos están truncados en `umbral`: se ajusta a los EXCESOS
    if cant.size >= 20 and np.ptp(cant) > 0 and (exc > 0).sum() >= 20:
        a, loc, esc = stats.gamma.fit(exc[exc > 0], floc=0.0)
        dist = stats.gamma(a, loc=0.0, scale=esc)
        out.update(modelo="gamma_sobre_umbral", gamma_forma=float(a), gamma_escala=float(esc), media_humedo=float(umbral + dist.mean()))
        cdf = lambda x: float(dist.cdf(x - umbral))
        inv = lambda u: float(umbral + dist.ppf(u))
    else:                                                # pocas lluvias en la ventana: empírica (se avisa)
        out.update(modelo="empirica", media_humedo=float(cant.mean()) if cant.size else 0.0)
        cs = np.sort(cant)
        cdf = lambda x: float(np.searchsorted(cs, x, side="right") / cs.size) if cs.size else 1.0
        inv = lambda u: float(np.quantile(cs, min(max(u, 0.0), 1.0))) if cs.size else 0.0
    out["esperado_mm"] = float(p * out["media_humedo"])
    cu = {}
    for nivel in NIVELES:                                # cuantiles de la mezcla (1−p de «seco» con valor < umbral ≈ 0)
        cu[f"p{int(nivel * 100):02d}"] = 0.0 if nivel <= (1 - p) else inv((nivel - (1 - p)) / p)
    out["cuantiles"] = cu
    out["prob_excede"] = {f">={x:g} mm": float(p * (1 - cdf(x))) if x >= umbral else float(p) for x in (1, 5, 10, 20, 50)}
    out["valores"] = flat
    return out


# ------------------------------------------------------------------ rango de fechas
def fechas_rango(f0, f1) -> list[pd.Timestamp]:
    return list(pd.date_range(pd.Timestamp(f0), pd.Timestamp(f1), freq="D"))
