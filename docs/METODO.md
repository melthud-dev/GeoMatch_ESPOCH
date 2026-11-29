# Método

## Definición de afinidad ambiental
_Pendiente: se completa con los postulados físicos que se elijan._ La afinidad es la similitud del perfil multidimensional (clima, relieve, hidrología, cobertura, exposición, cambio de cobertura, residuos) dentro de un buffer de radio fijo. La proximidad geográfica no entra en el puntaje; solo se usa para exigir que el candidato sea de otro país.

## Unidad de comparación
Buffer circular de 10 km (sensibilidad: 5 y 25 km). Una subcuenca no equivale a un municipio; los atributos de BasinATLAS se asignan por la subcuenca que contiene al punto y se declara así.

## Variables y postulados físicos
Variables candidatas tomadas de `catalog/variables.json` (ids del kit). Los postulados físicos se completan con el equipo.

| Dimensión | variable_id | Postulado / justificación | Fuente | Período |
|---|---|---|---|---|
| clima | precip_monthly, tmin, tmean, tmax, pet, pdsi | _por definir_ | TERRACLIMATE / CHIRPS_V3 | _por definir_ |
| relieve | elevation, slope | _por definir_ | COP_DEM_GLO30 | estático |
| hidrología | basins, runoff, surface_water | _por definir_ | HYDROATLAS / JRC_GSW | _por definir_ |
| cobertura | land_cover | _por definir_ | ESA_WORLDCOVER_2021 | 2021 |
| exposición | population_grid, built_surface | _por definir_ | GHSL | 2020 |
| cambio de cobertura | % pérdida arbórea | _por definir_ | HANSEN_GFC | 2001–2024 |
| residuos | sitios cercanos o desconocido | _por definir_ | OSM / CLIMATE_TRACE | _por definir_ |

## Normalización
_Pendiente_ (transformaciones log, rangos robustos por variable).

## Pesos y topes
Ver `config/config.yaml`. Ninguna dimensión aporta más del tope definido.

## Faltantes
NaN = desconocido. Se excluyen del cálculo, los pesos se renormalizan y se reporta la cobertura. La línea base, a propósito, no lo hace.

## Método principal vs línea base
Principal: Gower ponderado con reponderación. Línea base: euclídea z sin pesos.

## Validación con eventos observados
NASA GLC, FIRMS e IBTrACS no entran al perfil; se usan para comprobar que comunidades afines comparten regímenes de eventos parecidos (bloques espaciales; sesgos de reporte documentados).

## Evaluación
Sensibilidad de pesos (±50%) y radio, pares de control, acuerdo entre método y línea base.

## Matches: ciudad o provincia de otro país, y por qué
- **Nivel localidad:** cada localidad GeoNames es un perfil (buffer de 10 km). El ranking excluye por defecto el país de origen y exige una **separación mínima de 30 km entre matches** (GeoNames lista barrios y pueblos vecinos como localidades distintas; sin esto el top repite la misma ciudad).
- **Nivel provincia:** la provincia es el `admin1` de GeoNames; su perfil es el **promedio de los perfiles de sus localidades** (mínimo 3). Describe dónde hay localidades, no todo el territorio. Los nombres de provincia salen de `datos/raw/geonames/admin1CodesASCII.txt` si existe; si no, se muestra el código y la localidad mayor.
- **Explicación («por qué»):** `ambientia.match.explain` convierte la comparación en texto: dimensiones más cercanas con sus valores, **variables que difieren aunque la dimensión sea «parecida»**, dimensiones sin dato (no cuentan, no se asumen cero) y el aporte de cada dimensión (peso efectivo × cercanía / diferencia). Las etiquetas («muy parecidas» … «distintas») usan umbrales de distancia normalizada por el rango de la base: 0,10 / 0,20 / 0,35.
- **Cautela:** con cobertura < 60 % el texto lo avisa. «Se parece» describe cercanía de perfil, no causalidad.
- **Sesgo conocido:** cuando solo hay pocas dimensiones con dato, las más planas (relieve, cobertura) pesan mucho y favorecen coincidencias entre llanuras urbanas aunque el clima difiera (p. ej. Buenos Aires vs Santo Domingo). Mejora al completar dimensiones y al fijar los pesos con los postulados.

## Hidrología: caudal de río (añadido 2026-11-29)

- **Variables de la dimensión «Hidrología»:** `surface_water_pct` (JRC), `river_discharge_m3s` y `river_discharge_cv` (GloFAS v4 vía Open-Meteo Flood API) y `runoff_mm`
  (BasinATLAS, aún sin fuente cargada → desconocida).
- **Cómo se obtiene el caudal:** por cada celda de 0,05° (~5 km) se consultan 4 ventanas de 14 días de 2021 (feb, may, ago, nov). `river_discharge_m3s` es la media
  de las 4 ventanas (escala log1p en la comparación) y `river_discharge_cv` el coeficiente de variación entre ventanas (variabilidad estacional aproximada).
  Menos de 3 ventanas válidas = desconocido. Se eligió este muestreo por el límite gratuito de Open-Meteo (< 10.000 llamadas/día; una consulta de más de 2 semanas
  cuenta como varias): el trabajo es reanudable (`scripts/construir_caudal.py`).
- **Límites:** valor modelado de la celda, no medido; a 5 km puede no coincidir con el río cercano a la localidad; 4 ventanas de un solo año no son un régimen
  completo. En una zona dibujada se puede pedir el año completo (12 medias mensuales) a demanda.
- **Activar/desactivar y modificar:** en el panel «Variables dentro de cada tema» cada variable se puede apagar (deja de contar; nunca se rellena con 0). El simulador
  de escenarios permite ΔQ (%) del caudal y ΔAgua (puntos) de los candidatos; en la zona dibujada, los mismos ajustes sobre la propia zona. Son ejercicios de
  sensibilidad, no proyecciones hidrológicas.

### Actualización (2026-11-29): el caudal se consulta bajo demanda
No se descarga para todas las localidades. En Geo-Match, la casilla «Incluir caudal de ríos en la comparación» (apagada por defecto) consulta la API solo para la ciudad de origen y
las 60 candidatas que mejor coinciden **sin** caudal; luego recalcula el ranking dentro de ese grupo (todas con el mismo criterio) y el mazo se limita a ellas. Cada celda consultada
se guarda en `datos/interim/caudal_checkpoint.csv` y no se vuelve a pedir. Si la API falla se avisa en pantalla y se compara sin caudal. En el nivel Provincia/región y en modo estático
no está disponible. El script `scripts/construir_caudal.py` (descarga masiva reanudable) queda como opción, pero no es necesario.
