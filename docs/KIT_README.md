# AmbientIA · Kit científico para Claude Code

Versión del kit: **2026-11-27**  
Destino: `agusbrod-cell/AmbientIA-CoAfina`

Este paquete reúne en formatos legibles por humanos y máquinas los lineamientos conversados para convertir el catálogo de fuentes de AmbientIA en una base de trabajo **trazable, modular y científicamente defendible**.

## Qué incluye

- `CLAUDE.md`: reglas persistentes para Claude Code.
- `catalog/`: fuentes verificadas, variables y perfiles por país en JSON/CSV.
- `schemas/`: contratos JSON Schema para metadatos y salidas de modelos.
- `docs/`: arquitectura científica, taxonomía, validación, incertidumbre, trazabilidad y plan de implementación.
- `examples/`: ejemplos ejecutables y manifiestos.
- `.claude/commands/`: flujos de trabajo repetibles para auditar, incorporar fuentes y revisar predicciones.
- `MANIFEST.sha256`: integridad de todos los archivos del kit.

## Qué NO incluye

No contiene los grandes datasets de CHIRPS, ERA5-Land, TerraClimate, DEM, etc. Contiene el catálogo, los contratos y las reglas para descargarlos correctamente. Una fuente listada **no significa** que su dato ya esté descargado ni licenciado para redistribución.

## Uso rápido

1. Descomprimir en la raíz del repositorio.
2. Leer `INTEGRAR.md` antes de reemplazar archivos existentes.
3. Claude Code leerá `CLAUDE.md` al trabajar en el proyecto.
4. Ejecutar:

```bash
python examples/validate_catalog.py
python examples/derive_wind.py --u 3 --v 4
```

5. Para cada dataset real, crear un sidecar de metadatos siguiendo `schemas/dataset_metadata.schema.json` y `templates/dataset_metadata.example.json`.

## Principio rector

**Amenaza física + condiciones del territorio + exposición + vulnerabilidad + antecedentes observados**, manteniendo cada componente separado y conservando fuente, versión, licencia, procesamiento, calidad e incertidumbre.
