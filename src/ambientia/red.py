"""Conectividad de la app: sesión HTTP común, diagnóstico por servicio y respaldo cuando no hay conexión.

Principios:
  - Si un servicio no responde (sin red, DNS, tiempo agotado, certificado inválido), la app NO se rompe: avisa y usa los
    datos históricos precargados.
  - Certificados: por defecto se verifican. Se usa el almacén de certificados del sistema operativo (truststore), que
    resuelve certificados corporativos «self signed» de forma segura. Aceptar certificados NO verificados es una decisión
    EXPLÍCITA del usuario (`configurar(inseguro=True)`), nunca un valor por defecto.
  - HTTPS no se degrada a HTTP.
"""
from __future__ import annotations

import time
import warnings
from concurrent.futures import ThreadPoolExecutor, as_completed

import requests

USER_AGENT = "ambientia-prototipo"
INSEGURO = False          # solo True por elección explícita del usuario (casilla en la interfaz)
_ALMACEN_SISTEMA = None   # None = aún no intentado; True/False = resultado

# clave -> (nombre legible, URL de sondeo —basta con que el servidor responda—, capas que dependen de él)
SERVICIOS = {
    "power": ("NASA POWER (clima e histórico diario)", "https://power.larc.nasa.gov/api/temporal/daily/point", "atmósfera, predicción"),
    "isric": ("ISRIC SoilGrids (suelo)", "https://maps.isric.org/mapserv", "suelo"),
    "gcs": ("Google Cloud Storage (Hansen, JRC)", "https://storage.googleapis.com/earthenginepartners-hansen/", "bosque, agua"),
    "aws": ("AWS abierto (WorldCover, Copernicus DEM)", "https://esa-worldcover.s3.eu-central-1.amazonaws.com/", "terreno"),
    "openmeteo": ("Open-Meteo (pronóstico numérico)", "https://api.open-meteo.com/v1/forecast", "pronóstico a 16 días"),
    "flood": ("Open-Meteo Flood (caudal de ríos, GloFAS)", "https://flood-api.open-meteo.com/v1/flood", "caudal del río"),
}
CAPA_A_SERVICIO = {"terreno": "aws", "suelo": "isric", "bosque": "gcs", "agua": "gcs", "atmosfera": "power", "caudal": "flood"}
ESTADOS = {"ok": "✅ conectado", "certificado": "🔒 certificado no válido", "timeout": "⏱️ tiempo agotado",
           "sin_conexion": "📡 sin conexión", "http": "⚠️ el servidor respondió con error"}


def usar_almacen_del_sistema() -> bool:
    """Hace que Python confíe en el almacén de certificados del sistema (útil tras proxys corporativos). Idempotente."""
    global _ALMACEN_SISTEMA
    if _ALMACEN_SISTEMA is None:
        try:
            import truststore
            truststore.inject_into_ssl()
            _ALMACEN_SISTEMA = True
        except Exception:  # noqa: BLE001  librería ausente o entorno sin soporte: se sigue con certifi
            _ALMACEN_SISTEMA = False
    return _ALMACEN_SISTEMA


def configurar(inseguro: bool = False) -> None:
    """Fija si se aceptan certificados no verificados (también para las lecturas por ventana de GDAL)."""
    global INSEGURO
    INSEGURO = bool(inseguro)
    from ambientia.features import raster
    if INSEGURO:
        raster.ENV["GDAL_HTTP_UNSAFESSL"] = "YES"
        warnings.filterwarnings("ignore", message="Unverified HTTPS request")
    else:
        raster.ENV.pop("GDAL_HTTP_UNSAFESSL", None)


def get(url: str, timeout: float = 60, **kw) -> requests.Response:
    """requests.get con las reglas de la app (verificación de certificado, User-Agent común)."""
    usar_almacen_del_sistema()
    kw.setdefault("headers", {"User-Agent": USER_AGENT})
    kw["verify"] = not INSEGURO
    return requests.get(url, timeout=timeout, **kw)


def clasificar(exc: BaseException) -> str:
    """Convierte una excepción de red en un estado legible: certificado | timeout | sin_conexion | http."""
    texto = str(exc).lower()
    if isinstance(exc, requests.exceptions.SSLError) or "certificate" in texto or "ssl" in texto:
        return "certificado"
    if isinstance(exc, (requests.exceptions.ConnectTimeout, requests.exceptions.ReadTimeout, TimeoutError)) or "timed out" in texto:
        return "timeout"
    if isinstance(exc, requests.exceptions.HTTPError):
        return "http"
    return "sin_conexion"


def probar(clave: str, timeout: float = 6) -> dict:
    """Sondea un servicio. Cualquier respuesta HTTP < 500 cuenta como «llegó el servidor» (un 404 también)."""
    nombre, url, _ = SERVICIOS[clave]
    usar_almacen_del_sistema()
    t0 = time.time()
    try:
        r = requests.head(url, timeout=timeout, allow_redirects=True, verify=not INSEGURO, headers={"User-Agent": USER_AGENT})
        ok = r.status_code < 500
        return {"clave": clave, "nombre": nombre, "estado": "ok" if ok else "http", "ms": int((time.time() - t0) * 1000),
                "detalle": f"HTTP {r.status_code}"}
    except Exception as e:  # noqa: BLE001
        return {"clave": clave, "nombre": nombre, "estado": clasificar(e), "ms": int((time.time() - t0) * 1000), "detalle": str(e)[:160]}


def probar_todos(timeout: float = 6, on_listo=None) -> dict:
    """Sondea todos los servicios en paralelo. Devuelve {clave: resultado}. on_listo(resultado) se llama en el hilo que invoca."""
    out = {}
    with ThreadPoolExecutor(len(SERVICIOS)) as ex:
        for f in as_completed([ex.submit(probar, k, timeout) for k in SERVICIOS]):
            r = f.result()
            out[r["clave"]] = r
            if on_listo:
                on_listo(r)
    return {k: out[k] for k in SERVICIOS}


def servicios_caidos(estado: dict) -> set:
    return {k for k, v in estado.items() if v["estado"] != "ok"}


def resumen(estado: dict) -> str:
    """'todos' | 'parcial' | 'ninguno' según cuántos servicios responden."""
    ok = sum(v["estado"] == "ok" for v in estado.values())
    return "todos" if ok == len(estado) else ("ninguno" if ok == 0 else "parcial")


def modo_efectivo(preferencia: str, estado: dict | None) -> tuple[str, str]:
    """(modo, motivo). preferencia ∈ {'automatico','dinamico','estatico'}. En automático, sin ningún servicio → estático."""
    if preferencia == "estatico":
        return "estatico", "elegido por el usuario"
    if preferencia == "dinamico":
        return "dinamico", "elegido por el usuario"
    if estado is None:
        return "dinamico", "sin diagnóstico previo"
    r = resumen(estado)
    if r == "ninguno":
        return "estatico", "no responde ningún servicio: se usan los datos precargados"
    if r == "parcial":
        return "dinamico", "algunos servicios no responden: sus capas usan datos precargados"
    return "dinamico", "todos los servicios responden"
