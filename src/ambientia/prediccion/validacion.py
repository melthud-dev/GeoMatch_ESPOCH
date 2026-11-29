"""Validación fuera de muestra (leave-one-year-out) de la expectativa climática. Funciones PURAS.

Esquema: para cada año de validación se reestima la distribución SIN ese año y se compara con lo realmente observado en
fechas de ese año (cada `paso` días). Así no hay fuga temporal: el año evaluado nunca participa en su propia estimación.

Métricas (convenciones de verificación probabilística; Gneiting & Raftery, 2007, JASA 102):
  - MAE de la mediana; cobertura empírica del intervalo p10–p90 (nominal 80 %) y p25–p75 (nominal 50 %);
  - pérdida pinball media sobre los cuantiles evaluados (menor es mejor);
  - precipitación: puntaje de Brier de P(día húmedo) y su habilidad (BSS) frente a la frecuencia constante.
Líneas base: (1) climatología estacional SIN tendencia; (2) media/distribución anual constante (sin estacionalidad).
"""
from __future__ import annotations

import numpy as np

from . import estadistica as est

NIV_EVAL = (0.10, 0.25, 0.50, 0.75, 0.90)


def _pinball(obs: float, qs: dict, niveles=NIV_EVAL) -> float:
    tot = 0.0
    for n in niveles:
        qh = qs[f"p{int(n * 100):02d}"]
        tot += (obs - qh) * (n - (1.0 if obs < qh else 0.0))
    return tot / len(niveles)


def _cuantiles_globales(M, anios, excluir):
    v = M[anios != excluir]
    v = v[np.isfinite(v)]
    q = np.quantile(v, est.NIVELES)
    return {f"p{int(n * 100):02d}": float(x) for n, x in zip(est.NIVELES, q)}


def hindcast_continua(M, anios, variable: str, w: int = 7, n_anios_val: int = 15, paso: int = 7) -> dict:
    """Evalúa método (con tendencia si aplica), base estacional y base constante, leave-one-year-out."""
    anios_val = [a for a in anios[-n_anios_val:]]
    usar_t = variable in est.CON_TENDENCIA
    reg = {"metodo": [], "estacional": [], "constante": []}
    obs_l = []
    for y in anios_val:
        iy = int(np.where(anios == y)[0][0])
        cte = _cuantiles_globales(M, anios, y)
        for c in range(3, est.CAL, paso):
            obs = M[iy, c]
            if not np.isfinite(obs):
                continue
            try:
                pm = est.expectativa_continua(M, anios, c, int(y), w, con_tendencia=usar_t, excluir=int(y))["cuantiles"]
                pe = est.expectativa_continua(M, anios, c, int(y), w, con_tendencia=False, excluir=int(y))["cuantiles"]
            except ValueError:
                continue
            reg["metodo"].append(pm)
            reg["estacional"].append(pe)
            reg["constante"].append(cte)
            obs_l.append(obs)
    obs = np.array(obs_l)
    if obs.size < 30:
        raise ValueError("Muestra de validación insuficiente.")

    def metricas(qs):
        med = np.array([q["p50"] for q in qs])
        lo, hi = np.array([q["p10"] for q in qs]), np.array([q["p90"] for q in qs])
        l2, h2 = np.array([q["p25"] for q in qs]), np.array([q["p75"] for q in qs])
        return {"mae_mediana": float(np.mean(np.abs(obs - med))), "rmse_mediana": float(np.sqrt(np.mean((obs - med) ** 2))),
                "cobertura_p10_p90": float(np.mean((obs >= lo) & (obs <= hi))),
                "cobertura_p25_p75": float(np.mean((obs >= l2) & (obs <= h2))),
                "pinball_medio": float(np.mean([_pinball(o, q) for o, q in zip(obs, qs)]))}

    m, e, k = (metricas(reg[x]) for x in ("metodo", "estacional", "constante"))
    return {"n": int(obs.size), "anios_validados": [int(a) for a in anios_val], "paso_dias": paso, "ventana_dias": 2 * w + 1,
            "esquema": "leave-one-year-out (el año evaluado se excluye de la estimación)", "tendencia_aplicada": usar_t,
            "metodo": m, "base_estacional_sin_tendencia": e, "base_constante": k,
            "habilidad_mae_vs_estacional": float(1 - m["mae_mediana"] / e["mae_mediana"]) if e["mae_mediana"] > 0 else float("nan"),
            "habilidad_mae_vs_constante": float(1 - m["mae_mediana"] / k["mae_mediana"]) if k["mae_mediana"] > 0 else float("nan"),
            "habilidad_pinball_vs_constante": float(1 - m["pinball_medio"] / k["pinball_medio"]) if k["pinball_medio"] > 0 else float("nan")}


def hindcast_precip(M, anios, w: int = 7, n_anios_val: int = 15, paso: int = 7, umbral=est.UMBRAL_HUMEDO_MM) -> dict:
    """Brier de P(día húmedo) leave-one-year-out frente a la frecuencia húmeda constante; tabla de fiabilidad."""
    anios_val = [a for a in anios[-n_anios_val:]]
    pred, obs, base = [], [], []
    for y in anios_val:
        iy = int(np.where(anios == y)[0][0])
        otros = M[anios != y]
        pc = float(np.mean(otros[np.isfinite(otros)] >= umbral))
        for c in range(3, est.CAL, paso):
            o = M[iy, c]
            if not np.isfinite(o):
                continue
            try:
                p = est.expectativa_precip(M, anios, c, w, excluir=int(y), umbral=umbral)["p_humedo"]
            except ValueError:
                continue
            pred.append(p)
            obs.append(1.0 if o >= umbral else 0.0)
            base.append(pc)
    pred, obs, base = np.array(pred), np.array(obs), np.array(base)
    if obs.size < 30:
        raise ValueError("Muestra de validación insuficiente.")
    bs, bb = float(np.mean((pred - obs) ** 2)), float(np.mean((base - obs) ** 2))
    bins = np.linspace(0, 1, 6)
    fiab = []
    for i in range(5):
        m = (pred >= bins[i]) & (pred < bins[i + 1] + (1e-9 if i == 4 else 0))
        if m.sum() >= 10:
            fiab.append({"p_predicha_media": float(pred[m].mean()), "frecuencia_observada": float(obs[m].mean()), "n": int(m.sum())})
    return {"n": int(obs.size), "anios_validados": [int(a) for a in anios_val], "paso_dias": paso, "ventana_dias": 2 * w + 1,
            "esquema": "leave-one-year-out (el año evaluado se excluye de la estimación)", "umbral_mm": umbral,
            "brier_metodo": bs, "brier_base_constante": bb, "habilidad_brier_vs_constante": float(1 - bs / bb) if bb > 0 else float("nan"),
            "frecuencia_observada": float(obs.mean()), "p_predicha_media": float(pred.mean()), "fiabilidad": fiab}
