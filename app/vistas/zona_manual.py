"""Menú 2: dibujar una zona a mano. Al cerrar el polígono se lanza solo el análisis de todas las capas
(terreno, suelo, bosque, agua, atmósfera) y se muestra por pestañas; luego se compara con zonas afines."""
import json

import folium
import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from folium.plugins import Draw
from plotly.subplots import make_subplots
from pyproj import Geod
from shapely import contains_xy
from shapely.geometry import shape
from shapely.validation import make_valid
from streamlit_folium import st_folium

from ambientia import errores
from ambientia.features import capas, estatico, raster
from grafico3d import grafico3d
from progreso import Barra
from vistas import escena3d
from ambientia.match.explain import VARIABLES as NOMBRES_VAR
from ambientia.match.explain import legibles, por_que_corto
from comun import (CONFIG_BANDERA, ISO2, PAISES, url_bandera, SEPARACION_KM, comparacion_explicada, localidades_geonames, mapa_candidatas, radar, tabla_ranking)

GEOD = Geod(ellps="WGS84")
CAPAS = {"terreno": ("Terreno (cobertura y relieve)", "ESA WorldCover 2021 + Copernicus DEM GLO-30 (AWS)"),
         "suelo": ("Suelo (propiedades)", "SoilGrids 2.0 · maps.isric.org (WCS)"),
         "bosque": ("Bosque (cobertura y pérdida)", "Hansen GFC v1.13 (Google Cloud Storage)"),
         "agua": ("Agua superficial", "JRC Global Surface Water v1.4 (Google Cloud Storage)"),
         "atmosfera": ("Atmósfera (clima)", "NASA POWER 1991–2020 · power.larc.nasa.gov"),
         "caudal": ("Hidrología (caudal del río)", "GloFAS v4 · Open-Meteo Flood API (flood-api.open-meteo.com)")}
MESES = ["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"]


def _mapa(centro, zoom, zona=None):
    m = folium.Map(location=centro, zoom_start=zoom, tiles=None, control_scale=True)
    folium.TileLayer("OpenStreetMap", name="Calles").add_to(m)
    folium.TileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
                     attr="Esri World Imagery", name="Satélite").add_to(m)
    Draw(draw_options={"polygon": {"allowIntersection": False, "showArea": True, "shapeOptions": {"color": "#d62728"}},
                       "rectangle": {"shapeOptions": {"color": "#d62728"}}, "polyline": False, "circle": False,
                       "marker": False, "circlemarker": False}, edit_options={"edit": False, "remove": False}).add_to(m)
    if zona:       # la zona ya dibujada se vuelve a mostrar (p. ej. al volver de otra pestaña); se borra con el botón «Borrar zona»
        pts = [(y, x) for x, y in zona[0]]
        folium.Polygon(pts, color="#d62728", weight=3, fill=True, fill_opacity=0.18, tooltip="Tu zona dibujada").add_to(m)
        m.fit_bounds([[min(p[0] for p in pts), min(p[1] for p in pts)], [max(p[0] for p in pts), max(p[1] for p in pts)]], padding=(30, 30))
    folium.LayerControl(collapsed=True).add_to(m)
    return m


CAPA_COLS = {"terreno": ["tree_pct", "crop_pct", "grass_pct", "urban_pct", "elevation_m", "slope_deg"],
             "suelo": ["soil_clay_pct", "soil_sand_pct", "soil_soc_gkg", "soil_ph"], "bosque": ["forest_loss_pct"],
             "agua": ["surface_water_pct"], "atmosfera": ["precip_anual_mm", "tmean_c", "tmin_c", "tmax_c", "pet_mm"],
             "caudal": ["river_discharge_m3s", "river_discharge_cv"]}


def _error(res, capa):
    r = res.get(capa)
    if r is None:
        st.info("Capa no ejecutada.")
        return True
    if not r["ok"]:
        if r.get("sin_servicio"):
            st.warning(f"📡 No se pudo consultar esta capa en vivo. {errores.limpiar_texto(r['error'])} "
                       "La app usa los datos precargados de las localidades cercanas mientras tanto.")
        else:
            st.warning(f"⚠️ {errores.limpiar_texto(r['error'], 220)}")
        if r.get("error_tecnico"):
            with st.expander("Detalle técnico"):
                st.code(r["error_tecnico"])
        z = st.session_state.get("respaldo_est")
        vals = {c: z["medias"].get(c) for c in CAPA_COLS.get(capa, [])} if z and z.get("modo") != "ninguna" else {}
        vals = {c: v for c, v in vals.items() if v is not None}
        if vals:
            donde = "dentro de la zona" if z["modo"] == "dentro" else "más cercanas a la zona"
            st.info(f"📦 **Valores precargados aproximados** (promedio de {len(z['sel'])} localidad(es) {donde}). "
                    "Son históricos y regionales, no los de la zona exacta.")
            st.dataframe(pd.DataFrame([{"Variable": NOMBRES_VAR.get(c, (c, ""))[0], "Valor": round(v, 2), "Unidad": NOMBRES_VAR.get(c, ("", ""))[1]}
                                       for c, v in vals.items()]), hide_index=True, width="stretch")
        else:
            st.caption("No hay valores precargados para esta capa en las localidades cercanas.")
        return True
    return False


