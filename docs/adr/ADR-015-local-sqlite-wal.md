# ADR-015: Local SQLite (WAL), Simple Migrations, Startup Backups

**Status:** Accepted — migration and backup method set by ADR-023
**Date:** 2026-12-07 (amended 2026-12-08)

## Context
A single-user local app needs a zero-setup database. The web server reads while background work writes. The database holds irreplaceable reading history (ADR-005).

## Decision
- **SQLite in WAL mode**, under a gitignored `data/` folder — **never on OneDrive** or any sync service.
- **Migrations:** numbered `.sql` files applied in order on startup, tracked with `PRAGMA user_version`. No migration framework.
- **Backups:** on every startup, copy the database with the SQLite backup API and keep the last N (config `backups_to_keep`). Restore is tested (TRK-3). A personal-data export is available.

## Consequences
- No server to install; reads work during writes.
- `git pull` never requires deleting the database.
- Migrations stay readable plain SQL.

## Alternatives Considered
- **Alembic:** used in Jennifer's other projects for SQLite/Postgres parity; unnecessary for a SQLite-only app.
- **PostgreSQL / JSON files:** rejected — setup burden / no concurrency.
- **Database on OneDrive for sharing:** rejected — sync corrupts SQLite; sharing uses exported profile files (ADR-013).
