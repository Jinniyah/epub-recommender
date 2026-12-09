# ADR-006: Shared Code — Keep the Boundary Now, Extract Later

**Status:** Accepted — amended by ADR-023
**Date:** 2026-12-07 (amended 2026-12-08)

## Context
The naming parser, matcher, safe book-file reader, CSV helpers, path safety, and LLM client are useful to this app and to epub-renamer, epub-to-audio, and libib-tools. Copies drift. But a separate versioned repo created before anything uses it means a release and re-pin for every fix during the period the code changes most, and a second install for anyone else running it.

## Decision
Shared code lives **in this repo** under `src/.../common/`, with one rule: **`common/` never imports app code** (enforced by a test). When a second tool adopts it (INT-3), extract `common/` into a small versioned package and pin it everywhere. Tool-specific code (scoring, UI, scraping, TTS) never goes in `common/`.

## Consequences
- No release overhead while the code is still settling.
- The boundary keeps extraction a mechanical move, not a refactor.
- Until INT-3, the renamer keeps its own parser copy; the in-repo version becomes the source of truth at extraction.

## Alternatives Considered
- **Separate package from day one:** rejected (ADR-023) — overhead before there's a second user of the code.
- **Copy code per tool forever:** rejected — guaranteed drift.
