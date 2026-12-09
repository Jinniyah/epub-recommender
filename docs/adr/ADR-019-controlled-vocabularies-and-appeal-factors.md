# ADR-019: Controlled Vocabularies and Appeal-Factor Profiles

**Status:** Accepted
**Date:** 2026-12-07
**Amends:** ADR-007 (profile fields)

## Context
Free-form LLM genre tags sprawl ("urban fantasy," "contemporary fantasy," "modern fantasy" for the same book), which breaks filtering and daily-pick slots. Libraries use controlled vocabularies, and readers' advisory — the library practice of recommending by feel — uses established **appeal factors** (Joyce Saricks): pacing, characterization, story line, frame/tone, language/style. NoveList is built on them. Our original fields covered some of these but missed characterization and style.

## Decision
- **Genre, subgenre, and audience** come from a project-maintained controlled list (seeded from Library of Congress genre terms and BISAC fiction categories, trimmed to what the library needs). The LLM must choose from the list; anything else is rejected by schema validation. "Feels like" genre uses the same list.
- Audience values: juvenile, YA, adult.
- **Profile fields are organized by appeal factor** (pacing; characterization — e.g., character- vs. plot-driven; story line; tone/frame; language/style — e.g., dense vs. conversational), plus the project-specific fields that matter to this reader: humor style, politics, reading weight, profanity, content warnings, setting, length, commitment size, "changes over time."
- Scales remain 0–3, anchored with books from the library (ADR-007).

## Consequences
- Consistent filters and slots; the interpreted-request chips map to known values.
- The schema has a recognized basis — useful for the portfolio and for future fields.
- The vocabulary needs light maintenance (adding a missing subgenre is a deliberate change).

## Alternatives Considered
- **Free-form tags:** rejected — sprawl.
- **Full LCSH/BISAC lists:** rejected — far too large for one library; a trimmed list is enough.
