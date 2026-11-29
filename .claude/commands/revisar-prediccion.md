# Revisar predicción o proyección

1. Valida contra `schemas/model_output.schema.json`.
2. Separa probabilidad, intervalo, rendimiento y confianza técnica.
3. Revisa fuga temporal/espacial, calibración, baseline y prueba fuera de muestra.
4. Confirma objetivo, umbral, ubicación, horizonte, fuentes y versiones.
5. Marca como no operativa si faltan validación, datos o dominio.
6. Reescribe cualquier “X % de certeza” en lenguaje científicamente específico.
