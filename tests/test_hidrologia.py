import copy
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from ambientia.config import load_config  # noqa: E402
from ambientia.features import caudal  # noqa: E402
from ambientia.match import escenario as esc  # noqa: E402
from ambientia.match.engine import Motor  # noqa: E402


def test_celda_agrupa_puntos_cercanos():
    assert caudal.celda(-1.671, -78.652) == caudal.celda(-1.66, -78.64) == (-1.65, -78.65)
    assert caudal.celda(-1.671, -78.652) != caudal.celda(-1.80, -78.652)


def test_resumen_ventanas_media_cv_y_desconocido():
    r = caudal.resumen_ventanas([10.0, 20.0, 30.0, 40.0])
    assert r["river_discharge_m3s"] == 25.0 and abs(r["river_discharge_cv"] - np.std([10, 20, 30, 40]) / 25.0) < 1e-12 and r["n_ventanas"] == 4
    ralo = caudal.resumen_ventanas([10.0, np.nan, np.nan, 5.0])
    assert np.isnan(ralo["river_discharge_m3s"]) and ralo["n_ventanas"] == 2          # < 3 ventanas válidas: desconocido, no un número inventado


def test_muestreo_estacional_hace_4_llamadas_de_14_dias(monkeypatch):
    llamadas = []

    def falsa(lat, lon, ini, fin, timeout=60):
        llamadas.append((ini, fin))
        return np.full(14, float(len(llamadas)))

    monkeypatch.setattr(caudal, "ventana", falsa)
    r = caudal.muestreo_estacional(-1.67, -78.65)
    assert len(llamadas) == 4
    assert all((pd.Timestamp(b) - pd.Timestamp(a)).days == 13 for a, b in llamadas)     # 14 días = 1 llamada (límite gratuito de Open-Meteo)
    assert r["ventanas_m3s"] == [1.0, 2.0, 3.0, 4.0] and r["river_discharge_m3s"] == 2.5


def test_regimen_anual_calcula_meses(monkeypatch):
    dias = pd.date_range("2021-01-01", "2021-12-31")
    monkeypatch.setattr(caudal, "ventana", lambda *a, **k: np.array([float(d.month) for d in dias]))
    r = caudal.regimen_anual(0.0, -78.0)
    assert r["mensual_m3s"] == [float(m) for m in range(1, 13)] and r["max_m3s"] == 12.0 and r["min_m3s"] == 1.0 and r["n_dias"] == 365


def _perfiles():
    return pd.DataFrame({"id": ["A", "B", "C"], "nombre": list("ABC"), "iso3": ["ARG", "COL", "ECU"], "lat": [0.0, 1.0, 2.0], "lon": [0.0, 1.0, 2.0],
                         "river_discharge_m3s": [10.0, 20.0, 40.0], "surface_water_pct": [1.0, 2.0, 99.0]})


def test_escenario_hidrologico_modifica_candidatos_no_origen():
    df = esc.aplicar(_perfiles(), dq_pct=50, dagua=5, excluir_ids=["A"])
    assert df.loc[0, "river_discharge_m3s"] == 10.0 and df.loc[1, "river_discharge_m3s"] == 30.0 and df.loc[2, "river_discharge_m3s"] == 60.0
    assert df.loc[0, "surface_water_pct"] == 1.0 and df.loc[1, "surface_water_pct"] == 7.0 and df.loc[2, "surface_water_pct"] == 100.0    # tope 100
    assert esc.hay_escenario(dq_pct=10) and esc.hay_escenario(dagua=1) and not esc.hay_escenario()
    base = _perfiles()
    assert (esc.aplicar(base, dq_pct=-100).river_discharge_m3s >= 0).all()


def test_desactivar_una_variable_la_saca_del_calculo():
    cfg = load_config()
    assert "river_discharge_m3s" in cfg["dimensiones"]["hidrologia"]["columnas"]
    p = _perfiles()
    m = Motor(p, cfg, "gower")
    assert "river_discharge_m3s" in m.cols
    cfg2 = copy.deepcopy(cfg)
    for d in cfg2["dimensiones"].values():
        d["columnas"] = [c for c in d["columnas"] if c != "river_discharge_m3s"]
    m2 = Motor(p, cfg2, "gower")
    assert "river_discharge_m3s" not in m2.cols
    r1, r2 = m.comparar("A", "B"), m2.comparar("A", "B")
    assert "river_discharge_m3s" in set(r1["detalle"]["variable"]) and "river_discharge_m3s" not in set(r2["detalle"]["variable"])
    assert r1["similitud"] != pytest.approx(r2["similitud"])             # el caudal sí influía en el puntaje


def test_consultar_celdas_usa_memoria_y_no_repite(monkeypatch, tmp_path):
    llamadas = []

    def falsa(lat, lon):
        llamadas.append((lat, lon))
        return {"ventanas_m3s": [1.0, 2.0, 3.0, 4.0]}

    monkeypatch.setattr(caudal, "muestreo_estacional", falsa)
    ruta = tmp_path / "mem.csv"
    r1 = caudal.consultar_celdas([(0.0, 0.0), (1.0, 1.0)], ruta=ruta)
    assert r1["nuevas"] == 2 and r1["de_memoria"] == 0 and len(llamadas) == 2
    r2 = caudal.consultar_celdas([(0.0, 0.0), (1.0, 1.0), (2.0, 2.0)], ruta=ruta)
    assert r2["nuevas"] == 1 and r2["de_memoria"] == 2 and len(llamadas) == 3           # solo la celda nueva llama a la API
    assert r2["valores"][(1.0, 1.0)]["river_discharge_m3s"] == 2.5 and r2["error"] is None


def test_consultar_celdas_si_la_api_falla_se_detiene_y_lo_informa(monkeypatch, tmp_path):
    import requests

    def mala(lat, lon):
        raise requests.ConnectionError("sin red")

    monkeypatch.setattr(caudal, "muestreo_estacional", mala)
    r = caudal.consultar_celdas([(float(i), 0.0) for i in range(40)], ruta=tmp_path / "m.csv", workers=2)
    assert r["error"] is not None and r["nuevas"] == 0 and r["valores"] == {}
    assert len(r["fallidas"]) >= 5                                      # no se queda sin avisar; y se detuvo sin intentar las 40 en serio


def test_ranking_puede_limitarse_a_un_conjunto():
    p = _perfiles()
    m = Motor(p, load_config(), "gower")
    todos = set(m.ranking("A", 5, None, otro_pais=False)["id"])
    solo = m.ranking("A", 5, None, otro_pais=False, solo={"B"})
    assert todos == {"B", "C"} and list(solo["id"]) == ["B"]