def _tab_resumen(res, poly, area_km2, perim_km, c):
    a, b, c3 = st.columns(3)
    a.metric("Área", f"{area_km2:,.1f} km²")
    b.metric("Perímetro", f"{perim_km:,.1f} km")
    c3.metric("Centroide", f"{c.y:.3f}, {c.x:.3f}")
    st.markdown("**Estado de las capas**")
    filas = []
    for k, (nom, fuente) in CAPAS.items():
        r = res.get(k, {"ok": False, "error": "no ejecutada", "seg": 0})
        filas.append({"Capa": nom, "Fuente": fuente, "Estado": "✅ lista" if r["ok"] else "❌ sin datos",
                      "Tiempo (s)": r["seg"], "Detalle": "" if r["ok"] else errores.limpiar_texto(r["error"], 110)})
    st.dataframe(pd.DataFrame(filas), hide_index=True, width="stretch")
    t = res.get("terreno")
    if t and t["ok"]:
        d = t["datos"]
        e1, e2, e3, e4 = st.columns(4)
        if "elevation_m" in d:
            e1.metric("Elevación media", f"{d['elevation_m']:.0f} m")
            e2.metric("Mínima – máxima", f"{d['elev_min']:.0f} – {d['elev_max']:.0f} m")
            e3.metric("Rango p5–p95", f"{d['elev_p5']:.0f} – {d['elev_p95']:.0f} m")
            e4.metric("Pendiente media (~200 m)", f"{d['slope_deg']:.1f}°" if d["slope_deg"] == d["slope_deg"] else "—")
    loc = localidades_geonames()
    if not loc.empty:
        dentro = loc[contains_xy(poly, loc["longitud"].values, loc["latitud"].values)]
        p1, p2 = st.columns(2)
        p1.metric("Localidades GeoNames dentro", len(dentro))
        p2.metric("Población GeoNames (suma)", f"{int(dentro['poblacion_geonames'].sum()):,}")
        if len(dentro):
            st.dataframe(dentro.sort_values("poblacion_geonames", ascending=False).head(10)
                         .rename(columns={"nombre": "Localidad", "poblacion_geonames": "Población (GeoNames)",
                                          "latitud": "Lat", "longitud": "Lon", "pais_iso2": "País"}),
                         hide_index=True, width="stretch")
        st.caption("Población = suma de las localidades de GeoNames dentro del polígono (indicio, no censo). "
                   "La capa GHSL (población y superficie construida en grilla) aún no está incorporada.")


def _tab_suelo(res):
    t = res.get("terreno")
    if t and t["ok"] and "clases_pct" in t["datos"]:
        cl = pd.DataFrame([{"Clase": raster.WC_CLASES.get(k, (str(k), "#999"))[0], "%": v,
                            "color": raster.WC_CLASES.get(k, (str(k), "#999"))[1]}
                           for k, v in sorted(t["datos"]["clases_pct"].items(), key=lambda x: -x[1])])
        fig = go.Figure(go.Bar(x=cl["%"], y=cl["Clase"], orientation="h", marker_color=cl["color"]))
        fig.update_layout(height=300, margin=dict(l=0, r=10, t=30, b=0), title="Cobertura del suelo (ESA WorldCover 2021)",
                          yaxis=dict(autorange="reversed"), xaxis_title="% de la zona")
        st.plotly_chart(fig, width="stretch")
    st.markdown("**Propiedades del suelo (0–5 cm)**")
    if _error(res, "suelo"):
        return
    d = res["suelo"]["datos"]
    p = d["props"]
    valida = np.nanmax([v["valida_frac"] for v in p.values()])
    m = st.columns(6)
    m[0].metric("Textura (USDA)", d["textura_usda"] or "—")
    for col, v in zip(m[1:], ("clay", "sand", "silt", "soc", "phh2o")):
        x = p[v]
        col.metric(f"{x['nombre']} ({x['unidad']})", "—" if x["media"] is None else f"{x['media']:.1f}")
    filas = [{"Propiedad": x["nombre"], "Unidad": x["unidad"], "Media": None if x["media"] is None else round(x["media"], 1),
              "p5": None if x["p5"] is None else round(x["p5"], 1), "p95": None if x["p95"] is None else round(x["p95"], 1),
              "% de la zona con dato": round(x["valida_frac"] * 100)} for x in p.values()]
    st.dataframe(pd.DataFrame(filas), hide_index=True, width="stretch")
    if p["clay"]["media"] is not None and p["sand"]["media"] is not None and p["silt"]["media"] is not None:
        fig = go.Figure()
        for v, col in (("sand", "#e8c07d"), ("silt", "#a39e8f"), ("clay", "#b5651d")):
            fig.add_trace(go.Bar(y=["Composición"], x=[p[v]["media"]], name=p[v]["nombre"], orientation="h", marker_color=col))
        fig.update_layout(barmode="stack", height=140, margin=dict(l=0, r=0, t=10, b=0), xaxis_title="% (media de la zona)")
        st.plotly_chart(fig, width="stretch")
    if valida < 0.5:
        st.warning(f"Solo ~{valida * 100:.0f} % de la zona tiene dato de suelo (el resto es urbano, agua u otra superficie sin "
                   "predicción). Interpreta las medias con cautela.")
    st.caption(d["fuente"] + " El valor 0 se trató como «sin dato» (inferencia: la documentación consultada no define el nodata). "
               "La clase USDA se calcula sobre las medias de la zona.")


VARS_ATM = {"Humedad relativa (%)": ("hr_pct", "hr_pct", "%"), "Temperatura media (°C)": ("t_media_c", "tmean_c", "°C"),
            "Punto de rocío (°C)": ("t_rocio_c", "t_rocio_c", "°C"), "Nubosidad (%)": ("nubosidad_pct", "nubosidad_pct", "%"),
            "Radiación solar (MJ/m²/día)": ("radiacion_mj_m2_dia", "radiacion_mj_m2_dia", "MJ/m²/día"),
            "Viento a 10 m (m/s)": ("viento_ms", "viento_ms", "m/s"), "Presión (kPa)": ("presion_kpa", "presion_kpa", "kPa")}


