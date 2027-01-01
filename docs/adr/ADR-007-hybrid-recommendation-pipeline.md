# ADR-007: Hybrid Recommendation Pipeline

**Status:** Accepted · **Date:** 2026-12-08, amended 2027-01-01 (what was learned)

## Context
This is a single-user, content-based, query-driven recommender over about 4,000 works, so collaborative filtering doesn't apply. Explanations must be honest. Many books blend genres, so a hard genre filter would hide good picks. Over time, hard negative signals trap a reader in one corner of the library (a filter bubble), and LLMs favor famous books (popularity bias).

## Decision
1. **Hard filters:** an owned copy is present, format (ebook, audiobook or paper), version (such as cleaned copies only), read status, mode (new / continue), "don't recommend," collections or anthologies only when asked, nonfiction only when asked, the audience, and the highest film-style rating. The last two come from the request, else from the preferences. The reader can choose the mode; otherwise it comes from the request, and if that is silent, both new and started series are shown. Format and version must hold for the same copy: a cleaned ebook beside an ordinary audiobook isn't a cleaned audiobook. When a rating limit applies, a book whose profile is unsure is left out, because its rating is a guess.
2. **Score** the whole catalog: **query match + personal fit**. In v1, personal fit comes from the config preferences, matched on this PC to the words that the profiles use; later, from a taste model built on the EventLog. To continue a series, one that was read lately gets a little more, half as much for each year since. A book on the reader's TBR list gets up to half a main wish more: the first one all of it, the last one half of that, and always in proportion to how much of the request it fits. So the list decides between books that fit about equally well, never lifts one that doesn't fit, and never passes a filter. The boost is `TBR` in `ranking.py`. **Genre is a soft boost**: near-misses rank lower and are labeled ("sci-fi, reads like fantasy"). Standing tastes together never count for more than one main wish, and are ignored where the request speaks about the same thing. Content the reader asks to avoid moves a book down further than missing a main wish does.
3. **LLM rerank** of the best 30, optional and **off by default** (`rerank` in `[llm]`). In the first trial it graded slightly lower than scoring alone (1.30 against 1.37, five requests) and added 2 to 3 seconds, so it stays a switch to try until graded golden queries show that it helps. The search works fully without it, also when the AI can't be reached. It is sent the request and facts about the candidate books, never likes, turn-offs, loved books or history. It only gives an order, which is saved with the search.
4. **Post-processing:** series entry point or next unread (ADR-004), one card per Work, simple variety (one per series, one or two per author). A series that wasn't started is left out if its first book isn't owned or its places are unknown. A started series goes on with the next owned book, and the pick says so if a book in between isn't in the library. "Life is too short" counts for that one book only: the next one in its series is suggested, even if the series was never begun, and such a series still counts as new. The ranked order never changes: a book is passed over, and the next best takes its place.

**Daily picks** on Home are chosen without a request, scoring or AI: one book for each kind in `daily_picks` (settings), at random from what the standing filters and the series order allow, by main genre only. A pick comes from the TBR list one time in three if a listed book fits the kind. No book comes back before every other one had its turn. The picks are read back from the EventLog, so they stay the same all day.

The "why this" line is built from the actual scoring signals. The query parser's output is checked against an allowlist: the lists that the profiles use. It is sent the request only, never the standing tastes, and a request seen before isn't asked again. What the reader doesn't want wins over what they want. Target: under 5 seconds.

**Feedback is soft:** each signal has a defined strength, and penalties fade over time. Later, a labeled wildcard and a hidden-gem boost counter the bubble and popularity bias.

**"Doesn't fit" reasons** are the main feedback signal. The reader clicks a pick and says why, by tapping reasons drawn from that book's profile (e.g., "too violent", "not funny enough"), typing their own words, or both.
- **This search:** the current picks re-rank right away. That book goes, and books that share the trait move down but are never banned. Each reason counts as much as a main wish, and "too little" of something lowers the books that have no more of it. The same reason about two books counts once, at the widest level. Each answer can be undone, which restores the picks as they were.
- **Later searches:** reasons carry forward by default, with a box to untick when it's only today's mood. A stated reason counts gently from the first time and grows as more books agree, up to a cap. Signals the app infers for itself still need more than one data point.
- **Outside a search:** after “Life is too short” on any other page, the reader can say why in the same way, if they like. That answer belongs to no search, so it counts for later searches only. Giving up on a book without a reason teaches nothing. A reason for giving up counts only as long as that is in the book’s history: after “Not read” or “Add to TBR” it stops counting, and Undo brings it back.
- **Ratings:** 4 stars or more count toward the traits of a book, 2 or less against them, once two books agree. Traits that more than half of the books have teach nothing, and a liked book never teaches to want its content warnings.
- **Worked out for every search, never stored:** so an undone answer, a changed rating or a corrected score is right by itself. Books for and against the same trait are set off against each other, and everything counts half after every 180 days. Everything from ratings together counts at most half of the limit for standing tastes, so guesses never drown out what the reader said. Learned values share that limit with the tastes. The numbers are beside the others in `ranking.py`.
- **The request wins:** a carried-forward reason is ignored when the reader asks for that very thing.
- **Reasons balance the LLM rerank:** when the rerank is on, a book that has something the reader would rather not have never moves up from its scored place.
- **Visible and correctable:** the reader can see what was learned, from which books, and remove any of it. Forgetting a reason counts for later searches only, and takes older answers with the same reason about the same book with it.

Each reason is stored with its book and the request it was given for, if there was one, because reasons that aren't saved can't be recovered later.

Typed words go to the LLM with the book's title and profile scores, only to be matched to the same fixed list of reasons (schema-validated, untrusted). The author's name isn't sent. The panel says so. If the LLM can't be reached, the words are still saved and tapped reasons still work.

## Consequences
- A deterministic, testable core, with the LLM adding judgment at the edge.
- Quality is measured with graded **golden queries** and EventLog metrics (pick rate, finish rate, coverage), compared across scoring versions in place of A/B tests.
- Scoring takes adjustments as an input from the start (Sprint 08), so feedback doesn't mean reopening it.
- Weights need tuning; the scoring version is logged with every impression.

## Alternatives considered
- **Pure LLM over the whole catalog:** cost, latency, inconsistency.
- **Always rerank:** might help with nuanced requests, but the first trial didn't show it. Kept as a switch.
- **Strict genre filter / hard turn-off filters:** hides cross-genre books; causes the filter bubble.
