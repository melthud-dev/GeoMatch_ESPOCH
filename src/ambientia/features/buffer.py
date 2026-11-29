"""Buffer circular de radio fijo en km, construido en proyección métrica local."""
import geopandas as gpd


def make_buffers(points: gpd.GeoDataFrame, radius_km: float) -> gpd.GeoDataFrame:
    """Devuelve buffers geodésicos aproximados (UTM local por punto)."""
    out = []
    for geom, idx in zip(points.geometry, points.index):
        utm = gpd.GeoSeries([geom], crs=points.crs).estimate_utm_crs()
        buf = gpd.GeoSeries([geom], crs=points.crs).to_crs(utm).buffer(radius_km * 1000).to_crs(points.crs)
        out.append((idx, buf.iloc[0]))
    return gpd.GeoDataFrame(
        {"geometry": [b for _, b in out]}, index=[i for i, _ in out], crs=points.crs
    )
