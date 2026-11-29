"""Motor de afinidad: perfiles -> similitud por dimensión (Gower ponderado) + línea base + explicación.

Reglas (ver CLAUDE.md): NaN = desconocido, se excluye y se reponderan los pesos; la cobertura
se reporta aparte y no es una probabilidad. Solo la línea base rellena con 0 (a propósito).
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

META = ["id", "nombre", "iso3", "lat", "lon"]


def _dist_km(lat0, lon0, lat1, lon1):
    """Distancia haversine en km (NaN si falta alguna coordenada: no se considera cercana)."""
    if any(np.isnan([lat0, lon0, lat1, lon1])):
        return float("inf")
    p0, p1 = np.radians(lat0), np.radians(lat1)
    a = np.sin((p1 - p0) / 2) ** 2 + np.cos(p0) * np.cos(p1) * np.sin(np.radians(lon1 - lon0) / 2) ** 2
    return float(2 * 6371.0088 * np.arcsin(np.sqrt(a)))


@dataclass
class Motor:
    perfiles: pd.DataFrame            # meta + columnas del perfil (valores originales)
    config: dict
    metodo: str = "gower"             # "gower" (distancia al rango) | "gauss" (S_bio: similitud gaussiana con tolerancia σ)

    def __post_init__(self):
        c = self.config
        self.dims = {k: v for k, v in c["dimensiones"].items() if v["peso"] > 0 and v["columnas"]}
        self.cols = [x for d in self.dims.values() for x in d["columnas"]]
        tr = c["perfil"].get("transformaciones", {})
        self.perfiles = self.perfiles.copy()
        for col in self.cols:                       # columna sin fuente cargada aún = desconocida (NaN), no error
            if col not in self.perfiles.columns:
                self.perfiles[col] = np.nan
        t = self.perfiles.copy()
        for col, f in tr.items():
            if col in t and f == "log1p":
                t[col] = np.log1p(t[col])
        self.t = t.set_index("id")
        self._orig_idx = self.perfiles.set_index("id")
        self.rangos = (self.t[self.cols].max() - self.t[self.cols].min()).replace(0, 1.0)
        # σ de cada variable = desviación estándar en la base (banda de tolerancia de 1σ del método gaussiano)
        self.sigmas = self.t[self.cols].std(ddof=0).replace(0, 1.0).fillna(1.0)
        self.umbral = c["perfil"].get("umbral_coincide", 0.15)

    # ---------- pesos ----------
    def pesos_dimension(self, ajustes: dict | None = None) -> dict:
        w = {k: v["peso"] * (ajustes or {}).get(k, 1.0) for k, v in self.dims.items()}
        topes = {k: v["tope"] for k, v in self.dims.items()}
        return w, topes

    @staticmethod
    def _normalizar_con_topes(w: dict, topes: dict) -> dict:
        """Normaliza y recorta iterativamente para que ninguna dimensión pase su tope."""
        tot = sum(w.values())
        if tot == 0:
            return {k: 0.0 for k in w}
        n = {k: v / tot for k, v in w.items()}
        for _ in range(10):
            exceso = {k: v for k, v in n.items() if v > topes[k] + 1e-12}
            if not exceso:
                break
            libre = {k: v for k, v in n.items() if k not in exceso}
            for k in exceso:
                n[k] = topes[k]
            resto = 1 - sum(n[k] for k in exceso)
            s = sum(libre.values())
            if s == 0:
                break
            for k in libre:
                n[k] = libre[k] / s * resto
        return n

    # ---------- comparación ----------
    def comparar(self, origen: str, candidato: str, ajustes: dict | None = None) -> dict:
        w, topes = self.pesos_dimension(ajustes)
        a, b = self.t.loc[origen], self.t.loc[candidato]
        por_dim, filas = {}, []
        for k, d in self.dims.items():
            ds, n_ok = [], 0
            for col in d["columnas"]:
                x, y = a[col], b[col]
                if pd.isna(x) or pd.isna(y):
                    filas.append({"dimension": k, "variable": col, "origen": self._orig(origen, col),
                                  "candidato": self._orig(candidato, col), "dif_norm": np.nan, "z": np.nan, "estado": "desconocido"})
                    continue
                dn = abs(x - y) / self.rangos[col]
                z = abs(x - y) / self.sigmas[col]
                ds.append(1.0 - float(np.exp(-0.5 * z * z)) if self.metodo == "gauss" else dn)
                n_ok += 1
                coincide = (z <= 1.0) if self.metodo == "gauss" else (dn < self.umbral)
                filas.append({"dimension": k, "variable": col, "origen": self._orig(origen, col),
                              "candidato": self._orig(candidato, col), "dif_norm": dn, "z": float(z),
                              "estado": "coincide" if coincide else "difiere"})
            por_dim[k] = {"dist": float(np.mean(ds)) if ds else np.nan, "frac": n_ok / len(d["columnas"])}
        disp = {k: w[k] for k in w if not np.isnan(por_dim[k]["dist"])}
        if not disp:
            return {"similitud": np.nan, "cobertura": 0.0, "dims": por_dim, "detalle": pd.DataFrame(filas), "pesos": {}}
        pesos = self._normalizar_con_topes(disp, topes)
        dist = sum(pesos[k] * por_dim[k]["dist"] for k in pesos)
        tot_w = sum(w.values())
        cobertura = sum(w[k] * por_dim[k]["frac"] for k in w) / tot_w if tot_w else 0.0
        det = pd.DataFrame(filas)
        con_dato = det[det.estado != "desconocido"]
        return {"similitud": 1 - dist, "cobertura": cobertura, "dims": por_dim, "detalle": det, "pesos": pesos,
                "en_banda": int((con_dato["z"] <= 1.0).sum()), "n_vars": int(len(con_dato)), "metodo": self.metodo}

    def _orig(self, id_, col):
        return self._orig_idx.at[id_, col]

    def con_zona(self, fila: dict, id_: str = "ZONA", nombre: str = "Zona dibujada") -> "Motor":
        """Motor ampliado con un perfil externo (p. ej. una zona dibujada). Columnas ausentes = desconocido."""
        base = {"id": id_, "nombre": nombre, "iso3": "—", "lat": fila.get("lat", np.nan), "lon": fila.get("lon", np.nan)}
        base.update({c: fila.get(c, np.nan) for c in self.cols})
        df = pd.concat([self.perfiles, pd.DataFrame([base])], ignore_index=True)
        return Motor(df, self.config, self.metodo)

    def ranking(self, origen: str, top_k: int = 5, ajustes: dict | None = None, otro_pais: bool = True,
                paises: list | None = None, excluir: list | None = None,
                separacion_km: float = 0.0, solo: set | None = None) -> pd.DataFrame:
        """Top-k por similitud Gower ponderada (vectorizado). Misma lógica que `comparar`: NaN = desconocido,
        pesos reponderados con topes sobre las dimensiones con dato, cobertura aparte."""
        iso = self.t.loc[origen, "iso3"]
        excl = set(excluir or [])
        ids = np.array([i for i in self.t.index if i != origen and (not otro_pais or self.t.loc[i, "iso3"] != iso)
                        and (paises is None or self.t.loc[i, "iso3"] in paises) and (not excluir or i not in excl)
                        and (solo is None or i in solo)])
        if len(ids) == 0:
            return pd.DataFrame(columns=["rank", "id", "similitud", "cobertura", "nombre", "iso3", "lat", "lon"])
        w, topes = self.pesos_dimension(ajustes)
        tot_w = sum(w.values())
        arr = self.t.loc[ids, self.cols].to_numpy(float)
        o = self.t.loc[origen, self.cols].to_numpy(float)
        if self.metodo == "gauss":                                   # 1 − exp(−½ z²): distancia de la similitud gaussiana
            D = 1.0 - np.exp(-0.5 * (np.abs(arr - o) / self.sigmas.to_numpy(float)) ** 2)
        else:
            D = np.abs(arr - o) / self.rangos.to_numpy(float)        # NaN donde falta origen o candidato
        pos = {c: j for j, c in enumerate(self.cols)}
        nombres = list(self.dims)
        dist = np.full((len(ids), len(nombres)), np.nan)
        frac = np.zeros((len(ids), len(nombres)))
        for k, d in enumerate(nombres):
            idx = [pos[c] for c in self.dims[d]["columnas"]]
            sub = D[:, idx]
            valido = ~np.isnan(sub)
            cnt = valido.sum(1)
            suma = np.where(valido, sub, 0.0).sum(1)
            dist[:, k] = np.where(cnt > 0, suma / np.maximum(cnt, 1), np.nan)
            frac[:, k] = cnt / len(idx)
        sim = np.full(len(ids), np.nan)
        disponible = ~np.isnan(dist)
        patrones = {}
        for r, fila in enumerate(map(tuple, disponible)):
            patrones.setdefault(fila, []).append(r)
        for fila, rows in patrones.items():
            if not any(fila):
                continue
            wk = {nombres[k]: w[nombres[k]] for k in range(len(nombres)) if fila[k]}
            nw = self._normalizar_con_topes(wk, topes)
            vec = np.array([nw.get(nombres[k], 0.0) for k in range(len(nombres))])
            rows = np.array(rows)
            sim[rows] = 1 - np.nansum(dist[rows] * vec, axis=1)
        cob = (frac * np.array([w[n] for n in nombres])).sum(1) / tot_w if tot_w else np.zeros(len(ids))
        df = pd.DataFrame({"id": ids, "similitud": sim, "cobertura": cob}).dropna(subset=["similitud"])
        df = df.sort_values("similitud", ascending=False).reset_index(drop=True)
        meta = self.perfiles.set_index("id")[["nombre", "iso3", "lat", "lon"]]
        df = df.join(meta, on="id")
        if separacion_km > 0 and len(df) > 1:
            # evita que el top sea la misma metrópoli repetida (barrios/localidades vecinas): greedy por similitud
            elegidos = []
            la, lo = df["lat"].to_numpy(float), df["lon"].to_numpy(float)
            o_lat, o_lon = float(self.t.at[origen, "lat"]), float(self.t.at[origen, "lon"])
            for i in range(len(df)):
                if _dist_km(la[i], lo[i], o_lat, o_lon) < separacion_km:     # un barrio/suburbio del propio origen no es un match
                    continue
                if all(_dist_km(la[i], lo[i], la[j], lo[j]) >= separacion_km for j in elegidos):
                    elegidos.append(i)
                if len(elegidos) == top_k:
                    break
            df = df.iloc[elegidos].reset_index(drop=True)
        else:
            df = df.head(top_k).reset_index(drop=True)
        df.insert(0, "rank", df.index + 1)
        return df

    def baseline(self, origen: str, top_k: int = 5, otro_pais: bool = True) -> pd.DataFrame:
        """Euclídea sobre z-scores sin pesos; rellena faltantes con 0 (debilidad documentada)."""
        z = (self.t[self.cols] - self.t[self.cols].mean()) / self.t[self.cols].std(ddof=0)
        z = z.fillna(0)
        d = np.sqrt(((z - z.loc[origen]) ** 2).sum(axis=1)).drop(origen)
        if otro_pais:
            d = d[self.t.loc[d.index, "iso3"] != self.t.loc[origen, "iso3"]]
        d = d.nsmallest(top_k)
        out = pd.DataFrame({"id": d.index, "distancia_z": d.values})
        out.insert(0, "rank", out.index + 1)
        return out.join(self.perfiles.set_index("id")[["nombre", "iso3"]], on="id")

    def perfil_normalizado(self, id_: str) -> pd.Series:
        """Valor de cada dimensión en [0,1] (min-max por variable, promedio por dimensión) para radar."""
        mm = (self.t[self.cols] - self.t[self.cols].min()) / self.rangos
        fila = mm.loc[id_]
        return pd.Series({k: fila[d["columnas"]].mean() for k, d in self.dims.items()})
