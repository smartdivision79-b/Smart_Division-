# Smart Division — Architecture, Schema & API Reference

> Status: **All Blueprint Phases 1–8 + Smart Land Registration & GIS Mapping Upgrade Complete** — End-to-end map-first land registration (`Leaflet + Turf.js`, Method A/B/C, location-based map land features, bilingual English/Telugu 5-step farmer UI, Indian units `cent`/`sqyd`, modular GIS provider proxy), multi-owner subdivision, CAD editing, 3D Digital Twin, voting, grounded AI assistant, Planning Rules assistant, and security hardening are implemented and verified.

## 1. Service & Component Boundaries

```text
Browser UI (React + TypeScript + Tailwind + Leaflet + Turf.js + MapLibre GL JS + Interactive 2D CAD SVG + Three.js 3D Twin + Bilingual EN/TE UI + AI Assistant)
  |
  +-- REST API (FastAPI + Security Headers + Rate Limiting Middleware)
        |-- Auth & Privacy Export    (/auth/register, /auth/login, /auth/me, /auth/me/export)
        |-- Project, RBAC & Mobile   (/projects, /projects/{id}, /projects/{id}/audit-events, /projects/{id}/mobile-summary)
        |-- Member & Approver Guard  (/projects/{id}/members)
        |-- Owner & Pref Revisions   (/projects/{id}/owners, /owners/{id}, /owners/{id}/preferences)
        |-- Constraints              (/projects/{id}/constraints)
        |-- Modular GIS Proxy        (/gis/providers, /gis/geocode, /gis/reverse, /gis/streetview/*, /gis/tiles/*, /gis/search-land-reference)
        |-- Parcel & Land Register   (/projects/{id}/parcels, /parcels/manual-shape-preview, /parcels/{id}/registration, /parcels/{id}/boundary-draft, /parcels/{id}/imports, /parcels/{id}/site-features, /parcels/{id}/attachments, /parcels/{id}/export/*)
        |-- Layout & Validator       (/projects/{id}/layouts/generate, /projects/{id}/layouts, /layouts/{id}, /layouts/{id}/validate, /layouts/{id}/validations)
        |-- Fairness & Consensus     (/layouts/{id}/metrics, /layouts/{id}/comparison, /projects/{id}/comments, /projects/{id}/votes, /projects/{id}/approvals, /projects/{id}/revisions)
        |-- Grounded AI Assistant    (/projects/{id}/assistant/messages, /ai-actions/{id}/confirm)
        |-- 2D Editing & CAD Exports (/layouts/{id}/edit-preview, /layouts/{id}/commit-edit, /layouts/{id}/geometry, /layouts/{id}/restore-revision/{rev_id}, /layouts/{id}/exports, /projects/{id}/documents, /documents/{id})
        |-- 3D & Development Concepts(/layouts/{id}/model-3d, /plots/{id}/building-concepts, /parcels/{id}/terrain-analysis, /layouts/{id}/drainage-screening, /layouts/{id}/cost-estimates)
        +-- Planning Rules Assistant (/projects/{id}/rule-sources, /projects/{id}/rules, /projects/{id}/rules/{rule_id}/promote-constraint)
              |
              |-- CRS & Shapely Geometry Validation + Multi-Shape Builder (pyproj + shapely)
              |-- Server GIS Proxy & Throttled Geocoder (Google / MapTiler / ArcGIS / OSM Nominatim / Bhuvan WMS slots)
              |-- Deterministic Subdivision & Live 2D Editing Engine
              |-- Terrain Slope, D8 Flow Paths, Setback Envelopes & Cost Calculator
              |-- Cited Regulation Extractor & Conflict Checker
              |-- CAD & Reporting Exporters (ezdxf R2010 + fpdf2 PDF proposals + Land Summary PDF/GeoJSON)
              |-- Private Survey, Attachment, Rule & Export Storage (SHA-256 + short-lived signed download tokens)
              +-- SQLite (Dev) / PostgreSQL (Prod Target) across 34 SQLModel tables & 9 Alembic migrations
```

## 2. Database Schema & Migrations Summary
See [database_erd_and_migrations.md](./database_erd_and_migrations.md) for the full 34-table Entity-Relationship Diagram and Alembic migration history (`43ab4a9f9594` through `5e1da761c015`).

## 3. Role-Based Permission Rules (Backend-Enforced)
- **Cross-project isolation**: Every project endpoint verifies active membership in `project_members` (`403` otherwise).
- **Privacy**: Member emails and owner `contact_reference` values are returned only to `project_owner` or the owning user. Self-service `GET /auth/me/export` returns only the authenticated caller's own profile and participation summary.
- **Role capabilities**:
  - `project_owner`: Full lifecycle control (except manually setting `owners_agreed`, which requires unanimous Phase 4 voting), member/approver management, ownership shares, rule sources, exports, edits, approvals.
  - `professional_editor`: Add owners (non-share metadata), manage `layout_constraints` & `rule_sources`, run parcel imports, generate/edit layouts, run 3D concepts & exports.
  - `participant`: View project, update own linked owner metadata (excluding `ownership_share`), submit/revise own preferences, vote when required approver.
  - `reviewer`: Read-only collaboration access plus exporting PDF/DXF review packages with masked PII.
  - `read_only_viewer`: Read-only access with masked personal contact info and blocked write/edit actions.

## 4. Complete Documentation Index
- [database_erd_and_migrations.md](./database_erd_and_migrations.md) — 32-table Mermaid ERD & Alembic migrations
- [api_reference.md](./api_reference.md) — Full HTTP endpoint & RBAC reference
- [geometry_and_crs.md](./geometry_and_crs.md) — Metric CRS reprojection, GeoJSON validation & subdivision engine
- [ai_contract.md](./ai_contract.md) — Grounded AI assistant contract & two-step confirmation protocol
- [editing_and_exports.md](./editing_and_exports.md) — 2D CAD vertex editing, revision restore & PDF/DXF exporters
- [phase7_3d_and_concepts.md](./phase7_3d_and_concepts.md) — Three.js 3D Digital Twin, building envelopes, DEM drainage & costs
- [testing_and_datasets.md](./testing_and_datasets.md) — Test suite inventory & synthetic QA datasets
- [limitations_and_boundaries.md](./limitations_and_boundaries.md) — Legal, engineering, AI & rule-parser boundaries
- [deployment_and_backup.md](./deployment_and_backup.md) — Production PostgreSQL/TLS setup, rate limiting & backup drills
