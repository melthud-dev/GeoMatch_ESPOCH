"""Escena 3D de una zona dibujada, con capas activables.

Capas: relieve (color por elevación, cobertura, pendiente, temperatura u humedad estimadas por altitud), contorno de la zona,
localidades y atmósfera (nubes, lluvia, sol) por mes.

Importante (se avisa en la interfaz):
  - Nubes, lluvia y sol son una representación ILUSTRATIVA: la cobertura de nubes, la cantidad de gotas y el tamaño del sol
    escalan con valores de NASA POWER (reanálisis regional); no es una simulación meteorológica.
  - Temperatura y humedad «por altitud» son una ESTIMACIÓN física simple (gradientes estándar sobre el valor de la celda del
    modelo), no una medición ni una simulación: ver `campo_atmosferico`.
"""
from __future__ import annotations

import numpy as np
import plotly.graph_objects as go
from scipy.ndimage import gaussian_filter

from ambientia.features import raster

OPCIONES = ["🏔️ Relieve", "📍 Contorno de la zona", "🏘️ Localidades", "☁️ Nubes", "🌧️ Lluvia", "☀️ Sol"]
POR_DEFECTO = ["🏔️ Relieve", "📍 Contorno de la zona", "🏘️ Localidades"]
COLOR_MODOS = ["Elevación", "Cobertura del suelo", "Pendiente", "Temperatura estimada por altitud", "Humedad relativa estimada por altitud"]
LAPSE_T = -6.5       # °C por km: gradiente vertical de la atmósfera estándar (ISA)
LAPSE_TD = -1.8      # °C por km: descenso aproximado del punto de rocío con la altura en aire no saturado (aprox.)
MESES = ["Anual", "Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"]


# ------------------------------------------------------------------ utilidades puras (testeables)
def muestrear(a: np.ndarray, tr, X: np.ndarray, Y: np.ndarray) -> np.ndarray:
    """Valor de la grilla `a` (georreferenciada por `tr`) en las coordenadas (X, Y); NaN fuera de la grilla."""
    cols = np.floor((X - tr.c) / tr.a).astype(int)
    rows = np.floor((Y - tr.f) / tr.e).astype(int)
    ok = (rows >= 0) & (rows < a.shape[0]) & (cols >= 0) & (cols < a.shape[1])
    out = np.full(X.shape, np.nan)
    out[ok] = a[rows[ok], cols[ok]]
    return out


def mascara_nubes(n: int, fraccion: float, semilla: int = 7) -> np.ndarray:
    """Máscara booleana n x n de nubes cuya fracción cubierta ≈ `fraccion` (0–1), con manchas suaves y reproducibles."""
    fraccion = float(np.clip(fraccion, 0.0, 1.0))
    if fraccion <= 0:
        return np.zeros((n, n), bool)
    if fraccion >= 1:
        return np.ones((n, n), bool)
    ruido = gaussian_filter(np.random.default_rng(semilla).normal(size=(n, n)), sigma=max(n / 12, 1), mode="wrap")
    return ruido >= np.quantile(ruido, 1.0 - fraccion)


def cantidad_gotas(precip_mm: float, precip_max_mm: float, max_gotas: int = 300) -> int:
    """Número de trazos de lluvia, proporcional a la precipitación respecto al mes más lluvioso del año."""
    if precip_max_mm <= 0 or precip_mm <= 0:
        return 0
    return int(round(min(max_gotas, max_gotas * precip_mm / precip_max_mm)))


def _dem_en(g, x, y):
    xs, ys = g["xs"], g["ys"]
    dx, dy = xs[1] - xs[0], ys[0] - ys[1]
    c = np.clip(np.round((np.asarray(x) - xs[0]) / dx).astype(int), 0, len(xs) - 1)
    r = np.clip(np.round((ys[0] - np.asarray(y)) / dy).astype(int), 0, len(ys) - 1)
    return g["dem"][r, c].astype(float)


