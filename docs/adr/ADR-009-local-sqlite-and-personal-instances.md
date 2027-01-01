# ADR-009: Local SQLite, Plain Migrations, Personal Instances

**Status:** Accepted · **Date:** 2026-12-08

## Context
A single-user local app needs a zero-setup database. The web server reads while background work writes, and the database holds irreplaceable reading history (ADR-005). A family member wants the tool for the same library, but multi-user accounts add a lot of complexity. Profiles describe books, not readers, so profiling the same books twice wastes money.

## Decision
- **SQLite in WAL mode** in a gitignored `data/` folder, **never on a sync service**.
- **Migrations** are numbered `.sql` files applied on startup and tracked with `PRAGMA user_version`. No migration framework.
- **Backups** on every startup with the SQLite backup API, keeping the newest one of each day, for the last N days. **A restore** first saves the present database under a name that the cleanup leaves alone, refuses while the app or a scan has the database open, and tells the restored one which files were renamed since. So the app keeps one connection open while it runs.
- **Each person runs their own instance** with their own database, history, preferences, and API key. **Book profiles** can be exported to a file keyed by book identity and imported by another instance. Imports are schema-validated, size-capped, and untrusted. Precedence: your correction > shared correction > raw profile.

## Consequences
- Nothing to install; reads work during writes; `git pull` never requires deleting the database.
- Migrations stay readable SQL.
- No auth or multi-user logic, and one profiling cost for a shared library.

## Alternatives considered
- **Alembic:** unnecessary for a SQLite-only app.
- **PostgreSQL / JSON files:** setup burden / no concurrency.
- **Shared database on a sync service:** sync corrupts SQLite.
- **Multi-user single install:** complexity with no need.
