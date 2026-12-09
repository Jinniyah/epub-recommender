# ADR-010: Local Server Security Model

**Status:** Accepted — simplified by ADR-023
**Date:** 2026-12-07 (amended 2026-12-08)

## Context
"Localhost only" does not stop other websites open in the same browser from sending requests to the local server (cross-site requests, DNS rebinding). The app reads untrusted files, renders untrusted HTML (blurbs, LLM output, shared profiles), launches files, writes CSVs opened in Excel, and holds an API key that costs money.

## Decision
- Bind to **127.0.0.1**; validate the **Host** header (DNS rebinding).
- State changes are **POST only**, require a matching **Origin**, and must carry the random **per-launch token in a custom header**. Cross-site pages can't set that header, so this replaces separate CSRF tokens. Exit is protected the same way.
- **Debug mode never on**, with no config switch for it.
- Sanitize untrusted HTML with `nh3`; template autoescaping; strict **Content-Security-Policy**.
- Book files: zip-bomb caps, read in memory, `defusedxml`, Pillow pixel limit.
- "Open": book IDs only, allowed extensions, inside configured sources.
- LLM output is untrusted: allowlisted filters, parameterized SQL, no LLM tools.
- CSV exports escape `= + - @`.
- API key in `keyring`; never logged; prompts and book text not logged by default.
- Pinned dependencies, pip-audit, Dependabot, secret scanning; no admin rights; no auto-update.
- Outbound requests: HTTPS, timeouts, size and type checks.

## Consequences
- A malicious page, file, or shared profile can't drive the app, run code, or spend money.
- FND-8 builds this first; each feature ticket tests the rules it touches; QA-2 is a final sweep.

## Alternatives Considered
- **Trust localhost:** rejected — a well-known attack path.
- **Separate CSRF tokens in addition:** dropped (ADR-023) — redundant with Origin + custom-header token for this app.
