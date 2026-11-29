# Instrucciones persistentes para Claude Code — AmbientIA

## Misión

Construir AmbientIA como un sistema auditable para comparar comunidades y analizar amenazas ambientales usando datos abiertos, fuentes oficiales/científicas y métodos apropiados para cada fenómeno.

## Reglas no negociables

1. **No inventar datos, endpoints, licencias, versiones, resoluciones ni métricas.** Si no están comprobados, marcar `unknown` o `pendiente_verificacion`.
2. **Catálogo no equivale a dato descargado.** Solo afirmar que un archivo existe si está presente y se verificó su checksum.
3. **Cada artefacto conserva procedencia:** fuente, institución, producto, versión, URL, fecha de descarga, periodo, resolución, unidades, CRS, licencia, procesamiento y checksum.
4. **Separar variables y roles.** Predictores, eventos observados, exposición, vulnerabilidad y resultados de modelo van en carpetas/tablas distintas.
5. **No mezclar términos:** pronóstico, proyección, susceptibilidad, escenario y dato estático tienen significados diferentes.
6. **No usar “X % de certeza” sin especificar:** variable/evento, umbral, ubicación, horizonte, método, calibración y periodo de validación.
7. **Probabilidad del evento ≠ exactitud del modelo ≠ cobertura de un intervalo.** Presentarlas por separado.
8. **Validación temporal/espacial fuera de muestra.** Evitar particiones aleatorias cuando causen fuga temporal o espacial.
9. **Preferir la proyección oficial.** Por ejemplo, en Ecuador usar INEC Revisión 2024 como escenario base antes de crear una proyección experimental.
10. **No afirmar predicción exacta de sismos o erupciones.** Para sismos: amenaza probabilística; para volcanes: vigilancia y escenarios de amenaza.
11. **No tratar reanálisis o productos grillados como observaciones perfectas.** Contrastar con datos nacionales/estaciones cuando sea posible.
12. **No redistribuir datos sin revisar licencia.** Guardar enlace y receta de adquisición si la redistribución es incierta.

## Modelo conceptual

```text
amenaza física
+ condiciones del territorio
+ exposición humana e infraestructura
+ vulnerabilidad
+ antecedentes/eventos observados
= análisis de riesgo o afinidad ambiental
```

No crear un “modelo universal” para todos los fenómenos. Cada fenómeno necesita variables, horizonte, física, etiquetas y validación propias.

## Flujo obligatorio al incorporar datos

1. Leer `catalog/sources.json` y `catalog/variables.json`.
2. Confirmar fuente primaria, producto, versión, licencia y método de acceso.
3. Descargar sin alterar el original; calcular SHA-256.
4. Crear sidecar según `schemas/dataset_metadata.schema.json`.
5. Ejecutar controles de rango, unidades, CRS, faltantes, duplicados, cobertura y tiempo.
6. Guardar transformaciones en un pipeline reproducible; nunca editar el original manualmente.
7. Registrar derivados con inputs y parámetros.
8. Solo entonces exponer el dataset al modelado.

## Convenciones clave

- Países: ISO 3166-1 alpha-3 (`ARG`, `COL`, `CUB`, `DOM`, `ECU`).
- Fechas: ISO 8601 y UTC cuando exista hora.
- CRS geográfico de intercambio: `EPSG:4326`; para áreas/distancias usar una proyección métrica apropiada y documentarla.
- Unidades: SI o unidad canónica registrada; nunca inferir unidad por nombre de columna.
- Viento: conservar `u10` y `v10`. Derivar velocidad con `sqrt(u²+v²)` y dirección meteorológica **desde donde viene** con `(270 - degrees(atan2(v,u))) mod 360`; dirección nula si calma.
- Rasters categóricos: remuestreo por vecino más próximo; no bilinear.
- Rasters continuos: el remuestreo debe documentarse.

## Salida mínima de cualquier modelo

Toda predicción/proyección debe cumplir `schemas/model_output.schema.json` e incluir:

- objetivo, lugar y resolución;
- tiempo de emisión y horizonte;
- tipo de resultado;
- modelo y versión;
- fuentes y versiones;
- valor/probabilidad y unidad;
- intervalo/distribución cuando aplique;
- calibración y métricas fuera de muestra;
- calidad de datos;
- limitaciones y dominio de validez;
- indicación de si es oficial o experimental.

## Cómo comunicar incertidumbre

Correcto: “Probabilidad calibrada de 78 % de superar 50 mm en 72 h; intervalo predictivo del 90 %: 42–76 mm; validación 2021–2025; calidad de datos media.”

Incorrecto: “Lloverá con 90 % de certeza.”

La etiqueta cualitativa (`muy_baja` a `muy_alta`) describe **confianza técnica del sistema**, no la probabilidad del evento.

## Antes de cerrar una tarea

- Validar JSON/CSV y esquemas.
- Confirmar que no hay secretos, tokens o datos personales.
- Documentar fuentes y licencias.
- Ejecutar pruebas pertinentes.
- Indicar explícitamente qué se completó, qué no y por qué.

## Adenda del proyecto (reto AmbientIA · CoAfina 2026)

Leer `docs/ALCANCE_PROYECTO.md`. Resumen operativo:

- Producto: afinidad ambiental entre comunidades de ARG, COL, CUB, DOM y ECU, con explicación por variable. No es un sistema de pronóstico.
- Fuera del MVP: pronósticos, amenaza sísmica/volcánica, proyecciones de población.
- Salida de afinidad: `schemas/affinity_output.schema.json` (no `model_output`, que queda para módulos de amenaza).
- Parámetros del método: solo en `config/config.yaml`. Fuentes del reto ausentes del catálogo científico: `catalog/sources_reto.json`.
- Los faltantes son `desconocido`, nunca cero; la línea base es la única que puede rellenar con 0 (a propósito, documentado).
- Eventos observados = validación independiente, nunca parte del perfil.
- Estructura de datos: `datos/` (raw, interim, processed, derived), `modelos/`, `resultados/`. Los datos no se versionan.
- Idioma de documentación: español.
