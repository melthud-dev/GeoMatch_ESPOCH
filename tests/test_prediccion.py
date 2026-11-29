import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from ambientia.prediccion import estadistica as est  # noqa: E402
from ambientia.prediccion import validacion as val  # noqa: E402


def serie_temp(anios=34, tend=0.03, ruido=1.5, seed=3):
    """T(d) = 18 + 3·sin(2π d/365) + tend·(año−1991) + ruido gaussiano: propiedades conocidas."""
    f = pd.date_range("1991-01-01", periods=anios * 366, freq="D")
    f = f[f.year < 1991 + anios]
    rng = np.random.default_rng(seed)
    d = np.array([est.indice_calendario(x) for x in f])
    v = 18 + 3 * np.sin(2 * np.pi * d / 365) + tend * (f.year - 1991) + rng.normal(0, ruido, len(f))
    return pd.Series(v, index=f)


def serie_lluvia(anios=34, seed=5):
    """Día húmedo con p(d)=0.35+0.25·sin(2πd/365); cantidades ~ Gamma(forma 0.8, escala 8 mm)."""
    f = pd.date_range("1991-01-01", periods=anios * 366, freq="D")
    f = f[f.year < 1991 + anios]
    rng = np.random.default_rng(seed)
    d = np.array([est.indice_calendario(x) for x in f])
    p = 0.35 + 0.25 * np.sin(2 * np.pi * d / 365)
    mm = np.where(rng.random(len(f)) < p, rng.gamma(0.8, 8.0, len(f)) + 1.0, rng.uniform(0, 0.8, len(f)))
    return pd.Series(mm, index=f)


def test_matriz_anual_omite_29_de_febrero_y_ubica_los_dias():
    s = pd.Series(np.arange(731, dtype=float), index=pd.date_range("2000-01-01", periods=731, freq="D"))   # 2000 es bisiesto
    anios, M = est.matriz_anual(s)
    assert list(anios) == [2000, 2001] and M.shape == (2, 365)
    assert M[0, est.indice_calendario("2000-03-01")] == s["2000-03-01"]          # 29 feb no desplaza marzo
    assert est.indice_calendario("2000-02-29") == est.indice_calendario("2001-02-28")
    assert not np.isnan(M).any()


def test_tendencia_de_theil_sen_recupera_la_pendiente_real():
    anios, M = est.matriz_anual(serie_temp(tend=0.03))
    t = est.tendencia(M, anios, est.indice_calendario("2000-07-15"))
    lo, hi = t["ic90"]
    assert abs(t["pendiente_anio"] - 0.03) < 0.01 and lo < 0.03 < hi


def test_expectativa_continua_cuantiles_ordenados_y_cerca_de_lo_verdadero():
    anios, M = est.matriz_anual(serie_temp(tend=0.0))
    c = est.indice_calendario("2000-04-01")
    verdad = 18 + 3 * np.sin(2 * np.pi * c / 365)
    r = est.expectativa_continua(M, anios, c, 2025, con_tendencia=False)
    q = list(r["cuantiles"].values())
    assert q == sorted(q) and abs(r["cuantiles"]["p50"] - verdad) < 0.5
    assert 2 * 1.645 * 1.5 * 0.8 < r["cuantiles"]["p95"] - r["cuantiles"]["p05"] < 2 * 1.645 * 1.5 * 1.3   # ≈ ancho de ±1.645σ


def test_la_tendencia_corrige_hacia_el_anio_objetivo():
    anios, M = est.matriz_anual(serie_temp(tend=0.05))
    c = est.indice_calendario("2000-10-01")
    a = est.expectativa_continua(M, anios, c, 2024, con_tendencia=True)["cuantiles"]["p50"]
    b = est.expectativa_continua(M, anios, c, 2024, con_tendencia=False)["cuantiles"]["p50"]
    assert a - b > 0.5                                        # sin la corrección se subestima el calentamiento


def test_extrapolacion_lejana_se_declara():
    anios, M = est.matriz_anual(serie_temp())
    r = est.expectativa_continua(M, anios, 100, 2024 + 40)
    assert r["anios_extrapolacion"] == 40 and r["anios_extrapolacion"] > est.MAX_EXTRAPOLACION_ANIOS


def test_pocos_anios_no_inventan_resultados():
    anios, M = est.matriz_anual(serie_temp(anios=6))
    with pytest.raises(ValueError):
        est.expectativa_continua(M, anios, 100, 2030)


