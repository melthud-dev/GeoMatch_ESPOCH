"""Menú 1 · Geo-Match: ¿qué ciudad o provincia de OTRO país se parece a la que elijo, y por qué?

Experiencia de mazo de tarjetas (propuesta del equipo, Indexx.html) sobre el motor de AmbientIA: datos reales calculados y
trazables, índice gaussiano S_bio o Gower, pesos por tema, simulador de escenarios, importación de localidades por CSV,
análisis completo de la tarjeta enfocada y paneles de método y trazabilidad.
"""
import hashlib
import json
from concurrent.futures import ThreadPoolExecutor, as_completed

import numpy as np
import pandas as pd
import streamlit as st

import metodologia
from ambientia import errores
from ambientia.features import caudal, localidad
from ambientia.match import csv_localidades as csvl
from ambientia.match import escenario as esc
from ambientia.match import tarjetas as tj
from ambientia.match.engine import Motor
from comun import (PAISES, bandera, cfg_sin, comparacion_explicada, motor_base, motor_provincias, mtime_perfiles, variables_apagadas)
from mapas3 import hay_adm1, tres_mapas
from estilo import titulo_panel
from mazo import mazo
from pesos import panel_pesos
from progreso import Barra

ALCANCES = {"ALL": "Toda América Latina y el Caribe", "INTL": "Solo cruces internacionales", "LOCAL": "Solo contraste dentro de mi país"}
ORDENES = {"SCORE": "Mayor afinidad primero", "DIST": "Más cercanos primero", "SHUFFLE": "Modo descubrimiento (aleatorio)"}
K_MAZO = 25
POOL_CAUDAL = 60            # candidatas que mejor coinciden (sin caudal) a las que se les consulta el caudal si la persona lo activa
RIO_COLS = ("river_discharge_m3s", "river_discharge_cv")
MAX_FILAS_EN_VIVO = 10


def _reset_sim():
    st.session_state.update(sim_dp=0, sim_dt=0.0, sim_durb=0, sim_dq=0, sim_dagua=0)


def _hex_a_rgb(h: str):
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


def _motor_en_uso(cfg, base: pd.DataFrame, m_ref: Motor, metodo, provincia, dp, dt, durb, origen, extras, mt, dq=0, dagua=0, apagadas=()):
    """Motor sobre la base final (con escenario y/o localidades del CSV). Se cachea en la sesión para no reconstruirlo en cada gesto."""
    sim, ext = esc.hay_escenario(dp, dt, durb, dq, dagua), extras is not None and not provincia
    if not sim and not ext:
        return m_ref
    clave = json.dumps([provincia, metodo, mt, dp, dt, durb, dq, dagua, list(apagadas), origen if sim else "", len(extras) if ext else 0,
                        extras["tmean_c"].sum() if ext else 0], default=str)
    cache = st.session_state.setdefault("_motores_gm", {})
    if clave not in cache:
        if len(cache) > 4:
            cache.clear()
        cache[clave] = Motor(esc.aplicar(base, dp, dt, durb, [origen], dq, dagua), cfg_sin(cfg, apagadas), metodo)
    return cache[clave]


