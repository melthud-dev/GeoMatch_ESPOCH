"""Tres vistas de mapa (estructura de la propuesta del equipo): país del origen · conexión continental · país del candidato.

- Izquierda y derecha: el país de cada territorio. Si existen los polígonos administrativos (ADM1, ver `datos/raw/geoboundaries/`),
  se dibujan y se resalta la región que contiene el punto; si no, se dibujan las localidades de la base y su buffer de 10 km.
- Centro: el mapa de conexión (el que ya usaba la app) con la línea entre ambos y los buffers.
"""
import json
import math
from pathlib import Path

import pandas as pd
import pydeck as pdk
import streamlit as st
from shapely.geometry import Point, shape

from comun import PAISES, bandera, mapa_par

ADM1_DIR = Path(__file__).resolve().parents[1] / "datos" / "raw" / "geoboundaries"
VERDE, AZUL = (16, 185, 129), (56, 189, 248)
_T = '<div style="font-weight:700;font-size:.9rem;min-height:46px;line-height:22px">'


@st.cache_data(show_spinner=False)
def _adm1(iso3: str, mtime: float):
    f = ADM1_DIR / f"{iso3}_ADM1.geojson"
    if not f.exists():
        return None
    return json.loads(f.read_text(encoding="utf-8"))


def hay_adm1(iso3: str) -> bool:
    return (ADM1_DIR / f"{iso3}_ADM1.geojson").exists()


def _zoom(df: pd.DataFrame) -> tuple[float, float, float]:
    lat0, lat1, lon0, lon1 = df.lat.min(), df.lat.max(), df.lon.min(), df.lon.max()
    span = max(lat1 - lat0, (lon1 - lon0) * math.cos(math.radians((lat0 + lat1) / 2)), 0.5)
    return (lat0 + lat1) / 2, (lon0 + lon1) / 2, max(2.0, min(8.0, math.log2(360 / span) - 0.8))


def mapa_pais(iso3: str, punto: dict, color, perfiles: pd.DataFrame, altura: int, titulo: str):
    """Un país con el punto resaltado (región ADM1 si hay polígonos; si no, localidades de la base)."""
    sub = perfiles[perfiles.iso3 == iso3][["nombre", "lat", "lon"]].dropna()
    st.markdown(f"{_T}{titulo} · {bandera(iso3, 15)}{PAISES.get(iso3, iso3)}</div>", unsafe_allow_html=True)
    capas = []
    gj = _adm1(iso3, (ADM1_DIR / f"{iso3}_ADM1.geojson").stat().st_mtime) if hay_adm1(iso3) else None
    if gj:
        p = Point(punto["lon"], punto["lat"])
        feats = []
        for f in gj["features"]:
            try:
                dentro = shape(f["geometry"]).contains(p)
            except Exception:  # noqa: BLE001  geometría inválida: se dibuja sin resaltar
                dentro = False
            props = dict(f.get("properties", {}))
            props["fill"] = [*color, 150] if dentro else [30, 41, 59, 170]
            props["etiqueta"] = props.get("shapeName", "") or titulo
            feats.append({**f, "properties": props})
        capas.append(pdk.Layer("GeoJsonLayer", {"type": "FeatureCollection", "features": feats}, pickable=True, stroked=True,
                               get_fill_color="properties.fill", get_line_color=[148, 163, 184, 200], line_width_min_pixels=1))
    else:
        capas.append(pdk.Layer("ScatterplotLayer", sub, get_position="[lon, lat]", get_fill_color=[100, 116, 139, 120], get_radius=2500,
                               radius_min_pixels=2, radius_max_pixels=4, pickable=False))
    pt = pd.DataFrame([{**punto, "etiqueta": f"{titulo}: {punto['nombre']}"}])
    capas.append(pdk.Layer("ScatterplotLayer", pt, get_position="[lon, lat]", get_fill_color=[*color, 240], get_radius=3500,
                           radius_min_pixels=7, radius_max_pixels=12, pickable=True))
    capas.append(pdk.Layer("ScatterplotLayer", pt, get_position="[lon, lat]", get_radius=10000, stroked=True, filled=False,
                           get_line_color=[245, 158, 11, 255], line_width_min_pixels=2, pickable=False))
    base = pd.concat([sub, pt[["nombre", "lat", "lon"]]]) if not sub.empty else pt[["nombre", "lat", "lon"]]
    lat0, lon0, z = _zoom(base)
    st.pydeck_chart(pdk.Deck(map_style=None, initial_view_state=pdk.ViewState(latitude=lat0, longitude=lon0, zoom=z), layers=capas,
                             tooltip={"text": "{etiqueta}"}), height=altura)
    if not gj:
        st.caption("Sin polígonos ADM1: se muestran las localidades de la base.")


def tres_mapas(origen: dict, cand: dict | None, perfiles: pd.DataFrame, color_cand=AZUL, altura: int = 330):
    """origen/cand: {nombre, lat, lon, iso3}."""
    c1, c2, c3 = st.columns([1, 1.25, 1])
    with c1:
        mapa_pais(origen["iso3"], origen, VERDE, perfiles, altura, "Tu base")
    with c2:
        st.markdown(f"{_T}Conexión continental" + (f" · {bandera(origen['iso3'], 15)}→ {bandera(cand['iso3'], 15)}" if cand else "") + "</div>",
                    unsafe_allow_html=True)
        mapa_par(origen, cand, color_cand, altura)
    with c3:
        if cand:
            mapa_pais(cand["iso3"], cand, color_cand, perfiles, altura, "Candidato")
        else:
            st.info("Elige un candidato para ver su país.")
