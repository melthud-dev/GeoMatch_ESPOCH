# Incorporar fuente

1. Busca la fuente primaria en `catalog/sources.json`.
2. Verifica endpoint, versión, licencia, cita y autenticación actuales.
3. No descargues si redistribución/uso es incierto sin registrar la condición.
4. Descarga a `datos/raw`, calcula SHA-256 y crea sidecar conforme al schema.
5. Añade pipeline reproducible para recorte/transformación.
6. Actualiza catálogo solo con evidencia; nunca inventes campos.
