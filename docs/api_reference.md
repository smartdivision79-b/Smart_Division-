# Smart Division — REST API Reference

Base URL (local development): `http://localhost:8000`
Interactive OpenAPI / Swagger UI: `http://localhost:8000/docs`

All authenticated routes require `Authorization: Bearer <jwt_token>`.
All responses include security hardening headers (`X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy`) and apply configurable rate limiting (`RATE_LIMIT_PER_MINUTE`) on non-health routes.

---

## 1. System & Health

| Method | Path | Auth / RBAC | Description & Status Codes |
| :--- | :--- | :--- | :--- |
| `GET` | `/health` | Public | Database connectivity (`SELECT 1`), version (`1.0.0`), and active phase (`200`). |

---

## 2. Authentication & Privacy Self-Export

| Method | Path | Auth / RBAC | Description & Status Codes |
| :--- | :--- | :--- | :--- |
| `POST` | `/auth/register` | Public | Register account (`email`, `password`, `display_name`, optional `preferred_language` defaulting to `"en"`), hashes with PBKDF2-HMAC-SHA256 (`201`, `409` duplicate email). |
| `POST` | `/auth/login` | Public | Authenticate credentials and issue HS256 JWT token (`200`, `401` invalid credentials). |
| `GET` | `/auth/me` | Authenticated | Return current user's profile including `preferred_language` (`200`, `401`). |
| `PATCH` | `/auth/me` | Authenticated | Update current user's `display_name` and/or `preferred_language` (`en`, `te`, `hi`, `ta`, `kn`, `ml`, `mr`, `bn`, `gu`, `pa`, `or`, `as`, `sa`, `ur`, `es`, `fr`, `de`, `zh`, `ja`, `ar`, `pt`, `ru`) persisted per account (`200`, `422`). |
| `GET` | `/auth/languages` | Public | List all 22 supported platform languages with native names and `ltr`/`rtl` directions (`200`). |
| `GET` | `/auth/me/export` | Authenticated | GDPR/privacy self-export of caller's profile (incl. `preferred_language`), project memberships, vote count, and comment count (`200`). |

---

## 3. Projects, RBAC & Audit Events

| Method | Path | Auth / RBAC | Description & Status Codes |
| :--- | :--- | :--- | :--- |
| `POST` | `/projects` | Authenticated | Create project and assign caller as `project_owner` + `is_required_approver` (`201`, `422`). |
| `GET` | `/projects` | Authenticated | List projects where caller has active membership; supports filters (`200`). |
| `GET` | `/projects/{project_id}` | Any active member | Fetch project detail with caller's effective role (`200`, `403`, `404`). |
| `PATCH` | `/projects/{project_id}` | `project_owner` | Rename, update units/currency/mode, archive/reopen; blocks manual `owners_agreed` (`200`, `403`, `422`). |
| `GET` | `/projects/{project_id}/audit-events` | Any active member | Read append-only before/after JSON change audit trail (`200`, `403`). |
| `GET` | `/projects/{project_id}/mobile-summary` | Any active member | Low-bandwidth summary bundle (counts, consensus status, pending AI actions, rules summary) (`200`, `403`). |

---

## 4. Members, Landowners & Versioned Preferences

| Method | Path | Auth / RBAC | Description & Status Codes |
| :--- | :--- | :--- | :--- |
| `POST` | `/projects/{project_id}/members` | `project_owner` | Invite or activate registered user with role & required approver flag (`201`, `403`, `404`). |
| `GET` | `/projects/{project_id}/members` | Any active member | List members; masks personal emails for non-owners (`200`, `403`). |
| `PATCH` | `/projects/{project_id}/members/{member_id}` | `project_owner` | Change member role, approver status, or invitation status (`200`, `403`). |
| `POST` | `/projects/{project_id}/owners` | Owner / Prof. Editor | Create landowner (optional `user_id`, `ownership_share`, `preferred_plot_area_sqm`) (`201`, `403`, `422`). |
| `POST` | `/projects/{project_id}/owners/bulk` | Owner / Prof. Editor | Atomically create 2–50 landowners with optional account links, shares, contact references, and preferred areas (`201`, `400`, `403`, `409`, `422`). |
| `GET` | `/projects/{project_id}/owners` | Any active member | List owners and current preferences; masks `contact_reference` for non-owners (`200`). |
| `PATCH` | `/owners/{owner_id}` | Owner / Self (`participant`) | Update landowner; only `project_owner` may change `ownership_share` (`200`, `403`). |
| `PUT` | `/owners/{owner_id}/preferences` | Owner / Self (`participant`) | Append new versioned landowner preferences (`version + 1`, marks old non-current) (`200`, `403`). |
| `GET` | `/owners/{owner_id}/preferences` | Any active member | Retrieve full revision history of preferences for an owner (`200`, `403`). |

