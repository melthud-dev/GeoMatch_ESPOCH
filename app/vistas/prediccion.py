"""Menú 3: predicción por fecha para una ciudad o una zona dibujada, con el método y su respaldo científico siempre visibles.

Qué ofrece (y qué NO):
  - Expectativa climática estadística (cualquier fecha): distribución histórica de esa época del año con tendencia. NO es pronóstico.
  - Pronóstico físico numérico (solo los próximos 16 días y solo con conexión): modelo operativo, determinista.
"""
import json
from datetime import date, timedelta

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from pyproj import Geod
from scipy import stats
from shapely.geometry import shape
from shapely.validation import make_valid

from ambientia import errores
from ambientia.features import clima, estatico
from ambientia.match.explain import nombre_legible, por_que_corto
from ambientia.prediccion import analogos
from ambientia.prediccion import estadistica as est
from ambientia.prediccion import fuentes, salida, servicio
from comun import CONFIG_BANDERA, ISO2, PAISES, url_bandera
from progreso import Barra

HOY = pd.Timestamp.now().normalize()
VAR = fuentes.VARIABLES
ETAPAS = ["Serie histórica", "Estadística de la fecha", "Validación fuera de muestra", "Pronóstico físico (si aplica)"]
IDX_ETAPA = {"serie": 0, "estadistica": 1, "validacion": 2, "nwp": 3}


# ------------------------------------------------------------------ selección
def _lugar(perfiles) -> dict | None:
    ss = st.session_state
    tipo = st.radio("¿Dónde?", ["🏙️ Ciudad / localidad", "✏️ Zona dibujada en el mapa"], horizontal=True, key="pred_lugar_tipo")
    if tipo.startswith("🏙️"):
        c1, c2 = st.columns(2)
        pais = c1.selectbox("País", list(PAISES), format_func=lambda x: f"{PAISES[x]} ({x})", key="pred_pais")
        sub = perfiles[perfiles.iso3 == pais]
        if "poblacion_geonames" in sub:
            sub = sub.sort_values(["poblacion_geonames", "nombre"], ascending=[False, True])
        if sub.empty:
            st.info("Sin ciudades para este país en la base cargada.")
            return None
        sidx = sub.set_index("id")

        def etq(i):
            p = sidx.loc[i].get("poblacion_geonames", float("nan"))
            return f"{sidx.loc[i, 'nombre']} ({int(p):,} hab.)" if p == p and p > 0 else f"{sidx.loc[i, 'nombre']}"

        ciudad = c2.selectbox("Ciudad", sub["id"], format_func=etq, key="pred_ciudad")
        r = sidx.loc[ciudad]
        return {"tipo": "locality", "nombre": str(r["nombre"]), "lat": float(r["lat"]), "lon": float(r["lon"]),
                "celdas": [clima.celda(float(r["lat"]), float(r["lon"]))]}
    coords = ss.get("zona_coords")
    if coords is None:
        st.warning("✏️ **Dibuja primero una zona.** Ve al menú **«Dibujar y analizar una zona»**, ciérrala en el mapa y vuelve aquí.")
        return None
    poly = shape({"type": "Polygon", "coordinates": coords})
    poly = poly if poly.is_valid else make_valid(poly)
    c = poly.centroid
    area_km2 = abs(Geod(ellps="WGS84").geometry_area_perimeter(poly)[0]) / 1e6
    st.info(f"📍 **Recuerda:** esta zona es la que dibujaste en **«Dibujar y analizar una zona»** "
            f"({area_km2:,.0f} km², centro {c.y:.3f}, {c.x:.3f}). Para cambiarla, vuelve a ese menú y dibuja otra.")
    return {"tipo": "drawn_zone", "nombre": "Zona dibujada", "lat": c.y, "lon": c.x, "celdas": clima.celdas_en(poly)}


def _fechas() -> list | None:
    c1, c2 = st.columns([1, 2])
    modo = c1.radio("Fechas", ["Un día", "Rango de días"], key="pred_modo_fecha")
    base = (HOY + timedelta(days=30)).date()
    tope = (HOY + timedelta(days=365 * 35)).date()
    if modo == "Un día":
        f = c2.date_input("Fecha a analizar", value=base, min_value=date(1991, 1, 1), max_value=tope, key="pred_fecha")
        return [pd.Timestamp(f)]
    r = c2.date_input("Desde – hasta (máx. 31 días)", value=(base, base + timedelta(days=6)), min_value=date(1991, 1, 1),
                      max_value=tope, key="pred_rango")
    if not isinstance(r, tuple) or len(r) != 2:
        st.info("Elige la fecha de inicio y la de fin.")
        return None
    if (r[1] - r[0]).days > 30:
        st.warning("El rango máximo es de 31 días.")
        return None
    return list(pd.date_range(pd.Timestamp(r[0]), pd.Timestamp(r[1]), freq="D"))


