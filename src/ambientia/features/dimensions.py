"""Una función por dimensión. Se completan al definir los postulados físicos.

Cada función recibe buffers (GeoDataFrame) y devuelve DataFrame de variables.
"""
import pandas as pd


def suelo(buffers) -> pd.DataFrame:
    raise NotImplementedError("WorldCover: % por clase en el buffer")


def presion(buffers) -> pd.DataFrame:
    raise NotImplementedError("GHS POP / BUILT-S: población y % construido")


def hidrologia(buffers) -> pd.DataFrame:
    raise NotImplementedError("BasinATLAS: atributos de la subcuenca del punto")


def bosque(buffers) -> pd.DataFrame:
    raise NotImplementedError("Hansen GFC: % pérdida en el buffer")


def residuos(buffers) -> pd.DataFrame:
    raise NotImplementedError("OSM/Climate TRACE: NaN donde no hay cobertura")
