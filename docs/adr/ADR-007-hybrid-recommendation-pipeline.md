# ADR-007: Hybrid Recommendation Pipeline

**Status:** Accepted · **Date:** 2026-12-08, amended 2026-12-29 (feedback)

## Context
This is a single-user, content-based, query-driven recommender over about 4,000 works, so collaborative filtering doesn't apply. Explanations must be honest. Many books blend genres, so a hard genre filter would hide good picks. Over time, hard negative signals trap a reader in one corner of the library (a filter bubble), and LLMs favor famous books (popularity bias).

## Decision
1. **Hard filters:** an owned copy is present, format, read status, mode (new / continue), "don't recommend," collections or anthologies only when asked, nonfiction only when asked, the audience, and the highest film-style rating. The last two come from the request, else from the preferences. When a rating limit applies, a book whose profile is unsure is left out, because its rating is a guess.
2. **Score** the whole catalog: **query match + personal fit**. In v1, personal fit comes from the config preferences, matched on this PC to the words that the profiles use; later, from a taste model built on the EventLog. **Genre is a soft boost**: near-misses rank lower and are labeled ("sci-fi, reads like fantasy"). Standing tastes together never count for more than one main wish, and are ignored where the request speaks about the same thing. Content the reader asks to avoid moves a book down further than missing a main wish does.
3. **LLM rerank** of the top 20–40.
4. **Post-processing:** series entry point or next unread (ADR-004), one card per Work, simple variety (one per series, one or two per author). A series that wasn't started is left out if its first book isn't owned or its places are unknown. A started series goes on with the next owned book, and the pick says so if a book in between isn't in the library. The ranked order never changes: a book is passed over, and the next best takes its place.

The "why this" line is built from the actual scoring signals. The query parser's output is checked against an allowlist: the lists that the profiles use. It is sent the request only, never the standing tastes, and a request seen before isn't asked again. What the reader doesn't want wins over what they want. Target: under 5 seconds.

**Feedback is soft:** each signal has a defined strength, and penalties fade over time. Later, a labeled wildcard and a hidden-gem boost counter the bubble and popularity bias.

**"Doesn't fit" reasons** are the main feedback signal. The reader clicks a pick and says why, by tapping reasons drawn from that book's profile (e.g., "too violent", "not funny enough"), typing their own words, or both.
- **This search:** the current picks re-rank right away. That book goes, and books that share the trait move down but are never banned. Each answer can be undone.
- **Later searches:** reasons carry forward by default, with a box to untick when it's only today's mood. A stated reason counts gently from the first time and grows as more books agree, up to a cap. Signals the app infers for itself still need more than one data point.
- **The request wins:** a carried-forward reason is ignored when the reader asks for that very thing.
- **Reasons balance the LLM rerank:** they apply to the final order as well as the score, so the rerank can't lift a book back over a reason the reader gave.
- **Visible and correctable:** the reader can see what was learned and remove any of it.

Each reason is stored with its book and the request it was given for, because reasons that aren't saved can't be recovered later.

Typed words go to the LLM with the book's title and profile scores, only to be matched to the same fixed list of reasons (schema-validated, untrusted). The panel says so. If the LLM can't be reached, the words are still saved and tapped reasons still work.

## Consequences
- A deterministic, testable core, with the LLM adding judgment at the edge.
- Quality is measured with graded **golden queries** and EventLog metrics (pick rate, finish rate, coverage), compared across scoring versions in place of A/B tests.
- Scoring takes adjustments as an input from the start (Sprint 08), so feedback doesn't mean reopening it.
- Weights need tuning; the scoring version is logged with every impression.

## Alternatives considered
- **Pure LLM over the whole catalog:** cost, latency, inconsistency.
- **Pure scoring, no rerank:** weaker on nuanced requests; kept as an offline fallback.
- **Strict genre filter / hard turn-off filters:** hides cross-genre books; causes the filter bubble.
