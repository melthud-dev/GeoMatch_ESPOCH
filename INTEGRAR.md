# Integración segura en AmbientIA-CoAfina

## Opción recomendada

Descomprime este kit en la raíz del repositorio. Los nombres se eligieron para añadir documentación y configuración; no incluyen datasets grandes.

```bash
unzip AmbientIA_Claude_Scientific_Kit_2026-11-27.zip -d /ruta/AmbientIA-CoAfina
cd /ruta/AmbientIA-CoAfina
python examples/validate_catalog.py
```

## Si ya existe `CLAUDE.md`

No lo sobrescribas a ciegas. Fusiona sus instrucciones con este archivo y conserva, como mínimo, las secciones: verdad y trazabilidad, separación semántica, predicción/incertidumbre, validación y límites científicos.

## Ubicación de datos descargados

Los datos reales deben ir en una ubicación no versionada o en almacenamiento de objetos. Usa la estructura descrita en `docs/06_estructura_datos.md`. No subir a Git archivos masivos ni datos cuya licencia impida redistribución.

## Compatibilidad

Todos los textos están en UTF-8 y usan Markdown, JSON, CSV, YAML y Python estándar. Los JSON Schemas usan Draft 2020-12.
