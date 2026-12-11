# ADR-010: Shared Code — Keep the Boundary Now, Extract Later

**Status:** Accepted · **Date:** 2026-12-08

## Context
The naming parser, normalization, matcher, safe book-file reader, CSV helpers, path safety, and LLM client are useful to this app and to sister tools (epub-renamer, epub-to-audio, epub-automation). Copies drift. But a separate versioned package created before anything else uses it means a release and re-pin for every fix during the period the code changes most.

## Decision
Shared code lives **in this repo** under `src/.../common/`, with one rule: **`common/` never imports app code**, enforced by a test. When a second tool adopts it, `common/` is extracted into a small versioned package and pinned everywhere. Tool-specific code (scoring, UI, prompts) never goes in `common/`.

## Consequences
- No release overhead while the code is settling.
- Extraction is a mechanical move, not a refactor.
- Until then, sister tools keep their own copies; this repo's version becomes the source of truth at extraction.

## Alternatives considered
- **Separate package from day one:** overhead before there's a second user of the code.
- **Copy code per tool forever:** guaranteed drift.
