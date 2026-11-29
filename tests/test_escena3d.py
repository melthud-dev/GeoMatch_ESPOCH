import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from affine import Affine
from shapely.geometry import Polygon

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "app"))
from ambientia.features import capas  # noqa: E402
from vistas import escena3d  # noqa: E402


def _pz(n=120):
    xs = np.linspace(-78.6, -78.5, n)
    ys = np.linspace(-0.1, -0.2, n)
    X, Y = np.meshgrid(xs, ys)
    dem = (2800 + 300 * np.sin(X * 80) + 200 * np.cos(Y * 60)).astype("float32")
    return {"grids": {"dem": dem, "wc": np.full((n, n), 10, "uint8"), "mask": np.ones((n, n), bool), "xs": xs, "ys": ys,
                      "px_m": 100.0, "py_m": 100.0}}


def _poly():
    return Polygon([(-78.59, -0.11), (-78.51, -0.11), (-78.51, -0.19), (-78.59, -0.19)])


def _clima():
    mm = pd.DataFrame({"precip_mm": np.linspace(50, 250, 12), "nubosidad_pct": np.linspace(60, 90, 12),
                       "radiacion_mj_m2_dia": np.linspace(12, 16, 12)}, index=range(1, 13))
    return {"mensual": mm, "anual": {"nubosidad_pct": 75.0, "radiacion_mj_m2_dia": 14.0, "precip_anual_mm": float(mm.precip_mm.sum()),
                                      "viento_ms": 2.2}}


def _suelo():
    tr = Affine(0.0025, 0, -78.605, 0, -0.0025, -0.095)
    rng = np.random.default_rng(1)
    g = {p: {d: rng.uniform(10, 80, (40, 40)) for d in capas.PROFUNDIDADES} for p in ("clay", "sand", "soc", "phh2o")}
    return {"grids": g, "transform": tr, "shape": (40, 40), "profundidades": capas.PROFUNDIDADES,
            "unidades": {"clay": "%", "sand": "%", "soc": "g/kg", "phh2o": "pH"}}


def nombres(fig):
    return [t.name for t in fig.data]


def test_muestrear_indexa_bien_y_da_nan_fuera():
    a = np.arange(16, dtype=float).reshape(4, 4)
    tr = Affine(1.0, 0, 0.0, 0, -1.0, 4.0)                  # x: 0..4, y: 4..0
    X, Y = np.array([0.5, 3.5, 10.0]), np.array([3.5, 0.5, 0.5])
    r = escena3d.muestrear(a, tr, X, Y)
    assert r[0] == a[0, 0] and r[1] == a[3, 3] and np.isnan(r[2])


@pytest.mark.parametrize("frac", [0.0, 0.25, 0.5, 0.9, 1.0])
def test_mascara_nubes_respeta_la_fraccion(frac):
    m = escena3d.mascara_nubes(36, frac, semilla=3)
    assert abs(m.mean() - frac) < 0.03


def test_cantidad_gotas_crece_con_la_lluvia():
    assert escena3d.cantidad_gotas(0, 200) == 0
    assert escena3d.cantidad_gotas(50, 200) < escena3d.cantidad_gotas(150, 200) <= escena3d.cantidad_gotas(200, 200) == 300


def test_cada_capa_aparece_solo_si_esta_activa():
    pz, poly = _pz(), _poly()
    solo_relieve, _ = escena3d.figura(pz, poly, ["🏔️ Relieve"])
    assert nombres(solo_relieve) == ["Relieve"]
    con_todo, info = escena3d.figura(pz, poly, escena3d.OPCIONES, "Elevación", 2.0, False, _clima(), "Mar",
                                     pd.DataFrame({"nombre": ["X"], "longitud": [-78.55], "latitud": [-0.15], "poblacion_geonames": [1000]}))
    n = nombres(con_todo)
    assert "Relieve" in n and "Contorno de la zona" in n and "Localidades GeoNames" in n
    assert any(x.startswith("Nubes") for x in n) and any(x.startswith("Lluvia") for x in n) and any(x.startswith("Sol") for x in n)
    assert "Mar" in info["atmosfera"]


