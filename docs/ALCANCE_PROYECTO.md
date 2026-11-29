# Alcance del proyecto: afinidad ambiental (AmbientIA · CoAfina 2026)

Este documento fija cómo se usa el kit científico (`docs/00`–`08`, `CLAUDE.md`) dentro del reto.

## Producto
Dada una comunidad de ARG, COL, CUB, DOM o ECU, devolver comunidades **de otros países** ambientalmente afines, con explicación por variable, cobertura de datos y limitaciones.

## Qué se toma del kit
- Reglas de `CLAUDE.md` (procedencia, no inventar datos, separación semántica, CRS métrico, vecino más próximo en categóricos).
- Catálogo `catalog/` (20 fuentes, 58 variables) + `catalog/sources_reto.json` (fuentes del kit del reto ausentes en el catálogo científico).
- Estructura `datos/ modelos/ resultados/` y sidecars de metadatos por archivo.
- Etiquetas de confianza técnica (`config/confidence_levels.yaml`) con evidencia explícita.

## Qué NO entra al MVP
Pronósticos, calibración probabilística de eventos, amenaza sísmica/volcánica, proyecciones de población, modelos hidráulicos. Son del nivel 3 del plan (`07_plan_implementacion.md`) y no sirven a la afinidad.

## Cómo se usan los eventos observados
NASA GLC, FIRMS e IBTrACS **no** forman parte del perfil. Se usan como validación independiente: si el método acierta, comunidades afines deberían compartir regímenes de eventos parecidos. Se documentan los sesgos de reporte y se valida por bloques espaciales.

## Tipo de resultado
La afinidad es una comparación de atributos territoriales, no un pronóstico. Su salida se define en `schemas/affinity_output.schema.json` (extensión del proyecto). `model_output.schema.json` queda para eventuales módulos de amenaza.

## Terminología
Similitud ≠ probabilidad de evento ≠ exactitud del modelo. La cobertura de datos es la fracción del peso disponible, no una probabilidad.

## Integridad del kit
`MANIFEST.sha256` corresponde al kit original 1.0.0 (37 archivos verificados al integrarlo). Los archivos añadidos o modificados después no figuran en él.