def valores_mes(clima: dict, mes: str):
    """(nubosidad %, precipitación del periodo mm, precipitación mensual máx mm, radiación MJ/m²/día, radiación máx, texto)."""
    mm, an = clima["mensual"], clima["anual"]
    if mes == "Anual":
        nub, rad, prec = an["nubosidad_pct"], an["radiacion_mj_m2_dia"], an["precip_anual_mm"] / 12.0
        et = "promedio mensual del año"
    else:
        i = MESES.index(mes)              # «mensual» está indexado 1–12 (MESES[0] es «Anual»)
        nub, rad, prec = mm["nubosidad_pct"][i], mm["radiacion_mj_m2_dia"][i], mm["precip_mm"][i]
        et = mes
    texto = (f"{et}: lluvia {prec:.0f} mm/mes · nubes {nub:.0f} % · radiación {rad:.1f} MJ/m²/día · "
             f"viento {an['viento_ms']:.1f} m/s")
    return nub, prec, float(mm["precip_mm"].max()), rad, float(mm["radiacion_mj_m2_dia"].max()), texto


def _magnus(t):
    """Presión de vapor de saturación (hPa), fórmula de Magnus (Alduchov y Eskridge, 1996)."""
    t = np.asarray(t, float)
    return 6.1094 * np.exp(17.625 * t / (243.04 + t))


def base_atmosferica(clima: dict, mes: str):
    """(T °C, punto de rocío °C, humedad relativa %, elevación de la celda m) del modelo para el mes (o el promedio anual)."""
    mm, an = clima["mensual"], clima["anual"]
    if mes == "Anual":
        t, td, hr = an["tmean_c"], an["t_rocio_c"], an["hr_pct"]
    else:
        i = MESES.index(mes)              # «mensual» está indexado 1–12
        t, td, hr = mm["t_media_c"][i], mm["t_rocio_c"][i], mm["hr_pct"][i]
    return float(t), float(td), float(hr), float(clima["elevacion_celda_m"])


def campo_atmosferico(clima: dict, z, var: str, mes: str = "Anual") -> np.ndarray:
    """Temperatura (°C) o humedad relativa (%) estimadas a la altura `z` (m) dentro de la zona.

    Método (aproximación física, no medición): se parte del valor de la celda del reanálisis (a su elevación media) y se corrige por
    altura con gradientes estándar: T(z) = T_celda − 6,5 °C/km·Δz ; Td(z) = Td_celda − 1,8 °C/km·Δz ; HR = e_s(Td)/e_s(T)·100 (Magnus).
    Sirve para ver el patrón vertical (más frío y más húmedo arriba), no para predecir el valor exacto de un punto.
    """
    t0, td0, _, z0 = base_atmosferica(clima, mes)
    dz = (np.asarray(z, float) - z0) / 1000.0
    t = t0 + LAPSE_T * dz
    if var == "temperatura":
        return t
    td = np.minimum(td0 + LAPSE_TD * dz, t)          # el rocío no puede superar la temperatura
    return np.clip(100.0 * _magnus(td) / _magnus(t), 0.0, 100.0)