def _panel_csv(cfg, conexion):
    cols = sorted({c for d in cfg["dimensiones"].values() for c in d["columnas"]})
    ss = st.session_state
    st.caption("Sube un CSV con `nombre, lat, lon` (y `iso3` si quieres) y, opcionalmente, columnas del perfil. Lo que falte queda "
               "**desconocido**, nunca 0. Puedes completarlo con datos en vivo.")
    f = st.file_uploader("CSV de localidades", type=["csv", "txt"], key="gm_csv_file", label_visibility="collapsed")
    if f is not None and ss.get("_gm_csv_nombre") != (f.name, f.size):
        try:
            df, avisos = csvl.leer(f.getvalue(), cols)
            ss["gm_csv"], ss["_gm_csv_nombre"], ss["_gm_csv_avisos"] = df, (f.name, f.size), avisos
        except csvl.CsvInvalido as e:
            ss["_gm_csv_avisos"] = [f"❌ {e}"]
            ss.pop("gm_csv", None)
    for a in ss.get("_gm_csv_avisos", []):
        st.warning(a)
    df = ss.get("gm_csv")
    if df is None:
        return
    pend = df[df[cols].isna().all(axis=1)]
    st.success(f"✔ {len(df)} localidad(es) del CSV añadidas a la base de esta sesión ({len(pend)} sin datos ambientales).")
    c1, c2 = st.columns(2)
    en_vivo = conexion["efectivo"] == "dinamico"
    if c1.button("🌐 Completar en vivo", disabled=not en_vivo or pend.empty or len(pend) > MAX_FILAS_EN_VIVO, key="gm_csv_completar",
                 help=f"Consulta WorldCover, Copernicus DEM, NASA POWER, SoilGrids, Hansen y JRC (máx. {MAX_FILAS_EN_VIVO} filas)."):
        barra = Barra("Completando localidades con datos en vivo", ["filas"])
        res, hechas = {}, 0
        with ThreadPoolExecutor(3) as ex:
            futs = {ex.submit(localidad.perfil_localidad, r.lat, r.lon): r.id for r in pend.itertuples()}
            for fu in as_completed(futs):
                i = futs[fu]
                res[i] = fu.result()
                hechas += 1
                barra.fijar(hechas / len(pend), f"{hechas} de {len(pend)} localidades")
        nuevo = df.set_index("id")
        for i, (perfil, errores) in res.items():
            for k, v in perfil.items():
                nuevo.at[i, k] = v
            if errores:
                barra.nota(f"{nuevo.at[i, 'nombre']}: " + "; ".join(f"{k}: {v}" for k, v in errores.items()))
        ss["gm_csv"] = nuevo.reset_index()
        barra.fin("listo")
        st.rerun()
    if c2.button("🗑️ Quitar CSV", key="gm_csv_quitar"):
        for k in ("gm_csv", "_gm_csv_nombre", "_gm_csv_avisos"):
            ss.pop(k, None)
        st.rerun()
    if len(pend) > MAX_FILAS_EN_VIVO:
        st.caption(f"Completar en vivo admite hasta {MAX_FILAS_EN_VIVO} filas sin datos; este CSV tiene {len(pend)}.")


def _con_caudal(cfg, base: pd.DataFrame, m_ref: Motor, metodo, origen, ajustes, alcance, apagadas):
    """Consulta el caudal SOLO para el origen y las candidatas que mejor coinciden (con memoria: no repite llamadas). Devuelve
    (base con caudal, motor con caudal, ids permitidos, resumen) o (base, m_ref, None, None) si no se pudo (se avisa en pantalla)."""
    ss = st.session_state
    motor0 = m_ref if len(base) == len(m_ref.perfiles) else Motor(base, cfg_sin(cfg, apagadas), metodo)
    iso = motor0._orig_idx.loc[origen, "iso3"]
    rank = motor0.ranking(origen, POOL_CAUDAL, ajustes, otro_pais=(alcance == "INTL"), paises=[iso] if alcance == "LOCAL" else None, separacion_km=30.0)
    ids = [origen] + list(rank["id"])
    idx = base.set_index("id")
    celdas = {i: caudal.celda(float(idx.at[i, "lat"]), float(idx.at[i, "lon"])) for i in ids}
    clave = hashlib.md5(json.dumps(sorted(set(celdas.values()))).encode()).hexdigest()
    res = ss.get("_gm_caudal")
    if not res or res["clave"] != clave:
        barra = Barra(f"Consultando caudal de ríos (Open-Meteo, ≈{4 * len(set(celdas.values()))} llamadas como máximo)", ["celdas"])
        r = caudal.consultar_celdas(list(celdas.values()), on_progreso=lambda f, t="": barra.fijar(f, t))
        barra.limpiar()
        res = {"clave": clave, "r": r}
        ss["_gm_caudal"] = res
    r = res["r"]
    if r["error"] is not None:
        st.warning("💧 **No se pudo consultar el caudal de todas las localidades.** " + errores.amable(r["error"], "Open-Meteo Flood API")
                   + " Se compara sin caudal en las que no tienen dato. Puedes reintentar más tarde (lo ya consultado queda guardado).")
        with st.expander("Detalle técnico del error de la API"):
            st.code(errores.limpiar_texto(f"{type(r['error']).__name__}: {r['error']}", 300))
    vals = r["valores"]
    con_dato = [i for i in ids if celdas[i] in vals and np.isfinite(vals[celdas[i]]["river_discharge_m3s"])]
    if origen not in con_dato or len(con_dato) < 6:
        st.info("💧 No hay caudal suficiente para incluirlo en la comparación; se muestra el resultado sin caudal.")
        return base, m_ref, None, None
    b2 = base.copy()
    for c in RIO_COLS:
        b2[c] = np.nan
    pos = {i: n for n, i in enumerate(b2["id"])}
    for i in con_dato:
        for c in RIO_COLS:
            b2.iat[pos[i], b2.columns.get_loc(c)] = vals[celdas[i]][c]
    clave_m = json.dumps([clave, metodo, list(apagadas), len(b2)])
    cm = ss.setdefault("_gm_motor_q", {})
    if clave_m not in cm:
        cm.clear()
        cm[clave_m] = Motor(b2, cfg_sin(cfg, apagadas), metodo)
    return b2, cm[clave_m], set(con_dato) - {origen}, {"n": len(con_dato) - 1, "nuevas": r["nuevas"], "memoria": r["de_memoria"], "fallidas": len(r["fallidas"])}