---

## 5. Layout Constraints

| Method | Path | Auth / RBAC | Description & Status Codes |
| :--- | :--- | :--- | :--- |
| `POST` | `/projects/{project_id}/constraints` | Owner / Prof. Editor | Add typed constraint (`user_defined`, `rule_document`, `professionally_verified`) (`201`, `403`). |
| `GET` | `/projects/{project_id}/constraints` | Any active member | List active and historical constraints (`200`). |
| `PATCH` | `/projects/{project_id}/constraints/{constraint_id}` | Owner / Prof. Editor | Toggle `enabled`, adjust severity or parameters (`200`, `403`). |

---

## 6. Parcels, Map Registrations, Shapes, Attachments & Exports

| Method | Path | Auth / RBAC | Description & Status Codes |
| :--- | :--- | :--- | :--- |
| `POST` | `/projects/{project_id}/parcels/manual-shape-preview` | Any active member | Validate & calculate Square/Rectangle/Triangle/Trapezoid/Irregular shape without modifying DB (`200`, `422` when measurements insufficient/impossible). |
| `POST` | `/projects/{project_id}/parcels` | Owner / Prof. Editor | Create parcel via draft, multi-shape manual dimensions, or GeoJSON placeholder with linked `parcel_registrations` profile (`201`, `403`, `422`). |
| `GET` | `/projects/{project_id}/parcels` | Any active member | List project parcels with multi-unit conversions (`cent`, `sqyd`, `acre`, `hectare`, `m2`, `sqft`) and registration metadata (`200`). |
| `PATCH` | `/parcels/{parcel_id}/registration` | Owner / Prof. Editor | Update location hierarchy, survey/subdivision ref, land category, or draft/submit status; blocks invalid `officially_verified` self-claims (`200`, `422`). |
| `POST` | `/parcels/{parcel_id}/boundary-draft` | Owner / Prof. Editor | Save map-drawn WGS84 polygon & map-placed location features, auto-project to UTM metres, and keep original coordinates separate (`200`, `409`, `422`). |
| `POST` | `/parcels/{parcel_id}/imports` | Owner / Prof. Editor | Upload multipart `.geojson`/`.json` with CRS (`AUTO` auto-detects embedded CRS or WGS84) & source metadata; stores immutable v1 & projects to metres (`200`, `413`, `422`). |
| `POST` | `/parcels/{parcel_id}/survey-verification` | `project_owner` / `surveyor` | Record formal survey review transition (`pending`, `under_review`, `verified`, `rejected`) with required authority/date/evidence & non-title-certification note (`200`, `403`, `422`). |
| `GET` | `/parcels/{parcel_id}/geometry` | Any active member | Return projected coordinates, WGS84 display GeoJSON, edge lengths, registration profile, attachments, `verification_history`, and versions (`200`). |
| `POST` | `/parcels/{parcel_id}/site-features` | Owner / Prof. Editor | Attach or update roads, water bodies, buildings, trees, easements, or zones on new geometry version (`200`, `422`). |
| `POST` | `/parcels/{parcel_id}/attachments` | Owner / Prof. Editor | Upload supporting parcel photographs or PDF/FMB/GeoJSON documents privately (`201`, `413`, `422`). |
| `GET` | `/parcels/{parcel_id}/attachments` | Any active member | List private attachments for a parcel (`200`). |
| `GET` | `/parcel-attachments/{attachment_id}/link` | Any active member | Issue short-lived HMAC-signed download URL for an attachment (`200`). |
| `GET` | `/parcel-attachments/download` | Signed Token | Download attachment cleanly using signed token + active RBAC check (`200`, `403`). |
| `GET` | `/parcel-attachments/{attachment_id}` | Any active member | Direct RBAC-guarded attachment download (`200`, `403`, `404`). |
| `GET` | `/parcels/{parcel_id}/export/geojson` | Any active member | Download GeoJSON FeatureCollection with boundary, location features, Indian conversions & disclaimers (`200`). |
| `GET` | `/parcels/{parcel_id}/export/summary-pdf` | Any active member | Generate & stream printable Land Registration Summary PDF (`200`). |
| `GET` | `/survey-documents/{doc_id}` | Any active member | Download raw private survey upload after project RBAC check (`200`, `403`, `404`). |
| `GET` | `/survey-documents/{doc_id}/link` | Any active member | Issue short-lived HMAC-signed download URL (`200`). |
| `GET` | `/survey-documents/download` | Signed Token | Redeem short-lived token (`token` query param) without needing static public file URLs (`200`, `403`). |