def _analisis_atmosferico(clima, pz):
    """Análisis por variable atmosférica: ciclo anual, valor medio y —para temperatura y humedad— perfil con la altitud de la zona."""
    st.markdown("##### 🌦️ Análisis por variable atmosférica")
    nom = st.selectbox("Variable", list(VARS_ATM), key="atm3d_var")
    mcol, acol, u = VARS_ATM[nom]
    serie = np.asarray(clima["mensual"][mcol], float)
    anual = float(clima["anual"][acol])
    a, b, c = st.columns(3)
    a.metric("Media anual", f"{anual:.1f} {u}")
    b.metric("Mes más alto", f"{MESES[int(np.nanargmax(serie))]} · {np.nanmax(serie):.1f} {u}")
    c.metric("Mes más bajo", f"{MESES[int(np.nanargmin(serie))]} · {np.nanmin(serie):.1f} {u}")
    g1, g2 = st.columns(2)
    f = go.Figure(go.Scatter(x=MESES, y=serie, mode="lines+markers", line=dict(color="#38bdf8")))
    f.update_layout(height=280, margin=dict(l=0, r=0, t=30, b=0), title=f"{nom}: ciclo anual (NASA POWER, 1991–2020)", yaxis_title=u)
    g1.plotly_chart(f, width="stretch")
    if mcol in ("hr_pct", "t_media_c"):
        dem = pz["grids"]["dem"][pz["grids"]["mask"]]
        dem = dem[np.isfinite(dem)]
        if dem.size:
            zs = np.linspace(float(dem.min()), float(dem.max()), 40)
            var = "humedad" if mcol == "hr_pct" else "temperatura"
            f2 = go.Figure()
            for mes_, col in (("Anual", "#e5e7eb"), ("Ene", "#60a5fa"), ("Jul", "#f59e0b")):
                f2.add_trace(go.Scatter(x=escena3d.campo_atmosferico(clima, zs, var, mes_), y=zs, mode="lines", name=mes_, line=dict(color=col)))
            f2.update_layout(height=280, margin=dict(l=0, r=0, t=30, b=0), xaxis_title=u, yaxis_title="Altura (m)",
                             title=f"{nom} estimada según la altura de tu zona", legend=dict(orientation="h", y=-0.3))
            g2.plotly_chart(f2, width="stretch")
            st.caption("Estimación física simple: valor de la celda del modelo corregido por altura con gradientes estándar (temperatura −6,5 °C/km; "
                       "punto de rocío −1,8 °C/km; humedad por la fórmula de Magnus). Muestra el patrón vertical, no una medición.")
    else:
        g2.info("Esta variable se muestra como valor regional de la celda del modelo (no se corrige por altura).")


def _tab_3d(res, poly):
    if _error(res, "terreno") or "elevation_m" not in res["terreno"]["datos"]:
        return
    pz = res["terreno"]["datos"]
    visibles = st.multiselect("Capas visibles — activa o desactiva las que quieras ver", escena3d.OPCIONES,
                              default=escena3d.POR_DEFECTO, key="capas3d")
    a, b, c = st.columns(3)
    exag = a.slider("Exageración vertical", 1.0, 10.0, 2.0, 0.5, help="Solo visual: estira la altura del relieve.")
    color = b.selectbox("Color del relieve", escena3d.COLOR_MODOS, key="color3d",
                        help="Además de elevación, cobertura y pendiente, puedes colorear por la temperatura o la humedad estimadas según la altitud.")
    solo = c.checkbox("Solo la zona (ocultar el entorno)", False)

    clima = res["atmosfera"]["datos"] if res.get("atmosfera", {}).get("ok") else None
    mes = "Anual"
    if color.startswith(("Temperatura", "Humedad")) or any(o in visibles for o in ("☁️ Nubes", "🌧️ Lluvia", "☀️ Sol")):
        mes = st.select_slider("Mes del clima que se dibuja", options=escena3d.MESES, value="Anual", key="mes3d")

    loc = localidades_geonames()
    loc = loc[contains_xy(poly, loc["longitud"].values, loc["latitud"].values)] if not loc.empty else loc
    fig, info = escena3d.figura(pz, poly, visibles, color, exag, solo, clima, mes, loc)
    for aviso in info["avisos"]:
        st.info(aviso)
    grafico3d(fig, info.get("lluvia"), alto=700, key="fig3d")
    if info.get("lluvia"):
        st.caption("🌧️ Las gotas caen en animación continua (su cantidad escala con la lluvia del mes elegido). Es ilustrativo, no una simulación.")
    if info.get("campo"):
        st.markdown("**" + info["campo"] + "**")
    if info.get("atmosfera"):
        st.markdown("**Atmósfera dibujada · " + info["atmosfera"] + "**")
        st.caption("Representación ilustrativa: la cobertura de nubes, la cantidad de gotas y el tamaño del sol escalan con valores de "
                   "NASA POWER (reanálisis regional, celdas de ~50 km); no es una simulación meteorológica ni un pronóstico.")
    st.caption("Relieve: Copernicus DEM GLO-30. Cobertura: ESA WorldCover 2021. También puedes ocultar capas haciendo clic en la leyenda del gráfico. "
               "Arrastra para girar, rueda para acercar.")
    if clima is not None:
        _analisis_atmosferico(clima, pz)
    else:
        st.info("El análisis atmosférico no está disponible: la capa de atmósfera no se pudo obtener.")


def _tab_agua_bosque(res):
    c1, c2 = st.columns(2)
    with c1:
        st.markdown("**💧 Agua superficial (JRC, 1984–2021)**")
        if not _error(res, "agua"):
            d = res["agua"]["datos"]
            m1, m2 = st.columns(2)
            m1.metric("Ocurrencia media de agua", f"{d['ocurrencia_media_pct']:.2f} %")
            m2.metric("Con agua alguna vez (% zona)", f"{d['con_agua_alguna_vez_pct']:.2f} %")
            m3, m4 = st.columns(2)
            m3.metric("Agua frecuente ≥50 % (% zona)", f"{d['agua_frecuente_pct']:.2f} %")
            m4.metric("Agua casi permanente ≥90 %", f"{d['agua_permanente_ha']:.1f} ha")
            st.caption(d["fuente"])
    with c2:
        st.markdown("**🌳 Bosque (Hansen GFC)**")
        if not _error(res, "bosque"):
            d = res["bosque"]["datos"]
            m1, m2 = st.columns(2)
            m1.metric("Cobertura arbórea 2000 (media)", f"{d['cobertura_arborea_2000_pct']:.1f} %")
            m2.metric("≥30 % de árboles en 2000 (% zona)", f"{d['area_con_arboles_2000_pct']:.1f} %")
            m3, m4 = st.columns(2)
            m3.metric("Pérdida 2001–2025 (% zona)", f"{d['perdida_pct']:.2f} %")
            m4.metric("Pérdida (ha)", f"{d['perdida_ha']:.1f}")
            st.caption(d["fuente"] + " La pérdida de cobertura arbórea no equivale a deforestación permanente.")
    if res.get("bosque", {}).get("ok") and res["bosque"]["datos"]["perdida_por_anio_ha"]:
        py = res["bosque"]["datos"]["perdida_por_anio_ha"]
        fig = go.Figure(go.Bar(x=list(py), y=list(py.values()), marker_color="#8c564b"))
        fig.update_layout(height=280, margin=dict(l=0, r=0, t=30, b=0), title="Pérdida de cobertura arbórea por año (ha)",
                          xaxis_title="Año", yaxis_title="ha")
        st.plotly_chart(fig, width="stretch")