# ------------------------------------------------------------------ gráficos
def _hist_continua(r, unidad, nwp, obs):
    q = r["cuantiles"]
    fig = go.Figure(go.Histogram(x=r["valores"], nbinsx=32, marker_color="#4c78a8", opacity=0.85, name="Historia de esa época"))
    for k, nom, col, dash in (("p10", "p10", "#888", "dot"), ("p50", "mediana", "#1f77b4", "solid"), ("p90", "p90", "#888", "dot")):
        fig.add_vline(x=q[k], line_color=col, line_dash=dash, annotation_text=f"{nom} {q[k]:.1f}", annotation_position="top")
    if nwp is not None:
        fig.add_vline(x=nwp, line_color="#2ca02c", line_width=3, annotation_text=f"pronóstico físico {nwp:.1f}", annotation_position="bottom")
    if obs is not None:
        fig.add_vline(x=obs, line_color="#d62728", line_width=3, annotation_text=f"observado {obs:.1f}", annotation_position="bottom right")
    fig.update_layout(height=320, margin=dict(l=0, r=0, t=30, b=0), xaxis_title=unidad, yaxis_title="días", showlegend=False,
                      title=f"Distribución esperada (ventana de {r['ventana_dias']} días, {r['n_anios']} años)")
    return fig


def _hist_precip(r, nwp, obs):
    fig = go.Figure()
    v = r["valores"]
    v = v[v >= r["umbral_mm"]]
    if v.size:
        fig.add_trace(go.Histogram(x=v, nbinsx=30, histnorm="probability density", marker_color="#4c78a8", opacity=0.8, name="días húmedos"))
        if r["modelo"] == "gamma_sobre_umbral":
            x = np.linspace(r["umbral_mm"], max(v.max(), r["umbral_mm"] + 1), 200)
            fig.add_trace(go.Scatter(x=x, y=stats.gamma.pdf(x - r["umbral_mm"], r["gamma_forma"], scale=r["gamma_escala"]),
                                     mode="lines", line=dict(color="#d62728"), name="Gamma ajustada"))
    if nwp is not None:
        fig.add_vline(x=nwp, line_color="#2ca02c", line_width=3, annotation_text=f"pronóstico físico {nwp:.1f}")
    if obs is not None and obs >= r["umbral_mm"]:
        fig.add_vline(x=obs, line_color="#d62728", line_width=3, annotation_text=f"observado {obs:.1f}")
    fig.update_layout(height=320, margin=dict(l=0, r=0, t=30, b=0), xaxis_title="mm/día (solo días húmedos)", yaxis_title="densidad",
                      title=f"Cantidad de lluvia en días húmedos (ventana de {r['ventana_dias']} días)", legend=dict(orientation="h", y=-0.25))
    return fig


def _tendencia(M, anios, c, w, r, unidad):
    V = M[:, (np.arange(c - w, c + w + 1)) % est.CAL]
    ym = np.nanmean(V, axis=1)
    ok = np.isfinite(ym)
    fig = go.Figure(go.Scatter(x=anios[ok], y=ym[ok], mode="markers", marker=dict(color="#4c78a8"), name="media de la ventana"))
    t = r.get("tendencia")
    if t:
        inter = float(np.median(ym[ok] - t["pendiente_anio"] * anios[ok]))
        xs = np.array([anios.min(), anios.max()])
        fig.add_trace(go.Scatter(x=xs, y=inter + t["pendiente_anio"] * xs, mode="lines", line=dict(color="#d62728"),
                                 name=f"Theil–Sen: {t['pendiente_anio'] * 10:+.2f} {unidad}/década"))
    fig.update_layout(height=300, margin=dict(l=0, r=0, t=30, b=0), yaxis_title=unidad, title="Media de esa época del año, año por año",
                      legend=dict(orientation="h", y=-0.25))
    return fig


