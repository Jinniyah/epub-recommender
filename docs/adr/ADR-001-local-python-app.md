# ADR-001: Local Python App with CLI-First Stages and a Flask Web Page

**Status:** Accepted · **Date:** 2026-12-08

## Context
The app serves one person on one Windows PC and needs a visual interface (covers, cards, a series shelf). The library and reading history are personal and local. Sister tools (epub-renamer, epub-to-audio, epub-automation) are Python, and epub-automation already serves a local UI with Flask + waitress.

## Decision
- A Python application with five stages — **ingest → catalog → enrich → recommend → track/UI** — each runnable from the command line. The web UI calls the same functions as the CLI.
- The UI is a local web page: **Flask** with server-rendered Jinja templates (autoescape on) and a few small JSON endpoints, served by **waitress** on 127.0.0.1. Never the Flask dev server.
- Slow work (scans, LLM rerank) runs synchronously in a request or as a CLI stage. No async framework, no worker service.
- Launched from a minimal `.bat` file.

## Consequences
- Every stage is testable and re-runnable without a browser.
- Same stack as epub-automation, so patterns and fixes carry over.
- No built-in request validation: endpoints validate input explicitly, with tests.
- A local server is an attack surface; see ADR-008.

## Alternatives considered
- **Desktop GUI (Tkinter/Qt):** weaker for a cover-heavy layout.
- **Hosted web app:** personal data, local files, and hosting cost for no benefit.
- **FastAPI:** built-in validation and async, but more than a single-user local tool needs.