def _bloque_caudal(res, poly, estatico_medias=None):
    """Hidrología de la zona: caudal del río (GloFAS vía Open-Meteo), régimen anual a demanda y ajustes manuales para explorar."""
    st.markdown("---")
    st.markdown("**🌊 Caudal del río y ajustes hidrológicos**")
    if estatico_medias is not None:
        q, cv = estatico_medias.get("river_discharge_m3s"), estatico_medias.get("river_discharge_cv")
        a, b = st.columns(2)
        a.metric("Caudal medio (m³/s) · promedio de localidades", "desconocido" if q is None else f"{q:,.1f}")
        b.metric("Variabilidad estacional", "desconocida" if cv is None else f"{cv:.2f}")
        st.caption("Modo estático: promedio de las localidades precargadas. El régimen anual de 12 meses requiere datos dinámicos.")
    elif not _error(res, "caudal"):
        d = res["caudal"]["datos"]
        a, b, c3 = st.columns(3)
        a.metric("Caudal medio (m³/s)", "desconocido" if not np.isfinite(d["river_discharge_m3s"]) else f"{d['river_discharge_m3s']:,.1f}")
        b.metric("Variabilidad estacional", "desconocida" if not np.isfinite(d["river_discharge_cv"]) else f"{d['river_discharge_cv']:.2f}",
                 help="Coeficiente de variación entre 4 ventanas de 14 días (feb, may, ago, nov): alto = río muy estacional.")
        c3.metric("Celda de la API", f"{d['celda'][0]:.2f}, {d['celda'][1]:.2f}")
        f = go.Figure(go.Bar(x=["Feb", "May", "Ago", "Nov"], y=d["ventanas_m3s"], marker_color="#38bdf8"))
        f.update_layout(height=240, margin=dict(l=0, r=0, t=30, b=0), title=f"Caudal medio de 14 días por trimestre ({d['anio']})", yaxis_title="m³/s")
        st.plotly_chart(f, width="stretch")
        st.caption(d["fuente"] + " Con celdas de ~5 km, el río modelado puede no ser el que pasa por tu zona (la documentación lo advierte).")
        ss = st.session_state
        kreg = "regimen::" + json.dumps(ss["zona_coords"])
        if st.button("📈 Ver régimen anual (12 meses) — consulta más llamadas a la API", key="btn_regimen"):
            from ambientia.features import caudal as _cau
            try:
                ss[kreg] = _cau.regimen_anual(d["lat"], d["lon"])
            except Exception as e:  # noqa: BLE001
                st.warning(f"No se pudo obtener el régimen anual. {errores.amable(e)}")
        if kreg in ss:
            r = ss[kreg]
            f2 = go.Figure(go.Bar(x=MESES, y=r["mensual_m3s"], marker_color="#0ea5e9"))
            f2.update_layout(height=280, margin=dict(l=0, r=0, t=30, b=0), title=f"Régimen mensual del caudal ({r['anio']}, celda {r['celda'][0]:.2f}, {r['celda'][1]:.2f})",
                             yaxis_title="m³/s")
            st.plotly_chart(f2, width="stretch")
            st.caption(f"Año {r['anio']}: media {r['media_m3s']:,.1f} m³/s · mínimo {r['min_m3s']:,.1f} · máximo {r['max_m3s']:,.1f} ({r['n_dias']} días).")
    st.markdown("**Ajustes para explorar** (ejercicio de sensibilidad: cambian el perfil de tu zona al buscar zonas similares)")
    x1, x2 = st.columns(2)
    x1.slider("💧 Caudal ΔQ (%)", -50, 100, 0, 10, key="zona_dq", help="Multiplica el caudal medio de tu zona al compararla.")
    x2.slider("🌊 Agua superficial ΔAgua (puntos)", -5, 10, 0, 1, key="zona_dagua", help="Suma puntos a la ocurrencia de agua superficial de tu zona al compararla.")
    if st.session_state.get("zona_dq") or st.session_state.get("zona_dagua"):
        st.info("⚡ Ajustes activos: la sección «Zonas similares» usa tu zona con estos cambios. Ponlos en 0 para volver a los datos reales.")