def _rango(res, var):
    d = res["variables"][var]["por_fecha"]
    fs = [f for f in res["fechas"] if f in d]
    u = VAR[var][2]
    fig = go.Figure()
    if var == "precip_mm":
        fig.add_trace(go.Scatter(x=fs, y=[d[f]["res"]["p_humedo"] * 100 for f in fs], mode="lines+markers", name="P(día húmedo ≥1 mm) %",
                                 line=dict(color="#4c78a8")))
        fig.add_trace(go.Bar(x=fs, y=[d[f]["res"]["esperado_mm"] for f in fs], name="lluvia esperada (mm/día)", yaxis="y2",
                             marker_color="rgba(76,120,168,0.35)"))
        fig.update_layout(yaxis=dict(title="%", range=[0, 100]), yaxis2=dict(title="mm/día", overlaying="y", side="right"))
    else:
        q = lambda k: [d[f]["res"]["cuantiles"][k] for f in fs]
        fig.add_trace(go.Scatter(x=fs, y=q("p90"), mode="lines", line=dict(width=0), showlegend=False, hoverinfo="skip"))
        fig.add_trace(go.Scatter(x=fs, y=q("p10"), mode="lines", line=dict(width=0), fill="tonexty", fillcolor="rgba(76,120,168,0.25)",
                                 name="intervalo p10–p90"))
        fig.add_trace(go.Scatter(x=fs, y=q("p50"), mode="lines+markers", line=dict(color="#1f77b4"), name="mediana"))
        if res["nwp"] is not None and var in res["nwp"]:
            nw = res["nwp"][var].dropna()
            fig.add_trace(go.Scatter(x=nw.index, y=nw.values, mode="lines+markers", line=dict(color="#2ca02c", width=3), name="pronóstico físico"))
        obs = [(f, d[f]["observado"]) for f in fs if d[f]["observado"] is not None]
        if obs:
            fig.add_trace(go.Scatter(x=[a for a, _ in obs], y=[b for _, b in obs], mode="markers", marker=dict(color="#d62728", size=8), name="observado"))
        fig.update_layout(yaxis_title=u)
    fig.update_layout(height=340, margin=dict(l=0, r=0, t=30, b=0), legend=dict(orientation="h", y=-0.2),
                      title=f"{VAR[var][1]}: expectativa día por día")
    return fig


# ------------------------------------------------------------------ resultados
def _tarjetas(var, f, e, nwp_val):
    r, u = e["res"], VAR[var][2]
    if var == "precip_mm":
        a, b, c, d = st.columns(4)
        a.metric("Prob. de día húmedo (≥1 mm)", f"{r['p_humedo'] * 100:.0f} %", help=f"IC 90 %: {r['p_humedo_ic90'][0] * 100:.0f}–{r['p_humedo_ic90'][1] * 100:.0f} %")
        b.metric("Lluvia esperada", f"{r['esperado_mm']:.1f} mm/día")
        c.metric("Prob. de ≥ 10 mm", f"{r['prob_excede']['>=10 mm'] * 100:.0f} %")
        d.metric("Prob. de ≥ 20 mm", f"{r['prob_excede']['>=20 mm'] * 100:.0f} %")
    else:
        q = r["cuantiles"]
        a, b, c = st.columns(3)
        a.metric("Mediana esperada", f"{q['p50']:.1f} {u}")
        b.metric("Intervalo 80 % (p10 – p90)", f"{q['p10']:.1f} – {q['p90']:.1f} {u}")
        t = r.get("tendencia")
        c.metric("Tendencia", f"{t['pendiente_anio'] * 10:+.2f} {u}/década" if t else "sin corrección",
                 help=(f"IC 90 %: {t['ic90'][0] * 10:+.2f} a {t['ic90'][1] * 10:+.2f}" if t else "No se aplica tendencia a esta variable."))
    if e["anio_excluido"]:
        st.caption(f"📌 {f:%Y-%m-%d} está dentro de la serie: el año {e['anio_excluido']} se **excluyó** de la estimación (hindcast fuera de muestra).")
    if e["observado"] is not None:
        v = r["valores"]
        pct = float(np.mean(v <= e["observado"]) * 100)
        st.success(f"Observado ese día (reanálisis NASA POWER): **{e['observado']:.1f} {u}** — cayó en el percentil **{pct:.0f}** de la distribución esperada.")
    if nwp_val is not None:
        pct = float(np.mean(r["valores"] <= nwp_val) * 100)
        st.success(f"🌤️ Pronóstico físico (modelo numérico): **{nwp_val:.1f} {u}** — equivale al percentil **{pct:.0f}** de la historia de esa época.")
    if r.get("anios_extrapolacion", 0) > est.MAX_EXTRAPOLACION_ANIOS:
        st.warning(f"La fecha está {r['anios_extrapolacion']} años después del último dato: la tendencia lineal extrapolada es poco fiable.")
    elif r.get("anios_extrapolacion", 0) > 10:
        st.caption(f"La tendencia se extrapola {r['anios_extrapolacion']} años más allá de los datos: la incertidumbre real es mayor que la mostrada.")