def test_precipitacion_recupera_probabilidad_humeda_y_ajusta_gamma():
    anios, M = est.matriz_anual(serie_lluvia())
    c = est.indice_calendario("2000-04-01")                    # p verdadera ≈ 0.35 + 0.25·sin(...)
    p_true = 0.35 + 0.25 * np.sin(2 * np.pi * c / 365)
    r = est.expectativa_precip(M, anios, c)
    lo, hi = r["p_humedo_ic90"]
    assert abs(r["p_humedo"] - p_true) < 0.08 and lo <= r["p_humedo"] <= hi
    assert r["modelo"] == "gamma_sobre_umbral" and 0.6 < r["gamma_forma"] < 1.0
    ex = list(r["prob_excede"].values())
    assert ex == sorted(ex, reverse=True) and ex[0] <= r["p_humedo"] + 1e-9        # P(>x) decrece con x
    assert r["esperado_mm"] == pytest.approx(r["p_humedo"] * r["media_humedo"])


def test_hindcast_continuo_calibra_y_supera_la_base_constante():
    anios, M = est.matriz_anual(serie_temp(tend=0.03))
    v = val.hindcast_continua(M, anios, "tmean_c", n_anios_val=10, paso=11)
    assert v["n"] > 200 and "leave-one-year-out" in v["esquema"]
    assert abs(v["metodo"]["cobertura_p10_p90"] - 0.80) < 0.07          # el intervalo 80 % cubre ~80 % de lo observado
    assert v["habilidad_mae_vs_constante"] > 0.3                         # la estacionalidad aporta habilidad real
    assert v["metodo"]["pinball_medio"] < v["base_constante"]["pinball_medio"]


def test_hindcast_sin_tendencia_real_no_gana_a_la_base_estacional():
    anios, M = est.matriz_anual(serie_temp(tend=0.0))
    v = val.hindcast_continua(M, anios, "tmean_c", n_anios_val=10, paso=11)
    assert abs(v["habilidad_mae_vs_estacional"]) < 0.05                  # sin tendencia, corregir no mejora (ni empeora) mucho


def test_hindcast_precip_brier_supera_la_frecuencia_constante():
    anios, M = est.matriz_anual(serie_lluvia())
    v = val.hindcast_precip(M, anios, n_anios_val=10, paso=11)
    assert v["habilidad_brier_vs_constante"] > 0.0 and abs(v["frecuencia_observada"] - v["p_predicha_media"]) < 0.05
    assert all(abs(b["p_predicha_media"] - b["frecuencia_observada"]) < 0.2 for b in v["fiabilidad"])


def test_el_anio_evaluado_no_participa_en_su_estimacion():
    anios, M = est.matriz_anual(serie_temp(tend=0.0))
    M2 = M.copy()
    M2[-1] += 100.0                                                       # un año absurdo
    a = est.expectativa_continua(M, anios, 50, int(anios[-1]), con_tendencia=False, excluir=int(anios[-1]))["cuantiles"]
    b = est.expectativa_continua(M2, anios, 50, int(anios[-1]), con_tendencia=False, excluir=int(anios[-1]))["cuantiles"]
    assert a == b                                                         # excluir el año lo vuelve irrelevante: sin fuga temporal


# ---------------------------------------------------------------- servicio (orquestación)
from ambientia.prediccion import fuentes, salida, servicio  # noqa: E402


@pytest.fixture
def serie_sintetica(monkeypatch):
    t = serie_temp(tend=0.03)
    r = serie_lluvia()
    df = pd.DataFrame({"tmean_c": t, "tmax_c": t + 5, "tmin_c": t - 5, "precip_mm": r, "rad_mj": 15 + 0 * t})
    df = df[df.index.year <= 2024]
    llamadas = []

    def falsa(celdas, modo, on_progreso=None):
        llamadas.append(modo)
        if on_progreso:
            on_progreso(1.0, "ok")
        return df, {"celdas": [list(c) for c in celdas], "origenes": ["almacén local"], "periodo": "1991-01-01 a 2024-12-31",
                    "n_dias": len(df), "faltantes": {c: 0.0 for c in df.columns}}
    monkeypatch.setattr(fuentes, "serie_lugar", falsa)
    return df, llamadas


LUGAR = {"tipo": "locality", "nombre": "Ciudad de prueba", "lat": 0.0, "lon": -78.75, "celdas": [(0.0, -78.75)]}


def test_servicio_fecha_futura_devuelve_expectativa_y_validacion(serie_sintetica, tmp_path):
    r = servicio.calcular(LUGAR, ["2030-03-15"], ["tmean_c", "precip_mm"], "estatico", hoy="2026-11-28", cache_dir=tmp_path,
                          n_val=6, paso=20, nwp=False)
    f = pd.Timestamp("2030-03-15")
    t = r["variables"]["tmean_c"]["por_fecha"][f]
    assert t["observado"] is None and t["anio_excluido"] is None and t["lead_dias"] == (f - pd.Timestamp("2026-11-28")).days
    assert t["res"]["tendencia_aplicada"] and r["variables"]["tmean_c"]["validacion"]["n"] > 30
    assert 0 <= r["variables"]["precip_mm"]["por_fecha"][f]["res"]["p_humedo"] <= 1


