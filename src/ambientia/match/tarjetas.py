"""Tarjetas del mazo Geo-Match: convierte el ranking del motor en datos listos para la interfaz (sin Streamlit).

Diseño tomado de la propuesta del equipo (mazo de tarjetas, semáforo, «cosas en común», «espejo de transformación»), pero
alimentado con NUESTROS datos calculados y trazables, y con el motor (Gower o gaussiano S_bio).

Semáforo (criterio del equipo adaptado a más variables):
  verde    = S_bio ≥ 70 % y al menos el 60 % de las variables con dato dentro de 1σ (y no menos de 3)  → «match biofísico alto»
  amarillo = S_bio entre 50 y 70 %                                                                       → «afinidad parcial»
  rojo     = S_bio < 50 %                                                                                → «contraste de control»
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from . import explain
from .engine import _dist_km

SEMAFORO = {"verde": ("MATCH BIOFÍSICO ALTO", "#10b981"), "amarillo": ("AFINIDAD PARCIAL", "#f59e0b"),
            "rojo": ("CONTRASTE DE CONTROL", "#ef4444")}
VARS_CHIPS = [("precip_anual_mm", "Precipitación", "mm", 0), ("tmean_c", "Temp. media", "°C", 1), ("elevation_m", "Elevación", "m", 0),
              ("tree_pct", "Árboles", "%", 0), ("urban_pct", "Construido", "%", 0)]


def _v(x, dec=0):
    return None if x is None or (isinstance(x, float) and np.isnan(x)) else round(float(x), dec)


def semaforo(score: float, en_banda: int, n_vars: int) -> dict:
    minimo = max(3, math.ceil(0.6 * n_vars)) if n_vars else 3
    clave = "verde" if (score >= 70 and en_banda >= minimo) else ("amarillo" if score >= 50 else "rojo")
    return {"color": clave, "label": SEMAFORO[clave][0], "hex": SEMAFORO[clave][1]}


def rasgos_comunes(det: pd.DataFrame, lat0: float, lat1: float) -> list[dict]:
    """«Cosas en común»: variables con z ≤ 0.6 (criterio del equipo) o diferencia pequeña en cobertura/huella urbana."""
    d = det.set_index("variable")
    ok = lambda c, zmax=0.6: c in d.index and d.at[c, "estado"] != "desconocido" and d.at[c, "z"] <= zmax
    med = lambda c: (float(d.at[c, "origen"]) + float(d.at[c, "candidato"])) / 2
    gap = lambda c: abs(float(d.at[c, "origen"]) - float(d.at[c, "candidato"]))
    tiene = lambda c: c in d.index and d.at[c, "estado"] != "desconocido"
    r = []
    if ok("precip_anual_mm"):
        r.append({"icon": "🌧️", "tag": f"Lluvia hermana (~{med('precip_anual_mm'):,.0f} mm/año)"})
    if ok("tmean_c"):
        r.append({"icon": "🌡️", "tag": f"Mismo piso térmico (~{med('tmean_c'):.1f} °C)"})
    if ok("elevation_m"):
        e = float(d.at["elevation_m", "origen"])
        r.append({"icon": "⛰️", "tag": f"Altitud comparable ({'alta montaña' if e >= 2000 else 'media montaña' if e >= 800 else 'llanura baja'})"})
    if ok("slope_deg"):
        r.append({"icon": "📐", "tag": "Relieve de pendientes similares"})
    if tiene("tree_pct") and gap("tree_pct") <= 10:
        r.append({"icon": "🌿", "tag": f"Cobertura arbórea afín (~{med('tree_pct'):.0f} %)"})
    if tiene("urban_pct") and gap("urban_pct") <= 6:
        r.append({"icon": "🏙️", "tag": f"Huella urbana parecida (~{med('urban_pct'):.0f} %)"})
    if ok("soil_clay_pct") and ok("soil_sand_pct"):
        r.append({"icon": "🪨", "tag": "Suelo de textura parecida"})
    if ok("soil_soc_gkg"):
        r.append({"icon": "🌱", "tag": f"Carbono orgánico del suelo similar (~{med('soil_soc_gkg'):.0f} g/kg)"})
    if ok("surface_water_pct") and med("surface_water_pct") >= 1:
        r.append({"icon": "🌊", "tag": f"Agua superficial comparable (~{med('surface_water_pct'):.0f} %)"})
    if ok("forest_loss_pct") and med("forest_loss_pct") >= 1:
        r.append({"icon": "🪓", "tag": "Pérdida forestal reciente similar"})
    if ok("pet_mm"):
        r.append({"icon": "☀️", "tag": f"Demanda evaporativa similar (~{med('pet_mm'):,.0f} mm/año)"})
    if (lat0 >= 0) == (lat1 >= 0):
        r.append({"icon": "🧭", "tag": "Hemisferio Norte" if lat0 >= 0 else "Hemisferio Sur"})
    return r


def espejo(res: dict, e: dict, nom_o: str, nom_c: str) -> str:
    """«Espejo de transformación»: coincidencias biofísicas fuertes frente a diferencias de presión humana."""
    det = res["detalle"].set_index("variable")
    partes = []
    for fila in e["contrib"].head(2).itertuples():
        sub = res["detalle"][(res["detalle"].dimension == fila.dimension) & (res["detalle"].estado != "desconocido")].sort_values("z")
        if not sub.empty:
            partes.append(f"<b>{fila.nombre.lower()}</b> ({explain._par(sub.iloc[0])})")
    txt = (f"Sus mayores coincidencias están en {' y '.join(partes)}" if partes else "Sin coincidencias medibles")
    contr = []
    for c, nombre in (("urban_pct", "huella urbana"), ("tree_pct", "cobertura arbórea")):
        if c in det.index and det.at[c, "estado"] != "desconocido":
            a, b = float(det.at[c, "origen"]), float(det.at[c, "candidato"])
            if abs(a - b) >= 8:
                contr.append(f"{nombre} ({a:.0f} % vs {b:.0f} %)")
    txt += (", pero contrastan en " + " y ".join(contr) + ": <b>espejo de transformación</b>." if contr
            else "; también se parecen en presión humana, así que no hay espejo de transformación marcado.")
    return f"{nom_o} ↔ {nom_c}: {txt}"


def limites(res: dict, e: dict) -> str:
    partes = []
    if e["sin_dato"]:
        partes.append("sin dato en " + ", ".join(x.lower() for x in e["sin_dato"]) + " (no cuenta ni se asume 0)")
    partes.append(f"cobertura de datos {res['cobertura'] * 100:.0f} %")
    partes.append("el clima es regional (celda ~50 km) y puede diferir del microclima de la localidad")
    return "; ".join(partes).capitalize() + "."


def _fila_vars(res: dict) -> list[dict]:
    d = res["detalle"].set_index("variable")
    out = []
    for c, lbl, u, dec in VARS_CHIPS:
        if c in d.index and d.at[c, "estado"] != "desconocido":
            out.append({"lbl": lbl, "val": f"{_v(d.at[c, 'candidato'], dec):,.{dec}f} {u}", "sub": f"vs {_v(d.at[c, 'origen'], dec):,.{dec}f} {u}"})
        else:
            out.append({"lbl": lbl, "val": "—", "sub": "desconocido"})
    return out


def _paisaje(fila) -> dict:
    g = lambda k, dflt=0.0: dflt if k not in fila or pd.isna(fila[k]) else float(fila[k])
    tree, crop, urb = g("tree_pct"), g("crop_pct"), g("urban_pct")
    return {"temp": g("tmean_c", 18.0), "precip": g("precip_anual_mm", 1000.0), "elev": g("elevation_m", 200.0), "agua": g("surface_water_pct"),
            "veg": tree, "agro": crop, "urb": urb, "lat": g("lat"), "lon": g("lon"), "iso": str(fila.get("iso3", ""))}


def _repartir_paises(rank: pd.DataFrame, k: int) -> pd.DataFrame:
    """Elige k candidatas garantizando presencia de cada país: primero las mejores de cada país (cupo parejo), luego se completa por
    afinidad. Evita que un solo país vecino (p. ej. Colombia para Ecuador) llene todo el mazo. Resultado ordenado por afinidad."""
    paises = rank["iso3"].nunique()
    cupo = max(2, int(np.ceil(k / max(paises, 1))))
    elegidas = rank.groupby("iso3", sort=False).head(cupo)
    if len(elegidas) < k:
        resto = rank.drop(elegidas.index)
        elegidas = pd.concat([elegidas, resto.head(k - len(elegidas))])
    col = "similitud" if "similitud" in elegidas else elegidas.columns[0]
    return elegidas.sort_values(col, ascending=False).head(k)


def construir(motor, origen: str, ajustes: dict | None = None, k: int = 25, alcance: str = "ALL", orden: str = "SCORE",
              separacion_km: float = 30.0, nombre_prov=None, semilla: int = 7, solo_ids=None) -> list[dict]:
    """Lista de tarjetas (dicts JSON-serializables) para el mazo. alcance ∈ ALL|INTL|LOCAL; orden ∈ SCORE|DIST|SHUFFLE."""
    o = motor._orig_idx.loc[origen]
    iso = o["iso3"]
    kw = dict(otro_pais=(alcance == "INTL"), paises=[iso] if alcance == "LOCAL" else None, separacion_km=separacion_km,
              solo=set(solo_ids) if solo_ids is not None else None)
    rank = motor.ranking(origen, k * 4 if alcance != "LOCAL" else k, ajustes, **kw)
    if alcance != "LOCAL" and len(rank):
        rank = _repartir_paises(rank, k)
    tarjetas = []
    for r in rank.itertuples():
        res = motor.comparar(origen, r.id, ajustes)
        e = explain.explicar(res, o["nombre"], r.nombre)
        score = float(np.clip(res["similitud"] * 100, 10, 99))
        d = motor._orig_idx.loc[r.id]
        prov = nombre_prov(d) if nombre_prov else (str(d["provincia"]) if "provincia" in d and pd.notna(d["provincia"]) else "")
        tarjetas.append({
            "id": r.id, "nombre": r.nombre, "provincia": prov, "iso": r.iso3, "lat": float(r.lat), "lon": float(r.lon),
            "distKm": int(round(_dist_km(o["lat"], o["lon"], r.lat, r.lon))), "score": round(score, 1),
            "triage": semaforo(score, res["en_banda"], res["n_vars"]), "enBanda": res["en_banda"], "nVars": res["n_vars"],
            "internacional": bool(r.iso3 != iso), "cobertura": round(res["cobertura"] * 100),
            "chips": rasgos_comunes(res["detalle"], float(o["lat"]), float(r.lat)), "vars": _fila_vars(res),
            "paisaje": _paisaje(d), "paisajeOrigen": _paisaje(o), "espejo": espejo(res, e, o["nombre"], r.nombre),
            "limites": limites(res, e), "resumen": e["resumen"],
            "nHab": None if "poblacion_geonames" not in d or pd.isna(d["poblacion_geonames"]) else int(d["poblacion_geonames"]),
            "nLoc": None if "n_localidades" not in d or pd.isna(d["n_localidades"]) else int(d["n_localidades"]),
        })
    if orden == "DIST":
        tarjetas.sort(key=lambda t: t["distKm"])
    elif orden == "SHUFFLE":
        np.random.default_rng(semilla).shuffle(tarjetas)
    return tarjetas