def _panel_validacion(res):
    st.markdown("##### Validación fuera de muestra (leave-one-year-out)")
    st.caption("Se reestima la distribución **sin** el año evaluado y se compara con lo realmente ocurrido en fechas de ese año. "
               "Así el modelo nunca «ve» el dato que intenta predecir.")
    filas = []
    for var, d in res["variables"].items():
        v = d["validacion"]
        if v is None:
            continue
        if var == "precip_mm":
            filas.append({"Variable": VAR[var][1], "Muestra": v["n"], "Medida": "Brier de P(día húmedo)",
                          "Método": f"{v['brier_metodo']:.3f}", "Base constante": f"{v['brier_base_constante']:.3f}",
                          "Mejora (habilidad)": f"{v['habilidad_brier_vs_constante'] * 100:+.0f} %",
                          "Calibración": f"frec. observada {v['frecuencia_observada'] * 100:.0f} % vs predicha {v['p_predicha_media'] * 100:.0f} %"})
        else:
            m, e, k = v["metodo"], v["base_estacional_sin_tendencia"], v["base_constante"]
            filas.append({"Variable": VAR[var][1], "Muestra": v["n"], "Medida": f"Error medio de la mediana ({VAR[var][2]})",
                          "Método": f"{m['mae_mediana']:.2f}", "Base constante": f"{k['mae_mediana']:.2f}",
                          "Mejora (habilidad)": f"{v['habilidad_mae_vs_constante'] * 100:+.0f} % vs constante · {v['habilidad_mae_vs_estacional'] * 100:+.0f} % vs estacional",
                          "Calibración": f"el intervalo 80 % cubrió {m['cobertura_p10_p90'] * 100:.0f} % (ideal ≈ 80 %) · p25–p75: {m['cobertura_p25_p75'] * 100:.0f} % (ideal ≈ 50 %)"})
    if filas:
        st.dataframe(pd.DataFrame(filas), hide_index=True, width="stretch")
        st.caption("Habilidad = cuánto mejora el error respecto a la línea base (0 % = igual; negativo = peor). «Constante» usa la media anual sin "
                   "estacionalidad; «estacional» usa la climatología de esa época sin tendencia. En climas con poca estacionalidad (trópico) la "
                   "habilidad es modesta: es normal y el método no la disimula.")
    for var, d in res["variables"].items():
        v = d["validacion"]
        if var == "precip_mm" and v and v.get("fiabilidad"):
            st.markdown("**Fiabilidad de la probabilidad de lluvia** (si es fiable, predicha ≈ observada):")
            st.dataframe(pd.DataFrame(v["fiabilidad"]).rename(columns={"p_predicha_media": "Prob. predicha", "frecuencia_observada": "Frecuencia observada", "n": "Casos"}).round(3),
                         hide_index=True, width="stretch")
    st.caption("Esto mide qué tan bien el método reconstruye días **históricos**; no garantiza el mismo desempeño en un clima que cambia.")


def _panel_respaldo(res, hay_nwp):
    with st.expander("🔬 Respaldo científico: método, datos, validación y límites", expanded=True):
        m = salida.METODO_ESTADISTICO
        st.markdown(f"**Método estadístico (todas las fechas):** {m['name']}")
        st.write(m["description"])
        if hay_nwp:
            f = salida.METODO_FISICO
            st.markdown(f"**Método físico (próximos 16 días):** {f['name']}")
            st.write(f["description"])
        fu = res["fuente"]
        st.markdown(f"**Datos:** NASA POWER daily (MERRA-2), periodo {fu['periodo']}, {fu['n_dias']:,} días por celda; celdas: "
                    f"{', '.join(str(tuple(c)) for c in fu['celdas'])}; origen: {', '.join(sorted(set(fu['origenes'])))}. "
                    f"Modo de datos: **{'estático (almacén local)' if res['modo_datos'] == 'estatico' else 'dinámico (en vivo + almacén local)'}**.")
        st.markdown("**Parámetros:** ventana ± 7 días · cuantiles p05–p95 · umbral de día húmedo 1 mm · tendencia solo en temperaturas "
                    "(no se confía en ella a más de 30 años de los datos).")
        _panel_validacion(res)
        st.markdown("**Limitaciones:**")
        for x in salida.LIMITACIONES_ESTADISTICO + (salida.LIMITACIONES_FISICO if hay_nwp else []):
            st.markdown(f"- {x}")
        st.markdown("**Referencias metodológicas:**")
        for x in m["references"]:
            st.markdown(f"- {x}")
        st.caption("Comunicación de la incertidumbre: se reportan intervalos con su nivel nominal y su validación; no se afirman «porcentajes de "
                   "certeza» (la probabilidad de un evento, la exactitud del método y la cobertura de un intervalo son cosas distintas).")