---

## 6B. Modular GIS Providers, Geocoding & Reference Search

| Method | Path | Auth / RBAC | Description & Status Codes |
| :--- | :--- | :--- | :--- |
| `GET` | `/gis/providers` | Authenticated | Return all 12 modular layer specs, attributions, Street View/Cadastral connectivity flags (zero secret keys sent) (`200`). |
| `GET` | `/gis/geocode` | Authenticated | Query country/state/district/mandal/village/PIN via Google/MapTiler/throttled Nominatim proxy with precision tags (`200`, `503`). |
| `GET` | `/gis/reverse` | Authenticated | Reverse-geocode clicked map or browser GPS `(lat, lon)` coordinates into suggested place hierarchy (`200`, `422`, `503`). |
| `GET` | `/gis/streetview/status` | Authenticated | Check Google Street View metadata coverage and return legal disclaimer (`200`, `503`). |
| `GET` | `/gis/streetview/image` | Authenticated | Proxy Street View image bytes server-side without exposing API key (`200`, `503`). |
| `GET` | `/gis/tiles/{layer_id}/{z}/{x}/{y}` | Map Tile Proxy | Cached server-side tile proxy (`street_osm`, `topo_osm` with fallback, plus Google/MapTiler/ArcGIS/Bhuvan/Cadastral/Hazard) keeping keys off the client (`200`, `422`, `503`). |
| `POST` | `/gis/search-land-reference` | Authenticated | Method C lookup combining place hierarchy + survey reference while honestly reporting cadastral dataset status (`200`, `422`). |

---

## 7. Subdivision Generation & Geometric Validation

| Method | Path | Auth / RBAC | Description & Status Codes |
| :--- | :--- | :--- | :--- |
| `POST` | `/projects/{project_id}/layouts/generate` | Owner / Prof. Editor | Run deterministic multi-strategy Shapely partitioning (`street_front_strips`, `courtyard_cluster`, `perimeter_blocks`, etc.) (`201`, `403`, `422`). |
| `GET` | `/projects/{project_id}/layouts` | Any active member | List layouts for the project (`200`). |
| `GET` | `/layouts/{layout_id}` | Any active member | Full layout geometry bundle: plots, roads, shared areas, and validation checks (`200`, `403`). |
| `POST` | `/layouts/{layout_id}/validate` | Owner / Prof. Editor | Re-run Shapely + setback/access validation checks (`200`). |
| `GET` | `/layouts/{layout_id}/validations` | Any active member | Read stored `layout_validations` rows (`200`). |

---

## 8. Fairness Metrics, Collaboration, Voting & Approval Lock

| Method | Path | Auth / RBAC | Description & Status Codes |
| :--- | :--- | :--- | :--- |
| `GET` | `/layouts/{layout_id}/metrics` | Any active member | Compute deterministic per-owner area delta, frontage, compactness & fairness scores with data sources (`200`). |
| `GET` | `/layouts/{layout_id}/comparison` | Any active member | Compare candidate layout alongside peers (`200`). |
| `POST` | `/projects/{project_id}/comments` | Any active member | Post comment optionally pinned to `layout_id`, `plot_id`, and map `(map_x, map_y)` (`201`). |
| `GET` | `/projects/{project_id}/comments` | Any active member | List project comments chronologically (`200`). |
| `POST` | `/projects/{project_id}/votes` | Owner / Approver | Cast version-locked `approve` / `reject` / `abstain` vote (`200`, `409` if locked). |
| `GET` | `/projects/{project_id}/votes` | Any active member | Fetch tally, stale-vote flags, and unanimous readiness (`200`). |
| `POST` | `/projects/{project_id}/approvals` | `project_owner` | Lock approved layout and set `owners_agreed` ONLY when 100% of required approvers voted `approve` on active version (`201`, `409`, `422`). |
| `GET` | `/projects/{project_id}/approvals` | Any active member | List recorded approval decisions (`200`). |
| `GET` | `/projects/{project_id}/revisions` | Any active member | List layout revision snapshots (`200`). |

---

## 9. Grounded AI Assistant

