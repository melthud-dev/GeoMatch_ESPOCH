# Taxonomía de resultados

| Tipo | Pregunta | Horizonte típico | Ejemplo correcto |
|---|---|---|---|
| Observación | ¿Qué se midió/estimó para una fecha pasada o actual? | pasado/presente | precipitación observada/reanalizada |
| Pronóstico | ¿Qué puede ocurrir próximamente dadas condiciones actuales? | horas a meses | probabilidad de lluvia intensa en 72 h |
| Proyección | ¿Qué ocurriría bajo supuestos futuros? | años/décadas | población 2035 según escenario oficial |
| Susceptibilidad | ¿Dónde existen condiciones favorables? | estructural | susceptibilidad a deslizamiento |
| Escenario | ¿Qué impacto habría bajo una condición hipotética? | variable | inundación para lluvia de diseño |
| Amenaza probabilística | ¿Con qué frecuencia/intensidad puede ocurrir? | largo plazo | aceleración sísmica para periodo de retorno |
| Dato estático/lento | ¿Qué condición territorial cambia poco? | años | pendiente o geología |

## Regla de nombres

El campo `result_type` siempre usa uno de:

```text
observation, forecast, projection, susceptibility, scenario,
probabilistic_hazard, static_attribute
```

No presentar una climatología histórica como pronóstico ni una proyección condicional como observación futura.