def _descargas(res, lugar):
    st.markdown("##### Salida auditable (JSON conforme a `schemas/climate_expectation_output.schema.json`)")
    f0 = res["fechas"][0]
    cols = st.columns(max(len(res["variables"]), 1))
    for col, (var, d) in zip(cols, res["variables"].items()):
        e = d["por_fecha"].get(f0)
        if not e:
            continue
        s = salida.salida_expectativa(lugar, f0, VAR[var][1], VAR[var][2], e["lead_dias"], e["res"], d["validacion"], res["fuente"],
                                      res["modo_datos"], es_precip=var == "precip_mm")
        salida.validar(s)
        col.download_button(f"⬇️ {VAR[var][1]} · {f0:%Y-%m-%d}", salida.a_json(s), file_name=f"{s['output_id']}.json",
                            mime="application/json", key=f"dl_{var}")


def mostrar(res, lugar):
    nwp = res["nwp"]
    hay_nwp = nwp is not None
    st.success(f"**{lugar['nombre']}** · {res['fechas'][0]:%Y-%m-%d}" + (f" → {res['fechas'][-1]:%Y-%m-%d}" if len(res['fechas']) > 1 else "")
               + f" · datos {'estáticos' if res['modo_datos'] == 'estatico' else 'dinámicos'} · {res['fuente']['periodo']}")
    futuros = [f for f in res["fechas"] if f > res["serie_hasta"]]
    if futuros:
        st.info("📊 **Esto es una expectativa climática estadística, no un pronóstico del tiempo.** Describe lo típico para esa época del año "
                "(con tendencia de largo plazo), no lo que pasará ese día." + (" Para los próximos 16 días se añade un pronóstico físico numérico."
                                                                                if hay_nwp else ""))
    for a in res["avisos"]:
        st.warning(a)
    if res["nwp_error"]:
        st.caption("ℹ️ Pronóstico físico no disponible ahora: " + errores.amable(res["nwp_error"]) + " Se muestra la expectativa estadística.")

    tabs = st.tabs([VAR[v][1] for v in res["variables"]], key="tabs_prediccion")
    for tab, (var, d) in zip(tabs, res["variables"].items()):
        with tab:
            fechas = [f for f in res["fechas"] if f in d["por_fecha"]]
            if not fechas:
                st.warning("No hay datos suficientes para estas fechas.")
                continue
            if len(fechas) > 1:
                st.plotly_chart(_rango(res, var), width="stretch")
                f = st.select_slider("Detalle de un día", options=fechas, value=fechas[0], format_func=lambda x: f"{x:%Y-%m-%d}", key=f"det_{var}")
            else:
                f = fechas[0]
            e = d["por_fecha"][f]
            nv = None
            if hay_nwp and var in nwp and f in nwp.index and pd.notna(nwp.at[f, var]):
                nv = float(nwp.at[f, var])
            _tarjetas(var, f, e, nv)
            c1, c2 = st.columns(2)
            with c1:
                st.plotly_chart(_hist_precip(e["res"], nv, e["observado"]) if var == "precip_mm"
                                else _hist_continua(e["res"], VAR[var][2], nv, e["observado"]), width="stretch")
            with c2:
                if var != "precip_mm":
                    st.plotly_chart(_tendencia(d["M"], d["anios"], est.indice_calendario(f), 7, e["res"], VAR[var][2]), width="stretch")
                else:
                    r = e["res"]
                    st.markdown("**Modelo de lluvia (dos partes)**")
                    st.write(f"1) Probabilidad de día húmedo ≥ {r['umbral_mm']:g} mm: **{r['p_humedo'] * 100:.0f} %** "
                             f"(intervalo 90 %: {r['p_humedo_ic90'][0] * 100:.0f}–{r['p_humedo_ic90'][1] * 100:.0f} %, {r['n']} días).")
                    if r["modelo"] == "gamma_sobre_umbral":
                        st.write(f"2) Cantidad en días húmedos: {r['umbral_mm']:g} mm + Gamma(forma {r['gamma_forma']:.2f}, escala {r['gamma_escala']:.1f}); "
                                 f"media en días húmedos {r['media_humedo']:.1f} mm.")
                    else:
                        st.write("2) Pocas lluvias en la ventana: se usó la distribución empírica (menos precisa).")
                    st.dataframe(pd.DataFrame([{"Umbral": k, "Probabilidad": f"{v * 100:.0f} %"} for k, v in r["prob_excede"].items()]),
                                 hide_index=True, width="stretch")
    _panel_respaldo(res, hay_nwp)
    _descargas(res, lugar)



