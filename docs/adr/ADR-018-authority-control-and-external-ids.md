# ADR-018: Name Aliases Now; External Authority Sources Only If Needed

**Status:** Accepted — external sources gated on SPK-3 (ADR-023)
**Date:** 2026-12-07 (amended 2026-12-08)

## Context
The data has a short list of name variants and typos ("Le Guin, Ursula" / "LeGuin, Ursula" / "Guin, Ursula K Le"; "Benedict, Jacka"; "Brdiget"), pen names, and placeholders ("Unknown, Unknown"). Filenames match the naming convention 99%; Libib holds series names for 36% of items. External authority sources (ISFDB for SF/F, Open Library, Wikidata) could add series structure, pseudonyms, and omnibus contents.

## Decision
- **v1:** people and series each get a preferred name plus an **alias list**, seeded from the data and editable as CSV. Pen names are aliases of the person. Matching always goes through aliases; fuzzy title matching only within one author.
- **Gated:** authority adapters (PKG-8) and external IDs (CAT-3) are built **only if SPK-3 shows** that `#ZZ` positions or series structure can't be filled from Libib and filenames. If built: ISFDB → Open Library → Wikidata; terms checked; rate-limited; cached; dumps imported as data.
- Contribution roles are deferred; narrator is a Copy field.

## Consequences
- Simple, inspectable name handling in v1.
- External data only if it earns its maintenance cost.

## Alternatives Considered
- **Full authority control in v1:** deferred (ADR-023).
- **LLM-only normalization:** rejected — inconsistent for structure.
