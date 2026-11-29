# Incertidumbre y confianza

## Tres cantidades distintas

1. **Probabilidad del evento:** `P(Y=1|X)`.
2. **Intervalo predictivo:** rango de una variable futura con cobertura nominal.
3. **Desempeño/fiabilidad:** evidencia histórica fuera de muestra.

Nunca convertir `accuracy = 0.90` en “90 % de probabilidad”.

## Fuentes de incertidumbre

- medición y faltantes;
- resolución/interpolación;
- parámetros y estructura del modelo;
- condiciones iniciales;
- escenario futuro;
- variación espacial/temporal;
- cambio de dominio respecto al entrenamiento.

No se suman automáticamente como escalares; se modelan o documentan según el caso.

## Etiqueta de confianza técnica

| Nivel | Condición orientativa |
|---|---|
| muy_baja | datos insuficientes, sin validación o fuera de dominio |
| baja | mala calibración, error alto o cobertura escasa |
| moderada | calibración aceptable con limitaciones relevantes |
| alta | buen desempeño fuera de muestra y datos adecuados |
| muy_alta | robustez temporal, espacial y entre fuentes/modelos independientes |

La etiqueta requiere evidencia en `confidence_evidence`; no debe derivarse solo de un umbral arbitrario.

## Comunicación mínima

- evento/variable y umbral;
- ubicación y resolución;
- horizonte;
- probabilidad calibrada o estimación;
- intervalo y nivel nominal;
- métricas fuera de muestra;
- periodo de validación;
- calidad de datos y limitación principal.