# ------------------------------------------------------------------ análogos climáticos
def _hav(lat1, lon1, lat2, lon2):
    return 6371.0 * 2 * np.arcsin(np.sqrt(np.sin(np.radians(lat2 - lat1) / 2) ** 2
                                          + np.cos(np.radians(lat1)) * np.cos(np.radians(lat2)) * np.sin(np.radians(lon2 - lon1) / 2) ** 2))


def _perfil_lugar(lugar, perfiles, cfg):
    """(fila del perfil actual del lugar, ids a excluir, iso3). Ciudad: su perfil; zona dibujada: promedio de las localidades que contiene."""
    cols = sorted({c for d in cfg["dimensiones"].values() for c in d["columnas"]})
    d = _hav(lugar["lat"], lugar["lon"], perfiles["lat"].to_numpy(float), perfiles["lon"].to_numpy(float))
    cerca = perfiles.iloc[int(np.argmin(d))]
    iso = str(cerca["iso3"])
    if lugar["tipo"] == "locality":
        r = perfiles[(perfiles["nombre"] == lugar["nombre"]) & (np.abs(perfiles["lat"] - lugar["lat"]) < 1e-6)]
        r = r.iloc[0] if len(r) else cerca
        fila = {c: float(r[c]) for c in cols if c in r.index and pd.notna(r[c])}
        fila.update(lat=lugar["lat"], lon=lugar["lon"])
        return fila, [r["id"]], str(r["iso3"])
    coords = st.session_state.get("zona_coords")
    poly = shape({"type": "Polygon", "coordinates": coords})
    poly = poly if poly.is_valid else make_valid(poly)
    z = estatico.zona_desde_base(poly, perfiles, cols)
    if z["modo"] == "ninguna":
        return None, [], iso
    fila = {k: v for k, v in z["medias"].items() if v is not None}
    fila.update(lat=lugar["lat"], lon=lugar["lon"])
    return fila, list(z["sel"]["id"]), iso


def _top(m, ajustes, excluir, n):
    r = m.ranking("ZONA", 120, ajustes, otro_pais=False, excluir=excluir, separacion_km=30)
    if r.empty:
        return r
    r = r.groupby("iso3", sort=False).head(3).sort_values("similitud", ascending=False).head(n)
    return r.reset_index(drop=True)


def _tabla_analogos(r, m, idx, lat, lon, ajustes):
    num = lambda i, c, nd=0: None if pd.isna(idx.at[i, c]) else round(float(idx.at[i, c]), nd)
    return pd.DataFrame({"Bandera": r["iso3"].map(lambda i: url_bandera(i) if i in ISO2 else None), "Localidad": r["nombre"], "País": r["iso3"].map(PAISES).fillna(r["iso3"]),
                         "Distancia (km)": [int(_hav(lat, lon, a, b)) for a, b in zip(r["lat"], r["lon"])],
                         "Similitud": (r["similitud"] * 100).round(0).astype(int).astype(str) + " %",
                         "Temp. media hoy (°C)": [num(i, "tmean_c", 1) for i in r["id"]],
                         "Lluvia anual hoy (mm)": [num(i, "precip_anual_mm") for i in r["id"]],
                         "Altitud (m)": [num(i, "elevation_m") for i in r["id"]],
                         "Por qué": [por_que_corto(m.comparar("ZONA", i, ajustes)) for i in r["id"]]})


