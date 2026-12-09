# ADR-001: Python App with a Local Web Page, CLI-First Stages

**Status:** Accepted
**Date:** 2026-12-07

## Context
The app needs a visual interface (covers, cards, a series shelf) but serves one person on one PC. Jennifer's other tools (epub-renamer, epub-to-audio, libib-tools) are Python, launched from .bat files, and she prefers a web page interface.

## Decision
A Python application serving a local web page, launched by a minimal .bat file. The app has five stages — **ingest → catalog → enrich → recommend → track/UI** — each runnable from the command line. The web UI calls the same functions as the CLI. Background work runs in-process; no separate worker service. Web framework is chosen in DEC-3.

## Consequences
- Scanning, cataloging, and enrichment run headless, are testable without a browser, and can be scheduled.
- Re-running one stage doesn't require re-running the others.
- Reuses existing Python code (naming parser, reconcile matcher, LLM client).
- A local server brings browser-based attack surface; see ADR-010.

## Alternatives Considered
- **Desktop GUI (Tkinter/Qt):** rejected — weaker for a cover-heavy visual layout.
- **Hosted web app:** rejected — the library is local, data is personal, and hosting adds cost and security burden.
