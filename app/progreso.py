"""Barra de carga con porcentaje, pasos y tiempo transcurrido. Solo para el hilo principal de Streamlit.

El porcentaje es REAL: sale de pasos o sub-pasos completados (nunca una animación que avanza sola).
"""
import time

import streamlit as st


class Barra:
    def __init__(self, titulo: str, pasos: list[str]):
        self.titulo, self.pasos, self.i, self.sub_frac, self.t0 = titulo, list(pasos), 0, 0.0, time.time()
        self.cont = st.container()
        self.bar = self.cont.progress(0.0, text=f"{titulo}: 0 %")
        self.registro = self.cont.empty()
        self._lineas = []
        self._pintar("iniciando…")

    @property
    def fraccion(self) -> float:
        return min(1.0, (self.i + self.sub_frac) / max(len(self.pasos), 1))

    def _pintar(self, texto: str = "") -> None:
        paso = self.pasos[min(self.i, len(self.pasos) - 1)] if self.pasos else ""
        self.bar.progress(self.fraccion, text=f"{self.titulo}: {int(self.fraccion * 100)} % — {texto or paso} ({int(time.time() - self.t0)} s)")

    def sub(self, frac: float, texto: str = "") -> None:
        """Avance dentro del paso actual (0–1)."""
        self.sub_frac = max(0.0, min(float(frac), 1.0))
        self._pintar(texto)

    def avanzar(self, texto: str = "") -> None:
        """Cierra el paso actual y pasa al siguiente."""
        self.i, self.sub_frac = min(self.i + 1, len(self.pasos)), 0.0
        self._pintar(texto)

    def fijar(self, fraccion: float, texto: str = "") -> None:
        """Fija el porcentaje total directamente (cuando se conoce de otra fuente, p. ej. capas completadas)."""
        self.i, self.sub_frac = 0, max(0.0, min(float(fraccion), 1.0)) * max(len(self.pasos), 1)
        self._pintar(texto)

    def nota(self, linea: str) -> None:
        self._lineas.append(linea)
        self.registro.markdown("\n".join(f"- {x}" for x in self._lineas))

    def fin(self, texto: str = "listo") -> None:
        self.i, self.sub_frac = len(self.pasos), 0.0
        self.bar.progress(1.0, text=f"{self.titulo}: 100 % — {texto} ({int(time.time() - self.t0)} s)")

    def limpiar(self) -> None:
        self.cont.empty()