def _seccion_analogos(lugar, cfg, perfiles, motor, ajustes, conexion, fechas):
    from mapas3 import tres_mapas

    ss = st.session_state
    c1, c2 = st.columns([1, 1])
    anio = c1.number_input("Año a analizar", 1991, 2100, int(fechas[0].year), 1, key="analog_anio",
                           help="Puede ser pasado o futuro. Se usa el cambio de tendencia respecto a las normales 1991–2020 de la base.")
    extra = c2.slider("Escenario opcional: calentamiento adicional (°C)", 0.0, 4.0, 0.0, 0.5, key="analog_extra",
                      help="Ejercicio de sensibilidad que TÚ defines (0 = solo la tendencia observada). No es una proyección del sistema.")
    fila, excluir, iso = _perfil_lugar(lugar, perfiles, cfg)
    if fila is None:
        st.warning("No hay localidades precargadas en tu zona ni cerca de ella para describir su perfil actual.")
        return
    modo_datos = "estatico" if (conexion["efectivo"] == "estatico" or "power" in conexion["caidos"]) else "dinamico"
    clave = json.dumps([lugar["celdas"], modo_datos], default=str)
    if ss.get("analog_clave") != clave:
        barra = Barra("Serie histórica para las tendencias", ["serie"])
        try:
            serie, _ = fuentes.serie_lugar([tuple(c) for c in lugar["celdas"]], modo_datos, on_progreso=lambda f, t="": barra.fijar(f, t))
            ss["analog_serie"], ss["analog_clave"] = serie, clave
            barra.fin("listo")
            barra.limpiar()
        except fuentes.SinDatos as e:
            barra.limpiar()
            st.error(str(e))
            st.caption("Opciones: cambia a «Siempre dinámicos» si hay conexión, o espera a que termine el almacén local de series.")
            return
        except Exception as e:  # noqa: BLE001
            barra.limpiar()
            st.error(f"No se pudo leer la serie histórica. {errores.amable(e)}")
            return
    tend = analogos.tendencias(ss["analog_serie"])
    if "tmean_c" not in tend:
        st.warning("La serie histórica es demasiado corta para estimar una tendencia (mínimo 15 años).")
        return
    d = analogos.deltas(tend, int(anio), float(extra))
    fila_f = analogos.perfil_desplazado(fila, d["delta"])

    st.markdown(f"**{lugar['nombre']} en {int(anio)}**: su perfil actual desplazado por la tendencia observada y comparado con el perfil "
                "**actual** de las demás localidades.")
    inf = d["info"]
    a, b, c = st.columns(3)
    ti = inf["tmean_c"]
    a.metric("Cambio de temperatura media", f"{d['delta']['tmean_c']:+.2f} °C",
             help=f"IC 90 % de la tendencia: {ti['ic90'][0]:+.2f} a {ti['ic90'][1]:+.2f} °C" + (f" (más {extra:+.1f} °C de escenario)" if extra else ""))
    if "precip_anual_mm" in inf:
        pi = inf["precip_anual_mm"]
        b.metric("Cambio de lluvia anual", f"{pi['delta']:+.0f} mm" if pi["aplicada"] else "sin cambio",
                 help="Solo se aplica si la tendencia es estadísticamente distinguible de 0 (IC 90 %)." if pi["aplicada"]
                 else "La tendencia de lluvia no es distinguible de 0: se mantiene la normal.")
    c.metric("Equivale a cambiar de altitud", f"{-d['delta']['tmean_c'] / 6.5 * 1000:+.0f} m",
             help="Con el gradiente estándar de −6,5 °C/km, un clima 1 °C más cálido se parece al de un sitio ~154 m más bajo.")
    if d["anios_extrapolados"] > est.MAX_EXTRAPOLACION_ANIOS:
        st.warning(f"El año está {d['anios_extrapolados']} años después del último dato: la tendencia extrapolada es poco fiable.")
    elif d["anios_extrapolados"] > 0:
        st.caption(f"La tendencia se extrapola {d['anios_extrapolados']} años más allá de los datos: la incertidumbre real es mayor que la mostrada.")

    idx = motor.perfiles.set_index("id")
    m_hoy, m_fut = motor.con_zona(fila), motor.con_zona(fila_f)
    r_hoy, r_fut = _top(m_hoy, ajustes, excluir, 8), _top(m_fut, ajustes, excluir, 8)
    if r_fut.empty:
        st.info("No hay localidades con datos suficientes para comparar.")
        return
    t1, t2 = st.tabs([f"🔮 En {int(anio)} se parecerá a…", "📍 Hoy se parece a…"], key="tabs_analogos")
    with t1:
        st.dataframe(_tabla_analogos(r_fut, m_fut, idx, lugar["lat"], lugar["lon"], ajustes), hide_index=True, width="stretch", column_config=CONFIG_BANDERA)
    with t2:
        st.dataframe(_tabla_analogos(r_hoy, m_hoy, idx, lugar["lat"], lugar["lon"], ajustes), hide_index=True, width="stretch",
                     column_config=CONFIG_BANDERA)
    if not [n for n in r_fut["nombre"].head(3) if n not in set(r_hoy["nombre"].head(3))]:
        st.caption("Con la tendencia observada, los lugares más parecidos casi no cambian: el calentamiento estimado no alcanza para acercar el clima "
                   "a otros ambientes. Prueba el escenario de calentamiento adicional para explorar la sensibilidad.")
    sel = st.selectbox("Ver en los tres mapas", list(r_fut["id"]), key="analog_sel",
                       format_func=lambda i: f"{idx.at[i, 'nombre']} ({PAISES.get(idx.at[i, 'iso3'], '')})")
    f = idx.loc[sel]
    tres_mapas({"nombre": lugar["nombre"], "lat": lugar["lat"], "lon": lugar["lon"], "iso3": iso},
               {"nombre": str(f["nombre"]), "lat": float(f["lat"]), "lon": float(f["lon"]), "iso3": str(f["iso3"])}, perfiles)
    with st.expander("🔬 Método y límites de esta comparación"):
        st.markdown(analogos.__doc__.split("Método (explícito y limitado):")[1].strip())
        st.caption(f"Tendencias de {tend['tmean_c']['n_anios']} años de datos NASA POWER (MERRA-2) en {len(lugar['celdas'])} celda(s); pendientes Theil–Sen. "
                   "La base de localidades contiene normales 1991–2020.")
        st.dataframe(pd.DataFrame([{"Variable": nombre_legible(k, True), "Cambio aplicado": round(v["delta"], 2),
                                    "IC 90 % de la tendencia": f"{v['ic90'][0]:+.2f} a {v['ic90'][1]:+.2f}",
                                    "Tendencia por década": round(v["pendiente_decada"], 2),
                                    "Aplicada": "sí" if v["aplicada"] else "no (no significativa)"} for k, v in inf.items()]),
                     hide_index=True, width="stretch")


