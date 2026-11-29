# Modelo científico y selección de métodos

## Capas

```text
Datos observados → control de calidad → representación física
→ modelo estadístico/probabilístico → ensamble → calibración
→ incertidumbre → resultado auditable
```

## Matriz por fenómeno

| Fenómeno | Predictores mínimos | Método inicial | Salida válida |
|---|---|---|---|
| Inundación | lluvia, caudal/nivel, DEM, pendiente, flujo, suelo, agua antecedente | lluvia–escorrentía + modelo hidráulico o clasificador calibrado | probabilidad/extensión/profundidad con horizonte |
| Deslizamiento | lluvia acumulada, pendiente, suelo/geología, humedad, eventos | susceptibilidad o probabilidad calibrada; factor de seguridad solo con parámetros locales | mapa de susceptibilidad/probabilidad |
| Incendio | temperatura, HR, viento/ráfaga, precipitación previa, combustible, pendiente | FWI o modelo probabilístico validado | peligro/probabilidad, no ignición exacta |
| Sequía | precipitación, PET, humedad del suelo | SPI/SPEI/PDSI y pronóstico climático | categoría/probabilidad por escala temporal |
| Ciclón | trayectoria/ensamble, viento, lluvia, nivel/oleaje | productos oficiales + modelos de impacto | probabilidad y escenarios de impacto |
| Sismo | catálogo, fallas, suelo, exposición | análisis probabilístico de amenaza | amenaza/escenario; nunca fecha exacta |
| Volcán | vigilancia oficial, zonas de amenaza, viento, lluvia | escenarios oficiales y dispersión | escenario/impacto; nunca fecha exacta sin autoridad |
| Población | edad, sexo, fecundidad, mortalidad, migración | componentes por cohortes | proyección condicional, oficial o experimental |

## Selección de modelos

- Continuas: regresión/quantile regression, GAM, estado-espacio, Random Forest/boosting, bayesianos; series con división temporal.
- Binarias: logística, RF/boosting, bayesianos o ensambles; salida probabilística calibrada.
- Extremos: GEV para máximos por bloques o GPD/POT para excedencias, con diagnóstico de estacionariedad y sensibilidad.
- Física: preferir modelos establecidos y datos de modelos operativos antes que reimplementar dinámica atmosférica completa.

La complejidad debe justificarse por mejora fuera de muestra, no por novedad algorítmica.
