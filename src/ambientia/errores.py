"""Traduce errores técnicos de servicios remotos a mensajes entendibles. Sin Streamlit.

Los servicios a veces responden con páginas HTML de error (p. ej. «MapServer Message» de ISRIC con HTTP 200), timeouts, errores de
certificado o cortes de red. Eso nunca debe mostrarse al usuario tal cual: se resume qué pasó y qué hace la app (usar datos
precargados). El texto técnico original se conserva aparte (`tecnico`) para el registro y la depuración.
"""
from __future__ import annotations

import re

_HTML = re.compile(r"<\s*(html|head|body|title|!doctype)", re.I)


def clase(exc_o_texto) -> str:
    """validacion | certificado | timeout | servicio_caido | sin_conexion | limite | otro."""
    if isinstance(exc_o_texto, ValueError):          # avisos propios de la app (p. ej. «zona demasiado grande»): ya están en español claro
        return "validacion"
    t = (f"{type(exc_o_texto).__name__} {exc_o_texto}" if isinstance(exc_o_texto, BaseException) else str(exc_o_texto)).lower()
    if "certificate" in t or "ssl" in t or "certificado" in t:
        return "certificado"
    if "timed out" in t or "timeout" in t or "tiempo" in t:
        return "timeout"
    if "429" in t or "too many" in t or "rate limit" in t:
        return "limite"
    if _HTML.search(t) or "mapserver" in t or "msWCS".lower() in t or re.search(r"http\s*(5\d\d|4\d\d)", t) or "no respondió" in t \
            or "lecturaremotafallida" in t:
        return "servicio_caido"
    if any(x in t for x in ("connection", "resolve", "name or service", "network", "unreachable", "sin conexión", "serviciono")):
        return "sin_conexion"
    return "otro"


MENSAJES = {
    "certificado": "No se pudo verificar el certificado de seguridad del servicio.",
    "timeout": "El servicio tardó demasiado en responder.",
    "limite": "El servicio recibió demasiadas consultas y pidió esperar un momento.",
    "servicio_caido": "El servicio externo respondió con un error interno (está fallando de su lado, no en tu equipo).",
    "sin_conexion": "No hay conexión con el servicio.",
    "otro": "No se pudo obtener esta capa en vivo por un error inesperado.",
}


def amable(exc_o_texto, servicio: str | None = None) -> str:
    """Mensaje corto en español, sin HTML ni trazas."""
    c = clase(exc_o_texto)
    if c == "validacion":
        return limpiar_texto(str(exc_o_texto), 220)
    base = MENSAJES[c]
    de = f" ({servicio})" if servicio else ""
    return f"{base}{de}"


def es_de_conectividad(exc_o_texto) -> bool:
    """True si conviene tratar la capa como «sin servicio» y usar los datos precargados."""
    return clase(exc_o_texto) in ("certificado", "timeout", "limite", "servicio_caido", "sin_conexion")


def limpiar_texto(texto: str, max_len: int = 160) -> str:
    """Quita etiquetas HTML y espacios sobrantes de un texto que pueda venir de un servicio (uso defensivo en tablas/avisos)."""
    t = re.sub(r"<[^>]*>", " ", str(texto))
    t = re.sub(r"\s+", " ", t).strip()
    return t[:max_len]