# ------------------------------------------------------------------ construcción de la figura
def figura(pz: dict, poly, visibles: list[str], color_modo="Elevación", exag=2.0, solo_zona=False,
           clima: dict | None = None, mes="Anual", localidades=None) -> tuple[go.Figure, dict]:
    g = pz["grids"]
    dem, wc, mask, xs, ys = g["dem"], g["wc"], g["mask"], g["xs"], g["ys"]
    paso = max(1, len(xs) // 110)
    sl = (slice(None, None, paso), slice(None, None, paso))
    X, Y = np.meshgrid(xs[::paso], ys[::paso])
    z = dem[sl].astype(float)
    m = mask[sl]
    zc = np.where(m, z, np.nan) if solo_zona else z
    ext_x, ext_y = g["px_m"] * len(xs), g["py_m"] * len(ys)
    ancho = max(ext_x, ext_y)
    zmin, zmax = float(np.nanmin(z)), float(np.nanmax(z))
    rango = max(zmax - zmin, 1.0)
    info = {"avisos": []}
    fig = go.Figure()
    z_extremos = [zmin, zmax]

    # ---- relieve ----
    if "🏔️ Relieve" in visibles:
        kw = dict(colorscale="Earth", colorbar=dict(title="m", x=1.02, y=0.78, len=0.38))
        sc = None
        if color_modo == "Cobertura del suelo":
            codigos = list(raster.WC_CLASES)
            idx = {c: i for i, c in enumerate(codigos)}
            sc = np.vectorize(lambda c: idx.get(int(c), np.nan))(wc[sl]).astype(float)
            n = len(codigos)
            escala = []
            for i, c in enumerate(codigos):
                col = raster.WC_CLASES[c][1]
                escala += [[i / n, col], [(i + 1) / n, col]]
            kw = dict(surfacecolor=sc, colorscale=escala, cmin=0, cmax=n, showscale=False)
        elif color_modo == "Pendiente":
            rell = np.where(np.isfinite(z), z, np.nanmean(z))
            gy, gx = np.gradient(rell, g["py_m"] * paso, g["px_m"] * paso)
            sc = np.degrees(np.arctan(np.hypot(gx, gy)))
            kw = dict(surfacecolor=sc, colorscale="YlOrRd", colorbar=dict(title="°", x=1.02, y=0.78, len=0.38))
        elif color_modo.startswith(("Temperatura", "Humedad")):
            if clima is None:
                info["avisos"].append("Sin datos atmosféricos para colorear por temperatura o humedad (la capa de atmósfera no se pudo obtener).")
            else:
                hum = color_modo.startswith("Humedad")
                sc = campo_atmosferico(clima, z, "humedad" if hum else "temperatura", mes)
                kw = dict(surfacecolor=sc, colorscale="Blues" if hum else "RdYlBu_r",
                          colorbar=dict(title="%" if hum else "°C", x=1.02, y=0.78, len=0.38))
                info["campo"] = f"{color_modo} · {mes}: de {np.nanmin(sc):.1f} a {np.nanmax(sc):.1f} {'%' if hum else '°C'} en la zona"
        fig.add_trace(go.Surface(x=X, y=Y, z=zc, name="Relieve", showlegend=True, **kw))

    # ---- contorno ----
    ring = np.array(poly.exterior.coords)
    z_ring = np.nan_to_num(_dem_en(g, ring[:, 0], ring[:, 1]), nan=zmin) + 0.01 * rango
    if "📍 Contorno de la zona" in visibles:
        fig.add_trace(go.Scatter3d(x=ring[:, 0], y=ring[:, 1], z=z_ring, mode="lines", line=dict(color="red", width=6),
                                   name="Contorno de la zona", showlegend=True))

    # ---- localidades ----
    if "🏘️ Localidades" in visibles and localidades is not None and len(localidades):
        loc = localidades.sort_values("poblacion_geonames", ascending=False).head(40)
        zl = np.nan_to_num(_dem_en(g, loc["longitud"].to_numpy(), loc["latitud"].to_numpy()), nan=zmin) + 0.03 * rango
        fig.add_trace(go.Scatter3d(x=loc["longitud"], y=loc["latitud"], z=zl, mode="markers+text", text=loc["nombre"],
                                   textposition="top center", marker=dict(size=4, color="black"), name="Localidades GeoNames",
                                   showlegend=True))

    # ---- atmósfera ----
    quiere_atm = any(o in visibles for o in ("☁️ Nubes", "🌧️ Lluvia", "☀️ Sol"))
    if quiere_atm and clima is None:
        info["avisos"].append("Sin datos atmosféricos para esta zona (la capa de atmósfera no se pudo obtener).")
    elif quiere_atm:
        nub, prec, prec_max, rad, rad_max, texto = valores_mes(clima, mes)
        info["atmosfera"] = texto
        z_nube = zmax + 0.25 * rango + 20
        n_c = 36
        semilla = 7 + (MESES.index(mes) if mes in MESES else 0)
        mnub = mascara_nubes(n_c, nub / 100.0, semilla)
        xc, yc = np.linspace(xs.min(), xs.max(), n_c), np.linspace(ys.max(), ys.min(), n_c)
        z_extremos.append(z_nube)
        if "☁️ Nubes" in visibles:
            XC, YC = np.meshgrid(xc, yc)
            fig.add_trace(go.Surface(x=XC, y=YC, z=np.where(mnub, z_nube, np.nan), surfacecolor=np.zeros((n_c, n_c)),
                                     colorscale=[[0, "white"], [1, "white"]], showscale=False, opacity=0.55, name=f"Nubes ({nub:.0f} %)",
                                     showlegend=True, hoverinfo="skip"))
        if "🌧️ Lluvia" in visibles:
            n_g = cantidad_gotas(prec, prec_max)
            celdas = np.argwhere(mnub)
            if n_g > 0 and len(celdas):
                rng = np.random.default_rng(semilla + 100)
                pick = celdas[rng.integers(0, len(celdas), n_g)]
                gx = xc[pick[:, 1]] + rng.uniform(-0.5, 0.5, n_g) * (xc[1] - xc[0])
                gy = yc[pick[:, 0]] + rng.uniform(-0.5, 0.5, n_g) * (yc[0] - yc[1])
                gz = np.nan_to_num(_dem_en(g, gx, gy), nan=zmin)
                px, py, pzz = [], [], []
                for a, b, c0, c1 in zip(gx, gy, gz, np.full(n_g, z_nube)):
                    px += [a, a, None]
                    py += [b, b, None]
                    pzz += [c1, c0, None]
                fig.add_trace(go.Scatter3d(x=px, y=py, z=pzz, mode="lines", line=dict(color="#4c78a8", width=2),
                                           name=f"Lluvia ({prec:.0f} mm/mes)", showlegend=True, hoverinfo="skip"))
                # parámetros para que el navegador anime las gotas cayendo (la traza de arriba es el cuadro inicial)
                info["lluvia"] = {"idx": len(fig.data) - 1, "x": [float(v) for v in gx], "y": [float(v) for v in gy],
                                  "zt": [float(z_nube)] * n_g, "zb": [float(v) for v in gz], "largo": 0.14}
            elif n_g > 0:
                info["avisos"].append("Hay lluvia pero no hay nubes ese mes en la representación (nubosidad ≈ 0 %).")
        if "☀️ Sol" in visibles:
            tam = 8 + 12 * (rad / rad_max if rad_max > 0 else 0)
            fig.add_trace(go.Scatter3d(x=[xs.max()], y=[ys.max()], z=[z_nube + 0.12 * rango + 15], mode="markers+text",
                                       marker=dict(size=tam, color="gold", line=dict(color="orange", width=2)),
                                       text=[f"{rad:.1f} MJ/m²/día"], textposition="bottom center", name=f"Sol ({rad:.1f} MJ/m²/día)",
                                       showlegend=True))
            z_extremos.append(z_nube + 0.12 * rango + 15)

    zlo, zhi = min(z_extremos), max(z_extremos)
    fig.update_layout(height=700, margin=dict(l=0, r=0, t=10, b=0), legend=dict(orientation="h", y=-0.02),
                      scene=dict(aspectmode="manual", camera=dict(eye=dict(x=0.85, y=-1.0, z=0.75), center=dict(x=0, y=0, z=-0.15)),
                                 aspectratio=dict(x=ext_x / ancho, y=ext_y / ancho, z=float(np.clip((zhi - zlo) / ancho * exag, 0.05, 0.9))),
                                 xaxis_title="Lon", yaxis_title="Lat", zaxis_title="Altura (m)"))
    return fig, info
