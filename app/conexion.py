"""Panel de conexión y fuente de datos (barra lateral). Decide el modo efectivo: dinámico (en vivo) o estático (precargado).

Con «Automático»: si no responde ningún servicio (sin red, certificado inválido, tiempo agotado) la app sigue funcionando
con los datos históricos precargados y lo avisa; si responden algunos, las capas de los que fallan usan lo precargado.
"""
import time
from concurrent.futures import ThreadPoolExecutor

import pandas as pd
import streamlit as st

from ambientia import red
from progreso import Barra

PREFS = {"🤖 Automático (recomendado)": "automatico", "🌐 Siempre dinámicos (en vivo)": "dinamico",
         "📦 Siempre estáticos (precargados)": "estatico"}


_EJECUTOR = ThreadPoolExecutor(1)
_SONDEO = {"fut": None, "t": 0.0}       # a nivel de proceso: el sondeo se comparte entre sesiones y se renueva cada 5 minutos
VIGENCIA_S = 300


def iniciar_sondeo() -> None:
    """Lanza en segundo plano el sondeo de los servicios para que corra MIENTRAS se carga la base (no después, bloqueando)."""
    f = _SONDEO["fut"]
    if f is None or (f.done() and time.time() - _SONDEO["t"] > VIGENCIA_S):
        _SONDEO.update(fut=_EJECUTOR.submit(red.probar_todos), t=time.time())


def panel() -> dict:
    ss = st.session_state
    caja = st.sidebar.expander("🌐 Conexión y fuente de datos", expanded=False)
    with caja:
        pref = PREFS[st.radio("Fuente de datos", list(PREFS), key="pref_datos",
                              help="Automático: usa datos en vivo si hay conexión y, si no, los datos históricos precargados.")]
        st.caption("No hace falta HTTPS ni conexión para usar la app: sin conexión se trabaja con lo precargado.")
        inseguro = st.checkbox("Aceptar certificados no verificados (no recomendado)", value=False, key="chk_inseguro",
                               help="Solo si tu red usa un certificado propio («self signed») que Windows no reconoce. "
                                    "La app ya usa el almacén de certificados del sistema, que resuelve la mayoría de los casos.")
        if inseguro != red.INSEGURO:
            red.configurar(inseguro)
            ss.pop("conexion_estado", None)
        if inseguro:
            st.warning("Las conexiones no se verifican: un intermediario podría alterar los datos. Úsalo solo en una red de confianza.")
        probar = st.button("Probar conexión ahora", key="btn_probar")

    estado = ss.get("conexion_estado")
    if pref != "estatico" and estado is None and not probar and _SONDEO["fut"] is not None:
        estado = _SONDEO["fut"].result()                 # normalmente ya terminó mientras cargaba la base
        ss["conexion_estado"], ss["conexion_t"] = estado, time.time()
    if pref != "estatico" and (estado is None or probar):
        barra = Barra("Probando la conexión", ["servicios"])
        hechos = []

        def cb(r):
            hechos.append(r)
            barra.fijar(len(hechos) / len(red.SERVICIOS), f"{r['nombre']}: {red.ESTADOS[r['estado']]}")

        estado = red.probar_todos(on_listo=cb)
        ss["conexion_estado"], ss["conexion_t"] = estado, time.time()
        barra.limpiar()

    efectivo, motivo = red.modo_efectivo(pref, estado if pref != "estatico" else None)
    caidos = red.servicios_caidos(estado) if (estado and pref != "estatico") else set()
    with caja:
        if estado and pref != "estatico":
            st.dataframe(pd.DataFrame([{"Servicio": v["nombre"], "Estado": red.ESTADOS[v["estado"]], "ms": v["ms"], "Usado por": red.SERVICIOS[k][2]}
                                       for k, v in estado.items()]), hide_index=True, width="stretch")
            if any(v["estado"] == "certificado" for v in estado.values()):
                st.info("Hay servicios con certificado no válido. Si confías en tu red puedes marcar «Aceptar certificados no verificados»; "
                        "si no, la app usa los datos precargados.")
        st.caption(f"Modo actual: **{'dinámico' if efectivo == 'dinamico' else 'estático'}** — {motivo}.")
    return {"preferencia": pref, "estado": estado, "efectivo": efectivo, "motivo": motivo, "caidos": caidos}
