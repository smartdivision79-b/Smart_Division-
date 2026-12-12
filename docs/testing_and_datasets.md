# Smart Division — Testing Guide & Sample Datasets

All tests in Smart Division run offline against isolated temporary SQLite databases (backend) and Vitest + Testing Library JSDOM mocks (frontend).

---

## 1. Test Suites Inventory

### Backend (`backend/tests/`) — 14 Test Modules
| File | Scope Verified |
| :--- | :--- |
| [test_health.py](../backend/tests/test_health.py) | `/health` payload (`version: 1.0.0`, `phase-8-rules-and-hardening`) and SQLite `PRAGMA foreign_keys=ON`. |
| [test_auth.py](../backend/tests/test_auth.py) | Registration, PBKDF2 password hashing, HS256 JWT login, and `/auth/me` isolation. |
| [test_projects_rbac.py](../backend/tests/test_projects_rbac.py) | Project lifecycle, archive/reopen filters, cross-project `403` isolation, and role permissions. |
| [test_owners_preferences.py](../backend/tests/test_owners_preferences.py) | Multi-owner share tracking, immutable preference versioning, and privacy masking of emails/contacts. |
| [test_units_and_constraints.py](../backend/tests/test_units_and_constraints.py) | Canonical m² & Indian conversions (`cents`, `sqyd`, `sqft`, `acres`, `hectares`, `sqm`) and `LayoutConstraint` CRUD. |
| [test_parcels.py](../backend/tests/test_parcels.py) | GeoJSON import (`EPSG:32643` + `EPSG:4326`), self-intersection rejection, hole support, site features, private downloads. |
| [test_parcel_registration.py](../backend/tests/test_parcel_registration.py) | Map WGS84 polygon drafts, location features, multi-shape sufficiency (square/rect/tri/trapezoid/irregular), `officially_verified` blocking, photo RBAC, PDF/GeoJSON export. |
| [test_gis_providers.py](../backend/tests/test_gis_providers.py) | Server-only GIS key sanitization, 12-layer capabilities, Nominatim precision honesty, `503` outage handling, Street View check, and Method C search. |
| [test_layouts.py](../backend/tests/test_layouts.py) | Deterministic partitioning on 6,000 m² parcel, ownership share allocation, infeasibility detection, validator failure cases. |
| [test_collaboration_fairness.py](../backend/tests/test_collaboration_fairness.py) | Deterministic fairness metrics, anchored comments, unanimous version-locked voting, stale vote invalidation, approval lock. |
| [test_assistant.py](../backend/tests/test_assistant.py) | Grounded read queries, PII redaction, ambiguous prompt blocking, two-step confirmation for proposals. |
| [test_editing_and_exports.py](../backend/tests/test_editing_and_exports.py) | Live Shapely 2D edit preview/commit, revision restore, R2010 DXF & PDF proposal generation + RBAC download. |
| [test_phase7_expansion.py](../backend/tests/test_phase7_expansion.py) | Honest `flat_conceptual` 3D mode, building setback envelope check, DEM terrain slope/drainage flow, and user-rate costs. |
| [test_phase8_rules_and_hardening.py](../backend/tests/test_phase8_rules_and_hardening.py) | Cited planning rule parsing, conflict blocking (`409`), promotion to constraint, security headers, GDPR export, mobile summary & 20-request burst check. |

