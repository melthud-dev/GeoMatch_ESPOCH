"""Envoltorio del componente del mazo de tarjetas (app/componentes/mazo/index.html)."""
from pathlib import Path

import streamlit.components.v1 as components

_componente = components.declare_component("ambientia_mazo", path=str(Path(__file__).parent / "componentes" / "mazo"))


def mazo(cards: list, origen: str, sim: bool, saved: list, sig: str, key: str = "mazo"):
    """Muestra el mazo y devuelve el último evento {accion, id, indice, foco, saved, sig} o None.
    El recorrido (índice, historial) vive en el navegador y solo se reinicia si cambia `sig`."""
    return _componente(cards=cards, origen=origen, sim=sim, saved=saved, sig=sig, key=key, default=None)
