# Estructura de datos

```text
datos/
├── catalogo/
├── raw/                    # inmutable, fuera de Git si es grande
│   ├── clima/
│   ├── relieve/
│   ├── suelos_geologia/
│   ├── hidrologia/
│   ├── cobertura_cambio/
│   ├── oceano_costas/
│   ├── amenazas_geologicas/
│   ├── exposicion/
│   ├── vulnerabilidad/
│   └── eventos_observados/
├── interim/                # reproyección/limpieza reproducible
├── processed/              # variables listas para análisis
└── derived/                # indicadores y features
modelos/
├── fisicos/
├── estadisticos/
├── calibracion/
├── incertidumbre/
└── registry/
resultados/
├── hindcasts/
├── validacion/
└── produccion/
```

## Convención de nombres

```text
{ISO3}_{variable}_{source}_{version}_{start}_{end}_{resolution}.{ext}
```

Ejemplo: `ECU_precip_daily_chirps_v3_1981_2025_005deg.nc`.

## Sidecars

Cada archivo `x.ext` debe acompañarse de `x.metadata.json`. El sidecar incluye checksum del dato, no del sidecar. Los derivados agregan `parents` y parámetros.

## Separación semántica

- `predictors`: variables explicativas.
- `events`: etiquetas observadas.
- `exposure`: personas/activos.
- `vulnerability`: condiciones sociales.
- `model_outputs`: resultados con versión.

No unir todo en un CSV maestro. Usar claves espacio-temporales explícitas y documentar el método de unión.
