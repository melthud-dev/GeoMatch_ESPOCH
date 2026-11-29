"""Paneles «Justificación física y matemática del match» y «Trazabilidad del data kit y licencias» (estructura de la propuesta
del equipo, con el contenido real de AmbientIA: fórmulas, σ calculadas de la base y fuentes del catálogo)."""
import json
from pathlib import Path

import pandas as pd
import streamlit as st

from ambientia.match.explain import VARIABLES

ROOT = Path(__file__).resolve().parents[1]
FUENTES_USADAS = ["GEONAMES_CITIES500", "ESA_WORLDCOVER_2021", "COP_DEM_GLO30", "NASA_POWER", "SOILGRIDS", "HANSEN_GFC", "JRC_GSW",
                  "NASA_POWER_DAILY", "OPEN_METEO_FORECAST", "GEOBOUNDARIES", "OPEN_METEO_FLOOD_GLOFAS", "GHS_POP_R2023A", "GHS_BUILT_S_R2023A", "CLIMATE_TRACE_V7", "NATURAL_EARTH_110M"]


def _catalogo() -> dict:
    out = {}
    for f in ("sources.json", "sources_reto.json"):
        p = ROOT / "catalog" / f
        if p.exists():
            for s in json.loads(p.read_text(encoding="utf-8"))["sources"]:
                out[s["source_id"]] = s
    return out


def tabla_fuentes_html() -> str:
    cat = _catalogo()
    filas = []
    for sid in FUENTES_USADAS:
        s = cat.get(sid)
        if not s:
            continue
        rol = s.get("role") or ", ".join(s.get("domains", []))
        filas.append(f"<tr><td><strong>{s['name']}</strong><br><span class='code-tag'>{sid}</span></td><td>{rol}</td>"
                     f"<td>{s.get('license_note', 'sin verificar')}<br><span style='color:#64748b'>revisión: {s.get('verified_on', '—')}</span></td></tr>")
    return ("<table class='data-table'><thead><tr><th>Capa / recurso</th><th>Rol en el match</th><th>Licencia y estado</th></tr></thead><tbody>"
            + "".join(filas) + "</tbody></table>")


def panel(motor, metodo: str) -> None:
    izq, der = st.columns([1.05, 1.25], gap="large")
    with izq, st.container(border=True):
        st.markdown('<div class="panel-title">📐 Justificación física y matemática del match</div>', unsafe_allow_html=True)
        st.markdown(
            "Dos territorios hacen **match** cuando comparten condiciones ambientales —clima, relieve, suelo, agua, cobertura— pero pueden "
            "diferir en presión humana: es el **espejo de transformación**. El motor compara variable a variable, agrupa por tema, pesa cada "
            "tema (con tope de 30 %) y **excluye lo desconocido sin asumirlo cero**; la cobertura de datos se informa aparte.")
        if metodo == "gauss":
            st.latex(r"S_{bio}(A,B)=100\cdot\frac{\sum_k w_k\,\overline{\exp\!\left(-\tfrac12\left(\frac{x_{i,A}-x_{i,B}}{\sigma_i}\right)^2\right)}_{i\in k}}{\sum_k w_k}")
            st.caption("Índice gaussiano: cada variable aporta 1 si coincide y decae con la distancia medida en σ (bandas de tolerancia). "
                       "σ = desviación estándar de la variable en la base (se calcula de los datos, no es un valor fijo).")
        else:
            st.latex(r"S(A,B)=100\cdot\left[1-\frac{\sum_k w_k\,\overline{|x_{i,A}-x_{i,B}|/R_i}_{i\in k}}{\sum_k w_k}\right]")
            st.caption("Distancia de Gower: diferencia normalizada por el rango R de cada variable en la base.")
        st.markdown(
            "**Semáforo de lectura territorial:** <span style='color:#6ee7b7;font-weight:700'>verde</span> (≥ 70 % y ≥ 60 % de las variables con "
            "dato dentro de 1σ) = análogo biofísico · <span style='color:#fcd34d;font-weight:700'>ámbar</span> (50–69 %) = afinidad parcial · "
            "<span style='color:#fca5a5;font-weight:700'>rojo</span> (< 50 %) = contraste extremo.", unsafe_allow_html=True)
        with st.expander("Bandas de tolerancia (1σ) calculadas de la base"):
            filas = []
            for c in motor.cols:
                if motor.t[c].notna().any():
                    n, u = VARIABLES.get(c, (c, ""))
                    filas.append({"Variable": n, "σ (1 desv. estándar)": round(float(motor.sigmas[c]), 2), "Rango R": round(float(motor.rangos[c]), 1),
                                  "Unidad": u + (" (escala log1p)" if c in ("pop_density_km2", "waste_sites_10km", "river_discharge_m3s") else "")})
            st.dataframe(pd.DataFrame(filas), hide_index=True, width="stretch")
    with der, st.container(border=True):
        st.markdown('<div class="panel-title">📑 Trazabilidad del data kit y licencias</div>', unsafe_allow_html=True)
        st.markdown(tabla_fuentes_html(), unsafe_allow_html=True)
        st.caption("Cada archivo derivado lleva su ficha (fuente, versión, fecha, procesamiento, sha256) en `datos/**/*.metadata.json` y en "
                   "`datos/derived/registro_derivados.csv`. Las licencias y términos marcados como «sin verificar» deben revisarse antes de publicar derivados.")
