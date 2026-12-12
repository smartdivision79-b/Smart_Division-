# Smart Division — 3D Digital Land Twin & Preliminary Development Concepts (Phase 7)

## 1. Authoritative 2D-to-3D Synchronization (`GET /layouts/{id}/model-3d`)
- Derives 3D parcel boundaries, plots, roads, shared reserves, site features, and conceptual building volumes strictly from the persisted 2D layout geometries in projected meters (`projected_crs`).
- **Missing Terrain Honesty**: When no `TerrainDataset` has been uploaded for the layout's parcel, `has_terrain_elevation = false` and `surface_mode = "flat_conceptual"`. The Three.js scene labels the ground plane flat/conceptual and never fabricates elevations.
- Supports interactive orbit/pan/zoom, **Isometric 3D**, **Top-Down 2D Sync**, and **Street Level** camera presets, toggleable layers, and owner highlighting.

## 2. Plot-to-Home Conceptual Building Advisor (`POST /plots/{id}/building-concepts`)
- Computes an inward setback buildable envelope using Shapely polygon buffering (`setback_front_m`, `setback_side_m`, `setback_rear_m`) with explicit user-supplied `setback_source`.
- Reports footprint area, gross floor area (GFA), open-space ratio, perimeter clearance warnings, parking slots, and conceptual internal functional zones.
- Marked strictly as illustrative planning only (`NOT construction-ready structural, foundation, architectural, electrical, or fire-safety design`).

## 3. Terrain Analysis & Preliminary Drainage Screening
- `POST /parcels/{id}/terrain-analysis`: Analyzes rectangular elevation grids in projected meters (`x_min`, `y_min`, `resolution_m`, `vertical_datum`, `source`, `date`), computing gradient slope percentages, low-lying zones, contour elevation bands, and D8 steepest-descent downhill flow paths.
- `POST /layouts/{id}/drainage-screening`: Intersects computed flow paths and low-lying samples with plot and road polygons, flagging affected plots without claiming certified hydrology engineering.

## 4. Development Cost & Comparable Value Scenarios (`POST/GET /layouts/{id}/cost-estimates`)
- Pulls measured layout road areas, gross parcel areas, frontage lengths, and placed building GFAs.
- Exposes transparent unit rates, currencies, sources, uncertainties, and full user overrides with zero paywalls.
- Comparable gross plot value (`preliminary_estimated_gross_value`) remains `null` unless explicitly supplied via `comparable_value_per_sqm` + `comparable_source` (never AI-fabricated appraisals).
