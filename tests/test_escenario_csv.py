import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))
from ambientia.config import load_config  # noqa: E402
from ambientia.match import csv_localidades as csvl  # noqa: E402
from ambientia.match import escenario as esc  # noqa: E402
from ambientia.match import tarjetas as tj  # noqa: E402
from ambientia.match.engine import Motor  # noqa: E402
from generar_demo import generar  # noqa: E402


def test_escenario_aplica_las_reglas_del_equipo_y_no_toca_el_origen():
    df = generar()
    o = "ARG-001"
    e = esc.aplicar(df, dp_pct=-20, dt=2.0, durb=10, excluir_ids=[o])
    a, b = df.set_index("id"), e.set_index("id")
    assert b.loc[o].equals(a.loc[o]) or np.allclose(b.loc[o, "tmean_c"], a.loc[o, "tmean_c"])          # el origen no cambia
    c = "COL-001"
    ap = lambda x: pytest.approx(x, nan_ok=True)                  # un faltante sigue faltante (nunca se vuelve 0)
    assert b.at[c, "precip_anual_mm"] == ap(max(80, a.at[c, "precip_anual_mm"] * 0.8))
    assert b.at[c, "tmean_c"] == ap(a.at[c, "tmean_c"] + 2.0) and b.at[c, "tmax_c"] == ap(a.at[c, "tmax_c"] + 2.0)
    assert b.at[c, "urban_pct"] == ap(min(100, a.at[c, "urban_pct"] + 10))
    assert b.at[c, "tree_pct"] == ap(max(0, a.at[c, "tree_pct"] - 10))
    assert (b.loc[df.id[:5], "iso3"] == a.loc[df.id[:5], "iso3"]).all()


def test_sin_escenario_devuelve_copia_identica():
    df = generar()
    e = esc.aplicar(df)
    assert e.equals(df) and e is not df and not esc.hay_escenario(0, 0, 0) and esc.hay_escenario(0, 0.5, 0)


def test_un_calentamiento_fuerte_cambia_el_ranking():
    df, cfg = generar(), load_config()
    base = [x["id"] for x in tj.construir(Motor(df, cfg, "gauss"), "ARG-001", k=8)]
    cal = [x["id"] for x in tj.construir(Motor(esc.aplicar(df, dt=4.0, excluir_ids=["ARG-001"]), cfg, "gauss"), "ARG-001", k=8)]
    assert base != cal


CSV_OK = "nombre,lat,lon,iso3,tmean_c,precip_anual_mm\nMi pueblo,-0.5,-78.4,ecu,14.2,900\nOtro,4.6,-74.1,col,,\n".encode()


def test_csv_valido_se_normaliza_y_lo_que_falta_queda_desconocido():
    cols = ["tmean_c", "precip_anual_mm", "elevation_m", "tree_pct"]
    df, av = csvl.leer(CSV_OK, cols)
    assert list(df.id) == ["CSV001", "CSV002"] and list(df.iso3) == ["ECU", "COL"]
    assert df.at[0, "tmean_c"] == 14.2 and np.isnan(df.at[1, "tmean_c"]) and df["elevation_m"].isna().all()   # nunca 0
    assert df["fuente_csv"].all()


@pytest.mark.parametrize("contenido,msg", [(b"nombre,lat\nX,1\n", "Faltan columnas"), (b"nombre,lat,lon\n", "no tiene filas"),
                                             (b"nombre,lat,lon\nX,95,10\nY,abc,3\n", "coordenadas válidas")])
def test_csv_invalido_da_un_mensaje_claro(contenido, msg):
    with pytest.raises(csvl.CsvInvalido, match=msg):
        csvl.leer(contenido, ["tmean_c"])


def test_csv_descarta_filas_malas_y_avisa_y_no_pisa_ids():
    df, av = csvl.leer(b"nombre,lat,lon\nBuena,1,1\nMala,200,1\n", ["tmean_c"])
    assert len(df) == 1 and any("descartaron" in a for a in av) and any("DESCONOCIDAS" in a for a in av)
    base = generar()
    assert len(csvl.unir(base, df)) == len(base) + 1 and len(csvl.unir(base, None)) == len(base)
    choque = df.assign(id=base.id.iloc[0])
    assert len(csvl.unir(base, choque)) == len(base)


def test_perfil_localidad_tolera_capas_caidas_y_no_inventa(monkeypatch):
    from ambientia.features import capas, clima, localidad
    monkeypatch.setattr(localidad, "terreno", lambda lat, lon, km=10.0: {"elevation_m": 2800.0, "tree_pct": 30.0})
    monkeypatch.setattr(clima, "punto", lambda lat, lon: {"anual": {"precip_anual_mm": 1200.0, "tmean_c": 14.0, "tmin_c": 8.0, "tmax_c": 21.0, "pet_mm": 1500.0, "viento_ms": 2}})
    monkeypatch.setattr(capas, "suelo", lambda poly: (_ for _ in ()).throw(RuntimeError("ISRIC no responde")))
    monkeypatch.setattr(capas, "bosque", lambda poly, n_max=200, solo_perdida=True: {"perdida_pct": 1.5})
    monkeypatch.setattr(capas, "agua", lambda poly, n_max=200: {"ocurrencia_media_pct": 0.2})
    progreso = []
    perfil, err = localidad.perfil_localidad(-0.2, -78.5, on_progreso=lambda f, t: progreso.append(f))
    assert perfil["elevation_m"] == 2800.0 and perfil["precip_anual_mm"] == 1200.0 and perfil["forest_loss_pct"] == 1.5
    assert "viento_ms" not in perfil                                   # solo las columnas del perfil
    assert "soil_clay_pct" not in perfil and "suelo" in err and "suelo" in err["suelo"] and "Traceback" not in err["suelo"]    # capa caída: desconocida, con su motivo
    assert progreso[-1] == 1.0 and len(progreso) == 5
    c = localidad.circulo(-0.2, -78.5, 10.0)
    assert 0.9 < c.area * (111.0 ** 2) * math.cos(math.radians(0.2)) / (math.pi * 100) < 1.1           # ≈ círculo de 10 km


import math  # noqa: E402
