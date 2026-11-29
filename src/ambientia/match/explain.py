"""Explicación de un match (origen vs candidato) en lenguaje natural + contribuciones por dimensión.

Todo sale de `Motor.comparar`: distancias Gower normalizadas por el RANGO de cada variable en la base.
"Se parecen" describe cercanía de perfil; no afirma causalidad ni recomienda acciones (docs/08_limites_etica.md).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

# variable de la base -> (nombre legible, unidad)
VARIABLES = {
    "precip_anual_mm": ("Precipitación anual", "mm"), "tmean_c": ("Temperatura media", "°C"),
    "tmin_c": ("Temperatura mínima media", "°C"), "tmax_c": ("Temperatura máxima media", "°C"),
    "pet_mm": ("Evapotranspiración potencial (est.)", "mm/año"), "pdsi": ("Índice de sequía PDSI", ""),
    "elevation_m": ("Elevación media", "m"), "slope_deg": ("Pendiente media", "°"),
    "runoff_mm": ("Escorrentía", "mm"), "surface_water_pct": ("Agua superficial (ocurrencia)", "%"),
    "tree_pct": ("Cobertura de árboles", "%"), "crop_pct": ("Cultivos", "%"), "grass_pct": ("Pastizal y matorral", "%"),
    "urban_pct": ("Superficie construida (cobertura)", "%"), "pop_density_km2": ("Densidad de población", "hab/km²"),
    "built_pct": ("Superficie construida", "%"), "forest_loss_pct": ("Pérdida de cobertura arbórea", "%"),
    "waste_sites_10km": ("Sitios de residuos a 10 km", ""), "soil_clay_pct": ("Arcilla del suelo", "%"),
    "soil_sand_pct": ("Arena del suelo", "%"), "soil_soc_gkg": ("Carbono orgánico del suelo", "g/kg"),
    "soil_ph": ("pH del suelo", ""),
    "river_discharge_m3s": ("Caudal medio del río (modelado)", "m³/s"),
    "river_discharge_cv": ("Variabilidad estacional del caudal", ""),
}
# columnas que no son variables ambientales pero aparecen en tablas
COLUMNAS_TABLA = {"nombre": "Nombre", "iso3": "País", "provincia": "Provincia / región", "id": "Código", "lat": "Latitud", "lon": "Longitud",
                  "poblacion_geonames": "Población (GeoNames)", "poblacion_total": "Población total (suma)", "n_localidades": "N.º de localidades",
                  "rank": "#", "similitud": "Similitud", "cobertura": "Cobertura de datos", "dist_km": "Distancia (km)",
                  "hr_pct": "Humedad relativa", "nubosidad_pct": "Nubosidad", "radiacion_mj_m2_dia": "Radiación solar",
                  "viento_ms": "Viento a 10 m", "presion_kpa": "Presión", "t_rocio_c": "Punto de rocío"}


def nombre_legible(col: str, con_unidad: bool = False) -> str:
    """Nombre en español de una columna técnica (p. ej. `tmax_c` → «Temperatura máxima media (°C)»)."""
    if col in VARIABLES:
        n, u = VARIABLES[col]
        return f"{n} ({u})" if con_unidad and u else n
    return COLUMNAS_TABLA.get(col, col)


def legibles(df: pd.DataFrame, con_unidad: bool = True) -> pd.DataFrame:
    """Copia del DataFrame con las columnas técnicas renombradas a nombres entendibles."""
    return df.rename(columns={c: nombre_legible(c, con_unidad) for c in df.columns})


DIMENSIONES = {"clima": "Clima", "relieve": "Relieve", "hidrologia": "Hidrología", "cobertura": "Cobertura del suelo",
               "exposicion": "Exposición humana", "cambio_cobertura": "Cambio de cobertura", "residuos": "Residuos",
               "suelos": "Suelo (propiedades)"}
UMBRALES = ((0.10, "muy parecidas"), (0.20, "parecidas"), (0.35, "algo distintas"), (9.0, "distintas"))


def etiqueta(d: float) -> str:
    return next(t for u, t in UMBRALES if d < u)


def _num(v) -> str:
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return "—"
    v = float(v)
    return f"{v:,.0f}" if abs(v) >= 100 else (f"{v:.1f}" if abs(v) >= 1 else f"{v:.2f}")


def _par(fila) -> str:
    nom, u = VARIABLES.get(fila["variable"], (fila["variable"], ""))
    return f"{nom.lower()} {_num(fila['origen'])} vs {_num(fila['candidato'])}{(' ' + u) if u else ''}"


def explicar(res: dict, nombre_origen: str, nombre_cand: str) -> dict:
    """res = Motor.comparar(...). Devuelve resumen, viñetas, contribuciones por dimensión y avisos."""
    dims, pesos, det = res["dims"], res["pesos"], res["detalle"]
    filas = []
    for k, v in dims.items():
        if np.isnan(v["dist"]):
            continue
        p = pesos.get(k, 0.0)
        filas.append({"dimension": k, "nombre": DIMENSIONES.get(k, k), "peso": p, "dist": v["dist"],
                      "aporte_parecido": p * (1 - v["dist"]), "aporte_diferencia": p * v["dist"],
                      "etiqueta": etiqueta(v["dist"]), "datos": v["frac"]})
    contrib = pd.DataFrame(filas).sort_values("dist") if filas else pd.DataFrame(
        columns=["dimension", "nombre", "peso", "dist", "aporte_parecido", "aporte_diferencia", "etiqueta", "datos"])
    sin_dato = [DIMENSIONES.get(k, k) for k, v in dims.items() if np.isnan(v["dist"])]

    puntos = []
    for r in contrib.itertuples():
        sub = det[(det.dimension == r.dimension) & (det.estado != "desconocido")].sort_values("dif_norm")
        if sub.empty:
            continue
        cercanas = [_par(x) for _, x in sub.head(2).iterrows()]
        lejanas = [_par(x) for _, x in sub.tail(1).iterrows()] if len(sub) > 2 and r.dist >= 0.2 else []
        txt = f"**{r.nombre}** — {r.etiqueta} (distancia {r.dist:.2f}, pesa {r.peso * 100:.0f} % del puntaje): " + "; ".join(cercanas)
        if lejanas:
            txt += f". Lo que más las separa aquí: {lejanas[0]}"
        if r.datos < 1:
            txt += f" _(solo {r.datos * 100:.0f} % de las variables de esta dimensión tienen dato)_"
        puntos.append(txt)

    # diferencias a nivel de VARIABLE: una dimensión puede salir «parecida» en promedio y aun así tener una variable muy distinta
    dif = det[det.estado == "difiere"].sort_values("dif_norm", ascending=False).head(3)
    dif_txt = [_par(x) for _, x in dif.iterrows()]
    if dif_txt:
        puntos.append("**Diferencias a notar (variables que difieren):** " + "; ".join(dif_txt))

    if contrib.empty:
        resumen = f"No hay dimensiones con datos comparables entre {nombre_origen} y {nombre_cand}."
    else:
        top = contrib.head(2)["nombre"].tolist()
        peor = contrib.tail(1)
        resumen = f"**{nombre_cand}** se parece a **{nombre_origen}** sobre todo por " + " y ".join(top).lower()
        if peor.iloc[0]["dist"] >= 0.2:
            resumen += f"; lo que más las diferencia es {peor.iloc[0]['nombre'].lower()} ({peor.iloc[0]['etiqueta']})."
        elif dif_txt:
            resumen += "; ojo, difieren en " + "; ".join(dif_txt[:2]) + "."
        else:
            resumen += "; no hay diferencias marcadas en las variables con dato."
    cautela = None
    if res["cobertura"] < 0.6:
        cautela = (f"Cobertura de datos baja ({res['cobertura'] * 100:.0f} %): esta coincidencia se apoya en pocas dimensiones"
                   + (f"; sin dato: {', '.join(sin_dato)}" if sin_dato else "") + ". Tómala como pista, no como conclusión.")
    elif sin_dato:
        cautela = "Sin dato (no cuentan, no se asumen cero): " + ", ".join(sin_dato) + "."
    return {"resumen": resumen, "puntos": puntos, "contrib": contrib, "sin_dato": sin_dato, "cautela": cautela}


def por_que_corto(res: dict) -> str:
    """Una frase para la tabla del ranking: en qué se parecen y en qué difieren."""
    d = [(k, v["dist"]) for k, v in res["dims"].items() if not np.isnan(v["dist"])]
    if not d:
        return "sin datos comparables"
    d.sort(key=lambda x: x[1])
    cerca = ", ".join(DIMENSIONES.get(k, k).lower() for k, _ in d[:2])
    lejos = [k for k, v in d if v >= 0.2][-1:] if d[-1][1] >= 0.2 else []
    txt = f"se parecen en {cerca}"
    if lejos:
        return txt + f"; difieren en {DIMENSIONES.get(lejos[0], lejos[0]).lower()}"
    dif = res["detalle"][res["detalle"].estado == "difiere"].sort_values("dif_norm", ascending=False).head(1)
    if not dif.empty:
        return txt + f"; ojo: {VARIABLES.get(dif.iloc[0]['variable'], (dif.iloc[0]['variable'], ''))[0].lower()} difiere"
    return txt


def explain_pair(origin: pd.Series, candidate: pd.Series, weights: pd.Series, ranges: pd.Series, umbral: float = 0.15) -> pd.DataFrame:
    """Tabla con diferencia normalizada y estado (coincide / difiere / desconocido) por variable."""
    diff = (origin - candidate).abs() / ranges
    unknown = origin.isna() | candidate.isna()
    out = pd.DataFrame({"origen": origin, "candidato": candidate, "dif_norm": diff, "peso": weights})
    out["estado"] = "desconocido"
    out.loc[~unknown & (diff < umbral), "estado"] = "coincide"
    out.loc[~unknown & (diff >= umbral), "estado"] = "difiere"
    return out
