"""AmbientIA · afinidad ambiental entre territorios. Ejecutar: streamlit run app/streamlit_app.py"""
import streamlit as st

st.set_page_config(page_title="AmbientIA · Geo-Match", page_icon="🌎", layout="wide")

import estilo  # noqa: E402   (solo depende de streamlit: la pantalla de carga sale antes de importar lo pesado)

estilo.inyectar()
_sp = estilo.Splash() if "splash_hecho" not in st.session_state else None     # solo al entrar
if _sp:
    _sp.pintar(4, "Cargando librerías")

import importlib  # noqa: E402

try:
    from comun import NOMBRES_DIM, cargar, motor_base, motor_provincias, mtime_perfiles, variables_apagadas  # noqa: E402  (comun añade src/ al sys.path: va primero)
    import conexion  # noqa: E402
    from pesos import panel_pesos  # noqa: E402
except Exception:                       # si falla una importación, la pantalla de carga no debe quedar tapando el error
    if _sp:
        _sp.salir()
    raise


def _vista(nombre: str):
    """Carga una vista solo cuando se usa (zona_manual y prediccion arrastran rasterio, folium y scipy.stats: no se pagan al entrar)."""
    return importlib.import_module(f"vistas.{nombre}")


def principal(splash) -> None:
    ss = st.session_state
    mt = mtime_perfiles()
    if splash:
        conexion.iniciar_sondeo()                               # corre en segundo plano mientras se carga lo demás
        splash.pintar(12, "Leyendo la base de localidades")
    cfg, perfiles, es_demo = cargar(mt)
    if splash:
        splash.pintar(35, "Preparando el motor de similitud")
    motor = motor_base(mt, "gower", variables_apagadas())
    if splash:
        splash.pintar(55, "Preparando las provincias")
    motor_provincias(mt)
    ss["base_lista"] = True

    with st.sidebar:
        menu = st.radio("Menú", ["🃏 Geo-Match de territorios", "✏️ Dibujar y analizar una zona", "📅 Predicción por fecha"],
                        label_visibility="collapsed")
        st.divider()
    if splash:
        splash.pintar(70, "Comprobando los servicios de datos")
    cx = conexion.panel()          # diagnóstico de red + modo efectivo (dinámico / estático) con respaldo automático
    if splash:
        splash.pintar(85, "Armando la interfaz")

    desc = [NOMBRES_DIM.get(d, d) for d, v in motor.dims.items() if motor.t[v["columnas"]].isna().all().all()]
    pills = [("⚠️ datos sintéticos de demostración" if es_demo else f"📦 {len(perfiles):,} localidades reales precargadas", "warn" if es_demo else "ok"),
             ("🌐 datos en vivo" if cx["efectivo"] == "dinamico" else "📦 datos precargados (sin conexión o elegido)", "" if cx["efectivo"] == "dinamico" else "warn")]
    if desc:
        pills.append(("sin datos aún: " + ", ".join(desc), "warn"))
    estilo.hero("Geo-Match biofísico de territorios",
                "Explora pares territoriales como en una app de afinidad: desliza entre ciudades y provincias de América Latina y el Caribe, descubre qué "
                "comparten en clima, relieve, suelo y agua, y compáralas como espejos de transformación humana. Cada dato es trazable y cada match se explica.",
                "Reto 05 · CoAfina 2026", pills)

    if menu.startswith("🃏"):
        _vista("afines").render(cfg, perfiles, cx)
    else:
        with st.sidebar.expander("⚖️ ¿Qué te importa más al comparar?", expanded=False):
            ajustes = panel_pesos(motor)
        if menu.startswith("✏️"):
            _vista("zona_manual").render(cfg, perfiles, motor, ajustes, cx)
        else:
            _vista("prediccion").render(cfg, perfiles, motor, ajustes, cx)


if _sp:                                           # pantalla de carga con porcentaje real y salida con parallax
    try:
        principal(_sp)
    finally:
        _sp.salir()
        st.session_state["splash_hecho"] = True
else:
    principal(None)
