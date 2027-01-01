# ADR-008: Local Server Security Model

**Status:** Accepted · **Date:** 2026-12-08

## Context
"Localhost only" does not stop other websites open in the same browser from sending requests to a local server (cross-site requests, DNS rebinding). The app also reads untrusted files, renders untrusted HTML (blurbs, LLM output, shared profiles), shows book files in their folder, writes CSVs that open in Excel, and holds an API key that costs money.

## Decision
- Bind to **127.0.0.1**; validate the **Host** header against DNS rebinding.
- State changes are **POST only**, require a matching **Origin**, and must carry a random **per-launch token in a custom header**. Cross-site pages can't set that header, so it replaces separate CSRF tokens. Exit is protected the same way.
- **Debug mode is never on**, with no switch for it.
- Untrusted HTML is sanitized with `nh3`; templates autoescape; strict **Content-Security-Policy**: scripts, styles, images and fonts only from the app itself, and no styles written inside a page.
- Book files: zip-bomb caps, read in memory, `defusedxml`, Pillow pixel limit.
- The AI service's address is set in the code, and environment variables and proxy settings don't change it.
- "Show in folder" takes book IDs only, inside configured sources, and asks Windows itself to select the file, without a command line. One check decides what is inside those folders, for everything that touches a file (`common/paths.py`). The app never opens a book file, because the reader reads on another device.
- LLM output is untrusted: allowlisted filters, parameterized SQL, no LLM tools.
- CSV exports escape leading `= + - @`.
- API key in `keyring`, never logged; prompts and book text not logged by default.
- Pinned dependencies, pip-audit, Dependabot, secret scanning; no admin rights; no auto-update.

## Consequences
- A malicious page, file, or shared profile can't drive the app, run code, or spend money.
- These checks are built first, as Flask request hooks, and each feature tests the rules it touches.

## Alternatives considered
- **Trust localhost:** a well-known attack path.
- **CSRF tokens in addition:** redundant with Origin + custom-header token for this app.
