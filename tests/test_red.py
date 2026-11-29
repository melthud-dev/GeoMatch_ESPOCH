import sys
from pathlib import Path

import pytest
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from ambientia import red  # noqa: E402
from ambientia.features import raster  # noqa: E402


@pytest.fixture(autouse=True)
def _restaurar():
    yield
    red.configurar(False)


class Resp:
    def __init__(self, code):
        self.status_code = code


def test_clasifica_los_errores_de_red():
    assert red.clasificar(requests.exceptions.SSLError("CERTIFICATE_VERIFY_FAILED: self signed certificate")) == "certificado"
    assert red.clasificar(requests.exceptions.ConnectionError("[SSL: CERTIFICATE_VERIFY_FAILED]")) == "certificado"
    assert red.clasificar(requests.exceptions.ConnectTimeout("x")) == "timeout"
    assert red.clasificar(requests.exceptions.ReadTimeout("x")) == "timeout"
    assert red.clasificar(requests.exceptions.ConnectionError("Max retries exceeded: Name or service not known")) == "sin_conexion"
    assert red.clasificar(requests.exceptions.HTTPError("500")) == "http"


def test_probar_distingue_servidor_que_responde_de_certificado_y_de_error_5xx(monkeypatch):
    monkeypatch.setattr(requests, "head", lambda *a, **k: Resp(404))
    assert red.probar("power")["estado"] == "ok"                      # un 404 también prueba que el servidor está ahí
    monkeypatch.setattr(requests, "head", lambda *a, **k: Resp(503))
    assert red.probar("power")["estado"] == "http"

    def mal(*a, **k):
        raise requests.exceptions.SSLError("self signed certificate")
    monkeypatch.setattr(requests, "head", mal)
    r = red.probar("isric")
    assert r["estado"] == "certificado" and "self signed" in r["detalle"]


def test_modo_efectivo_automatico_cae_a_estatico_solo_sin_ningun_servicio():
    ok = {k: {"estado": "ok"} for k in red.SERVICIOS}
    todo_mal = {k: {"estado": "certificado"} for k in red.SERVICIOS}
    parcial = {**ok, "isric": {"estado": "timeout"}}
    assert red.modo_efectivo("automatico", ok)[0] == "dinamico"
    assert red.modo_efectivo("automatico", todo_mal)[0] == "estatico"
    m, motivo = red.modo_efectivo("automatico", parcial)
    assert m == "dinamico" and "precargados" in motivo and red.servicios_caidos(parcial) == {"isric"}
    assert red.modo_efectivo("estatico", ok)[0] == "estatico"          # lo que elige el usuario manda
    assert red.modo_efectivo("dinamico", todo_mal)[0] == "dinamico"
    assert red.resumen(ok) == "todos" and red.resumen(todo_mal) == "ninguno" and red.resumen(parcial) == "parcial"


def test_los_certificados_se_verifican_salvo_decision_explicita(monkeypatch):
    visto = {}
    monkeypatch.setattr(requests, "get", lambda url, **k: visto.update(k) or Resp(200))
    red.get("https://ejemplo.org")
    assert visto["verify"] is True                                      # por defecto SIEMPRE se verifica
    red.configurar(True)
    red.get("https://ejemplo.org")
    assert visto["verify"] is False and raster.ENV.get("GDAL_HTTP_UNSAFESSL") == "YES"
    red.configurar(False)
    red.get("https://ejemplo.org")
    assert visto["verify"] is True and "GDAL_HTTP_UNSAFESSL" not in raster.ENV   # y vuelve a verificarse


def test_probar_todos_avisa_cada_servicio(monkeypatch):
    monkeypatch.setattr(requests, "head", lambda *a, **k: Resp(200))
    vistos = []
    e = red.probar_todos(on_listo=vistos.append)
    assert set(e) == set(red.SERVICIOS) and len(vistos) == len(red.SERVICIOS)


def test_capas_con_servicio_caido_fallan_al_instante_y_las_demas_siguen(monkeypatch):
    from shapely.geometry import Polygon

    from ambientia.features import capas
    for nombre in ("suelo", "bosque", "agua"):
        monkeypatch.setattr(capas, nombre, lambda p, _n=nombre: {"capa": _n})
    monkeypatch.setattr(raster, "perfil_zona", lambda p: {"capa": "terreno"})
    monkeypatch.setattr(capas.clima, "zona", lambda p, on_progreso=None: {"capa": "atmosfera"})
    ticks = []
    r = capas.analizar(Polygon([(0, 0), (1, 0), (1, 1)]), omitir={"isric", "gcs"}, on_tick=lambda e, h, n: ticks.append(sum(e.values()) / len(e)))
    assert r["suelo"]["sin_servicio"] and r["bosque"]["sin_servicio"] and r["agua"]["sin_servicio"]   # isric y gcs caídos
    assert r["terreno"]["ok"] and r["atmosfera"]["ok"]                                              # el resto no se ve afectado
    assert ticks and ticks[-1] == pytest.approx(1.0)                                                # el porcentaje llega a 100 %


def test_una_tesela_inexistente_es_none_pero_un_fallo_de_red_no_se_guarda_como_sin_dato(monkeypatch):
    import numpy as np
    import rasterio

    monkeypatch.setattr(raster.time, "sleep", lambda s: None)
    xs, ys = np.linspace(0, 1, 5), np.linspace(1, 0, 5)
    rows, cols = np.arange(4), np.arange(4)

    def abre(msg):
        def f(*a, **k):
            raise rasterio.errors.RasterioIOError(msg)
        return f
    monkeypatch.setattr(rasterio, "open", abre("'/vsicurl/https://x/y.tif' does not exist in the file system, and is not recognized as a supported dataset name."))
    assert raster._leer_tesela("u", xs, ys, rows, cols, None) is None                  # océano/sin tesela: legítimo
    monkeypatch.setattr(rasterio, "open", abre("CURL error: Timeout was reached"))
    with pytest.raises(raster.LecturaRemotaFallida):
        raster._leer_tesela("u", xs, ys, rows, cols, None)                              # fallo transitorio: error, nunca «desconocido»