def _tab_atmosfera(res):
    if _error(res, "atmosfera"):
        return
    cl = res["atmosfera"]["datos"]
    an, mm = cl["anual"], cl["mensual"]
    r1 = st.columns(6)
    r1[0].metric("Precip. anual (mm)", f"{an['precip_anual_mm']:.0f}")
    r1[1].metric("Temp. media (°C)", f"{an['tmean_c']:.1f}")
    r1[2].metric("Temp. mín. media (°C)", f"{an['tmin_c']:.1f}")
    r1[3].metric("Temp. máx. media (°C)", f"{an['tmax_c']:.1f}")
    r1[4].metric("ET0 estimada (mm/año)", f"{an['pet_mm']:.0f}")
    r1[5].metric("Humedad relativa (%)", f"{an['hr_pct']:.0f}")
    r2 = st.columns(6)
    r2[0].metric("Radiación (MJ/m²/día)", f"{an['radiacion_mj_m2_dia']:.1f}")
    r2[1].metric("Presión (kPa)", f"{an['presion_kpa']:.1f}")
    r2[2].metric("Nubosidad (%)", f"{an['nubosidad_pct']:.0f}")
    r2[3].metric("Viento 10 m (m/s)", f"{an['viento_ms']:.1f}")
    r2[4].metric("Dirección viento (°)", f"{an['dir_viento_deg']:.0f}")
    r2[5].metric("Rocío °C · hum. esp. g/kg", f"{an['t_rocio_c']:.1f} · {an['humedad_esp_gkg']:.1f}")

    fig = make_subplots(specs=[[{"secondary_y": True}]])
    fig.add_trace(go.Bar(x=MESES, y=mm["precip_mm"], name="Precipitación (mm)", marker_color="#4c78a8"), secondary_y=False)
    for col, nom, color, dash in (("t_media_c", "Temp. media", "#e45756", None), ("t_max_c", "Temp. máx. media", "#f58518", "dot"),
                                  ("t_min_c", "Temp. mín. media", "#72b7b2", "dot")):
        fig.add_trace(go.Scatter(x=MESES, y=mm[col], name=nom, line=dict(color=color, dash=dash)), secondary_y=True)
    fig.update_layout(height=340, margin=dict(l=0, r=0, t=30, b=0), title="Climograma mensual", legend=dict(orientation="h", y=-0.2))
    fig.update_yaxes(title_text="mm", secondary_y=False)
    fig.update_yaxes(title_text="°C", secondary_y=True)
    st.plotly_chart(fig, width="stretch")

    g1, g2 = st.columns(2)
    with g1:
        f = make_subplots(specs=[[{"secondary_y": True}]])
        f.add_trace(go.Bar(x=MESES, y=mm["radiacion_mj_m2_dia"], name="Radiación (MJ/m²/día)", marker_color="#f2c14e"), secondary_y=False)
        f.add_trace(go.Scatter(x=MESES, y=mm["nubosidad_pct"], name="Nubosidad (%)", line=dict(color="#7f7f7f")), secondary_y=True)
        f.update_layout(height=300, margin=dict(l=0, r=0, t=30, b=0), title="Radiación solar y nubosidad", legend=dict(orientation="h", y=-0.25))
        st.plotly_chart(f, width="stretch")
        f = make_subplots(specs=[[{"secondary_y": True}]])
        f.add_trace(go.Scatter(x=MESES, y=mm["hr_pct"], name="Humedad relativa (%)", line=dict(color="#1f77b4")), secondary_y=False)
        f.add_trace(go.Scatter(x=MESES, y=mm["t_rocio_c"], name="Punto de rocío (°C)", line=dict(color="#17becf", dash="dot")), secondary_y=True)
        f.update_layout(height=300, margin=dict(l=0, r=0, t=30, b=0), title="Humedad", legend=dict(orientation="h", y=-0.25))
        st.plotly_chart(f, width="stretch")
    with g2:
        f = make_subplots(specs=[[{"secondary_y": True}]])
        f.add_trace(go.Bar(x=MESES, y=mm["viento_ms"], name="Viento (m/s)", marker_color="#9ecae1"), secondary_y=False)
        f.add_trace(go.Scatter(x=MESES, y=mm["dir_viento_deg"], name="Dirección (°)", mode="markers", marker=dict(color="#d62728", size=8)),
                    secondary_y=True)
        f.update_yaxes(range=[0, 360], secondary_y=True)
        f.update_layout(height=300, margin=dict(l=0, r=0, t=30, b=0), title="Viento a 10 m", legend=dict(orientation="h", y=-0.25))
        st.plotly_chart(f, width="stretch")
        f = go.Figure(go.Scatter(x=MESES, y=mm["presion_kpa"], line=dict(color="#2ca02c")))
        f.update_layout(height=300, margin=dict(l=0, r=0, t=30, b=0), title="Presión superficial (kPa)")
        st.plotly_chart(f, width="stretch")
    st.caption(f"Fuente: {cl['fuente']}. Celdas usadas: {cl['n_celdas']} {cl['celdas']}; elevación media de las celdas del modelo "
               f"{cl['elevacion_celda_m']:.0f} m (la de tu zona puede ser muy distinta: en montaña la temperatura de la celda no es la del "
               "lugar). ET0 es una estimación Hargreaves-Samani, no un dato de la fuente. Dirección del viento: la definición oficial de la "
               "fuente no indica si es «desde» o «hacia» (por eso no se traduce a puntos cardinales). Reanálisis regional, no estaciones.")


def _con_ajustes_hidro(fila: dict) -> dict:
    """Aplica a la zona los ajustes manuales de hidrología (sliders de la pestaña «Agua y bosque»): es un ejercicio de sensibilidad."""
    ss = st.session_state
    dq, da = ss.get("zona_dq", 0), ss.get("zona_dagua", 0)
    f = dict(fila)
    if dq and f.get("river_discharge_m3s") is not None:
        f["river_discharge_m3s"] = max(0.0, f["river_discharge_m3s"] * (1 + dq / 100.0))
    if da and f.get("surface_water_pct") is not None:
        f["surface_water_pct"] = min(100.0, max(0.0, f["surface_water_pct"] + da))
    return f


def _fila_dinamica(res, c) -> dict:
    """Perfil de la zona dibujada con las columnas que también tiene la base (lo desconocido no se incluye)."""
    fila = {"lat": c.y, "lon": c.x}
    t = res.get("terreno")
    if t and t["ok"]:
        fila.update({k: t["datos"][k] for k in ("tree_pct", "crop_pct", "grass_pct", "urban_pct", "elevation_m", "slope_deg")
                     if k in t["datos"]})
    a = res.get("atmosfera")
    if a and a["ok"]:
        fila.update({k: v for k, v in a["datos"]["anual"].items() if k in ("precip_anual_mm", "tmean_c", "tmin_c", "tmax_c", "pet_mm")})
    if res.get("suelo", {}).get("ok"):
        pr = res["suelo"]["datos"]["props"]
        for col, v in (("soil_clay_pct", "clay"), ("soil_sand_pct", "sand"), ("soil_soc_gkg", "soc"), ("soil_ph", "phh2o")):
            if pr[v]["media"] is not None:
                fila[col] = pr[v]["media"]
    if res.get("agua", {}).get("ok"):
        fila["surface_water_pct"] = res["agua"]["datos"]["ocurrencia_media_pct"]
    if res.get("caudal", {}).get("ok"):
        q = res["caudal"]["datos"]
        if np.isfinite(q["river_discharge_m3s"]):
            fila["river_discharge_m3s"], fila["river_discharge_cv"] = q["river_discharge_m3s"], q["river_discharge_cv"]
    if res.get("bosque", {}).get("ok"):
        fila["forest_loss_pct"] = res["bosque"]["datos"]["perdida_pct"]
    return _con_ajustes_hidro(fila)