def render(cfg, perfiles, conexion):
    ss = st.session_state
    mt = mtime_perfiles()
    aviso_cob = cfg["faltantes"]["cobertura_minima_aviso"]
    prov_ok = motor_provincias(mt) is not None
    mapa_slot = st.container()
    izq, der = st.columns([1, 2.15], gap="large")

    # ------------------------------------------------------------ panel izquierdo
    with izq, st.container(border=True):
        titulo_panel("⚙️ 1. Tu territorio base y parámetros")
        nivel = st.radio("Nivel de comparación", ["🏙️ Ciudad / localidad"] + (["🗺️ Provincia / región"] if prov_ok else []), key="gm_nivel")
        provincia = nivel.startswith("🗺️")
        metodo = "gauss" if st.radio("Índice de afinidad", ["Gaussiano S_bio (bandas de tolerancia σ)", "Gower (distancia al rango)"],
                                     key="gm_metodo").startswith("Gauss") else "gower"
        extras = None if provincia else ss.get("gm_csv")
        apagadas = variables_apagadas()
        m_ref = motor_provincias(mt, metodo, apagadas) if provincia else motor_base(mt, metodo, apagadas)
        base = csvl.unir(m_ref.perfiles, extras)
        paises_op = [p for p in PAISES if (base.iso3 == p).any()] + sorted(set(base.iso3) - set(PAISES))
        pais = st.selectbox("📍 País", paises_op, format_func=lambda x: f"{PAISES.get(x, 'Localidades del CSV' if x == 'CSV' else x)} ({x})", key="gm_pais")
        st.markdown(f"{bandera(pais, 16)}<span style='color:#94a3b8;font-size:.85rem'>{PAISES.get(pais, pais)}</span>", unsafe_allow_html=True)
        orden_col = "poblacion_total" if provincia else "poblacion_geonames"
        sub = base[base.iso3 == pais]
        if orden_col in sub:
            sub = sub.sort_values([orden_col, "nombre"], ascending=[False, True])
        if sub.empty:
            st.info("Sin datos para este país.")
            return
        sidx = sub.set_index("id")

        def etq(i):
            r = sidx.loc[i]
            if provincia:
                return f"{r['nombre']} · {int(r['n_localidades'])} localidades"
            p = r.get("poblacion_geonames", float("nan"))
            extra = f", {r['provincia']}" if "provincia" in r and isinstance(r.get("provincia"), str) and r["provincia"] else ""
            return f"{r['nombre']}{extra} ({int(p):,} hab.)" if p == p and p > 0 else f"{r['nombre']}{extra}"

        origen = st.selectbox("🏷️ " + ("Tu provincia base" if provincia else "Tu ciudad / localidad base"), sub["id"], format_func=etq, key="gm_origen")
        o = sidx.loc[origen]
        fm = lambda c, d=0, u="": "—" if c not in o or pd.isna(o[c]) else f"{o[c]:,.{d}f}{u}"
        st.markdown(f'<div class="mini-metrics"><div><span>Temp. media</span><strong>{fm("tmean_c", 1, " °C")}</strong></div>'
                    f'<div><span>Precipitación</span><strong>{fm("precip_anual_mm", 0, " mm")}</strong></div>'
                    f'<div><span>Elevación</span><strong>{fm("elevation_m", 0, " m")}</strong></div></div>', unsafe_allow_html=True)

        en_vivo = conexion["efectivo"] == "dinamico"
        st.checkbox("💧 Incluir caudal de ríos en la comparación", key="gm_usar_caudal", disabled=provincia or not en_vivo,
                    help="Consulta la API de Open-Meteo (GloFAS) solo para tu ciudad y las candidatas que mejor coinciden, no para todas las localidades. "
                         "Usa cupo gratuito (≈4 llamadas por localidad; lo ya consultado se guarda y no se repite).")
        if provincia:
            st.caption("El caudal solo está disponible en el nivel «Ciudad / localidad».")
        elif not en_vivo:
            st.caption("El caudal requiere datos dinámicos (consulta la API de Open-Meteo).")
        elif ss.get("gm_usar_caudal"):
            st.caption("Activado: se consulta el caudal de tu ciudad y de las candidatas que mejor coinciden (lo ya consultado no se repite).")
        else:
            st.caption("Desactivado: no se hace ninguna llamada a la API de caudal.")
        usar_q = bool(ss.get("gm_usar_caudal")) and not provincia and en_vivo
        with st.expander("⚖️ Pesos por tema"):
            ajustes = panel_pesos(m_ref)
        with st.expander("🧪 Simulador de escenarios"):
            st.markdown('<span class="sim-title">Modifica a los candidatos para evaluar resiliencia ante cambio climático o expansión urbana.</span>',
                        unsafe_allow_html=True)
            ss.setdefault("sim_dp", 0), ss.setdefault("sim_dt", 0.0), ss.setdefault("sim_durb", 0)
            dp = st.slider("🌧️ Variación de lluvia ΔP (%)", -40, 40, step=5, key="sim_dp")
            dt = st.slider("🌡️ Calentamiento ΔT (°C)", -2.0, 4.0, step=0.5, key="sim_dt")
            durb = st.slider("🏙️ Expansión urbana ΔUrb (puntos)", -15, 25, step=5, key="sim_durb")
            ss.setdefault("sim_dq", 0), ss.setdefault("sim_dagua", 0)
            dq = st.slider("💧 Caudal del río ΔQ (%)", -50, 100, step=10, key="sim_dq", help="Multiplica el caudal medio de los candidatos.")
            dagua = st.slider("🌊 Agua superficial ΔAgua (puntos)", -5, 10, step=1, key="sim_dagua",
                              help="Suma puntos a la ocurrencia de agua superficial de los candidatos.")
            st.button("Datos reales (0)", on_click=_reset_sim, key="sim_reset")
            st.caption("Es un ejercicio de **sensibilidad**, no una proyección: solo aplica los deltas a los candidatos.")
        with st.expander("📂 Cargar localidades reales (CSV abierto)"):
            _panel_csv(cfg, conexion)

    solo_ids, info_q = None, None
    if usar_q:
        base, m_ref, solo_ids, info_q = _con_caudal(cfg, base, m_ref, metodo, origen, ajustes, ss.get("gm_alcance", "INTL"), apagadas)
    sim = esc.hay_escenario(dp, dt, durb, dq, dagua)
    motor = _motor_en_uso(cfg, base, m_ref, metodo, provincia, dp, dt, durb, origen, extras, mt, dq, dagua, apagadas)

    # ------------------------------------------------------------ mazo
    with der:
        c1, c2, c3 = st.columns([1.5, 1.3, 1])
        alcance = c1.selectbox("🃏 Explorar", list(ALCANCES), index=1, format_func=ALCANCES.get, key="gm_alcance",
                               help="Por defecto solo cruces internacionales: la cercanía geográfica no cuenta como afinidad.")
        orden = c2.selectbox("Orden", list(ORDENES), format_func=ORDENES.get, key="gm_orden")
        c3.markdown(f'<div style="padding-top:1.9rem"><span class="status-pill {"warn" if sim else "ok"}">'
                    f'{"⚡ simulación activa" if sim else "✔ datos reales"}</span></div>', unsafe_allow_html=True)
        if info_q:
            st.caption(f"💧 Caudal incluido: {info_q['n']} candidatas consultadas ({info_q['nuevas']} llamadas nuevas, {info_q['memoria']} desde la memoria). "
                       f"El mazo se limita a las {info_q['n']} que mejor coinciden. Fuente: GloFAS v4 vía Open-Meteo (valor modelado de celdas de ~5 km).")
        sig = hashlib.md5(json.dumps([provincia, metodo, origen, alcance, orden, sorted(ajustes.items()), dp, dt, durb, dq, dagua, list(apagadas),
                                      sorted(solo_ids) if solo_ids else None, len(extras) if extras is not None else 0, mt], default=str).encode()).hexdigest()
        cache = ss.get("_gm_cartas")
        if not cache or cache["sig"] != sig:
            cache = {"sig": sig, "cards": tj.construir(motor, origen, ajustes, K_MAZO, alcance, orden, 0.0 if provincia else 30.0, solo_ids=solo_ids),
                     "saved0": list(ss.get("gm_saved", []))}       # foto de las conexiones SOLO al crear el mazo
            ss["_gm_cartas"] = cache
        cards = cache["cards"]
        # Streamlit identifica el componente por sus argumentos: si cambiaran en cada «conectar» el mazo se reiniciaría.
        # Por eso los argumentos son fijos mientras no cambie `sig`; el recorrido y las conexiones viven en el navegador.
        evento = mazo(cards, str(o["nombre"]), sim, cache["saved0"], sig, key="gm_mazo")
        if evento:
            ss["gm_saved"] = evento.get("saved", [])
        foco = (evento or {}).get("foco")
        ids = [c["id"] for c in cards]
        if foco not in ids:
            foco = ids[0] if ids else None

        if foco:
            with st.container(border=True):
                nom_foco = next(c["nombre"] for c in cards if c["id"] == foco)
                titulo_panel(f"🔍 Análisis completo: {o['nombre']} ↔ {nom_foco}")
                comparacion_explicada(motor, origen, None, ajustes, aviso_cob, key="gm", cand=foco)
        saved = ss.get("gm_saved", [])
        if saved:
            with st.container(border=True):
                titulo_panel(f"💚 Tus conexiones guardadas ({len(saved)})")
                tabla = pd.DataFrame([{"Conexión": s["label"], "Afinidad S_bio (%)": s["score"]} for s in saved])
                st.dataframe(tabla, hide_index=True, width="stretch")
                st.download_button("⬇️ Descargar conexiones (CSV)", tabla.to_csv(index=False).encode("utf-8"), "conexiones_geomatch.csv", "text/csv")

    # ------------------------------------------------------------ mapa (se rellena al conocer la tarjeta enfocada)
    with mapa_slot, st.container(border=True):
        titulo_panel("🗺️ Contexto cartográfico · tres vistas con buffer geodésico de 10 km")
        c = next((x for x in cards if x["id"] == foco), None)
        tres_mapas({"nombre": str(o["nombre"]), "lat": float(o["lat"]), "lon": float(o["lon"]), "iso3": str(o["iso3"])},
                   {"nombre": c["nombre"], "lat": c["lat"], "lon": c["lon"], "iso3": c["iso"]} if c else None, base,
                   _hex_a_rgb(c["triage"]["hex"]) if c else (56, 189, 248))
        st.caption("● verde: tu territorio · ● color del semáforo: candidato · ○ ámbar: buffer de 10 km con el que se calculó cada perfil. "
                   "Izquierda y derecha: el país de cada uno; centro: la conexión entre ambos. "
                   + ("Regiones administrativas (ADM1) dibujadas desde geoBoundaries." if hay_adm1(str(o["iso3"]))
                      else "Polígonos administrativos (ADM1) aún no incorporados: se muestran las localidades de la base."))

    metodologia.panel(motor, metodo)
