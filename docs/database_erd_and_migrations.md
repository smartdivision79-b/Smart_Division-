# Smart Division — Database Schema, ERD & Migrations

Smart Division uses **SQLModel + SQLAlchemy + Alembic** across **34 relational tables** implemented incrementally across Phases 1–8 and the Smart Land Registration & GIS upgrade.

- **Local Development**: SQLite (`sqlite:///./smart_division.db`) with `PRAGMA foreign_keys=ON` enabled on every connection in [session.py](../backend/app/db/session.py).
- **Production Target**: PostgreSQL (+ PostGIS extension when storing native spatial indices) via standard `DATABASE_URL` connection strings and the same Alembic revision history.

---

## 1. Entity-Relationship Diagram (All 34 Tables)

```mermaid
erDiagram
    users ||--o{ organization_members : "joins"
    organizations ||--o{ organization_members : "has"
    users ||--o{ project_members : "participates"
    projects ||--o{ project_members : "grants_rbac"
    users ||--o{ projects : "creates"

    projects ||--o{ owners : "has_landowners"
    users ||--o{ owners : "optional_login"
    owners ||--o{ owner_preferences : "versioned_prefs"

    projects ||--o{ layout_constraints : "defines_rules"
    projects ||--o{ audit_events : "logs_changes"

    projects ||--o{ parcels : "contains"
    parcels ||--|| parcel_registrations : "registration_profile"
    parcels ||--o{ parcel_attachments : "photos_and_docs"
    parcels ||--o{ survey_documents : "stores_files"
    parcels ||--o{ parcel_geometry_versions : "versions_crs"
    survey_documents ||--o{ parcel_geometry_versions : "sources"

    projects ||--o{ layouts : "generates"
    parcels ||--o{ layouts : "subdivides"
    parcel_geometry_versions ||--o{ layouts : "pins_version"
    layouts ||--o{ plots : "contains"
    owners ||--o{ plots : "assigned_to"
    plots ||--o{ plot_geometry_versions : "tracks_edits"
    layouts ||--o{ roads : "access_network"
    layouts ||--o{ shared_areas : "common_space"
    layouts ||--o{ layout_validations : "geometry_checks"

    layouts ||--o{ layout_metrics : "fairness_scores"
    projects ||--o{ comments : "threads"
    layouts ||--o{ comments : "pinpoints"
    plots ||--o{ comments : "optional_target"
    projects ||--o{ votes : "records"
    layouts ||--o{ votes : "version_locked"
    projects ||--o{ approvals : "unanimous_signoff"
    layouts ||--o{ approvals : "records"
    projects ||--o{ revisions : "snapshots"
    layouts ||--o{ revisions : "restores_from"

    projects ||--o{ ai_conversations : "assistant_chats"
    ai_conversations ||--o{ ai_messages : "stores_turns"
    ai_conversations ||--o{ ai_actions : "proposes_tools"

    projects ||--o{ documents : "exports_history"
    layouts ||--o{ documents : "renders_pdf_dxf"

    plots ||--o{ buildings : "conceptual_massing"
    layouts ||--o{ buildings : "groups"
    parcels ||--o{ terrain_datasets : "dem_grids"
    projects ||--o{ cost_estimates : "tracks_costs"
    layouts ||--o{ cost_estimates : "itemizes"

    projects ||--o{ rule_sources : "registers_bylaws"
    rule_sources ||--o{ extracted_rules : "cites_sections"
    layout_constraints ||--o{ extracted_rules : "promoted_to"
```

---

## 2. Table Inventory by Phase

### Phase 1 — Foundation, Auth, RBAC, Owners & Auditing
Migration: [43ab4a9f9594_phase_1_foundation_tables.py](../backend/alembic/versions/43ab4a9f9594_phase_1_foundation_tables.py)
1. `users`: `id`, `email`, `password_hash` (`PBKDF2-HMAC-SHA256`), `display_name`, `status`, `created_at`.
2. `organizations`: `id`, `name`, `type`, `created_at`.
3. `organization_members`: `id`, `organization_id`, `user_id`, `role`, `created_at`.
4. `projects`: `id`, `name`, `location`, `description`, `status`, `default_units`, `currency`, `allocation_mode`, `shared_area_policy`, `estimated_area_value`, `estimated_area_unit`, `estimated_area_sqm`, `created_by`, `created_at`, `updated_at`.
5. `project_members`: `id`, `project_id`, `user_id`, `role`, `is_required_approver`, `invitation_status`, `created_at`, `updated_at`.
6. `owners`: `id`, `project_id`, `user_id` (nullable), `display_name`, `contact_reference`, `ownership_share`, `preferred_plot_area_sqm`, `status`, `created_at`, `updated_at`.
7. `owner_preferences`: `id`, `owner_id`, `version`, `is_current`, `preference_type`, `value_json`, `priority`, `weight`, `is_hard_constraint`, `source`, `created_by`, `created_at`.
8. `layout_constraints`: `id`, `project_id`, `type`, `parameters_json`, `source`, `severity`, `enabled`, `created_by`, `created_at`, `updated_at`.
9. `audit_events`: `id`, `project_id`, `actor_id`, `event_type`, `object_type`, `object_id`, `before_json`, `after_json`, `timestamp`.

