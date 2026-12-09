# ADR index — one line each. Open a file only when you need the reasoning.

| ADR | Decision | Status |
|---|---|---|
| 001 | Python app, local web page, five CLI-first stages | Accepted |
| 002 | Library source is the private `F:\! OneDrive Backup`; read-only; `! eBooks, Software` excluded | Accepted |
| 003 | Stable Work IDs; identity key is a matching attribute | Accepted (amended by 016) |
| 004 | Reading history = dated events; status derived | Accepted |
| 005 | App is master of reading history; Libib is a seed; optional export back | Accepted |
| 006 | Shared code in-repo under `common/`; extract to a package at INT-3 | Amended by 023 |
| 007 | LLM vibe profiles: per Work, anchored 0–3, versioned, provenance | Amended by 019; pending spikes |
| 008 | Pipeline: filters → score (query + preferences/taste) → LLM rerank → post-processing | Accepted; v1 scope per 023 |
| 009 | Genre is a soft preference; near-misses labeled | Accepted |
| 010 | Local server security: localhost, Host, Origin + launch-token header, CSP, no debug | Amended by 023 |
| 011 | Files on disk are the source of truth for copies | Accepted (amended by 016) |
| 012 | Libib entries included per tag | Accepted |
| 013 | Personal instances; book profiles optionally shared | Accepted |
| 014 | Event logging from day one; soft, fading feedback | Accepted (amended by 021) |
| 015 | Local SQLite (WAL); numbered SQL migrations; startup backups | Amended by 023 |
| 016 | Work → Copy; version as Copy columns | Amended by 023 |
| 017 | Series parents + entry-point overrides; start at lowest-numbered novel (#0.5 first, collections never); `#ZZ` never #01 | Amended by 023; Q11/Q14 2026-12-08 |
| 018 | Name aliases now; external authority sources only if SPK-3 shows need | Amended by 023; gated on SPK-3 |
| 019 | Controlled vocabularies; appeal-factor profile fields | Accepted |
| 020 | Collection column (copy label) from v1; second collection (ING-8) shown by default and in taste, collection on detail | Amended by 023; Q7 2026-12-08 |
| 021 | Cold start: config preferences, bulk marking, Read it | Amended by 023 |
| 022 | Books read elsewhere inform taste; never recommended (TRK-9) | Accepted |
| 023 | v1 simplification after independent design review | Accepted |
| 024 | Flask + waitress for the local web page | Accepted |
| 025 | LLM client ported from epub-automation; OpenAI or Gemini by config | Accepted |
