# ADR-024: Flask for the Local Web Page

**Status:** Accepted (answers Q18, closes DEC-3)
**Date:** 2026-12-08

## Context
The UI is a local web page on 127.0.0.1, used by one person at a time on a Windows PC (Q10: PC only; Q16: the second user also runs Windows). The candidates were FastAPI, used in EMS_ReadyKit, and Flask. The sister tool `epub-automation` already serves its local UI with Flask + waitress (its ADR-0001).

## Decision
- **Flask**, with server-rendered Jinja templates (autoescape on) and small JSON endpoints where a page needs them (for example, the Read it swap).
- Served by **waitress**, never the Flask dev server, so debug mode can't be turned on by accident (ADR-010).
- Slow work (LLM rerank, scans) runs synchronously within a request or as a CLI stage. No async framework.

## Consequences
- Same stack as `epub-automation`, so patterns and fixes carry over between the two tools.
- No automatic request validation: endpoints validate input explicitly, and tests cover it.
- The ADR-010 security checks (Host, Origin, launch-token header, CSP) are written as Flask `before_request`/`after_request` hooks in FND-8.

## Alternatives Considered
- **FastAPI:** same framework as EMS_ReadyKit, with built-in validation and async. Rejected: Jennifer's choice was Flask, and for a single-user local tool its simplicity outweighs async.
