import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))
from ambientia.config import load_config  # noqa: E402
from ambientia.match import tarjetas as tj  # noqa: E402
from ambientia.match.engine import Motor  # noqa: E402
from generar_demo import generar  # noqa: E402


@pytest.fixture(scope="module")
def motor():
    return Motor(generar(), load_config(), "gauss")


def test_semaforo_sigue_el_criterio_del_equipo():
    assert tj.semaforo(85, 10, 12)["color"] == "verde"              # ≥70 % y ≥60 % de variables en 1σ
    assert tj.semaforo(85, 4, 12)["color"] == "amarillo"            # buen puntaje pero pocas variables en banda: no es verde
    assert tj.semaforo(55, 12, 12)["color"] == "amarillo"
    assert tj.semaforo(49.9, 12, 12)["color"] == "rojo"
    assert tj.semaforo(90, 3, 4)["color"] == "verde"                # el mínimo absoluto es 3 variables


def test_las_tarjetas_son_serializables_ordenadas_y_cumplen_el_alcance(motor):
    t = tj.construir(motor, "ARG-001", k=8, alcance="INTL")
    json.dumps(t)                                                    # debe poder enviarse a la interfaz
    assert len(t) == 8 and all(x["internacional"] and x["iso"] != "ARG" for x in t)
    assert [x["score"] for x in t] == sorted([x["score"] for x in t], reverse=True)
    loc = tj.construir(motor, "ARG-001", k=5, alcance="LOCAL")
    assert loc and all(x["iso"] == "ARG" and not x["internacional"] for x in loc)
    d = tj.construir(motor, "ARG-001", k=8, alcance="ALL", orden="DIST")
    assert [x["distKm"] for x in d] == sorted(x["distKm"] for x in d)


def test_orden_aleatorio_es_reproducible_con_semilla(motor):
    a = [x["id"] for x in tj.construir(motor, "COL-001", k=8, orden="SHUFFLE", semilla=3)]
    b = [x["id"] for x in tj.construir(motor, "COL-001", k=8, orden="SHUFFLE", semilla=3)]
    assert a == b and a != [x["id"] for x in tj.construir(motor, "COL-001", k=8, orden="SCORE")]


def test_los_campos_de_la_tarjeta_son_coherentes(motor):
    x = tj.construir(motor, "ECU-001", k=3)[0]
    assert 10 <= x["score"] <= 99 and 0 <= x["cobertura"] <= 100 and x["enBanda"] <= x["nVars"]
    assert len(x["vars"]) == 5 and x["triage"]["hex"].startswith("#")
    assert "espejo de transformación" in x["espejo"] or "no hay espejo" in x["espejo"]
    assert x["limites"].endswith(".") and set(x["paisaje"]) >= {"temp", "precip", "elev", "veg", "agro", "urb", "lat", "lon"}


def test_rasgos_comunes_aparecen_solo_si_las_variables_coinciden():
    det = pd.DataFrame([
        {"variable": "tmean_c", "origen": 15.0, "candidato": 15.4, "z": 0.1, "estado": "coincide", "dimension": "clima"},
        {"variable": "precip_anual_mm", "origen": 800.0, "candidato": 3000.0, "z": 3.0, "estado": "difiere", "dimension": "clima"},
        {"variable": "elevation_m", "origen": 2800.0, "candidato": 2600.0, "z": 0.2, "estado": "coincide", "dimension": "relieve"},
        {"variable": "urban_pct", "origen": 30.0, "candidato": 12.0, "z": 1.5, "estado": "difiere", "dimension": "cobertura"},
        {"variable": "soil_soc_gkg", "origen": np.nan, "candidato": np.nan, "z": np.nan, "estado": "desconocido", "dimension": "suelos"},
    ])
    tags = " | ".join(r["tag"] for r in tj.rasgos_comunes(det, -0.2, -3.0))
    assert "piso térmico" in tags and "alta montaña" in tags and "Hemisferio Sur" in tags
    assert "Lluvia hermana" not in tags and "Huella urbana" not in tags and "Carbono" not in tags   # lo que difiere o es desconocido no se afirma


def test_los_vecinos_del_propio_origen_no_son_matches(motor):
    o = motor.perfiles.set_index("id").loc["ARG-001"]
    cerca = tj.construir(motor, "ARG-001", k=25, alcance="ALL", separacion_km=3000.0)       # radio enorme: nadie del mismo entorno
    assert all(tj._dist_km(o["lat"], o["lon"], c["lat"], c["lon"]) >= 3000 for c in cerca)
    sin = tj.construir(motor, "ARG-001", k=25, alcance="ALL", separacion_km=0.0)
    assert len(sin) >= len(cerca)
