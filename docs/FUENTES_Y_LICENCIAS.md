# Fuentes y licencias

Catálogo completo: `fuentes.csv` del kit (revisión 2026-11-22).

| Fuente | Rol aquí | Licencia | Nota |
|---|---|---|---|
| GeoNames cities500 | Localidades (puntos) | CC BY 4.0 | Puntos, no límites |
| ESA WorldCover 2021 v200 | Suelo | CC BY 4.0 | No restar 2020 de 2021 |
| GHS POP / BUILT-S R2023A (2020, 1 km) | Presión humana | CC BY 4.0 | Mollweide |
| BasinATLAS v1.0 | Hidrología | CC BY 4.0 | Subcuenca ≠ municipio |
| Hansen GFC v1.13 | Bosque | CC BY 4.0 | Pérdida ≠ deforestación permanente |
| OSM | Residuos (presión) | ODbL 1.0 | Share-alike; cobertura desigual |
| Climate TRACE | Ilustrativo | CC BY 4.0 (con excepciones) | Muestras de 3 registros por país |
| geoBoundaries / Natural Earth | Contexto | por archivo / dominio público | Solo ARG y ECU ADM1 |

Cada derivado se registra en `datos/derived/registro_derivados.csv`. Imágenes y logos del kit no tienen licencia abierta: no se reutilizan.


## Catálogos
- `catalog/sources.json`: 20 fuentes del kit científico (verificadas 2026-11-27 según el kit).
- `catalog/sources_reto.json`: GeoNames, Hansen, OSM, Climate TRACE, geoBoundaries y Natural Earth (kit del reto, revisión 2026-11-22).
- Catálogo no equivale a dato descargado: cada archivo real lleva sidecar con sha256.

## Capas de la zona dibujada (análisis automático)
Al cerrar el polígono, `ambientia.features.capas.analizar` lanza en paralelo estas capas. Cada una es independiente: si falla, las demás siguen y el error se muestra (nunca se rellena con 0).

| Capa | Fuente | Acceso | Notas verificadas / no verificadas |
|---|---|---|---|
| Terreno | ESA WorldCover 2021 + Copernicus DEM GLO-30 | COG en AWS, lectura por ventana | Pendiente a escala común ~200 m (igual que localidades) |
| Suelo | SoilGrids 2.0, 0-5 cm, media | WCS de ISRIC | Factores de conversión confirmados en docs ISRIC (arcilla/arena/limo ÷10 → %, SOC ÷10 → g/kg, pH ÷10). **El valor 0 como «sin dato» es una inferencia** (no documentado) |
| Bosque | Hansen GFC v1.13 | GeoTIFF en Google Cloud Storage, por ventana | Año de pérdida = 2000 + valor (convención de Hansen, no re-verificada en la documentación) |
| Agua | JRC Global Surface Water v1.4 (ocurrencia) | GeoTIFF en Google Cloud Storage, por ventana | Histórica; no mide caudal ni riesgo de inundación |
| Atmósfera | NASA POWER 1991–2020 | API de climatología | Unidades verificadas en la API de parámetros de POWER. La convención de `WD10M` (desde/hacia) no está documentada |

Servicios externos contactados desde la app (se envían las coordenadas de la zona): `maps.isric.org`, `power.larc.nasa.gov`, y lecturas de `esa-worldcover` / `copernicus-dem-30m` (AWS) y `storage.googleapis.com` (Hansen, JRC). Términos de uso de NASA POWER, ISRIC y Copernicus DEM: **sin revisar**.

## Open-Meteo Flood API (GloFAS v4) — añadido 2026-11-29
Datos de caudal CC BY 4.0 (atribución a Open-Meteo y a GloFAS/Copernicus). El uso gratuito de la API es **solo no comercial** (< 10.000 llamadas/día, 600/min).
Si el proyecto pasara a un uso comercial haría falta una suscripción (endpoint `customer-api`). Las coordenadas de las localidades/zonas se envían al servicio.
Términos leídos en open-meteo.com/en/terms y /pricing el 2026-11-29.
