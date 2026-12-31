# One-Page Summary: Daily-News Crossword

## 1. Key Design Choices
- **Zero-dependency standard-library pipeline + live RSS feeds**: Built purely on Python 3.12's standard library (`urllib`, `xml.etree.ElementTree`, `email.utils`). News is fetched concurrently from BBC, The Guardian, NYT, ESPN, and date-scoped Google News RSS, strictly filtered to exact UTC `published_date == news_date` (also rejecting any URL with a mismatched embedded date).
- **Deterministic backtracking 9×9 grid builder + validate-and-select loop**: Rather than a brittle SAT/ILP solver, `grid_builder.py` packs 8 intersecting words onto a 9×9 grid with orthogonal neighbor checks (preventing stray 2+ letter runs), verifies standard numbering via `check_puzzle.py`'s exact rules, generates up to 16 valid layouts per day, and scores them against `CreatorPolicy`.
- **Three-tier news clues + leak-proof sanitization**: `clue_generator.py` builds `easy` (static gloss + article context), `medium` (contextual news quote), and `hard` (body-only detail hidden from headline skimmers) clues. A guard identical to `check_puzzle.py` strips substrings and breaks cross-word boundary concatenations (`"fine tuning"` for `NET`).
- **Strict Creator/Player separation**: `make_public_view()` strips answers, topics, and sources before passing clues and a `#`/`_`-only board to `player.py`. Personas are stateless, unchanging, and receive only articles within their reading scope (`sports_fan` gets full sports text + non-sports headlines only; `entertainment_fan` gets films/music/celebrity only; `current_affairs_fan` gets politics/business/tech only) plus a static general crossword lexicon (`GENERAL_LEXICON`).
- **Code-driven policy self-update**: Between rounds, `improver.py` inspects only `words_solved`, `gave_up`, miss streaks, and in-scope vs. out-of-scope misses to update `creator_state.json` (`topic_targets`, `easy_bridge_target`, `non_sports_headline_target`, `min_in_scope_overlap`, `streak_guard_enabled`, `prefer_crossings`).

## 2. What Was Rejected
- **LLM API / external NLP dependencies**: Rejected to keep a clean checkout runnable with zero API keys or `pip install` steps, and to keep persona behavior deterministic and auditable.
- **Google News RSS alone**: Google News RSS returns mostly bare headlines without descriptions, making it impossible to distinguish headline-only reading (`sports_fan` on non-sports) from full-article reading. Combining BBC/Guardian/NYT RSS (rich descriptions) with Google News RSS fallback solved this.
- **Greedy confidence-sorted attempt order for personas**: Letting personas sort all solvable clues ahead of all misses would trivialize `sports_fan`'s 3-miss streak limit. Using standard crossword grid order (`1A, 1D, ...`) makes clue placement and streak avoidance genuinely matter.
- **Unconstrained `easy_bridge_target` / asymmetric `4/2` topic skew**: Early trials showed that pushing `easy_bridge_target` to 4 without trimming `non_sports_headline_target` pushed `sports_fan` to `7/8`, while an asymmetric `{sports: 2, entertainment: 2, current_affairs: 4}` shift caused `current_affairs_fan` to overshoot (`7/8`) and starved `entertainment_fan` (`4/8`). Coupling easy-bridge additions with headline-visibility trimming and symmetric topic rebalancing fixed both.

## 3. What the Creator Learned
1. **Drop `other` slots**: On Round 1 (`2026-12-23`), `{sports: 2, entertainment: 2, current_affairs: 2, other: 2}` left `entertainment_fan` and `current_affairs_fan` with too few in-scope footholds (`0/8`, `2/8`). Eliminating `other` in favor of `{sports: 2, entertainment: 3, current_affairs: 3}` gave every persona 2–3 native articles.
2. **Grid-order streak guarding matters**: Enabling `streak_guard_enabled=True` after Round 1 prevented 3 consecutive hard/body-only clues from clustering early in grid order before `sports_fan` could land 5 solves.
3. **Cross-topic general-knowledge bridges + crossings**: Raising `easy_bridge_target` (`0 -> 4`) and `prefer_crossings` (`0.0 -> 0.9`) while capping `non_sports_headline_target` at `3` enabled out-of-scope personas to bridge 2–3 words outside their reading beat without letting `sports_fan` sweep the grid.

## 4. Did It Actually Improve?
**Yes — measurably and consistently.**
- **Training progression (`2026-12-23` to `2026-12-27`)**:
  - Round 1: `sports=1/8 (gave_up=True)`, `ent=0/8 (gave_up=True)`, `ca=2/8`
  - Round 2: `sports=6/8`, `ent=4/8`, `ca=5/8`
  - Round 3: `sports=5/8`, `ent=4/8`, `ca=3/8`
  - Round 4: `sports=5/8`, `ent=6/8`, `ca=5/8`
  - Round 5: `sports=5/8`, `ent=6/8`, `ca=6/8`
- **Final unseen run (`2026-12-28`, `2026-12-29`, `2026-12-30`)**:
  - `final-1` (`2026-12-28`): `sports=5/8`, `ent=6/8`, `ca=6/8` (`gave_up=False`)
  - `final-2` (`2026-12-29`): `sports=5/8`, `ent=6/8`, `ca=6/8` (`gave_up=False`)
  - `final-3` (`2026-12-30`): `sports=5/8`, `ent=6/8`, `ca=6/8` (`gave_up=False`)
  All 8 puzzles (5 training + 3 unseen final) pass `check_puzzle.py`, and all 9 persona plays on the 3 unseen days hit the exact 5–6 target with zero give-ups.

## 5. Where the Personas Are Unlike Real People
- **Strict sequential grid traversal without skipping or revisiting**: Humans scan the whole puzzle, jump between easy Across/Down clues, and revisit missed clues once crossing letters appear; our personas march strictly in `1A, 1D, ...` order in a single pass.
- **Bag-of-tokens + static lexicon matching vs. world reasoning**: Real solvers combine grammar, trivia, wordplay, and loose news recall from prior weeks. Our personas rely on lexical overlap with exact same-day RSS text and a fixed ~200-word dictionary, so they rarely make creative leaps or morphological guesses unless crossing letters match.
- **Uniform headline recall vs. selective human memory**: `sports_fan` checks every non-sports RSS headline deterministically, whereas a real reader skims only salient front-page stories and forgets minor ones.
- **Binary pass vs. partial letter penciling**: Real players pencil tentative letters to help crossings before confirming a full word; our simulator only fills grid letters after an exact full-word match.
