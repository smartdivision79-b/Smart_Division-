# Smart Division — Production Deployment, Security & Backup Guide

---

## 1. Environment Variables Reference

Configure runtime behavior via `.env` at the repository root (template in [.env.example](../.env.example)):

| Variable | Local Default | Production Recommendation |
| :--- | :--- | :--- |
| `APP_NAME` | `"Smart Division"` | Display name |
| `APP_ENV` | `development` | `production` |
| `DEBUG` | `true` | `false` |
| `DATABASE_URL` | `sqlite:///./smart_division.db` | `postgresql+psycopg://user:pass@host:5432/smart_division` |
| `STORAGE_DIR` | `./storage` | Dedicated encrypted private volume / object mount |
| `SECRET_KEY` | `replace-with-a-long-random-secret-key` | Strong >= 32-byte cryptographically random secret |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `60` | `30`–`60` for tight session lifetime |
| `CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | Exact HTTPS frontend origin(s), never `*` |
| `AI_PROVIDER` | `none` | `none` (offline deterministic) or configured provider |
| `AI_API_KEY` | `""` | Inject via secret manager, never commit |
| `GOOGLE_MAPS_API_KEY` | `""` | Optional Google Maps Platform / Street View server key (never exposed to browser) |
| `MAPTILER_API_KEY` | `""` | Optional commercial Street / Satellite / Geocoding key |
| `ARCGIS_API_KEY` | `""` | Optional ArcGIS Location Platform key for production Esri Imagery/Topo |
| `BHUVAN_TOKEN` / `BHUVAN_WMS_URL` | `""` | Optional ISRO Bhuvan institutional credentials & WMS tile URL |
| `CADASTRAL_WMS_URL` | `""` | Optional authorized revenue/cadastral WMS tile template |
| `HAZARD_WMS_URL` | `""` | Optional flood hazard WMS with `HAZARD_SOURCE_LABEL` & `HAZARD_SOURCE_DATE` |
| `GEOCODING_PROVIDER` | `nominatim` | `nominatim`, `google`, or `maptiler` |
| `RATE_LIMIT_PER_MINUTE` | `300` | Adjust (`120`–`300`) behind trusted reverse-proxy `X-Forwarded-For` |
| `VITE_API_BASE_URL` | `http://localhost:8000` | Public HTTPS API URL (`https://api.example.com`) |

---

## 2. Database Migration to PostgreSQL (+ PostGIS)

1. Provision a PostgreSQL 15+ database (optionally enable PostGIS: `CREATE EXTENSION IF NOT EXISTS postgis;`).
2. Install PostgreSQL driver (`psycopg[binary]`) alongside backend dependencies (`sqlalchemy` uses `create_db_engine(database_url)` in [session.py](../backend/app/db/session.py)).
3. Set `DATABASE_URL` in production `.env` / secrets manager.
4. Run Alembic migrations before launching workers:
   ```bash
   cd backend
   python -m alembic upgrade head
   ```
5. Verify database health via `GET /health` -> `{"status": "ok", "database": "ok", "version": "1.0.0"}`.

---

## 3. Built-In Security Controls

1. **Password & Token Security** ([security.py](../backend/app/core/security.py)):
   - Passwords hashed with `PBKDF2-HMAC-SHA256` (`600,000` iterations + random 16-byte salt).
   - Access tokens signed with HS256 using `SECRET_KEY`; project downloads use HMAC-SHA256 expiring download tokens.
2. **HTTP Security Headers Middleware** ([main.py](../backend/app/main.py)):
   - `X-Content-Type-Options: nosniff`
   - `X-Frame-Options: DENY`
   - `Referrer-Policy: no-referrer`
   - `Permissions-Policy: geolocation=(self), camera=(), microphone=()` (permits first-party GPS permission prompts when farmer clicks "Use My Location")
3. **Rate Limiting Middleware**:
   - Enforces `RATE_LIMIT_PER_MINUTE` sliding 60-second window per client IP (skips `/health`).
   - Note: In-memory buckets apply per Python worker process; place Nginx / Cloudflare / API Gateway rate limits in front of multi-replica deployments.
4. **Private Storage & RBAC**:
   - Survey GeoJSON uploads, exported DXF/PDF files, and rule sources live under `STORAGE_DIR/projects/{project_id}/...` with path traversal protection and no unauthenticated static file serving.
   - Every project endpoint validates active membership via `require_project_access`.
5. **User Self-Service Data Export**:
   - Authenticated users can call `GET /auth/me/export` to export their own profile, memberships, and aggregate participation counts without exposing other users' data.

---

## 4. Production Hosting Checklist

- Terminate TLS 1.3 (`HTTPS`) at Nginx / Caddy / cloud load balancer; enable `HSTS` at the TLS proxy layer.
- Serve the built frontend (`npm run build` -> `frontend/dist/`) behind CDN or static web server with Content-Security-Policy headers.
- Run Uvicorn / Gunicorn with multiple workers (`uvicorn app.main:app --host 0.0.0.0 --port 8000`) in non-debug mode (`DEBUG=false`).
- Monitor `GET /health` continuously for readiness/liveness probes and inspect structured audit logs (`audit_events` table).

---

## 5. Render Blueprint Deployment

The repository includes a root-level `render.yaml` Blueprint for a demo deployment with a FastAPI service, React static site, and Render Postgres database. In Render, create a Blueprint, connect this repository, and apply the configuration. The API build installs the backend from `backend/pyproject.toml`, applies Alembic migrations at startup, and exposes `/health` for health checks. The frontend API URL and backend CORS origin are wired to the two Render service URLs.

The Blueprint uses free plans for a no-cost trial. Free web services have an ephemeral filesystem, so uploaded survey and export files can disappear on restart or deploy. The free Postgres plan is temporary and is not suitable for durable production data. For production, use a paid Postgres plan and attach a persistent disk to the API service, setting `STORAGE_DIR` to the disk mount path; configure backups for both.

---

## 6. Backup & Restore Procedure

Both **PostgreSQL (or SQLite)** AND the **`STORAGE_DIR/` private file tree** must be backed up together on the same schedule, because `survey_documents`, `documents`, and `rule_sources` rows store metadata referencing `storage_key` blobs with SHA-256 checksums.

### Backup
- **PostgreSQL**:
  ```bash
  pg_dump --format=custom --no-owner --file="smart_division_$(date +%F).dump" "$DATABASE_URL"
  ```
- **SQLite (dev/single-node)**:
  ```bash
  sqlite3 smart_division.db ".backup 'smart_division_backup.db'"
  ```
- **Private Storage Blobs**:
  Snapshot or sync `STORAGE_DIR` (`rsync` / S3 versioning / encrypted snapshot).

### Restore Verification (Recommended Periodic Drill)
1. Restore the database snapshot into an isolated staging DB and copy the matching `STORAGE_DIR`.
2. Run `alembic upgrade head` (no-op if current).
3. Verify checksum integrity of sampled `survey_documents` / `documents` against stored `checksum` SHA-256 hashes and confirm `GET /health` returns HTTP `200`.
