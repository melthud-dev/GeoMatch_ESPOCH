import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from ambientia.prediccion import analogos  # noqa: E402


def _serie(pend_t=0.05, anios=range(1991, 2025)):
    idx = pd.date_range(f"{min(anios)}-01-01", f"{max(anios)}-12-31", freq="D")
    t = 12 + pend_t * (idx.year - 2005.5) + 0.3 * np.sin(2 * np.pi * idx.day_of_year / 365)
    p = np.full(len(idx), 3.0)
    return pd.DataFrame({"tmean_c": t, "tmax_c": t + 5, "tmin_c": t - 5, "precip_mm": p}, index=idx)


def test_tendencia_recupera_la_pendiente():
    t = analogos.tendencias(_serie(0.05))
    assert abs(t["tmean_c"]["pendiente_anio"] - 0.05) < 0.005 and t["tmean_c"]["significativa"]
    assert not t["precip_mm"]["significativa"]               # lluvia constante: sin tendencia distinguible


def test_delta_es_cero_en_el_centro_de_las_normales_y_crece_despues():
    t = analogos.tendencias(_serie(0.05))
    assert abs(analogos.deltas(t, 2005)["delta"]["tmean_c"]) < 0.05
    d30 = analogos.deltas(t, 2030)
    assert 1.1 < d30["delta"]["tmean_c"] < 1.4 and d30["delta"]["precip_anual_mm"] == 0.0
    assert d30["anios_extrapolados"] == 6


def test_escenario_suma_calentamiento_y_pet_queda_desconocida():
    t = analogos.tendencias(_serie(0.0))
    d = analogos.deltas(t, 2030, extra_dt=2.0)
    p = analogos.perfil_desplazado({"tmean_c": 12.0, "tmax_c": 17.0, "tmin_c": 7.0, "precip_anual_mm": 900.0, "pet_mm": 1000.0, "elevation_m": 2800.0}, d["delta"])
    assert abs(p["tmean_c"] - 14.0) < 0.05 and p["elevation_m"] == 2800.0 and np.isnan(p["pet_mm"]) and p["precip_anual_mm"] == 900.0


def test_precip_solo_se_aplica_si_es_significativa():
    s = _serie(0.0)
    s["precip_mm"] = 3.0 + 0.002 * (s.index.year - 1991)
    t = analogos.tendencias(s)
    assert t["precip_mm"]["significativa"]
    assert analogos.deltas(t, 2030)["delta"]["precip_anual_mm"] > 0


def test_errores_amables_no_muestran_html_y_conservan_avisos_propios():
    from ambientia import errores
    html = RuntimeError("SoilGrids WCS no respondió para clay: HTTP 200: <HTML><HEAD><TITLE>MapServer Message</TITLE></HEAD> msWCSGetCoverageMetadata20()")
    m = errores.amable(html, "suelo")
    assert "<" not in m and "MapServer" not in m and "servicio" in m.lower()
    assert errores.es_de_conectividad(html)
    aviso = ValueError("Zona demasiado grande para JRC (>80 km de lado); dibuja una más chica.")
    assert errores.amable(aviso) == "Zona demasiado grande para JRC (>80 km de lado); dibuja una más chica." and not errores.es_de_conectividad(aviso)
    assert "certificado" in errores.amable(RuntimeError("SSL: CERTIFICATE_VERIFY_FAILED")).lower()
