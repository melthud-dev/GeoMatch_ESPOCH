# Fuentes, evidencia y trazabilidad

## Jerarquía sugerida

1. Observación o publicación oficial nacional.
2. Producto oficial/científico global con documentación y revisión.
3. Publicación académica o consorcio reconocido.
4. Derivado interno reproducible.
5. Fuente secundaria solo para descubrimiento, nunca como sustituto silencioso.

## Registro obligatorio

Cada archivo debe tener un sidecar JSON con los campos del esquema `dataset_metadata.schema.json`. El checksum se calcula sobre el archivo original. Toda transformación crea un nuevo registro con `parents`, código/commit y parámetros.

## Catálogo verificable

`sources.json` registra URLs y limitaciones. La fecha `verified_on` indica que la página institucional fue comprobada; no garantiza disponibilidad futura ni licencia universal. Al descargar, volver a verificar:

- producto y versión;
- términos/licencia;
- cita recomendada;
- formato y unidades;
- cobertura temporal y espacial;
- autenticación/cuotas;
- fecha de actualización.

## Fuentes base verificadas

- CHIRPS v3: https://www.chc.ucsb.edu/data/chirps3
- ERA5-Land: https://cds.climate.copernicus.eu/datasets/reanalysis-era5-land
- TerraClimate: https://www.climatologylab.org/terraclimate/
- Copernicus DEM: https://dataspace.copernicus.eu/explore-data/data-collections/copernicus-contributing-missions/collections-description/COP-DEM
- HydroATLAS: https://www.hydrosheds.org/hydroatlas
- ESA WorldCover: https://esa-worldcover.org/en/data-access
- SoilGrids: https://docs.isric.org/globaldata/soilgrids/
- NASA FIRMS: https://www.earthdata.nasa.gov/data/tools/firms
- NASA Global Landslide Catalog: https://data.nasa.gov/dataset/global-landslide-catalog-export
- NOAA IBTrACS: https://www.ncei.noaa.gov/products/international-best-track-archive
- INEC Ecuador Revisión 2024: https://www.ecuadorencifras.gob.ec/documentos/web-inec/Poblacion_y_Demografia/Proyecciones_Poblacionales/censo_2022/revision_2024/
- WMO EPS guide: https://wmo.int/guidelines-ensemble-prediction-systems-and-forecasting