### Phase 2 — Parcel Geometry, CRS Projection & Private Survey Storage
Migration: [74cde0647856_phase_2_parcel_and_survey_tables.py](../backend/alembic/versions/74cde0647856_phase_2_parcel_and_survey_tables.py)
10. `parcels`: Canonical m² `area_sqm`, `perimeter_m`, `source_status`, `crs`, `projected_crs`, `survey_date`, `source_authority`, `stated_accuracy`, `is_verified_geometry`, `active_version`.
11. `survey_documents`: `storage_key`, `original_filename`, `file_type`, `file_size_bytes`, SHA-256 `checksum`, `crs`, `units`, `stated_accuracy`, `metadata_json`.
12. `parcel_geometry_versions`: `version`, `is_immutable_source`, `geometry_geojson`, `projected_geometry_geojson`, `display_wgs84_geojson`, `site_features_json`, `area_sqm`, `perimeter_m`, `validation_status`, `validation_details_json`.

### Phase 3 — Subdivision Engine & Geometric Validator
Migration: [608c87d2bf68_phase_3_layout_and_validation_tables.py](../backend/alembic/versions/608c87d2bf68_phase_3_layout_and_validation_tables.py)
13. `layouts`: `parcel_id`, `parcel_version_id`, `mode`, `shared_area_policy`, `status`, `version`, `algorithm_version`, `parameters_json`, `seed`, `is_locked`.
14. `plots`: `layout_id`, `owner_id`, `plot_label`, `target_area`, `actual_area`, `perimeter_m`, `frontage_m`, `min_width_m`, `compactness`, `has_road_access`, `active_version`, `score_summary`.
15. `plot_geometry_versions`: Immutable geometry history per plot (`version`, `geometry_geojson`, `display_wgs84_geojson`, `area`, `perimeter`).
16. `roads`: Internal road corridors (`road_type`, `width`, `area`, `geometry_geojson`, `display_wgs84_geojson`, `source`).
17. `shared_areas`: Shared spaces / exclusions (`type`, `area`, `geometry_geojson`, `display_wgs84_geojson`, `allocation_policy`).
18. `layout_validations`: Pass/warn/fail geometry checks (`check_type`, `status`, `severity`, `details_json`).

### Phase 4 — Fairness Metrics, Collaboration, Voting & Approval Lock
Migration: [f2cce739d8c5_phase_4_collaboration_fairness_and_.py](../backend/alembic/versions/f2cce739d8c5_phase_4_collaboration_fairness_and_.py)
19. `layout_metrics`: Deterministic owner and aggregate fairness metrics with explicit `data_source`, `uncertainty`, and `explanation`.
20. `comments`: Threaded layout/plot feedback (`map_x`, `map_y`, `body`).
21. `votes`: Per-owner / approver votes bound to `layout_version` (`approve`, `reject`, `abstain`, `rationale`).
22. `approvals`: Unanimous agreement audit record with notice version/text (`preliminary_owners_agreed`).
23. `revisions`: Layout version snapshots (`revision_number`, `snapshot_ref`, `summary`).

### Phase 5 — Grounded AI Assistant
Migration: [db5d812a8dfd_phase_5_ai_assistant_tables.py](../backend/alembic/versions/db5d812a8dfd_phase_5_ai_assistant_tables.py)
24. `ai_conversations`: Per-project & user assistant thread.
25. `ai_messages`: Message role, `intent` classification, content, and `tool_trace`.
26. `ai_actions`: Structured state-change proposals (`pending_confirmation`, `confirmed`, `rejected`) never executed without explicit confirmation.

