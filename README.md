# Smart Division (Smart_Division-)

An AI-assisted, geometry-first land-sharing, subdivision, and preliminary site-planning workspace.

> **Project Status**: **Complete (Blueprint Phases 1–8 + Smart Land Registration, GIS Tile Proxy, Survey Workflow & 22-Language Support Verified)** — Includes full **22-language i18n** (`en`, `te`, `hi`, `ta`, `kn`, `ml`, `mr`, `bn`, `gu`, `pa`, `or`, `as`, `sa`, `ur`, `es`, `fr`, `de`, `zh`, `ja`, `ar`, `pt`, `ru`) with native script display, searchable navbar selector, per-user persistent `preferred_language` isolation, Arabic/Urdu RTL mirroring (with LTR preservation for maps, SVGs, and engineering metrics), and a multilingual AI assistant alongside the 5-step farmer-friendly land registration workflow (`Leaflet + Turf.js` map polygon/feature drawing, multi-shape manual calculator across Square/Rectangle/Triangle/Trapezoid/Irregular, place & survey reference search, modular 12-layer cached GIS tile & geocoding proxy, Indian/metric/imperial conversions across `m²`, `sq ft`, `sq yd`, `acres`, `cents`, and `hectares`), formal Survey Verification Workflow (`pending` / `under_review` / `verified` / `rejected` with reviewer audit history), inline owner target-area validation, GeoJSON `AUTO` CRS detection, multi-orientation Shapely subdivision + road/setback rules, collaborative voting, grounded confirmation-gated AI assistant, interactive 2D CAD vertex editing & PDF/DXF exports, Three.js 3D Digital Twin, Planning Rules Assistant, and production security hardening.

> **Important Scope Notice**: Smart Division supports preliminary planning and multi-owner collaboration. In-app proposals, area calculations, rule summaries, and unanimous selections are **not** legal subdivision approvals, cadastral surveys, or certified engineering designs.

---

## Documentation Pack (`docs/`)
- [Architecture Overview](docs/architecture.md)
- [Database Schema, 32-Table ERD & Migrations](docs/database_erd_and_migrations.md)
- [REST API Reference](docs/api_reference.md)
- [Geometry, CRS & Subdivision Engine](docs/geometry_and_crs.md)
- [Grounded AI Assistant Contract](docs/ai_contract.md)
- [2D CAD Editing & PDF/DXF Exports](docs/editing_and_exports.md)
- [3D Digital Twin & Development Concepts](docs/phase7_3d_and_concepts.md)
- [Testing Guide & Synthetic QA Datasets](docs/testing_and_datasets.md)
- [Synthetic India Parcel GeoJSON Sample](docs/sample_data/synthetic_india_parcel_6000_utm43n.geojson)
- [Scope Limitations & Regulatory Boundaries](docs/limitations_and_boundaries.md)
- [Production Deployment & Backup Guide](docs/deployment_and_backup.md)

---

## Repository Structure

```text
smart division/
├── backend/                # FastAPI + SQLModel + Alembic + Geometry/CAD/GIS/Rules engines
│   ├── alembic/            # 14 database migrations (SQLite dev / PostgreSQL prod)
│   ├── app/
│   │   ├── core/           # Config, PBKDF2/JWT security & RBAC guards
│   │   ├── db/             # Engine and database session management
│   │   ├── models/         # 36 SQLModel tables across Phases 1–8, GIS & Survey Verification
│   │   ├── routers/        # 13 domain REST API routers + /health
│   │   ├── schemas/        # Pydantic v2 request/response contracts
│   │   ├── services/       # Shapely subdivision, multi-shape math, GIS proxy, CAD/PDF export, rules
│   │   └── main.py         # FastAPI entrypoint, security headers & rate limiter
│   ├── tests/              # 14 pytest modules (unit + full-stack API tests)
│   ├── alembic.ini
│   └── pyproject.toml
├── frontend/               # React 19 + TypeScript + Vite + Tailwind + Leaflet + Turf + MapLibre + Three.js
│   └── src/                # Bilingual EN/TE wizard, Leaflet GIS map, 2D CAD editor, 3D Twin & 16 Vitest suites
├── docs/                   # Full technical, API, ERD, testing & boundary documentation
├── .env.example            # Template environment variables (incl. optional GIS provider keys)
└── README.md
```

---

## Setup & Run Instructions

### 1. Environment File
Copy `.env.example` to `.env`:
- **Windows (PowerShell)**:
  ```powershell
  Copy-Item .env.example .env
  ```
- **macOS / Linux**:
  ```bash
  cp .env.example .env
  ```

### 2. Backend Setup & Launch (Python + FastAPI)

#### Windows (PowerShell)
> **Note for Windows**: If `pip.exe` or `.ps1` activation scripts are blocked by system policy, invoke Python directly through `.venv\Scripts\python.exe -m ...`.

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -e ".[geometry,dev]"
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

Run backend checks (from repository root or `backend/`):
```powershell
.\backend\.venv\Scripts\python.exe -m pytest -c backend\pyproject.toml backend\tests -v
.\backend\.venv\Scripts\python.exe -m ruff check backend
.\backend\.venv\Scripts\python.exe -m ruff format --check backend
```

#### macOS / Linux
```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e ".[geometry,dev]"
alembic upgrade head
uvicorn app.main:app --reload --port 8000
```

### 3. Frontend Setup & Launch (React + TypeScript + Vite)

#### Windows (PowerShell)
> **Note for Windows**: Use `npm.cmd` instead of `npm` if PowerShell execution policy blocks `npm.ps1`.

```powershell
npm.cmd --prefix frontend install
npm.cmd --prefix frontend run dev
```

Run frontend checks:
```powershell
npm.cmd --prefix frontend run typecheck
npm.cmd --prefix frontend run lint
npm.cmd --prefix frontend test
npm.cmd --prefix frontend run build
```

#### macOS / Linux
```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173` in your browser (API docs at `http://localhost:8000/docs`).

---

## Multi-Language Support & Adding New Languages

Smart Division supports **22 languages** with native scripts, searchable navbar switching, per-account `preferred_language` persistence (`PATCH /auth/me`), RTL mirroring for Arabic (`ar`) and Urdu (`ur`) while keeping maps, SVGs, and engineering numbers in LTR, and localized AI Assistant responses.

### Modular Architecture
- `backend/app/core/i18n.py` — Backend registry of language codes, English/native names, and `ltr`/`rtl` directions.
- `backend/app/core/assistant_i18n.py` — Localized deterministic assistant headers, labels, and legal disclaimers.
- `frontend/src/i18n/languages.ts` — Frontend metadata registry (`SUPPORTED_LANGUAGES`, search filter, speech locale codes).
- `frontend/src/i18n/locales/*.json` — Modular JSON UI translation catalogs (`en.json` acts as schema baseline & automatic fallback).

### Adding a New Language
1. Copy `frontend/src/i18n/locales/en.json` to `frontend/src/i18n/locales/<code >.json` and translate the values while keeping JSON keys, `Smart Division`, numeric units, and legal meaning intact.
2. Register the new locale in `frontend/src/i18n/languages.ts` (`SUPPORTED_LANGUAGES`) and import it into `LOCALE_CATALOGS` in `frontend/src/i18n/translator.ts`.
3. Add the corresponding `LanguageSpec` entry to `backend/app/core/i18n.py` (`SUPPORTED_LANGUAGES`) and localized strings to `backend/app/core/assistant_i18n.py`.
4. Run `npm.cmd --prefix frontend test` and pytest to confirm complete key coverage and fallback safety.
