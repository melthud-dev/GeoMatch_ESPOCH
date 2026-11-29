"""Construcción de la salida auditable (esquema schemas/climate_expectation_output.schema.json) y textos de método.

Reglas de comunicación (CLAUDE.md): nunca «X % de certeza»; se declara variable, fecha, lugar, método, periodo de datos,
intervalo con su nivel nominal, validación fuera de muestra y limitaciones. Expectativa climática ≠ pronóstico.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import jsonschema
import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
ESQUEMA = ROOT / "schemas" / "climate_expectation_output.schema.json"

METODO_ESTADISTICO = {
    "name": "Climatología condicional con corrección de tendencia (Theil–Sen) y modelo húmedo/seco–Gamma para la lluvia",
    "family": "statistical",
    "description": (
        "Se reúnen los valores diarios de la misma época del año (fecha ± 7 días) de todos los años de la serie histórica. "
        "Temperaturas: cada valor se lleva al año objetivo sumando la tendencia lineal robusta (pendiente de Theil–Sen de las "
        "medias anuales de la ventana) y se toman cuantiles empíricos. Radiación: cuantiles empíricos sin tendencia. Precipitación: "
        "probabilidad de día húmedo (≥ 1 mm) con intervalo de Wilson y cantidad en días húmedos ~ Gamma ajustada a los excesos sobre "
        "el umbral (máxima verosimilitud). No usa condiciones meteorológicas actuales: describe lo TÍPICO, no lo que pasará."),
    "references": [
        "Sen, P.K. (1968). Estimates of the regression coefficient based on Kendall's tau. JASA 63, 1379–1389.",
        "Wilks, D.S. (2011). Statistical Methods in the Atmospheric Sciences, 3.ª ed., Academic Press (modelos húmedo/seco y Gamma).",
        "WMO-No. 1203 (2017). Guidelines on the Calculation of Climate Normals.",
        "Gneiting, T. y Raftery, A.E. (2007). Strictly proper scoring rules, prediction, and estimation. JASA 102, 359–378 (pérdida pinball/Brier)."],
}
METODO_FISICO = {
    "name": "Predicción numérica del tiempo (NWP) — modelos operativos vía Open-Meteo",
    "family": "physical",
    "description": (
        "Modelos numéricos operativos que integran las ecuaciones de la dinámica atmosférica a partir del estado actual de la "
        "atmósfera. Open-Meteo combina modelos de servicios meteorológicos nacionales («best match»); la respuesta no indica "
        "qué modelo concreto se usó para cada punto. El valor es determinista (sin probabilidades) y solo es aplicable en los "
        "primeros 16 días."),
    "references": ["WMO-No. 1091 (2012). Guidelines on Ensemble Prediction Systems and Forecasting (listado en el catálogo del kit)."],
}
LIMITACIONES_ESTADISTICO = [
    "Es una expectativa climática: NO es un pronóstico del tiempo y no sabe si ese día habrá un evento extremo concreto.",
    "El clima es regional (celda de NASA POWER ~50 km): no representa el microclima de la localidad ni de la zona dibujada.",
    "Reanálisis (MERRA-2) con precipitación corregida con observaciones: puede tener sesgos, sobre todo en montaña y en extremos.",
    "No incorpora El Niño/La Niña ni otras señales de variabilidad interanual; la tendencia es lineal y se extrapola.",
    "Cuanto más lejos del último año de datos (2024), mayor la incertidumbre de la tendencia; pasados 30 años no se confía en ella."]
LIMITACIONES_FISICO = ["Solo cubre 16 días; la fiabilidad cae con el horizonte.", "Determinista: no informa la probabilidad del resultado.",
                       "Es un pronóstico regional de malla: puede fallar localmente (sobre todo lluvia convectiva y relieve)."]


def _base(lugar: dict, fecha, variable: str, unidad: str, lead: int, estado_modo: str) -> dict:
    return {"output_id": f"{lugar['nombre'].replace(' ', '_')}_{variable}_{pd.Timestamp(fecha):%Y%m%d}",
            "issued_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "target": {"variable": variable, "unit": unidad, "date": f"{pd.Timestamp(fecha):%Y-%m-%d}"},
            "location": {"kind": lugar["tipo"], "name": lugar["nombre"], "lat": float(lugar["lat"]), "lon": float(lugar["lon"]),
                         "cells": [list(c) for c in lugar.get("celdas", [])], "spatial_resolution": "celda NASA POWER ~0,5° x 0,625°"},
            "horizon": {"lead_days": int(lead), "note": f"datos: {estado_modo}"}, "status": "experimental"}


def salida_expectativa(lugar, fecha, variable, unidad, lead, res: dict, validacion: dict | None, fuente: dict, modo: str,
                       es_precip: bool = False) -> dict:
    q = res["cuantiles"]
    out = _base(lugar, fecha, variable, unidad, lead, modo)
    out["result_type"] = "climatological_expectation"
    out["method"] = {**METODO_ESTADISTICO, "parameters": {"ventana_dias": res["ventana_dias"], "niveles": list(q),
                                                          "umbral_dia_humedo_mm": res.get("umbral_mm"),
                                                          "tendencia_aplicada": res.get("tendencia_aplicada", False)}}
    out["sources"] = [{"name": "NASA POWER daily (MERRA-2)", "version_or_period": fuente["periodo"],
                       "origin": ", ".join(sorted(set(fuente["origenes"])))}]
    est = {"median": q["p50"], "mean": res.get("media", res.get("esperado_mm")), "unit": unidad, "quantiles": q}
    if es_precip:
        est["probabilities"] = {"dia_humedo(>=%g mm)" % res["umbral_mm"]: res["p_humedo"], **res["prob_excede"]}
    out["estimate"] = est
    out["uncertainty"] = {"kind": "intervalo empírico de la distribución condicional", "interval_nominal": 0.80,
                          "lower": q["p10"], "upper": q["p90"],
                          "note": "p10–p90 de los valores históricos de la ventana; no es un intervalo de confianza de la mediana."}
    out["validation"] = ({"scheme": validacion["esquema"], "period": f"{validacion['anios_validados'][0]}–{validacion['anios_validados'][-1]}",
                          "n": validacion["n"], "metrics": validacion.get("metodo", validacion),
                          "baselines": {k: validacion[k] for k in validacion if k.startswith("base") or k.startswith("habilidad")},
                          "note": "validación sobre la misma serie histórica (hindcast), no sobre eventos futuros"}
                         if validacion else {"scheme": "no ejecutada", "note": "sin validación para esta variable"})
    out["data_quality"] = {"n_observations": int(res["n"]), "missing_fraction": fuente["faltantes"].get(
        {"temperatura media": "tmean_c"}.get(variable, "tmean_c"), None), "origin": ", ".join(sorted(set(fuente["origenes"]))),
        "extrapolation_years": int(res.get("anios_extrapolacion", 0))}
    out["limitations"] = list(LIMITACIONES_ESTADISTICO)
    return out


def salida_nwp(lugar, fecha, variable, unidad, lead, valor: float | None, modo: str) -> dict:
    out = _base(lugar, fecha, variable, unidad, lead, modo)
    out["result_type"] = "forecast"
    out["method"] = {**METODO_FISICO, "parameters": {"horizonte_max_dias": 16}}
    out["sources"] = [{"name": "Open-Meteo forecast API", "version_or_period": "consulta en vivo", "origin": "descarga"}]
    out["estimate"] = {"median": None, "mean": None, "unit": unidad, "deterministic_value": valor}
    out["uncertainty"] = {"kind": "no disponible (pronóstico determinista)", "interval_nominal": None, "lower": None, "upper": None,
                          "note": "Compárese con la expectativa climática para ubicar el valor en su distribución histórica."}
    out["validation"] = {"scheme": "no ejecutada en esta app", "note": "la verificación operativa de los modelos NWP la realizan sus servicios meteorológicos"}
    out["data_quality"] = {"origin": "descarga"}
    out["limitations"] = list(LIMITACIONES_FISICO)
    return out


def validar(salida: dict) -> None:
    jsonschema.validate(salida, json.loads(ESQUEMA.read_text(encoding="utf-8")))


def a_json(salida: dict) -> str:
    return json.dumps(salida, ensure_ascii=False, indent=2, default=float)
