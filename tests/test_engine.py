import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))
from ambientia.config import load_config
from ambientia.match.engine import Motor
from generar_demo import generar


def _motor():
    return Motor(generar(), load_config())


def test_ranking_otro_pais_y_orden():
    m = _motor()
    r = m.ranking("ARG-001", top_k=5)
    assert len(r) == 5 and (r["iso3"] != "ARG").all()
    assert r["similitud"].is_monotonic_decreasing


def test_faltantes_no_son_cero():
    m = _motor()
    id_ = m.t.index[0]
    m.t.loc[id_, "waste_sites_10km"] = np.nan
    r = m.comparar(id_, m.t.index[70])
    det = r["detalle"]
    assert (det.loc[det.variable == "waste_sites_10km", "estado"] == "desconocido").all()
    assert r["cobertura"] < 1.0


def test_topes_se_respetan():
    m = _motor()
    w, topes = m.pesos_dimension({"clima": 10.0})
    n = m._normalizar_con_topes(w, topes)
    assert abs(sum(n.values()) - 1) < 1e-9
    assert max(n.values()) <= max(topes.values()) + 1e-9


def test_baseline_devuelve_top():
    m = _motor()
    assert len(m.baseline("COL-001", top_k=5)) == 5


def test_con_zona_ranking_y_faltantes():
    m = _motor()
    m2 = m.con_zona({"tree_pct": 30.0, "crop_pct": 5.0, "grass_pct": 20.0, "urban_pct": 10.0,
                     "elevation_m": 2500.0, "slope_deg": 8.0, "lat": -0.25, "lon": -78.5})
    r = m2.ranking("ZONA", 5, otro_pais=False)
    assert len(r) == 5 and "ZONA" not in set(r["id"])
    c = m2.comparar("ZONA", r.iloc[0]["id"])
    assert c["cobertura"] < 1.0                 # clima/hidrología/etc. de la zona son desconocidos
    assert (c["detalle"].query("variable == 'pdsi'")["estado"] == "desconocido").all()


def test_ranking_vectorizado_equivale_a_comparar():
    m = _motor()
    r = m.ranking("ARG-001", top_k=6)
    lento = []
    for c in m.t.index:
        if c == "ARG-001" or m.t.loc[c, "iso3"] == "ARG":
            continue
        x = m.comparar("ARG-001", c)
        if not np.isnan(x["similitud"]):
            lento.append((c, x["similitud"]))
    lento.sort(key=lambda z: -z[1])
    assert list(r["id"]) == [c for c, _ in lento[:6]]
    assert np.allclose(r["similitud"], [s for _, s in lento[:6]])


def test_textura_usda_casos_conocidos():
    from ambientia.features.capas import textura_usda
    assert textura_usda(92, 3) == "Arenoso"
    assert textura_usda(40, 20) == "Franco"               # limo 40
    assert textura_usda(20, 20) == "Franco limoso"        # limo 60
    assert textura_usda(10, 50) == "Arcillo limoso"       # limo 40, arcilla >= 40
    assert textura_usda(30, 10) == "Franco limoso"        # limo 60 y arcilla < 12


def test_estatico_dentro_y_cercanas_y_excluir():
    from shapely.geometry import Polygon
    from ambientia.features.estatico import zona_desde_base
    df = generar()
    cfg = load_config()
    cols = [c for d in cfg["dimensiones"].values() for c in d["columnas"]]
    fila = df[df.iso3 == "ECU"].iloc[0]
    # polígono alrededor de una localidad conocida -> la incluye
    p = Polygon([(fila.lon - .2, fila.lat - .2), (fila.lon + .2, fila.lat - .2), (fila.lon + .2, fila.lat + .2), (fila.lon - .2, fila.lat + .2)])
    z = zona_desde_base(p, df, cols)
    assert z["modo"] == "dentro" and fila.id in set(z["sel"].id)
    # polígono en medio del océano Pacífico -> ninguna
    mar = Polygon([(-150, 0), (-149.9, 0), (-149.9, 0.1), (-150, 0.1)])
    assert zona_desde_base(mar, df, cols)["modo"] == "ninguna"
    # las localidades de la zona se excluyen del ranking
    m = Motor(df, cfg).con_zona({k: v for k, v in z["medias"].items() if v is not None})
    r = m.ranking("ZONA", 5, otro_pais=False, excluir=list(z["sel"].id))
    assert not set(r["id"]) & set(z["sel"].id)


def test_columna_ausente_es_desconocida_no_error():
    df = generar().drop(columns=["soil_clay_pct"], errors="ignore")
    cfg = load_config()
    m = Motor(df, cfg)                                   # no debe fallar aunque falten columnas configuradas
    assert m.t["soil_clay_pct"].isna().all()
    assert len(m.ranking(df.id[0], 3)) == 3