### Frontend (`frontend/src/`) — 15 Test Modules
- [App.test.tsx](../frontend/src/App.test.tsx)
- [utils/units.test.ts](../frontend/src/utils/units.test.ts)
- [utils/gisGeometry.test.ts](../frontend/src/utils/gisGeometry.test.ts)
- [components/OwnersTab.test.tsx](../frontend/src/components/OwnersTab.test.tsx)
- [components/ParcelsTab.test.tsx](../frontend/src/components/ParcelsTab.test.tsx)
- [components/LandRegistrationMap.test.tsx](../frontend/src/components/LandRegistrationMap.test.tsx)
- [components/ManualShapeInputPanel.test.tsx](../frontend/src/components/ManualShapeInputPanel.test.tsx)
- [components/PlaceReferenceSearchPanel.test.tsx](../frontend/src/components/PlaceReferenceSearchPanel.test.tsx)
- [components/FarmerRegistrationWizard.test.tsx](../frontend/src/components/FarmerRegistrationWizard.test.tsx)
- [components/LayoutsTab.test.tsx](../frontend/src/components/LayoutsTab.test.tsx)
- [components/CompareVoteTab.test.tsx](../frontend/src/components/CompareVoteTab.test.tsx)
- [components/AssistantPanel.test.tsx](../frontend/src/components/AssistantPanel.test.tsx)
- [components/LayoutEditorPanel.test.tsx](../frontend/src/components/LayoutEditorPanel.test.tsx)
- [components/DevelopmentConceptsTab.test.tsx](../frontend/src/components/DevelopmentConceptsTab.test.tsx)
- [components/PlanningRulesTab.test.tsx](../frontend/src/components/PlanningRulesTab.test.tsx)

---

## 2. How to Run Verification Commands

### Windows (PowerShell from repository root)
```powershell
# Backend lint, formatting & full pytest suite
.\backend\.venv\Scripts\python.exe -m ruff check backend
.\backend\.venv\Scripts\python.exe -m ruff format --check backend
.\backend\.venv\Scripts\python.exe -m pytest -c backend\pyproject.toml backend\tests -v

# Frontend TypeScript check, ESLint, Vitest & Vite production bundle
npm.cmd --prefix frontend run typecheck
npm.cmd --prefix frontend run lint
npm.cmd --prefix frontend test
npm.cmd --prefix frontend run build
```

### macOS / Linux (from repository root)
```bash
cd backend && ruff check . && ruff format --check . && pytest -v
cd ../frontend && npm run typecheck && npm run lint && npm test && npm run build
```

---

## 3. Sample Synthetic Datasets for Manual QA

### A. Synthetic 6,000 m² Parcel GeoJSON (`EPSG:32643` UTM Zone 43N)
Use [the downloadable sample GeoJSON](./sample_data/synthetic_india_parcel_6000_utm43n.geojson) and upload it via **Parcels & Map** with CRS `EPSG:32643`. This is synthetic geometry for testing only; it does not identify a real property, ownership, or available land.

The sample geometry is shown here for reference:
```json
{
  "type": "Feature",
  "properties": { "parcel_code": "SYNTH-6000" },
  "geometry": {
    "type": "Polygon",
    "coordinates": [
      [
        [378000.0, 2048000.0],
        [378100.0, 2048000.0],
        [378100.0, 2048060.0],
        [378000.0, 2048060.0],
        [378000.0, 2048000.0]
      ]
    ]
  }
}
```
Expected verified metrics: **6,000.0 m²** area, **320.0 m** perimeter, edge lengths **100 m × 60 m**.

### B. Synthetic 4×5 DEM Elevation Grid (Metres, `LOCAL:METRIC` / Projected Offset)
Use in **3D Twin & Concepts -> Upload Elevation Grid (DEM)**:
- `x_min`: `0` (or `378000` for the UTM parcel above), `y_min`: `0` (or `2048000`)
- `resolution_m`: `25`
- `grid` JSON:
```json
[
  [106.0, 104.0, 102.0, 100.5, 100.0],
  [107.0, 105.0, 103.0, 101.0, 100.2],
  [108.5, 106.5, 104.5, 102.0, 101.0],
  [110.0, 108.0, 106.0, 103.5, 102.0]
]
```

### C. Sample Local Planning Rule Texts (Testing Citations & Conflict Detection)
**Source 1 (`Example Municipality` — Residential Subdivision Bylaw 2025, effective `2025-04-01`)**:
```text
Section 4.1: Minimum access road width 6.0 m for four-plot lanes.
Section 4.2: Minimum plot area 450 m2 in zone R1.
Section 4.3: Zoning requires residential land use and building approval.
```
**Source 2 (`State Highway Overlay` — Access Overlay 2026, effective `2026-01-15`)**:
```text
Clause 9.4: Minimum road width 9.0 m near collector streets.
```
Uploading both flags the `6.0 m` vs `9.0 m` road width contradiction as `conflicting_source` and prevents promoting the disputed value (`HTTP 409`).
