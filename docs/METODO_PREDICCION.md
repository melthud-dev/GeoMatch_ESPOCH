# Predicción por fecha: método y respaldo científico

Menú «📅 Predicción por fecha». Código: `src/ambientia/prediccion/` (estadística pura, validación, fuentes, servicio, salida) y `app/vistas/prediccion.py`.

## Qué es y qué NO es
- **Expectativa climática (estadística), para cualquier fecha.** Dice qué valores son *típicos* de esa época del año en ese lugar, con la tendencia de largo plazo. **No es un pronóstico del tiempo** (CLAUDE.md, regla 5: una climatología no se presenta como pronóstico).
- **Pronóstico físico (solo próximos 16 días y solo con conexión).** Modelo numérico del tiempo (NWP) servido por Open-Meteo. Es determinista: no informa probabilidades.
- Más allá de ~2 semanas **no existe predicción determinista fiable**; la app no inventa una: muestra la expectativa climática y lo dice.

## Método estadístico
1. **Datos:** serie diaria 1991–2024 de NASA POWER (MERRA-2) para la celda de ~0,5° × 0,625° del lugar (una zona dibujada promedia hasta 9 celdas). Variables: temperatura media/máxima/mínima, precipitación, radiación solar.
2. **Ventana estacional:** valores de la fecha ± 7 días de cada año (calendario de 365 días; el 29 feb se omite).
3. **Variables continuas:** cuantiles empíricos p05–p95. En temperaturas cada valor se lleva al año objetivo con la **tendencia de Theil–Sen** (pendiente robusta de las medias anuales de la ventana; IC 90 %). Radiación: sin tendencia. Más de 30 años de extrapolación se declara no fiable.
4. **Precipitación diaria:** modelo de dos partes (Wilks, 2011): P(día húmedo ≥ 1 mm) empírica con **intervalo de Wilson**, y cantidad en días húmedos = 1 mm + **Gamma** ajustada a los *excesos* sobre el umbral (los días húmedos están truncados; ajustar la Gamma a los datos crudos sesga la forma). Cuantiles y excedencias de la mezcla.
5. **Si la fecha cae dentro de la serie** (p. ej. 2019-04-03) el año objetivo **se excluye** de la estimación y se compara con lo observado: es un hindcast fuera de muestra.

## Validación (siempre visible en la app)
**Leave-one-year-out:** para cada uno de los últimos 12 años se reestima la distribución *sin* ese año y se compara con lo ocurrido en fechas de ese año (cada 10 días). Métricas (Gneiting y Raftery, 2007): error medio de la mediana, **cobertura empírica** del intervalo p10–p90 (ideal ≈ 80 %) y p25–p75 (≈ 50 %), pérdida pinball; en lluvia, **Brier** de P(día húmedo), su habilidad y una tabla de fiabilidad. Líneas base: media anual constante y climatología estacional sin tendencia. La habilidad se informa tal cual, también cuando es ≈ 0 o negativa.

Ejemplo real (Bogotá, 12 años): cobertura p10–p90 = 82 %; habilidad vs constante +10 %; Brier 0,196 vs 0,218 (+10 %). Buenos Aires: +57 % vs constante, −1 % vs estacional (la corrección de tendencia no mejoró en esa celda).

## Comunicación de la incertidumbre
Se reportan intervalos con su nivel nominal (80 %) y su validación; no se afirman «porcentajes de certeza» (probabilidad del evento ≠ exactitud del método ≠ cobertura del intervalo). Cada resultado se puede descargar como JSON conforme a `schemas/climate_expectation_output.schema.json`.

## Limitaciones
- Clima **regional** (celda ~50 km): no es el microclima de la localidad ni de la zona.
- Reanálisis (MERRA-2) con precipitación corregida; sesgos posibles en montaña y extremos.
- No incorpora El Niño/La Niña ni variabilidad interanual; la tendencia es lineal.
- La validación mide qué tan bien se reconstruyen días *históricos*; no garantiza el mismo desempeño en un clima que cambia.
- El pronóstico físico: 16 días, determinista, malla regional; Open-Meteo no indica qué modelo concreto usó.

## Fuente de datos: dinámica, estática y respaldo
- **Dinámico:** usa el almacén local si la celda existe (la historia no cambia) y, si no, la descarga y la guarda. Añade el pronóstico físico si hay conexión y la fecha está a ≤ 16 días.
- **Estático:** solo el almacén local `datos/derived/series_diarias/` (`scripts/construir_series_diarias.py`, ~138 KB por celda). Si una celda falta, lo dice; no inventa.
- **Automático (recomendado):** sondea 5 servicios; si ninguno responde usa lo precargado; si responden algunos, sus capas usan lo precargado y las demás van en vivo.
- **Certificados:** se verifican siempre y se usa el almacén de certificados del sistema (arregla certificados corporativos). Aceptar certificados no verificados es una casilla explícita, desactivada por defecto.

## Referencias metodológicas
- Sen, P.K. (1968). Estimates of the regression coefficient based on Kendall's tau. *JASA* 63, 1379–1389.
- Wilks, D.S. (2011). *Statistical Methods in the Atmospheric Sciences*, 3.ª ed. Academic Press.
- WMO-No. 1203 (2017). *Guidelines on the Calculation of Climate Normals*.
- Gneiting, T. y Raftery, A.E. (2007). Strictly proper scoring rules, prediction, and estimation. *JASA* 102, 359–378.
- WMO-No. 1091 (2012). *Guidelines on Ensemble Prediction Systems and Forecasting* (en el catálogo del kit).