def _tab_afines(res, c, motor, ajustes, aviso_cob):
    fila = _fila_dinamica(res, c)
    m2 = motor.con_zona(fila)
    f1, f2 = st.columns([1, 2])
    k = f1.slider("Cuántas recomendaciones", 3, 10, 5, key="k_zona")
    paises = f2.multiselect("Países a considerar", list(PAISES), default=list(PAISES), format_func=lambda x: PAISES[x])
    rank = m2.ranking("ZONA", k, ajustes, otro_pais=False, paises=paises or None, separacion_km=SEPARACION_KM)
    if rank.empty:
        st.error("No hay candidatas con datos suficientes.")
        return
    q1, q2 = st.columns([3, 2])
    with q1:
        fig, desc = radar(m2, "ZONA", "Zona dibujada")
        st.plotly_chart(fig, width="stretch")
        if desc:
            st.caption("Dimensiones sin dato (desconocidas, no cero): " + ", ".join(desc))
    with q2:
        mapa_candidatas("Zona dibujada", c.y, c.x, rank)
    tabla_ranking(rank, aviso_cob, m2, 'ZONA', ajustes)
    st.subheader("Comparación explicada")
    comparacion_explicada(m2, "ZONA", rank, ajustes, aviso_cob, key="zona")
    st.caption("La zona se compara con las columnas que también tienen las comunidades de la base. Las capas de la zona sin equivalente "
               "en la base (suelo, atmósfera ampliada, bosque y agua mientras no se calculen para las localidades) no influyen aún en el ranking.")



def _hav_km(lat1, lon1, lat2, lon2):
    return 6371.0 * 2 * np.arcsin(np.sqrt(np.sin(np.radians(lat2 - lat1) / 2) ** 2
                                          + np.cos(np.radians(lat1)) * np.cos(np.radians(lat2)) * np.sin(np.radians(lon2 - lon1) / 2) ** 2))


def _seccion_similares(fila, c, poly, motor, ajustes, aviso_cob, perfiles, excluir=None, clave="din"):
    """Zonas parecidas a la dibujada: (A) en los alrededores, (B) en otros países; con las tres vistas de mapa."""
    from mapas3 import tres_mapas

    with st.container(border=True):
        st.markdown("#### 🧭 Zonas similares a la que dibujaste")
        m2 = motor.con_zona(fila)
        dentro = list(perfiles.loc[contains_xy(poly, perfiles["lon"].values, perfiles["lat"].values), "id"])
        rank = m2.ranking("ZONA", 400, ajustes, otro_pais=False, excluir=list(set(dentro) | set(excluir or [])), separacion_km=5)
        if rank.empty:
            st.info("No hay localidades con datos suficientes para comparar con tu zona.")
            return
        rank = rank.assign(dist_km=_hav_km(c.y, c.x, rank["lat"].values, rank["lon"].values))
        d_cerca = perfiles.assign(d=_hav_km(c.y, c.x, perfiles["lat"].values, perfiles["lon"].values)).nsmallest(1, "d")
        iso_zona = str(d_cerca["iso3"].iloc[0]) if len(d_cerca) else "COL"
        r1, r2 = st.columns([2, 1])
        radio = r1.slider("Radio de búsqueda alrededor de tu zona (km)", 25, 400, 150, 25, key=f"radio_{clave}",
                          help="Busca zonas parecidas dentro de esta distancia del centro de tu zona.")
        n_cerca = r2.slider("Cuántas mostrar", 3, 10, 6, key=f"ncerca_{clave}")
        cerca = rank[(rank["dist_km"] <= radio) & (rank["iso3"] == iso_zona)].head(n_cerca)
        lejos = rank[rank["iso3"] != iso_zona].groupby("iso3", sort=False).head(2).sort_values("similitud", ascending=False).head(n_cerca)
        pestanas = st.tabs([f"📍 En los alrededores ({len(cerca)})", f"🌎 En otros países ({len(lejos)})"], key=f"tabs_sim_{clave}")
        elegible = {}
        for tab, df, tit in ((pestanas[0], cerca, "alrededores"), (pestanas[1], lejos, "otros países")):
            with tab:
                if df.empty:
                    st.info("Ninguna localidad con datos suficientes" + (f" a menos de {radio} km." if tit == "alrededores" else "."))
                    continue
                t = df[["nombre", "iso3", "dist_km", "similitud", "cobertura"]].copy()
                t.insert(0, "Bandera", t["iso3"].map(lambda i: url_bandera(i) if i in ISO2 else None))
                t["iso3"] = t["iso3"].map(PAISES).fillna(t["iso3"])
                t["dist_km"] = t["dist_km"].round(0).astype(int)
                t["similitud"] = (t["similitud"] * 100).round(0).astype(int).astype(str) + " %"
                t["cobertura"] = (t["cobertura"] * 100).round(0).astype(int).astype(str) + " %"
                t["Por qué"] = [por_que_corto(m2.comparar("ZONA", i, ajustes)) for i in df["id"]]
                st.dataframe(legibles(t, False), hide_index=True, width="stretch", column_config=CONFIG_BANDERA)
                for r in df.itertuples():
                    elegible[r.id] = f"{r.nombre} ({PAISES.get(r.iso3, r.iso3)}, {r.dist_km:,.0f} km)"
        if not elegible:
            return
        sel = st.selectbox("Ver en los tres mapas", list(elegible), format_func=elegible.get, key=f"sel_sim_{clave}")
        fila_c = m2.perfiles.set_index("id").loc[sel]
        tres_mapas({"nombre": "Zona dibujada", "lat": float(c.y), "lon": float(c.x), "iso3": iso_zona},
                   {"nombre": str(fila_c["nombre"]), "lat": float(fila_c["lat"]), "lon": float(fila_c["lon"]), "iso3": str(fila_c["iso3"])},
                   perfiles)
        st.caption("«Similitud» compara el perfil ambiental de la zona con el de cada localidad (buffer de 10 km): clima, relieve, cobertura y las "
                   "capas disponibles. Es afinidad de perfil, no igualdad: abre la pestaña «Zonas afines» para la explicación variable por variable.")


# ====================================================================== MODO ESTÁTICO
def _fmt(v, f="{:.1f}", unidad=""):
    return "desconocido" if v is None else f.format(v) + unidad


