"""Utilidades compartidas por las vistas de la app."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import pydeck as pdk
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))
from ambientia.config import load_config  # noqa: E402
from ambientia.match.engine import Motor  # noqa: E402
from ambientia.match.explain import explicar, legibles, nombre_legible, por_que_corto  # noqa: E402

NOMBRES_DIM = {"clima": "Clima", "relieve": "Relieve", "hidrologia": "Hidrología", "cobertura": "Cobertura del suelo",
               "exposicion": "Exposición humana", "cambio_cobertura": "Cambio de cobertura", "residuos": "Residuos",
               "suelos": "Suelo (propiedades)"}
PAISES = {"ARG": "Argentina", "COL": "Colombia", "CUB": "Cuba", "DOM": "Rep. Dominicana", "ECU": "Ecuador"}
ISO2 = {"ARG": "ar", "COL": "co", "CUB": "cu", "DOM": "do", "ECU": "ec"}
EMOJI = {"ARG": "🇦🇷", "COL": "🇨🇴", "CUB": "🇨🇺", "DOM": "🇩🇴", "ECU": "🇪🇨"}


def url_bandera(iso3: str, alto: int = 40) -> str:
    """URL de la imagen de la bandera (flagcdn.com, solo se pide la imagen: no se envía ningún dato del usuario)."""
    return f"https://flagcdn.com/h{alto}/{ISO2.get(iso3, 'un')}.png"


CONFIG_BANDERA = {"Bandera": st.column_config.ImageColumn("", width="small")}


def bandera(iso3: str, alto: int = 18) -> str:
    """HTML de la bandera como imagen (Windows no dibuja los emojis de bandera); si no carga, queda el nombre del país."""
    if iso3 not in ISO2:
        return ""
    return (f'<img src="{url_bandera(iso3, 40)}" alt="{PAISES[iso3]}" title="{PAISES[iso3]}" width="24" height="16" '
            f'style="width:24px;height:16px;object-fit:cover;vertical-align:-3px;margin-right:6px;border-radius:2px;'
            f'box-shadow:0 0 0 1px rgba(148,163,184,.35)">')
ISO3_2 = {"ARG": "AR", "COL": "CO", "CUB": "CU", "DOM": "DO", "ECU": "EC"}
GEONAMES = ROOT / "datos/raw/kit_reto/datos/localidades_latam_caribe_geonames.csv"
ADMIN1_NOMBRES = ROOT / "datos/raw/geonames/admin1CodesASCII.txt"     # opcional: nombres de provincias
MIN_LOCALIDADES_PROVINCIA = 3
SEPARACION_KM = 30.0          # separación mínima entre matches de nivel localidad (evita repetir la misma metrópoli)


def mtime_perfiles() -> float:
    """Marca de tiempo del archivo de perfiles en uso: invalida la caché cuando el pipeline lo actualiza."""
    cfg = load_config()
    for k in ("archivo", "archivo_demo"):
        p = ROOT / cfg["perfil"][k]
        if p.exists():
            return p.stat().st_mtime
    return 0.0


@st.cache_data
def cargar(mt: float = 0.0):
    cfg = load_config()
    real, demo = ROOT / cfg["perfil"]["archivo"], ROOT / cfg["perfil"]["archivo_demo"]
    if real.exists():
        df = pd.read_csv(real)
        if GEONAMES.exists() and df["id"].astype(str).str.startswith("GN").all():     # código de provincia (admin1) de GeoNames
            adm = pd.read_csv(GEONAMES, usecols=["geonameid", "admin1"], dtype={"admin1": str}).set_index("geonameid")["admin1"]
            df["admin1"] = df["id"].str[2:].astype(int).map(adm)
            nom = nombres_provincias(_mtime_admin1())
            df["provincia"] = [nom.get(f"{ISO3_2.get(i, '')}.{a}", "") for i, a in zip(df["iso3"], df["admin1"])]
        return cfg, df, False
    if not demo.exists():
        from generar_demo import generar
        demo.parent.mkdir(parents=True, exist_ok=True)
        generar().to_csv(demo, index=False)
    return cfg, pd.read_csv(demo), True


def variables_apagadas() -> tuple:
    """Variables que la persona desactivó en el panel «Variables dentro de cada tema» (casillas var_on_<columna> = False)."""
    return tuple(sorted(k[len("var_on_"):] for k, v in st.session_state.items() if k.startswith("var_on_") and v is False))


def cfg_sin(cfg: dict, apagadas=()) -> dict:
    """Copia de la configuración sin las columnas desactivadas. Si se apagaran TODAS se ignora (no hay nada que comparar)."""
    if not apagadas:
        return cfg
    import copy
    c = copy.deepcopy(cfg)
    for d in c["dimensiones"].values():
        d["columnas"] = [x for x in d["columnas"] if x not in apagadas]
    if not any(d["columnas"] for d in c["dimensiones"].values()):
        return cfg
    return c


@st.cache_resource
def motor_base(mt: float = 0.0, metodo: str = "gower", apagadas: tuple = ()):
    cfg, perfiles, _ = cargar(mt)
    return Motor(perfiles, cfg_sin(cfg, apagadas), metodo)


def _mtime_admin1() -> float:
    return ADMIN1_NOMBRES.stat().st_mtime if ADMIN1_NOMBRES.exists() else 0.0


@st.cache_data
def nombres_provincias(mt: float = 0.0):
    """{'AR.01': 'Buenos Aires', ...} si existe el archivo opcional de GeoNames; si no, vacío. `mt` invalida la caché."""
    if not ADMIN1_NOMBRES.exists():
        return {}
    d = {}
    for linea in ADMIN1_NOMBRES.read_text(encoding="utf-8").splitlines():
        partes = linea.split("\t")
        if len(partes) >= 2:
            d[partes[0]] = partes[1]
    return d


def perfiles_provincias(perfiles: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    """Perfil de cada provincia (admin1 de GeoNames) = promedio de los perfiles de sus localidades.
    NO es el perfil del territorio completo: describe donde hay localidades. Se exigen >= MIN_LOCALIDADES_PROVINCIA."""
    if "admin1" not in perfiles.columns or perfiles["admin1"].isna().all():
        return pd.DataFrame()
    if "poblacion_geonames" not in perfiles.columns:                 # p. ej. datos sintéticos: población desconocida
        perfiles = perfiles.assign(poblacion_geonames=np.nan)
    cols = sorted({x for d in cfg["dimensiones"].values() for x in d["columnas"] if x in perfiles.columns})
    nombres = nombres_provincias(_mtime_admin1())
    filas = []
    for (iso3, adm), g in perfiles.dropna(subset=["admin1"]).groupby(["iso3", "admin1"]):
        if len(g) < MIN_LOCALIDADES_PROVINCIA:
            continue
        mayor = g.sort_values("poblacion_geonames", ascending=False).iloc[0]["nombre"]
        nom = nombres.get(f"{ISO3_2.get(iso3, '')}.{adm}")
        etiqueta = nom if nom else f"Provincia {adm} (incl. {mayor})"
        fila = {"id": f"PR_{iso3}_{adm}", "nombre": etiqueta, "iso3": iso3, "lat": g["lat"].mean(), "lon": g["lon"].mean(),
                "n_localidades": len(g), "poblacion_total": g["poblacion_geonames"].sum(min_count=1), "localidad_mayor": mayor,
                "nombre_oficial": bool(nom)}
        fila.update({c: (g[c].mean() if g[c].notna().any() else np.nan) for c in cols})
        filas.append(fila)
    return pd.DataFrame(filas)


@st.cache_resource
def motor_provincias(mt: float = 0.0, metodo: str = "gower", apagadas: tuple = ()):
    cfg, perfiles, es_demo = cargar(mt)
    if es_demo:
        return None
    prov = perfiles_provincias(perfiles, cfg)
    return Motor(prov, cfg_sin(cfg, apagadas), metodo) if not prov.empty else None


@st.cache_data
def localidades_geonames():
    if not GEONAMES.exists():
        return pd.DataFrame(columns=["nombre", "latitud", "longitud", "poblacion_geonames", "pais_iso2"])
    return pd.read_csv(GEONAMES, usecols=["nombre", "latitud", "longitud", "poblacion_geonames", "pais_iso2"])


def radar(motor, id_, nombre, altura=340):
    p = motor.perfil_normalizado(id_)
    etiquetas = [NOMBRES_DIM.get(x, x) for x in p.index]
    vals = p.fillna(0).values.tolist()
    fig = go.Figure(go.Scatterpolar(r=vals + [vals[0]], theta=etiquetas + [etiquetas[0]], fill="toself", name=nombre))
    fig.update_layout(polar=dict(radialaxis=dict(range=[0, 1], showticklabels=False)), height=altura,
                      margin=dict(l=30, r=30, t=20, b=20), showlegend=False)
    desconocidas = [NOMBRES_DIM.get(k, k) for k, v in p.items() if pd.isna(v)]
    return fig, desconocidas


def mapa_candidatas(origen_nombre, origen_lat, origen_lon, rank):
    pts = pd.concat([rank.assign(tipo="candidata")[["nombre", "lat", "lon", "tipo"]],
                     pd.DataFrame([{"nombre": origen_nombre, "lat": origen_lat, "lon": origen_lon, "tipo": "origen"}])])
    pts["color"] = pts["tipo"].map({"origen": [220, 50, 50, 220], "candidata": [30, 120, 220, 200]})
    st.pydeck_chart(pdk.Deck(map_style=None, initial_view_state=pdk.ViewState(latitude=-5, longitude=-72, zoom=2.2),
                             layers=[pdk.Layer("ScatterplotLayer", pts, get_position="[lon, lat]", get_fill_color="color",
                                               get_radius=90000, pickable=True)], tooltip={"text": "{nombre}"}))


def tabla_ranking(rank, aviso_cob, motor=None, origen=None, ajustes=None, etiqueta="Comunidad"):
    """Ranking de matches. Si se pasa `motor` y `origen`, añade la columna «Por qué» (en qué se parecen y en qué difieren)."""
    vis = rank.copy()
    vis["País"] = vis["iso3"].map(PAISES).fillna(vis["iso3"])
    vis["Bandera"] = vis["iso3"].map(lambda i: url_bandera(i) if i in ISO2 else None)
    vis["Cobertura de datos"] = (vis["cobertura"] * 100).round(0).astype(int).astype(str) + " %"
    vis["Aviso"] = np.where(vis["cobertura"] < aviso_cob, "⚠️ pocos datos: interpretar con cautela", "")
    vis["Similitud"] = vis["similitud"].round(3)
    cols = ["Bandera", "rank", "nombre", "País", "Similitud", "Cobertura de datos"]
    if motor is not None and origen is not None:
        vis["Por qué"] = [por_que_corto(motor.comparar(origen, i, ajustes)) for i in vis["id"]]
        cols.append("Por qué")
    if motor is not None and "n_localidades" in motor.perfiles.columns:
        vis["N.º localidades"] = vis["id"].map(motor.perfiles.set_index("id")["n_localidades"])
        cols.insert(4, "N.º localidades")
    cols.append("Aviso")
    st.dataframe(vis[cols].rename(columns={"rank": "#", "nombre": etiqueta}), hide_index=True, width="stretch",
                 column_config=CONFIG_BANDERA)
    st.caption("Similitud: 1 − distancia Gower ponderada (0–1). Cobertura: parte del peso con datos disponibles; "
               "no es una probabilidad ni mide exactitud. «Por qué» resume dimensiones: abajo está la explicación completa.")


def comparacion_explicada(motor, origen, rank, ajustes, aviso_cob, key, cand=None):
    if cand is None:
        cand = st.selectbox("Elige un match para ver por qué se parece", rank["id"], key=f"cand_{key}",
                            format_func=lambda i: rank.set_index("id").loc[i, "nombre"])
    r = motor.comparar(origen, cand, ajustes)
    nom_o = motor._orig_idx.loc[origen, "nombre"]
    nom_c = motor._orig_idx.loc[cand, "nombre"]
    e = explicar(r, nom_o, nom_c)

    m1, m2, m3 = st.columns(3)
    m1.metric("Similitud", f"{r['similitud']:.3f}")
    m2.metric("Cobertura de datos", f"{r['cobertura'] * 100:.0f} %")
    m3.metric("Variables desconocidas", int((r["detalle"].estado == "desconocido").sum()))

    st.markdown("#### ¿Por qué se parecen?")
    st.markdown(e["resumen"])
    for p in e["puntos"]:
        st.markdown("- " + p)
    if e["cautela"]:
        (st.warning if r["cobertura"] < aviso_cob else st.caption)(e["cautela"])

    c = e["contrib"]
    if not c.empty:
        fig = go.Figure()
        fig.add_trace(go.Bar(y=c["nombre"], x=c["aporte_parecido"], name="Aporta a la semejanza", orientation="h", marker_color="#2ca02c"))
        fig.add_trace(go.Bar(y=c["nombre"], x=c["aporte_diferencia"], name="Aporta a la diferencia", orientation="h", marker_color="#d62728"))
        fig.update_layout(barmode="stack", height=60 + 42 * len(c), margin=dict(l=0, r=10, t=30, b=0),
                          title="Aporte de cada dimensión (peso efectivo × cercanía / diferencia)", yaxis=dict(autorange="reversed"),
                          legend=dict(orientation="h", y=-0.3))
        st.plotly_chart(fig, width="stretch")
    st.caption("«Se parece» describe cercanía de perfil ambiental respecto al rango de la base; no implica causalidad ni la misma "
               "condición en todo el territorio.")

    with st.expander("Detalle variable por variable"):
        dd = pd.DataFrame([{"Dimensión": NOMBRES_DIM.get(k_, k_), "Peso efectivo": f"{r['pesos'].get(k_, 0) * 100:.0f} %",
                            "Distancia": ("desconocido" if np.isnan(v["dist"]) else f'{v["dist"]:.3f}'),
                            "Variables con dato": f"{v['frac'] * 100:.0f} %"} for k_, v in r["dims"].items()])
        st.dataframe(dd, hide_index=True, width="stretch")
        det = r["detalle"].copy()
        det["Dimensión"] = det["dimension"].map(lambda x: NOMBRES_DIM.get(x, x))
        det["Variable"] = det["variable"].map(lambda x: nombre_legible(x, True))
        det["Diferencia norm."] = det["dif_norm"].map(lambda x: "—" if pd.isna(x) else f"{x:.3f}")
        det["Estado"] = det["estado"].map({"coincide": "🟢 coincide", "difiere": "🔴 difiere", "desconocido": "⚪ desconocido"})
        for col in ("origen", "candidato"):
            det[col] = det[col].map(lambda x: "—" if pd.isna(x) else f"{float(x):.2f}")
        st.dataframe(det[["Dimensión", "Variable", "origen", "candidato", "Diferencia norm.", "Estado"]]
                     .rename(columns={"origen": "Tu territorio", "candidato": "Candidato"}),
                     hide_index=True, width="stretch")
        st.caption("«—» = dato desconocido: se excluye del cálculo y no se trata como cero.")


NE_PAISES = ROOT / "datos/derived/naturalearth_paises_110m.geojson"


@st.cache_data(show_spinner=False)
def paises_base(mtime: float):
    """Contornos de países (Natural Earth 1:110m) con relleno: los 5 países del reto resaltados, el resto tenue."""
    import json as _json
    gj = _json.loads(NE_PAISES.read_text(encoding="utf-8"))
    for f in gj["features"]:
        p = f["properties"]
        p["fill"] = [16, 185, 129, 40] if p.get("iso3") in PAISES else [30, 41, 59, 120]
        p["etiqueta"] = p.get("nombre", "")
    return gj


def mapa_par(origen: dict, cand: dict | None, color_cand=(56, 189, 248), altura: int = 340):
    """Mapa del origen y del candidato enfocado: puntos, línea y el buffer circular de 10 km con el que se calculó cada perfil."""
    import math

    puntos = [{"nombre": origen["nombre"], "lat": origen["lat"], "lon": origen["lon"], "color": [16, 185, 129, 235], "etiqueta": f"Tu territorio: {origen['nombre']}"}]
    capas_ = []
    if NE_PAISES.exists():      # mapa base: contornos de países (Natural Earth 110m)
        capas_.append(pdk.Layer("GeoJsonLayer", paises_base(NE_PAISES.stat().st_mtime), stroked=True, filled=True, get_fill_color="properties.fill",
                                get_line_color=[100, 116, 139, 170], line_width_min_pixels=1, pickable=False))
    if cand:
        puntos.append({"nombre": cand["nombre"], "lat": cand["lat"], "lon": cand["lon"], "color": [*color_cand, 235], "etiqueta": f"Candidato: {cand['nombre']}"})
        capas_.append(pdk.Layer("LineLayer", [{"a": [origen["lon"], origen["lat"]], "b": [cand["lon"], cand["lat"]]}], get_source_position="a",
                                get_target_position="b", get_color=[148, 163, 184, 160], get_width=2, pickable=False))
    df = pd.DataFrame(puntos)
    capas_.append(pdk.Layer("ScatterplotLayer", df, get_position="[lon, lat]", get_fill_color="color", get_radius=3500, radius_min_pixels=6, radius_max_pixels=11,
                            pickable=True))
    capas_.append(pdk.Layer("ScatterplotLayer", df, get_position="[lon, lat]", get_radius=10000, stroked=True, filled=False,
                            get_line_color=[245, 158, 11, 255], line_width_min_pixels=2, pickable=False))        # buffer geodésico de 10 km
    if cand:
        d = math.hypot((cand["lat"] - origen["lat"]) * 111, (cand["lon"] - origen["lon"]) * 111 * math.cos(math.radians(origen["lat"])))
        zoom = max(1.2, min(9.0, 9.2 - math.log2(max(d, 10) / 10) * 0.95))
        lat0, lon0 = (origen["lat"] + cand["lat"]) / 2, (origen["lon"] + cand["lon"]) / 2
    else:
        zoom, lat0, lon0 = 6.0, origen["lat"], origen["lon"]
    st.pydeck_chart(pdk.Deck(map_style=None, initial_view_state=pdk.ViewState(latitude=lat0, longitude=lon0, zoom=zoom), layers=capas_,
                             tooltip={"text": "{etiqueta}"}), height=altura)