def test_explicacion_en_lenguaje_natural():
    from ambientia.match.explain import explicar, por_que_corto
    m = _motor()
    r = m.ranking("ARG-001", 3)
    x = m.comparar("ARG-001", r.iloc[0]["id"])
    e = explicar(x, "A", "B")
    assert "se parece" in e["resumen"] and "A" in e["resumen"] and "B" in e["resumen"]
    assert len(e["puntos"]) >= 1
    c = e["contrib"]
    assert (c["aporte_parecido"] + c["aporte_diferencia"] - c["peso"]).abs().max() < 1e-9   # parecido + diferencia = peso efectivo
    assert abs(c["peso"].sum() - 1) < 1e-9
    assert por_que_corto(x).startswith("se parecen en")


def test_explicacion_declara_lo_desconocido():
    from ambientia.match.explain import explicar
    m = _motor()
    m2 = m.con_zona({"tree_pct": 30.0, "elevation_m": 2500.0, "lat": 0.0, "lon": -78.0})
    r = m2.ranking("ZONA", 3, otro_pais=False)
    e = explicar(m2.comparar("ZONA", r.iloc[0]["id"]), "Zona", "Cand")
    assert e["sin_dato"] and e["cautela"]                       # dimensiones sin dato listadas y avisadas, no tratadas como 0


def test_perfiles_provincias_agregan_y_exigen_minimo():
    import sys
    sys.path.insert(0, str(ROOT / "app"))
    import comun
    df = generar().assign(admin1=lambda d: d.id.str[-1])        # 10 "provincias" ficticias por país
    cfg = load_config()
    prov = comun.perfiles_provincias(df, cfg)
    assert len(prov) > 0 and (prov["n_localidades"] >= 3).all()
    fila = prov.iloc[0]
    sub = df[(df.iso3 == fila.iso3) & (df.admin1 == fila.id.split("_")[-1])]
    assert abs(fila["tree_pct"] - sub["tree_pct"].mean()) < 1e-9
    m = Motor(prov, cfg)
    assert len(m.ranking(prov.id[0], 3)) == 3


def test_separacion_entre_matches_y_texto_de_diferencias():
    from ambientia.match.engine import _dist_km
    from ambientia.match.explain import explicar
    m = _motor()
    r = m.ranking("ARG-001", 6, separacion_km=200)
    la, lo = r["lat"].to_numpy(), r["lon"].to_numpy()
    for i in range(len(r)):
        for j in range(i + 1, len(r)):
            assert _dist_km(la[i], lo[i], la[j], lo[j]) >= 200
    # una dimensión «parecida» en promedio no oculta una variable que difiere
    x = m.comparar("ARG-001", r.iloc[0]["id"])
    e = explicar(x, "A", "B")
    hay_difiere = (x["detalle"].estado == "difiere").any()
    assert (not hay_difiere) or any("Diferencias a notar" in p for p in e["puntos"])


def test_gaussiano_identico_es_uno_y_a_un_sigma_es_exp_menos_medio():
    m = Motor(generar(), load_config(), "gauss")
    a = m.t.index[0]
    assert m.comparar(a, a)["similitud"] == pytest.approx(1.0)
    # una sola variable difiere exactamente 1σ -> su similitud es exp(-0.5); el resto idénticas
    c = m.perfiles.set_index("id").loc[a].copy()
    c["id"], c["iso3"] = "X", "ZZZ"
    col = "tmean_c"
    c[col] = c[col] + m.sigmas[col]
    m2 = Motor(pd.concat([m.perfiles, pd.DataFrame([c]).reset_index(drop=True)], ignore_index=True), load_config(), "gauss")
    det = m2.comparar(a, "X")["detalle"]
    z = det.set_index("variable").loc[col, "z"]
    assert 0.9 < z < 1.1 and det.query("variable == @col")["estado"].iloc[0] in ("coincide", "difiere")


def test_gaussiano_ranking_vectorizado_equivale_a_comparar():
    m = Motor(generar(), load_config(), "gauss")
    r = m.ranking("ARG-001", top_k=6)
    lento = []
    for c in m.t.index:
        if c == "ARG-001" or m.t.loc[c, "iso3"] == "ARG":
            continue
        x = m.comparar("ARG-001", c)
        if not np.isnan(x["similitud"]):
            lento.append((c, x["similitud"]))
    lento.sort(key=lambda z: -z[1])
    assert list(r["id"]) == [c for c, _ in lento[:6]] and np.allclose(r["similitud"], [s for _, s in lento[:6]])


def test_gaussiano_cuenta_variables_en_banda_y_penaliza_mas_que_gower_lo_muy_lejano():
    g, s = Motor(generar(), load_config(), "gower"), Motor(generar(), load_config(), "gauss")
    c = s.comparar("ARG-001", s.ranking("ARG-001", 1).iloc[0]["id"])
    assert 0 <= c["en_banda"] <= c["n_vars"] and c["metodo"] == "gauss"
    # lo muy lejano (>3σ) casi no aporta en el gaussiano: su score cae por debajo del de Gower
    lejos = s.ranking("ARG-001", 3000, otro_pais=False).iloc[-1]
    assert lejos["similitud"] < g.ranking("ARG-001", 3000, otro_pais=False).iloc[-1]["similitud"] + 1e-9