| Method | Path | Auth / RBAC | Description & Status Codes |
| :--- | :--- | :--- | :--- |
| `POST` | `/projects/{project_id}/assistant/messages` | Any active member | Send prompt (`content`, optional `source_layout_id`, optional `language`); server inspects DB metrics/rules, classifies multilingual intents, and responds in the user's preferred language (`201`, `403`). |
| `GET` | `/projects/{project_id}/assistant/messages` | Any active member | Retrieve conversation messages and pending action cards (`200`). |
| `POST` | `/ai-actions/{action_id}/confirm` | Authorized Role | Explicitly confirm (`confirm=true`) or reject (`confirm=false`) a proposed mutation before DB write (`200`, `403`, `409`). |

---

## 10. 2D CAD Editing, Revision Restore & PDF/DXF Exports

| Method | Path | Auth / RBAC | Description & Status Codes |
| :--- | :--- | :--- | :--- |
| `POST` | `/layouts/{layout_id}/edit-preview` | Owner / Prof. Editor | Validate edited plot/road vertices in memory using Shapely before committing (`200`, `403`, `422`). |
| `POST` | `/layouts/{layout_id}/commit-edit` | Owner / Prof. Editor | Commit valid edit: increments `layout.version`, updates plots, records snapshot revision, and invalidates prior-version votes (`200`, `409`, `422`). |
| `PATCH` | `/layouts/{layout_id}/geometry` | Owner / Prof. Editor | Alias endpoint for direct geometry commit (`200`). |
| `POST` | `/layouts/{layout_id}/restore-revision/{revision_id}` | Owner / Prof. Editor | Restore layout geometries from a saved revision (`version + 1`) (`200`, `404`, `409`). |
| `POST` | `/layouts/{layout_id}/exports` | Owner / Prof. Editor / Reviewer | Generate CAD DXF (`ezdxf` R2010) or PDF proposal (`fpdf2`) into private storage (`201`, `403`). |
| `GET` | `/projects/{project_id}/documents` | Any active member | List exported documents with checksums and signed download links (`200`). |
| `GET` | `/documents/{doc_id}` | Any active member | Download exported PDF/DXF with RBAC verification (`200`, `403`, `404`). |
| `GET` | `/documents/download` | Signed Token | Redeem short-lived signed export download token (`200`, `403`). |

---

## 11. 3D Digital Twin, Conceptual Buildings, DEM Terrain & Costs

| Method | Path | Auth / RBAC | Description & Status Codes |
| :--- | :--- | :--- | :--- |
| `GET` | `/layouts/{layout_id}/model-3d` | Any active member | Build 3D scene payload (`flat_conceptual` when no DEM vs `dem_elevation` when terrain uploaded), buildings, and flow paths (`200`). |
| `POST` | `/plots/{plot_id}/building-concepts` | Owner / Prof. Editor | Check rectangular building footprint against Shapely setback envelope (`conceptual` or `outside_envelope`), compute GFA & site coverage (`201`, `403`). |
| `POST` | `/parcels/{parcel_id}/terrain-analysis` | Owner / Prof. Editor | Ingest DEM matrix (`>= 2x2`), compute min/max elevation, mean/max slope %, D8 flow paths, and save `terrain_datasets` row (`201`, `422`). |
| `GET` | `/parcels/{parcel_id}/terrain` | Any active member | Fetch stored terrain summary and computed flow lines (`200`). |
| `POST` | `/layouts/{layout_id}/drainage-screening` | Owner / Prof. Editor | Screen plot intersection against DEM downhill flow paths (`flat_conceptual_no_elevation` if no DEM uploaded) (`200`). |
| `POST` | `/layouts/{layout_id}/cost-estimates` | Owner / Prof. Editor | Calculate preliminary development costs & residual value using explicit user unit rates (`201`, `403`). |
| `GET` | `/layouts/{layout_id}/cost-estimates` | Any active member | Read itemized cost estimates for a layout (`200`). |

---

## 12. Local Planning Rules Assistant

| Method | Path | Auth / RBAC | Description & Status Codes |
| :--- | :--- | :--- | :--- |
| `POST` | `/projects/{project_id}/rule-sources` | Owner / Prof. Editor | Register jurisdiction bylaw text with effective/publication dates, extract cited rules, flag missing core categories & cross-source numeric conflicts (`201`, `403`). |
| `GET` | `/projects/{project_id}/rules` | Any active member | Retrieve all sources, extracted rules (`verified_rule_text` vs `ai_interpretation` vs `conflicting_source`), missing gaps, and disclaimer (`200`). |
| `POST` | `/projects/{project_id}/rules/{rule_id}/promote-constraint` | Owner / Prof. Editor | Promote an unambiguous numeric rule into `layout_constraints` (`source="rule_document"`); returns `409 Conflict` if rule is conflicting or missing (`201`, `403`, `404`, `409`). |
