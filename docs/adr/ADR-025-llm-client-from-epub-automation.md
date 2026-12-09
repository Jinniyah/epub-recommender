# ADR-025: LLM Client Reused from epub-automation; OpenAI or Gemini by Config

**Status:** Accepted (answers Q22, closes DEC-1 with Q19/Q20)
**Date:** 2026-12-08

## Context
Jennifer wants to reuse her existing LLM code (brainstorm requirement). DEC-1 found two copies:
- `epub-renamer\ai_providers\`: the original. A provider registry, an `AIProvider` base class, OpenAI (`gpt-4o-mini`, temperature 0), and a `NullProvider` fallback.
- `epub-automation\pipeline\ai_providers\`: a port of the renamer's code that adds a Gemini provider (`google-genai` SDK) and a shared lenient JSON parser (`parse_json_object`).

Both copies are written for one task, filename metadata. The recommender needs different prompts (profiles, query parsing, rerank), schema validation, and token usage (PKG-7).

## Decision
- PKG-7 ports the **epub-automation** version (registry, base class, OpenAI, Gemini, Null) into `common/`, then adds what this app needs: schema-validated JSON, retry with backoff, and token-usage return values (the app writes CostLog).
- Provider and model are **config settings** (`[llm] provider = "openai" | "gemini"`). The key stays in Windows Credential Manager (NFR6).
- Prompts belong to the recommender, not the provider classes.

## Consequences
- Fourth copy of the provider code until INT-3 extracts `common/` into the shared package. That extraction is what removes the duplication.
- **Gemini free tier:** Google can see the text sent to it (book metadata and blurbs for profiling). That trade-off was already accepted for epub-automation, and it applies here only if Gemini is chosen. Billing must never be enabled on the Gemini project, because that removes free-tier status. README note in REL-1.
- Budget cap and cost preview (FR27) must cope with a provider that reports $0.

## Alternatives Considered
- **epub-renamer original, OpenAI only:** rejected. It lacks Gemini and the shared parser that epub-automation already added.
- **Write a new client:** rejected. Reuse is the stated requirement, and the registry fits.
