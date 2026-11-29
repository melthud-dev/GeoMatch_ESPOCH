"""Panel «¿Qué te importa más al comparar?» (pesos por tema), reutilizable en cualquier menú."""
import plotly.graph_objects as go
import streamlit as st

from ambientia.match.explain import nombre_legible
from comun import NOMBRES_DIM, load_config

PERFILES = {
    "Equilibrado (recomendado)": {},
    "Clima primero": {"clima": 2.0},
    "Territorio primero (relieve, suelo, cobertura, agua)": {"relieve": 2.0, "cobertura": 2.0, "suelos": 2.0, "hidrologia": 2.0},
    "Presión humana primero (población, bosque, residuos)": {"exposicion": 2.0, "cambio_cobertura": 2.0, "residuos": 2.0},
    "Personalizado": None,
}
NIVELES = {"No cuenta": 0.0, "Poco": 0.5, "Normal": 1.0, "Mucho": 2.0}


AYUDA = {"surface_water_pct": "Porcentaje de tiempo con agua en el buffer de 10 km (JRC, 1984–2021).",
         "river_discharge_m3s": "Caudal medio del río modelado en la celda de ~5 km (GloFAS v4 vía Open-Meteo, 4 ventanas de 14 días de 2021). "
                                "Puede no coincidir con el río más cercano a la localidad.",
         "river_discharge_cv": "Cuánto cambia el caudal entre estaciones (variación entre las 4 ventanas): alto = río muy estacional.",
         "runoff_mm": "Escorrentía (BasinATLAS): todavía sin fuente cargada."}


def _restablecer_variables():
    for k in [k for k in st.session_state if k.startswith("var_on_")]:
        st.session_state[k] = True


def panel_variables(motor) -> None:
    """Casillas para activar o desactivar variables concretas dentro de cada tema (la hidrología va primero). Lo desactivado no cuenta
    en la comparación y NO se trata como cero; los datos no cambian."""
    cfg = load_config()
    st.markdown("**🔬 Variables dentro de cada tema**")
    st.caption("Activa o desactiva variables concretas. Una variable desactivada deja de contar en el puntaje (no se rellena con 0).")
    orden = ["hidrologia"] + [d for d in cfg["dimensiones"] if d != "hidrologia"]
    for d in orden:
        if d not in cfg["dimensiones"]:
            continue
        st.markdown(f"<span style='font-size:.8rem;color:#94a3b8'>{'💧 ' if d == 'hidrologia' else ''}{NOMBRES_DIM.get(d, d)}</span>", unsafe_allow_html=True)
        for c in cfg["dimensiones"][d]["columnas"]:
            vacia = c not in motor.perfiles.columns or motor.perfiles[c].isna().all()
            bajo_demanda = c.startswith("river_discharge")
            etiqueta = nombre_legible(c, True) + (" · se consulta al activar «Incluir caudal»" if (vacia and bajo_demanda) else " · sin datos aún" if vacia else "")
            st.checkbox(etiqueta, value=True, key=f"var_on_{c}", disabled=bool(vacia and not bajo_demanda), help=AYUDA.get(c))
    st.button("Restablecer variables", on_click=_restablecer_variables, key="btn_reset_vars")


def panel_pesos(motor) -> dict:
    """Dibuja el panel en el contenedor actual y devuelve {tema: multiplicador}."""
    sin_datos = {d for d, v in motor.dims.items() if motor.t[v["columnas"]].isna().all().all()}
    st.caption("Para decidir si dos lugares se parecen, la app mira varios **temas** (clima, relieve, suelo…). Aquí eliges cuánto cuenta "
               "cada uno. **Si no estás seguro, deja «Equilibrado».** No cambia los datos: solo cuánto pesa cada tema en el puntaje.")
    perfil = st.radio("Perfil", list(PERFILES), key="perfil_pesos")
    if PERFILES[perfil] is None:
        ajustes = {}
        for d in motor.dims:
            nivel = st.select_slider(NOMBRES_DIM.get(d, d) + (" (sin datos aún)" if d in sin_datos else ""), options=list(NIVELES),
                                     value="Normal", key=f"w_{d}")
            ajustes[d] = NIVELES[nivel]
    else:
        ajustes = {d: PERFILES[perfil].get(d, 1.0) for d in motor.dims}
    w, topes = motor.pesos_dimension(ajustes)
    w = {d: v for d, v in w.items() if d not in sin_datos and v > 0}
    if w:
        efectivo = motor._normalizar_con_topes(w, {d: topes[d] for d in w})
        orden = sorted(efectivo, key=efectivo.get)
        fig = go.Figure(go.Bar(x=[efectivo[d] * 100 for d in orden], y=[NOMBRES_DIM.get(d, d) for d in orden], orientation="h",
                               marker_color="#10b981", text=[f"{efectivo[d] * 100:.0f} %" for d in orden], textposition="auto"))
        fig.update_layout(height=40 + 28 * len(orden), margin=dict(l=0, r=0, t=24, b=0), title="Peso real (suma 100 %)", xaxis=dict(visible=False),
                          paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)", font_color="#cbd5e1")
        st.plotly_chart(fig, width="stretch")
    if sin_datos:
        st.caption("Sin datos aún en la base (no entran al cálculo): " + ", ".join(NOMBRES_DIM.get(d, d) for d in sorted(sin_datos)) + ".")
    st.caption("Ningún tema puede pesar más de 30 % para que uno solo no decida todo el ranking.")
    st.divider()
    panel_variables(motor)
    return ajustes