def test_sin_relieve_y_sin_atmosfera_no_dibuja_nubes():
    fig, info = escena3d.figura(_pz(), _poly(), ["📍 Contorno de la zona"], clima=_clima())
    assert nombres(fig) == ["Contorno de la zona"]


def test_faltan_datos_se_avisa_y_no_se_inventa():
    fig, info = escena3d.figura(_pz(), _poly(), ["🏔️ Relieve", "☁️ Nubes"], clima=None)
    assert len(info["avisos"]) == 1
    assert nombres(fig) == ["Relieve"]                       # sin clima no se dibuja nada inventado


def test_lluvia_sin_nubes_se_avisa():
    clima = _clima()
    clima["mensual"]["nubosidad_pct"] = 0.0
    fig, info = escena3d.figura(_pz(), _poly(), ["🌧️ Lluvia"], clima=clima, mes="Mar")
    assert not any(x.startswith("Lluvia") for x in nombres(fig)) and any("no hay nubes" in a for a in info["avisos"])


def test_tiff_a_array_lee_un_geotiff_en_memoria():
    import rasterio
    from rasterio.io import MemoryFile
    arr = np.arange(12, dtype="int16").reshape(3, 4)
    with MemoryFile() as mf:
        with mf.open(driver="GTiff", height=3, width=4, count=1, dtype="int16", crs="EPSG:4326",
                     transform=rasterio.transform.from_origin(-78, 0, 0.1, 0.1)) as d:
            d.write(arr, 1)
        a, tr = capas._tiff_a_array(mf.read())
    assert (a == arr).all() and abs(tr.a - 0.1) < 1e-9


def _clima_atm():
    c = _clima()
    mm = c["mensual"].assign(t_media_c=np.linspace(14, 15, 12), t_rocio_c=np.linspace(9, 10, 12), hr_pct=np.linspace(70, 75, 12))
    c.update(mensual=mm, elevacion_celda_m=2800.0)
    c["anual"].update(tmean_c=14.5, t_rocio_c=9.5, hr_pct=72.0)
    return c


def test_campo_atmosferico_baja_la_temperatura_con_la_altura():
    c = _clima_atm()
    t = escena3d.campo_atmosferico(c, np.array([2800.0, 3800.0]), "temperatura")
    assert abs(t[0] - 14.5) < 1e-9 and abs((t[0] - t[1]) - 6.5) < 1e-9       # −6,5 °C por km


def test_humedad_estimada_esta_entre_0_y_100_y_sube_con_la_altura():
    c = _clima_atm()
    h = escena3d.campo_atmosferico(c, np.array([2000.0, 2800.0, 4000.0]), "humedad", "Mar")
    assert ((h >= 0) & (h <= 100)).all() and h[0] < h[1] < h[2]


def test_colorear_por_temperatura_usa_el_clima_o_avisa():
    fig, info = escena3d.figura(_pz(), _poly(), ["🏔️ Relieve"], "Temperatura estimada por altitud", clima=_clima_atm(), mes="Anual")
    assert fig.data[0].surfacecolor is not None and "campo" in info
    fig, info = escena3d.figura(_pz(), _poly(), ["🏔️ Relieve"], "Humedad relativa estimada por altitud", clima=None)
    assert any("atmosféricos" in a for a in info["avisos"])


def test_no_hay_opciones_de_suelo():
    assert not any("uelo" in o and "Cobertura" not in o for o in escena3d.OPCIONES)
    assert not any(m.startswith("Suelo") for m in escena3d.COLOR_MODOS)


def test_lluvia_entrega_parametros_para_animar_la_caida():
    fig, info = escena3d.figura(_pz(), _poly(), ["🏔️ Relieve", "☁️ Nubes", "🌧️ Lluvia"], clima=_clima(), mes="Mar")
    ll = info["lluvia"]
    assert fig.data[ll["idx"]].name.startswith("Lluvia")
    assert len(ll["x"]) == len(ll["y"]) == len(ll["zt"]) == len(ll["zb"]) > 0
    assert all(t > b for t, b in zip(ll["zt"], ll["zb"]))               # las gotas caen desde la nube hasta el suelo
    sin, info2 = escena3d.figura(_pz(), _poly(), ["🏔️ Relieve"], clima=_clima())
    assert "lluvia" not in info2
