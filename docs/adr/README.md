# Architecture decisions

One line each. Each ADR records the context, the decision, its consequences, and the alternatives rejected.

| ADR | Decision |
|---|---|
| [001](ADR-001-local-python-app.md) | Local Python app; CLI-first stages; Flask + waitress web page |
| [002](ADR-002-library-is-read-only-source-of-truth.md) | Files on disk are the source of truth for copies and only ever renamed, with an OK per book; Libib included per tag |
| [003](ADR-003-work-and-copy-model.md) | Work → Copy with stable IDs; version as Copy columns; schema ready for later features |
| [004](ADR-004-series-and-name-authority.md) | Series entry points and alias lists; thin Wikidata + ISFDB lookup suggests missing positions |
| [005](ADR-005-reading-history.md) | Reading history as dated events owned by the app; Libib seed; cold start via config + Read it |
| [006](ADR-006-llm-book-profiles.md) | LLM profiles per Work: appeal factors, 0–3 scales anchored at every level, controlled vocabularies, strict structured output |
| [007](ADR-007-hybrid-recommendation-pipeline.md) | Filters → scoring → optional LLM rerank (off by default) → post-processing; soft genre and soft, fading feedback |
| [008](ADR-008-local-server-security.md) | Local server security: Host, Origin + launch-token header, CSP, sanitizing, no debug |
| [009](ADR-009-local-sqlite-and-personal-instances.md) | SQLite WAL, plain SQL migrations, startup backups; one instance per person, shareable profiles |
| [010](ADR-010-shared-code-boundary.md) | Shared code in-repo under `common/`, boundary test-enforced, extracted when a second tool adopts it |
| [011](ADR-011-spike-results.md) | Spike results: go; exact-key matching + CSV review, thin authority lookup, strict profiles, scoring before AI rerank |
