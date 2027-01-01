# ADR-006: LLM Book Profiles with Controlled Vocabularies

**Status:** Accepted · **Date:** 2026-12-11

## Context
Mood requests ("dry humor, not political") can't be answered from blurbs. An LLM can describe most books from title and author, but fine-grained 1–10 scores are inconsistent, free-form genre tags sprawl, and obscure titles get weaker answers. Readers' advisory — the library practice of recommending by feel — uses established **appeal factors** (Saricks): pacing, characterization, story line, tone, and style. Existing LLM client code lives in a sister tool.

## Decision
- **One profile per Work**, generated once and cached, as **structured JSON**: the provider's **strict Structured Outputs** mode, then validation against the full schema; retry once on failure. Plain JSON mode drifted off the controlled lists in 95% of spike profiles (ADR-011).
- Fields are organized by **appeal factor**, plus what matters to this reader: humor style, politics, reading weight, profanity, content warnings, setting, length, work type (novel / collection / anthology).
- Scales are **0–3** (none / light / moderate / heavy), with **an example book at every level**: famous books that the model knows well. They aren't taken from the library, because the prompt is public. The model writes a short justification before each score. End-point-only anchors let scores bunch in the middle.
- **Genre, subgenre, and audience come from a controlled list** (trimmed from Library of Congress genre terms and BISAC). Anything else fails validation.
- A **film-style rating** (G to NC-17) and the romance pairing label are worked out from the profile each time and never stored, so correcting a score corrects them. The rating is the highest one any single trait reaches. Violence makes a book R through its score of 3 only: the warnings "graphic violence" and "gore" alone make it PG-13, because the AI also gives them to milder books. The pairing is information only and never hides a book.
- Small faults in a valid answer, such as a list that is too long, are repaired instead of paying for another try.
- Each profile records **model, prompt version, date, and confidence**.
- **The text of a book is never sent,** only facts about it, such as its title, author, series and description. The books are under copyright, so features that need their text, such as a recap of a series, are left out.
- Cost preview, monthly budget cap, resumable runs. The most a question could cost, retries included, must fit in what is left of the cap before it is asked. A call with an unknown cost counts as that most. A model without a known price is refused.
- The model is **gpt-6-luna**. The spike's gpt-4o-mini is retired on 2027-01-14.
- The **LLM client is ported from epub-automation** (provider registry; OpenAI, Gemini, and a null provider), with schema validation, retry, and token usage added. Provider and model are config settings; the key lives in Windows Credential Manager. Prompts belong to the app, not the client. The LLM gets no tools, and its output is untrusted.

## Consequences
- One-time cost, then cheap searches; consistent, explainable scores.
- The schema has a recognized basis, and the vocabulary needs light, deliberate maintenance.
- With Gemini's free tier, Google can see the metadata sent; billing must never be enabled on that project.

## Alternatives considered
- **Embeddings only:** poor at negatives ("not political").
- **Whole catalog in every prompt:** costly, slow, and inconsistent between queries.
- **Free-form tags / full LCSH:** sprawl, or far too large for one library.
