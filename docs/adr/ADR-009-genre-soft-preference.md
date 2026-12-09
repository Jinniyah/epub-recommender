# ADR-009: Genre Is a Soft Preference; Near-Misses Are Labeled

**Status:** Accepted
**Date:** 2026-12-07

## Context
Many authors blend genres or jump categories (Pern is technically sci-fi but reads like fantasy; Dresden is fantasy and mystery). A hard genre filter would hide good matches.

## Decision
A named genre **boosts** matches but doesn't exclude near-misses. Profiles store a primary genre, secondary genres, subgenre tags, and a "feels like" genre. Blends ("dark fantasy," "cozy mystery") are interpreted as genre + modifiers (tone, setting). Near-misses rank below exact hits unless they match everything else much better, and are labeled ("Sci-fi, reads like fantasy"). Every result shows clickable genre tags.

## Consequences
- Fewer missed good picks; honest labeling keeps trust.
- Daily-pick slots use the primary genre so a crossover appears in one slot only.

## Alternatives Considered
- **Strict genre filter:** rejected by Jennifer — too many cross-genre books would disappear.