# ------------------------------------------------------------------ vista
def render(cfg, perfiles, motor, ajustes, conexion):
    ss = st.session_state
    st.subheader("📅 Predicción por fecha")
    st.caption("Elige un lugar y una fecha. Se calcula una **expectativa climática estadística** con datos históricos (y, si la fecha está "
               "en los próximos 16 días y hay conexión, también un **pronóstico físico**). Siempre se indica qué método se usó y su respaldo.")
    modo = conexion["efectivo"]
    st.info(f"Fuente de datos: **{'dinámica (en vivo, con almacén local de respaldo)' if modo == 'dinamico' else 'estática (solo datos históricos precargados)'}** — {conexion['motivo']}.")
    lugar = _lugar(perfiles)
    if lugar is None:          # sin lugar (p. ej. zona sin dibujar) no se muestra nada más
        return
    fechas = _fechas()
    if not fechas:
        return
    tab_exp, tab_ana = st.tabs(["📈 Clima esperado en esa fecha", "🔁 ¿A qué lugares se parecerá?"], key="tabs_pred_modo")
    with tab_ana:
        st.caption("Compara el clima esperado de tu lugar en el año elegido (pasado o futuro) con el clima **actual** de localidades de todos los países: "
                   "por ejemplo, ¿a qué ciudad de hoy se parecerá Riobamba en 2030? La respuesta sale de los datos, sea cual sea.")
        _seccion_analogos(lugar, cfg, perfiles, motor, ajustes, conexion, fechas)
    with tab_exp:
        _expectativa(lugar, fechas, conexion)


def _expectativa(lugar, fechas, conexion):
    ss = st.session_state
    modo = conexion["efectivo"]
    vars_sel = st.multiselect("Variables", list(VAR), default=["tmean_c", "precip_mm"], format_func=lambda v: f"{VAR[v][1]} ({VAR[v][2]})", key="pred_vars")
    if not vars_sel:
        return
    sig = json.dumps([lugar["nombre"], lugar["celdas"], [str(f.date()) for f in fechas], vars_sel, modo, sorted(conexion["caidos"])], default=str)
    if st.button("🔮 Calcular", type="primary"):
        barra = Barra("Predicción por fecha", ETAPAS)

        def prog(par, texto=""):
            etapa, frac = par
            barra.i = IDX_ETAPA[etapa]
            barra.sub(frac, texto)

        try:
            ss["pred_res"] = servicio.calcular(lugar, fechas, vars_sel, modo, on_progreso=prog, caidos=conexion["caidos"])
            ss["pred_sig"], ss["pred_lugar"] = sig, lugar
            barra.fin("listo")
        except fuentes.SinDatos as e:
            barra.limpiar()
            st.error(f"{e}")
            st.caption("Opciones: cambia a «Siempre dinámicos» si hay conexión, o espera a que termine la construcción del almacén local de series.")
            ss.pop("pred_res", None)
        except Exception as e:  # noqa: BLE001
            barra.limpiar()
            st.error(f"No se pudo calcular. {errores.amable(e)}")
            with st.expander("Detalle técnico"):
                st.code(errores.limpiar_texto(f"{type(e).__name__}: {e}", 400))
            ss.pop("pred_res", None)
    if ss.get("pred_res") is not None:
        if ss.get("pred_sig") != sig:
            st.warning("Cambiaste el lugar, las fechas o las variables: pulsa **Calcular** para actualizar. Abajo se ve el resultado anterior.")
        mostrar(ss["pred_res"], ss["pred_lugar"])