def _render_estatico(poly, area_km2, perim_km, c, cfg, perfiles, motor, ajustes, aviso_cob):
    cols = sorted({x for d in cfg["dimensiones"].values() for x in d["columnas"]} | {"poblacion_geonames"})
    z = estatico.zona_desde_base(poly, perfiles, cols)
    sel, m, nv = z["sel"], z["medias"], z["n_validos"]
    st.success("📦 Modo estático: se usa solo la base precargada. **No se consulta ningún servicio de datos.** "
               "(Los mapas de fondo del dibujo sí se cargan desde OpenStreetMap/Esri.)")
    if z["modo"] == "ninguna":
        st.warning(f"No hay localidades precargadas dentro de la zona ni a menos de {z['radio_km']:.0f} km de su centroide. "
                   "Cambia a datos dinámicos para analizarla con consulta en vivo.")
        return
    if z["modo"] == "cercanas":
        st.info(f"Ninguna localidad cae dentro del polígono: se usan las {len(sel)} más cercanas al centroide "
                f"(a ≤ {z['radio_km']:.0f} km). Es una aproximación más débil.")
    st.caption("Los valores son el **promedio de los perfiles de las localidades seleccionadas** (cada uno resume un buffer de 10 km "
               "alrededor de la localidad, no la zona exacta). Faltantes = desconocido, nunca 0.")

    _seccion_similares(_con_ajustes_hidro({**{k: v for k, v in m.items() if v is not None and k != "poblacion_geonames"}, "lat": c.y, "lon": c.x}),
                       c, poly, motor, ajustes, aviso_cob, perfiles, excluir=list(sel["id"]), clave="est")
    t_res, t_suelo, t_3d, t_agua, t_atm, t_afin = st.tabs(
        ["📊 Resumen", "🌱 Suelo y cobertura", "🏔️ Relieve 3D", "💧 Agua y bosque", "🌦️ Atmósfera", "🔎 Zonas afines"],
        key="tabs_zona_estatica")
    with t_res:
        a, b, c3, d = st.columns(4)
        a.metric("Área", f"{area_km2:,.1f} km²")
        b.metric("Perímetro", f"{perim_km:,.1f} km")
        c3.metric("Centroide", f"{c.y:.3f}, {c.x:.3f}")
        d.metric("Localidades usadas", len(sel))
        pop = sel["poblacion_geonames"] if "poblacion_geonames" in sel else pd.Series(dtype=float)
        st.metric("Población GeoNames (suma)", f"{int(pop.sum()):,}" if pop.notna().any() else "desconocida")
        mostrar = [x for x in ("nombre", "iso3", "poblacion_geonames", "elevation_m", "tmean_c", "precip_anual_mm", "tree_pct", "urban_pct")
                   if x in sel.columns]
        tabla_sel = (sel[mostrar].sort_values("poblacion_geonames", ascending=False) if "poblacion_geonames" in mostrar else sel[mostrar]).round(1)
        st.dataframe(legibles(tabla_sel), hide_index=True, width="stretch")
    with t_suelo:
        cob = {"Árboles": m.get("tree_pct"), "Pastizal/matorral": m.get("grass_pct"), "Cultivo": m.get("crop_pct"),
               "Construido": m.get("urban_pct")}
        if any(v is not None for v in cob.values()):
            fig = go.Figure(go.Bar(x=[v or 0 for v in cob.values()], y=list(cob), orientation="h",
                                   marker_color=["#006400", "#ffff4c", "#f096ff", "#fa0000"]))
            fig.update_layout(height=260, margin=dict(l=0, r=10, t=30, b=0), title="Cobertura del suelo (promedio de las localidades)",
                              yaxis=dict(autorange="reversed"), xaxis_title="%")
            st.plotly_chart(fig, width="stretch")
            st.caption("No incluye agua, humedal ni suelo desnudo (clases no resumidas en la base).")
        sm = st.columns(4)
        for col, (k, nom, u) in zip(sm, (("soil_clay_pct", "Arcilla", "%"), ("soil_sand_pct", "Arena", "%"),
                                         ("soil_soc_gkg", "Carbono orgánico", "g/kg"), ("soil_ph", "pH en agua", ""))):
            col.metric(f"{nom} ({u})" if u else nom, _fmt(m.get(k)))
    with t_3d:
        st.info("El relieve 3D necesita leer el modelo de elevación en vivo: cámbiate a **datos dinámicos** para verlo.")
        e1, e2, e3 = st.columns(3)
        e1.metric("Elevación media (m)", _fmt(m.get("elevation_m"), "{:.0f}"))
        e2.metric("Pendiente media (°)", _fmt(m.get("slope_deg")))
        e3.metric("Rango entre localidades (m)",
                  "—" if "elevation_m" not in sel or sel["elevation_m"].notna().sum() < 2
                  else f"{sel['elevation_m'].min():.0f} – {sel['elevation_m'].max():.0f}")
    with t_agua:
        w1, w2 = st.columns(2)
        w1.metric("Agua superficial, ocurrencia media (%)", _fmt(m.get("surface_water_pct"), "{:.2f}"))
        w2.metric("Pérdida de cobertura arbórea 2001–2025 (% área)", _fmt(m.get("forest_loss_pct"), "{:.2f}"))
        if m.get("surface_water_pct") is None and m.get("forest_loss_pct") is None:
            st.info("Estas capas aún no están precargadas para las localidades. Usa datos dinámicos para calcularlas.")
        _bloque_caudal({}, poly, estatico_medias=m)
    with t_atm:
        a1 = st.columns(5)
        a1[0].metric("Precip. anual (mm)", _fmt(m.get("precip_anual_mm"), "{:.0f}"))
        a1[1].metric("Temp. media (°C)", _fmt(m.get("tmean_c")))
        a1[2].metric("Temp. mín. media (°C)", _fmt(m.get("tmin_c")))
        a1[3].metric("Temp. máx. media (°C)", _fmt(m.get("tmax_c")))
        a1[4].metric("ET0 estimada (mm/año)", _fmt(m.get("pet_mm"), "{:.0f}"))
        st.caption("NASA POWER 1991–2020, celdas de ~50 km, promedio de las localidades. Los gráficos mensuales, radiación, humedad, "
                   "viento y presión requieren datos dinámicos.")
    with t_afin:
        fila = _con_ajustes_hidro({k: v for k, v in m.items() if v is not None and k != "poblacion_geonames"})
        fila.update(lat=c.y, lon=c.x)
        m2 = motor.con_zona(fila)
        f1, f2 = st.columns([1, 2])
        k = f1.slider("Cuántas recomendaciones", 3, 10, 5, key="k_zona_est")
        paises = f2.multiselect("Países a considerar", list(PAISES), default=list(PAISES), format_func=lambda x: PAISES[x],
                                key="paises_est")
        rank = m2.ranking("ZONA", k, ajustes, otro_pais=False, paises=paises or None, excluir=list(sel["id"]), separacion_km=SEPARACION_KM)
        if rank.empty:
            st.error("No hay candidatas con datos suficientes.")
            return
        q1, q2 = st.columns([3, 2])
        with q1:
            fig, desc = radar(m2, "ZONA", "Zona dibujada")
            st.plotly_chart(fig, width="stretch")
            if desc:
                st.caption("Dimensiones sin dato (desconocidas, no cero): " + ", ".join(desc))
        with q2:
            mapa_candidatas("Zona dibujada", c.y, c.x, rank)
        tabla_ranking(rank, aviso_cob, m2, 'ZONA', ajustes)
        st.subheader("Comparación explicada")
        comparacion_explicada(m2, "ZONA", rank, ajustes, aviso_cob, key="zona_est")
        st.caption("Las localidades usadas para describir la zona se excluyen de las candidatas.")



