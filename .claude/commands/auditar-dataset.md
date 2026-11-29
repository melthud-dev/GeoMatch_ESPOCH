# Auditar dataset

1. Identifica archivo y sidecar.
2. Comprueba checksum, fuente, versión, licencia, URL y fecha.
3. Verifica formato, CRS, unidades, cobertura, faltantes, duplicados y rangos.
4. Comprueba que el método de reproyección/remuestreo sea apropiado.
5. Devuelve una tabla `PASS/WARN/FAIL`, evidencia y correcciones propuestas.
6. No modifiques el original.