### Phase 6 — CAD Exports & Document History
Migration: [44ad0d4c0461_phase_6_document_exports_table.py](../backend/alembic/versions/44ad0d4c0461_phase_6_document_exports_table.py)
27. `documents`: Generated `pdf_proposal` and `dxf_layout` files (`layout_version`, `filename`, `storage_key`, SHA-256 `checksum`, `file_size_bytes`, `metadata_json`).

### Phase 7 — 3D Digital Twin, Conceptual Buildings, DEM Terrain & Costs
Migration: [5c0b51e09860_phase_7_3d_buildings_terrain_cost_tables.py](../backend/alembic/versions/5c0b51e09860_phase_7_3d_buildings_terrain_cost_tables.py)
28. `buildings`: Preliminary conceptual footprints inside plot setback envelopes (`concept_type`, `footprint_geometry`, `parameters_json`, `status`).
29. `terrain_datasets`: Uploaded elevation grids (`resolution`, `vertical_datum`, `source`, `date`, `metadata_json`).
30. `cost_estimates`: User-rate itemized preliminary infrastructure/development costs (`category`, `quantity`, `unit`, `unit_rate`, `total_amount`, `currency`, `assumptions_json`).

### Phase 8 — Jurisdiction Planning Rules & Hardening
Migration: [f4295c87c885_phase_8_jurisdiction_rule_sources_table.py](../backend/alembic/versions/f4295c87c885_phase_8_jurisdiction_rule_sources_table.py)
31. `rule_sources`: Uploaded regulation sources with `jurisdiction`, `title`, `authority`, `publication_date`, `effective_date`, `source_reference`, `raw_text`, `storage_key`, SHA-256 `checksum`.
32. `extracted_rules`: Cited provisions linking `rule_source_id`, `section_citation`, `rule_category`, `extracted_value_json`, verbatim `extracted_text`, separated `interpretation_note`, `provenance_status` (`verified_rule_text`, `ai_interpretation`, `conflicting_source`, `missing_source`), `conflict_details`, and optional promoted `applied_constraint_id`.

### Smart Land Registration & GIS Input Upgrade (Phase A)
Migration: [5e1da761c015_phase_a_parcel_registrations_and_.py](../backend/alembic/versions/5e1da761c015_phase_a_parcel_registrations_and_.py)
33. `parcel_registrations`: Location hierarchy (`country`, `state`, `district`, `mandal_taluk`, `village`, `city`, `pin_code`, `centroid_lat`, `centroid_lon`, `location_source`, `location_confidence`), `identification_method`, `survey_number`, `subdivision_number`, `shape_type`, `manual_dimensions_json`, raw `submitted_coordinates_json`, land metadata (`land_category`, `road_access`, `water_availability`, `irrigation_source`, `soil_type`, `current_land_use`), `registration_status`, `is_draft`, `verification_source`, and `verification_date`.
34. `parcel_attachments`: Private supporting parcel photographs, FMB sketches, and land record PDFs (`category`, `storage_key`, `content_type`, SHA-256 `checksum`, `uploaded_by`).

---

## 3. Alembic Migration Chain & Commands

| Order | Revision ID | Description |
| :--- | :--- | :--- |
| 1 | `43ab4a9f9594` | Phase 1 foundation tables |
| 2 | `74cde0647856` | Phase 2 parcel and survey tables |
| 3 | `608c87d2bf68` | Phase 3 layout and validation tables |
| 4 | `f2cce739d8c5` | Phase 4 collaboration, fairness and revision tables |
| 5 | `db5d812a8dfd` | Phase 5 AI assistant tables |
| 6 | `44ad0d4c0461` | Phase 6 document exports table |
| 7 | `5c0b51e09860` | Phase 7 3D buildings, terrain and cost tables |
| 8 | `f4295c87c885` | Phase 8 jurisdiction rule sources and extracted rules tables |
| 9 | `5e1da761c015` (`head`) | Smart Land Registration (`parcel_registrations`, `parcel_attachments`) |

### Upgrade to Latest Schema
From `backend/`:
```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head
```

### Verify Current Head & Test Clean Upgrade/Downgrade
From `backend/`:
```powershell
$env:DATABASE_URL="sqlite:///./alembic_check_temp.db"
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic downgrade -1
.\.venv\Scripts\python.exe -m alembic upgrade head
Remove-Item -ErrorAction SilentlyContinue alembic_check_temp.db
```