def render(cfg, perfiles, motor, ajustes, conexion):
    aviso_cob = cfg["faltantes"]["cobertura_minima_aviso"]
    ss = st.session_state
    for k, v in (("zona_coords", None), ("mapa_n", 0), ("mapa_centro", [-5.0, -72.0]), ("mapa_zoom", 4),
                 ("analisis", None), ("analisis_key", None)):
        ss.setdefault(k, v)

    dinamico = conexion["efectivo"] == "dinamico"
    st.info(f"Fuente de datos: **{'dinámica (en vivo)' if dinamico else 'estática (precargada)'}** — {conexion['motivo']}. "
            "Puedes cambiarla en «🌐 Conexión y fuente de datos», en la barra lateral.")
    st.subheader("Dibuja una zona en el mapa")
    st.caption("Usa la herramienta de polígono (icono ⬠ a la izquierda del mapa): haz clic para añadir los puntos que quieras y "
               "**cierra la zona haciendo clic otra vez en el primer punto**. También puedes usar el rectángulo. "
               + ("Al cerrarla se lanza **sola** el análisis de todas las capas en vivo." if dinamico
                  else "Modo estático: el análisis usa solo la base precargada."))
    cmap, cbtn = st.columns([5, 1])
    with cbtn:
        if st.button("🗑️ Borrar zona", width="stretch"):
            ss.update(zona_coords=None, analisis=None, analisis_key=None)
            ss["mapa_n"] += 1
            st.rerun()
    out = st_folium(_mapa(ss["mapa_centro"], ss["mapa_zoom"], ss["zona_coords"]), height=480, width=None,
                    key=f"mapa_zona_{ss['mapa_n']}", returned_objects=["all_drawings"])
    if out:
        dib = [f for f in (out.get("all_drawings") or []) if f.get("geometry", {}).get("type") == "Polygon"]
        if dib:
            nuevo = dib[-1]["geometry"]["coordinates"]
            if nuevo != ss["zona_coords"]:
                ss["zona_coords"] = nuevo

    if ss["zona_coords"] is None:
        st.info("Aún no hay zona. Dibuja un polígono para lanzar el análisis.")
        return

    poly = shape({"type": "Polygon", "coordinates": ss["zona_coords"]})
    if not poly.is_valid:
        poly = make_valid(poly)
    area_km2 = abs(GEOD.geometry_area_perimeter(poly)[0]) / 1e6
    perim_km = GEOD.geometry_area_perimeter(poly)[1] / 1e3
    c = poly.centroid
    if area_km2 > 40000:
        st.error(f"La zona es muy grande ({area_km2:,.0f} km²). Dibuja una de menos de 40.000 km².")
        return

    if not dinamico:
        _render_estatico(poly, area_km2, perim_km, c, cfg, perfiles, motor, ajustes, aviso_cob)
        return

    key = json.dumps(ss["zona_coords"])
    if ss["analisis_key"] != key:
        barra = Barra("Analizando las capas de la zona", ["capas"])
        barra.nota("Servicios consultados (se envían las coordenadas de la zona): " + "; ".join(v[1] for v in CAPAS.values()))
        if conexion["caidos"]:
            barra.nota("Sin respuesta ahora (se usarán datos precargados): " + ", ".join(sorted(conexion["caidos"])))

        def listo(nombre, r):
            barra.nota(f"{'✅' if r['ok'] else '❌'} {CAPAS[nombre][0]} — {r['seg']} s" + ("" if r["ok"] else f" · {errores.limpiar_texto(r['error'], 110)}"))

        def tick(estado, hechas, total):
            barra.fijar(sum(estado.values()) / len(estado), f"{hechas} de {total} capas terminadas")

        ss["analisis"] = capas.analizar(poly, on_listo=listo, omitir=conexion["caidos"], on_tick=tick)
        ss["analisis_key"] = key
        barra.fin("análisis de capas completo")
    cols_resp = sorted({c for cs in CAPA_COLS.values() for c in cs})
    ss["respaldo_est"] = estatico.zona_desde_base(poly, perfiles, cols_resp)       # aproximación precargada para capas que fallen
    res = ss["analisis"]
    _seccion_similares(_fila_dinamica(res, c), c, poly, motor, ajustes, aviso_cob, perfiles, clave="din")

    t_res, t_suelo, t_3d, t_agua, t_atm, t_afin = st.tabs(
        ["📊 Resumen", "🌱 Suelo y cobertura", "🏔️ Relieve 3D", "💧 Agua y bosque", "🌦️ Atmósfera", "🔎 Zonas afines"],
        key="tabs_zona_dinamica")      # con clave, la pestaña activa se conserva al cambiar controles
    with t_res:
        _tab_resumen(res, poly, area_km2, perim_km, c)
    with t_suelo:
        _tab_suelo(res)
    with t_3d:
        _tab_3d(res, poly)
    with t_agua:
        _tab_agua_bosque(res)
        _bloque_caudal(res, poly)
    with t_atm:
        _tab_atmosfera(res)
    with t_afin:
        _tab_afines(res, c, motor, ajustes, aviso_cob)
