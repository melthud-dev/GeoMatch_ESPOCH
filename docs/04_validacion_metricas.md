# Validación y métricas

## Particiones

Para datos temporales: entrenamiento → calibración → prueba final, siempre en orden temporal. Usar hindcasts/retropronósticos cuando corresponda. Para mapas, evaluar también generalización espacial por bloques o cuencas.

## Métricas

**Probabilidades:** Brier Score, Log Loss, curva de calibración, ECE, ROC-AUC, PR-AUC.  
**Continuas:** MAE, RMSE, sesgo, CRPS, cobertura y anchura del intervalo.  
**Mapas de eventos:** IoU, Critical Success Index, Probability of Detection, False Alarm Ratio.  
**Población:** errores por cohorte/territorio y coherencia de agregación; comparar con revisión oficial disponible.

## Calibración

Platt, isotónica, beta o bayesiana para probabilidades; conformal/quantile methods para intervalos, con conjunto de calibración separado. Reportar diagramas de fiabilidad y tamaño de muestra por bin.

## Eventos raros

- No usar solo accuracy.
- Reportar prevalencia.
- Priorizar PR-AUC, sensibilidad, precisión y falsas alarmas.
- Evitar sobremuestreo antes de la partición.

## Regla de producción

No promover un modelo si no hay prueba fuera de muestra, registro de versión, periodo de evaluación, baseline y análisis de deriva/dominio.
