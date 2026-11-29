"""Gráfico Plotly 3D como componente propio: sirve Plotly.js en local (sin CDN) y anima la lluvia (gotas que caen) en el navegador."""
import json
import shutil
from pathlib import Path

import plotly
import streamlit.components.v1 as components

_DIR = Path(__file__).parent / "componentes" / "plotly3d"
_JS = _DIR / "plotly.min.js"
if not _JS.exists():             # copia local de la librería instalada (MIT): evita depender de un CDN
    shutil.copy(Path(plotly.__file__).parent / "package_data" / "plotly.min.js", _JS)
_componente = components.declare_component("ambientia_plotly3d", path=str(_DIR))


def grafico3d(fig, lluvia: dict | None = None, alto: int = 700, key: str = "fig3d", rev: str = "fig"):
    """`lluvia` = {idx, x, y, zt, zb, largo} (de escena3d.figura): el navegador mueve esa traza para que caiga. `rev` mantiene la cámara."""
    return _componente(fig=json.loads(fig.to_json()), lluvia=lluvia, alto=alto, rev=rev, key=key, default=None)
