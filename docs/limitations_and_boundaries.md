# Smart Division — Scope Boundaries & Known Limitations

Smart Division is a **preliminary multi-owner land-planning and collaborative decision-support platform**. It is built so calculations remain deterministic, transparent, and auditable — and so its outputs are never mistaken for legal or certified engineering approvals.

---

## 1. What Smart Division IS NOT (Statutory & Legal Boundaries)

| Domain | What Smart Division Provides | What Must Still Happen Outside the Platform |
| :--- | :--- | :--- |
| **Cadastral Survey & Title Boundary** | Reprojects uploaded GeoJSON polygons to metre-based CRS, validates self-intersections/holes, and preserves immutable v1 survey uploads. | Boundary monuments, GNSS/total-station field re-surveys, and legal deed descriptions **must** be executed by a **licensed land surveyor**. |
| **Legal Approval & Title Partition** | Tracks required-approver votes bound to a `layout_version` and records `preliminary_owners_agreed`. | In-app unanimous agreement records shared landowner consensus only — **not** municipal planning approval, subdivision registration, or transfer of title. Formal legal counsel and land registry filings remain required. |
| **Civil, Road & Drainage Engineering** | Screens slope (`%`) and D8 flow-path intersections across uploaded DEM grids (`terrain_datasets`), or explicitly states `flat_conceptual_no_elevation` when absent. | Stormwater detention sizing, IDF rainfall hydrology, soil percolation, geotechnical stability, utility trenching, and pavement design **must** be certified by a **licensed civil engineer**. |
| **Architecture & Building Permits** | Checks rectangular conceptual building boxes against setback buffers inside plots (`conceptual` vs `outside_envelope`) and reports gross floor area. | Building massing outputs explicitly state they are **NOT construction-ready**; structural engineering, fire egress, solar/daylight compliance, and building permit drawings require a **licensed architect/engineer**. |
| **Valuation & Cost Budgeting** | Computes totals strictly by multiplying measured plot/road areas by explicit user-supplied `unit_rate` entries in `cost_estimates`. | No live market comparables, tax assessments, or automated bank appraisals are fabricated. Engage a certified land valuer and quantity surveyor before financial commitments. |

---

## 2. Technical & Functional Boundaries

### Jurisdiction Planning Rules Assistant (Phase 8)
- **User-Sourced Documents Only**: Rules are extracted strictly from regulation text explicitly uploaded into a project (`rule_sources`) alongside user-supplied authority, publication date, and effective date. Smart Division does **not** scrape external government websites or guarantee that an uploaded bylaw is still in force.
- **Deterministic Pattern Extraction**: In offline/deterministic mode (`planning_rules.py`), numeric extraction uses explicit regex patterns covering 6 core numeric categories (`min_plot_area_sqm`, `min_plot_frontage_m`, `min_road_width_m`, `setback_front_m`, `setback_side_m`, `setback_rear_m`) and keyword-flags qualitative land-use/approval lines as `ai_interpretation`. Non-standard wording, tabular PDF bylaws without text paste, or non-English ordinances may appear in `missing_categories` until structured text is entered.
- **Conflict Gate**: When multiple uploaded sources produce different numeric values for the same category, Smart Division marks both rules `conflicting_source` and blocks automatic promotion (`409 Conflict`) until human planners clarify and resolve them.

### AI Assistant Boundaries (Phase 5)
- **Zero Unconfirmed Writes**: Sending chat prompts never alters project state, owner preferences, layouts, or votes. Every write action creates a `pending_confirmation` card requiring explicit confirmation by an authorized role.
- **Zero Synthetic Geometry**: The AI layer cannot alter or fabricate geometry numbers; Shapely computes areas, intersections, and setbacks.

### Terrain & 3D Visualization Honesty (Phase 7)
- **No Fake Mountains**: Without an uploaded DEM grid (`terrain_datasets`), the 3D scene honestly sets `has_terrain_elevation = false` and `surface_mode = "flat_conceptual"`, and drainage screening returns empty `flow_paths` (`flat_conceptual_no_elevation`).

### Mobile Client Delivery (Phase 8)
- The backend exposes the low-bandwidth `GET /projects/{project_id}/mobile-summary` API and the web UI uses Tailwind responsive utility classes (`sm:`, `md:`, `lg:`). A standalone native React Native / Expo / iOS / Android mobile binary is **not** packaged in this repository.

### External GIS Map Layers, Geocoding & Cadastral Boundaries
- **User-Drawn Maps Are Never Official Boundaries**: Polygons drawn on satellite imagery are geodesic/UTM map-derived approximations (`source_status="sketch_unverified"`, `is_verified_geometry=false`) and are blocked by the backend from self-promoting to `officially_verified`.
- **Street View & Government Datasets**: Forest Cover, Agriculture LULC, Flood Hazard, Google Street View, and Indian State Cadastral overlays explicitly display `"Key / Authorized Dataset Required"` unless valid agency credentials/URLs are configured in `.env`. Public OSM/Nominatim/OpenTopoMap/Esri dev endpoints are subject to upstream usage terms and quotas; replace with paid keys (`GOOGLE_MAPS_API_KEY`, `MAPTILER_API_KEY`, `ARCGIS_API_KEY`, `BHUVAN_WMS_URL`) for commercial production traffic.
- **Manual Irregular Plots**: Side lengths alone cannot determine an irregular plot's exact area; `manual_shapes.py` rejects side-only inputs and requires either corner coordinates or radial diagonal lengths.

### Rate Limiting Scope
- Built-in middleware enforces per-IP sliding-window limits (`RATE_LIMIT_PER_MINUTE`) in-memory inside the FastAPI process. Multi-worker deployments behind load balancers should pair this with gateway/reverse-proxy or Redis-backed rate limiting.
