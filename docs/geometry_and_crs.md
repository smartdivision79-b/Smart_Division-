# Smart Division — Geometry Assumptions, CRS Handling & Supported Formats

> Covers Blueprint Sections 3.2, 7, 9.3, and 18.

## 1. Coordinate Reference System (CRS) Rules
1. **Never measure square metres or linear metres directly from longitude/latitude degrees.**
2. **Geographic Inputs (`EPSG:4326` / `OGC:CRS84`)**:
   - Coordinates are checked for valid `[longitude, latitude]` axis bounds (`[-180..180]`, `[-90..90]`).
   - Centroid `(lon, lat)` deterministically selects the local UTM EPSG zone (`EPSG:326xx` northern hemisphere, `EPSG:327xx` southern hemisphere; e.g., `EPSG:32643` for Western/Southern India).
   - Geometries are transformed using `pyproj.Transformer(..., always_xy=True)` before measuring area or perimeter via Shapely.
3. **Projected Metre Inputs (e.g., `EPSG:32643`)**:
   - Verified to be projected with linear axis units in metres.
   - Reprojected to `EPSG:4326` solely for MapLibre GL JS browser display (`display_wgs84_geojson`), while metric calculations remain in the projected CRS.
   - `EPSG:3857` (Web Mercator) is never used directly for parcel area calculations; inputs in `EPSG:3857` are transformed to local UTM and flagged `review_required`.
4. **Synthetic / Local Planar Metric (`LOCAL:METRIC`)**:
   - Used for synthetic engineering test parcels (such as the `100 m × 60 m = 6,000 m²` benchmark) and unverified manual rectangular previews.
   - Rendered in the proportional Metric Plan view without inventing Earth coordinates.

## 2. Supported Input Formats & Immutability
- **Phase 2 Supported Format**: GeoJSON (`.geojson`, `.json`) containing `Polygon`, `MultiPolygon`, `Feature`, or `FeatureCollection` of polygonal boundaries (including interior holes/courtyards).
- **Planned Adapters (Later Phases)**: DXF, Shapefile/GeoPackage, KML, and explicit human-verified survey PDF/image digitization.
- **Immutability**: Uploaded GeoJSON files are hashed (`SHA-256`), stored in private storage (`STORAGE_DIR`), and locked as `version = 1` (`is_immutable_source = true`). Site features (`existing_road`, `building`, `tree`, `water_body`, `easement`, `access_corridor`, `restricted_zone`, `shared_facility`) are saved on working copies (`version = 2, 3, ...`).