def test_servicio_fecha_pasada_excluye_el_anio_y_compara_con_lo_observado(serie_sintetica, tmp_path):
    df, _ = serie_sintetica
    r = servicio.calcular(LUGAR, ["2019-04-03"], ["tmean_c"], "estatico", hoy="2026-11-28", validar=False, nwp=False)
    e = r["variables"]["tmean_c"]["por_fecha"][pd.Timestamp("2019-04-03")]
    assert e["anio_excluido"] == 2019 and e["observado"] == pytest.approx(df.at[pd.Timestamp("2019-04-03"), "tmean_c"])
    assert 2019 not in range(e["res"]["anio_min"], e["res"]["anio_min"]) and e["res"]["n_anios"] == 33   # 34 años - el excluido


def test_servicio_con_power_caido_usa_el_almacen_y_lo_avisa(serie_sintetica, tmp_path):
    _, llamadas = serie_sintetica
    r = servicio.calcular(LUGAR, ["2030-03-15"], ["tmean_c"], "dinamico", validar=False, nwp=False, caidos={"power"})
    assert llamadas == ["estatico"] and any("NASA POWER no responde" in a for a in r["avisos"])


def test_servicio_nwp_solo_dentro_de_16_dias_y_con_conexion(serie_sintetica, monkeypatch):
    pedido = {}
    monkeypatch.setattr(fuentes, "pronostico_nwp", lambda lat, lon, f0, f1: pedido.update(f0=f0, f1=f1) or pd.DataFrame(
        {"tmean_c": [18.0]}, index=[pd.Timestamp(f0)]))
    r = servicio.calcular(LUGAR, ["2026-12-03"], ["tmean_c"], "dinamico", hoy="2026-11-28", validar=False)
    assert r["nwp"] is not None and pedido["f0"] == pd.Timestamp("2026-12-03")
    lejos = servicio.calcular(LUGAR, ["2027-02-01"], ["tmean_c"], "dinamico", hoy="2026-11-28", validar=False)
    assert lejos["nwp"] is None and lejos["nwp_error"] is None               # fuera del horizonte: ni se intenta
    sin = servicio.calcular(LUGAR, ["2026-12-03"], ["tmean_c"], "estatico", hoy="2026-11-28", validar=False)
    assert sin["nwp"] is None and "Sin conexión" in sin["nwp_error"]         # estático: no hay pronóstico físico, y se dice


def test_la_validacion_se_cachea_en_disco(serie_sintetica, tmp_path):
    celdas = LUGAR["celdas"]
    t = serie_temp()
    anios, M = est.matriz_anual(t)
    a = servicio.validar_variable(celdas, "tmean_c", M, anios, n_val=5, paso=30, cache_dir=tmp_path)
    assert len(list(tmp_path.glob("*.json"))) == 1
    b = servicio.validar_variable(celdas, "tmean_c", M * 0 + 1, anios, n_val=5, paso=30, cache_dir=tmp_path)   # si no leyera caché fallaría/cambiaría
    assert a == b


def test_salida_cumple_el_esquema_y_no_promete_certeza(serie_sintetica, tmp_path):
    r = servicio.calcular(LUGAR, ["2030-03-15"], ["tmean_c", "precip_mm"], "estatico", hoy="2026-11-28", cache_dir=tmp_path,
                          n_val=6, paso=20, nwp=False)
    f = pd.Timestamp("2030-03-15")
    for var, es_p in (("tmean_c", False), ("precip_mm", True)):
        d = r["variables"][var]
        s = salida.salida_expectativa(LUGAR | {"tipo": "locality"}, f, fuentes.VARIABLES[var][1], fuentes.VARIABLES[var][2],
                                      d["por_fecha"][f]["lead_dias"], d["por_fecha"][f]["res"], d["validacion"], r["fuente"], "estatico", es_p)
        salida.validar(s)                                                        # lanza si no cumple el esquema
        txt = salida.a_json(s).lower()
        assert "climatological_expectation" in txt and "no es un pronóstico" in txt and "certeza" not in txt
    n = salida.salida_nwp(LUGAR, f, "Temperatura media", "°C", 5, 18.2, "dinamico")
    salida.validar(n)
    assert n["result_type"] == "forecast" and n["method"]["family"] == "physical"


def test_almacen_local_ida_y_vuelta(tmp_path, monkeypatch):
    monkeypatch.setattr(fuentes, "SERIES_DIR", tmp_path)
    df = pd.DataFrame({c: np.arange(5, dtype=float) for c in fuentes.VARIABLES}, index=pd.date_range("1991-01-01", periods=5))
    fuentes.guardar_local((0.0, -78.75), df)
    assert fuentes.celdas_almacenadas() == {(0.0, -78.75)}
    leido = fuentes.leer_local((0.0, -78.75))
    assert (leido.values == df.values).all() and leido.attrs["meta"]["fuente"].startswith("NASA POWER")
    with pytest.raises(fuentes.SinDatos):
        fuentes.serie_celda((9.0, 9.0), "estatico")                                # estático sin celda: lo dice, no inventa
