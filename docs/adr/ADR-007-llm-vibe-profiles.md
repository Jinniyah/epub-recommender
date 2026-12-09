# ADR-007: LLM-Generated Vibe Profiles — Anchored 0–3 Scales, Versioned

**Status:** Accepted (pending spikes SPK-4/SPK-5) — fields amended by ADR-019 (appeal factors, controlled vocabularies)
**Date:** 2026-12-07

## Context
Mood requests ("dry humor, not political") can't be answered from blurbs. An LLM can describe most books from title and author. Fine-grained 1–10 scores from an LLM are inconsistent, obscure titles get weaker profiles, and the field list will keep growing.

## Decision
- One profile per **Work** (shared by all its versions and copies), with a series-level summary and a "changes over time" note where a series drifts. *(Originally per series; the data review showed ~3,500–4,500 works, and series hierarchy (ADR-017) makes per-work profiles with series summaries the cleaner unit. Cost is still a one-time spend with a preview and cap.)*
- **Structured JSON** validated against a schema; retry on malformed output.
- Scales are **0–3** (none / light / moderate / heavy), **anchored with books from the library** in the prompt (e.g., politics 0 = Murderbot, 3 = later Expanse).
- Every profile records **model, prompt version, date, and confidence**. Low-confidence works are re-profiled from the EPUB text and authority data.
- **Profile versioning:** adding a field backfills only that field.
- Manual corrections live in a separate Override table and survive re-enrichment.
- Cost preview before running; monthly budget cap; resumable.

## Consequences
- One-time cost, then cheap searches.
- Consistent, explainable scores grounded in Jennifer's own sense of the words.
- The spikes may change field choices or scales.

## Alternatives Considered
- **Per-series profiles only:** superseded — breaks down for sub-series and standalones within universes.
- **Embeddings only:** rejected for v1 — poor at negatives ("not political").
- **Send the whole catalog with every query:** possible spike shortcut, but costly and inconsistent per query.
