# Smart Division — Interactive 2D CAD Editing, Revisions & Exports (Phase 6)

## 1. Interactive 2D Editing Workflow
1. Authorized editors (`project_owner` or `professional_editor`) open the **2D CAD Editor** from a non-locked candidate layout.
2. Users can select plots on the SVG plan, drag vertex handles (with optional metric snap grid), insert/remove exterior vertices, rename plot labels, split plot envelopes, or edit numeric `(X, Y)` coordinates directly via accessible keyboard controls.
3. Undo/Redo (`Ctrl+Z` / `Ctrl+Y`) and local draft recovery preserve in-progress geometry clearly separately from committed server state.
4. Every preview (`POST /layouts/{id}/edit-preview`) sends the modified GeoJSON rings to the backend Shapely geometry engine, which recomputes actual areas, perimeters, frontages, minimum widths, and all mandatory validation checks (`geometry_validity`, `inside_parcel`, `no_overlaps`, `gaps_and_slivers`, `area_reconciliation`, `road_access`, `hard_constraints`).
5. Commits (`POST /layouts/{id}/commit-edit` and `PATCH /layouts/{id}/geometry`):
   - Enforce optimistic locking via `expected_version` (`409 Conflict` if stale).
   - Reject invalid edits (`422 Unprocessable Content`) without modifying stored layout geometry.
   - Bump `Layout.version`, append new `PlotGeometryVersion` records, clear/replace validations, create an immutable `Revision`, and automatically invalidate older `Vote` records (`VoteStatus.STALE`).
6. Revision Restore (`POST /layouts/{id}/restore-revision/{revision_id}`) restores historical geometry safely onto a new layout version after re-running current mandatory validation checks.

## 2. Deterministic Exports (`PDF` & `DXF`)
- `POST /layouts/{id}/exports` with `{"format": "pdf" | "dxf"}`:
  - **DXF (`ezdxf`, R2010)**: Separates entities onto `PARCEL_BOUNDARY`, `PLOTS`, `ROADS`, `SHARED_AREAS`, and `LABELS` layers using unrounded projected meter coordinates, plus metadata and conceptual disclaimer `MTEXT`.
  - **PDF (`fpdf2`)**: Includes projected CRS & units, source boundary version & SHA-256 checksum, scaled 2D plan diagram, plot/fairness allocation table, validation results, comments/voting/approval record, and non-cadastral/non-construction limitations notices.
- All exported files are stored privately under `STORAGE_DIR/projects/{project_id}/exports/`, tracked in the `documents` table with SHA-256 checksums, logged in `audit_events`, and downloaded only by authorized project members via `GET /documents/download?token=...` or `GET /documents/{doc_id}`.
