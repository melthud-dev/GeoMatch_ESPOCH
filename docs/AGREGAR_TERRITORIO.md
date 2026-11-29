# Cómo agregar un territorio

1. Añadir el código ISO3 a `paises` en `config/config.yaml`.
2. Verificar que la localidad exista en GeoNames (o agregar el punto a mano con id, nombre, país, lat, lon).
3. Ejecutar la ingesta y el cálculo de features para ese país (`scripts/`).
4. Revisar la cobertura de datos en el perfil; los faltantes aparecen como desconocido.
5. Registrar los derivados en `datos/derived/registro_derivados.csv`.
