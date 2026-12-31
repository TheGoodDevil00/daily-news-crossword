# Daily-News Crossword Engine — Summary

## Key Design Choices
- **Role-separated LLM pipeline with a frozen benchmark player**: The Creator and Optimizer are configured for `gemini-3-flash-preview` (`thinkingLevel=MEDIUM` on the Optimizer) while the Player is pinned to a fixed `gemini-3.5-flash-lite` model (`seed=42`, `thinkingLevel=MINIMAL`), with automatic retry/failover audited per call in `improvement_log.md`. During this autonomous run, `gemini-3-flash-preview` hit its daily free-tier cap, so the runner transparently failed over to `gemini-3.5-flash-lite` across roles (logged verbatim in `improvement_log.md`).
- **Strict context isolation & shared visibility contract**: `make_public_view` strips answers, topics, tiers, and URLs before play. `build_persona_news_digest` exposes full article bodies *only* for a persona's beat and headlines *only* elsewhere. Both Creator and Player share one `ARTICLE_BODY_MAX_CHARS = 520` constant so a `beat_deep` clue can never rely on text truncated away from the Player.
- **Grounded candidate generation + combinatorial 9×9 packing + copy-edit pass**: The Creator generates ~30–36 grounded `(answer, clue, tier)` candidates per day; deterministic guards verify verbatim article presence, exact date/URL alignment, promo/topic normalization, strict `in_headline=False` + rich-body enforcement on `beat_deep`, and zero substring leaks. A backtracking solver packs 8 connected words from **8 distinct articles** (enforcing unique URLs whenever available) while spreading `beat_deep` and `headline_accessible` across beats. A final copy-edit pass polishes the 8 placed clues for NYT-Mini grammar, PG tone, and ambiguity before play.
- **Damped dual-channel autonomous calibration**: After each round, the Optimizer sees only quantitative play diagnostics and the per-word solve matrix—never future articles—and updates structured policy parameters (`topic_targets`, `tier_targets`, `clue_specificity`, `crossing_weight`, `max_proper_nouns`) under bounded discrete/continuous step caps (`±1` tier transfer normally, `±0.10` specificity, `±0.25` crossing weight, sign-consistency guard) plus 3–5 incremental editorial guidelines.

## What Was Rejected
- **Heuristic lexicon / template generation**: Rule-based fill-in-the-blank templates and dictionary-scoring players collude on shared heuristics and produce stilted, unplayable clues.
- **Undamped policy jumps & wholesale guideline rewrites**: Unconstrained `tier_targets` swings (`1/2/5 <-> 4/3/1`) and full prompt rewrites caused bang-bang oscillations and `sports_fan` give-up crashes; discrete slot damping and incremental guideline edits eliminated runaway swings.
- **Penalizing a 5/8 finish with `gave_up=True`**: The spec sample (`sports_fan`: `5/8`, `gave_up=True`) sits inside the 5–6 target band; penalizing give-ups only on early crashes (`words_solved < 5`) stopped the Optimizer from over-correcting healthy rounds.
- **Duplicate-article packing & unverified `beat_deep` labels**: Earlier runs packed multiple words from the same story and tagged headline words as `beat_deep`, breaking beat differentiation; enforcing unique URLs and `not in_headline` fixed both structurally.

## What the Creator Learned
- **Drop `other` slots immediately**: In Round 1, `other`-topic words (`BLUES`, `DEBUT`) solved 3/3 and 2/3, wasting calibration budget because no persona owns `other`. The Optimizer set `other -> 0` after Round 1 and held `3 / 2 / 3` (`sports / entertainment / current_affairs`) thereafter.
- **Balance `3 / 3 / 2` tiers at moderate specificity (`0.45`)**: Too many `headline_accessible` slots caused sweeps (`6/8/7` in R1, `7/6/8` in R3), while overly opaque `beat_deep` / `bridge` clues created `0/3` dead ends (`INDEX`, `DRAMA` in R2) and pushed `current_affairs_fan` to `4/8` (R2, R4). Stepping smoothly to `tiers={3, 3, 2}`, `clue_specificity=0.45`, `crossing_weight=0.55`, and `max_proper_nouns=2` converged on a clean **`6 / 6 / 6`** (`0.0` loss) in Round 5, where the Optimizer held the policy steady.
- **True body-only clues drive real beat separation**: Across training and finals, verified non-headline clues cleanly isolated specialist readers (`SATIRICAL`, `CYCLING`, `EGGS`, `CHOONG`, `BURNHAM`, `DURGA`, `BIRDS`, `EFIRA`).

## Did It Improve?
| Split | Dates | Persona Scores (`S / E / CA`) | Give-Ups | Avg Loss | In-Target (5–6) |
|---|---|---|---:|---:|---:|
| Round 1 Baseline | `2026-12-23` | R1 `6/8/7` | 0 / 3 | **3.00** | 1 / 3 (33%) |
| Training (5 rounds) | `2026-12-23`–`2026-12-27` | R1 `6/8/7`, R2 `5/5/4`, R3 `7/6/8`, R4 `6/6/4`, R5 `6/6/6` | **0 / 15** | **1.60** | **9 / 15 (60%)** |
| Final Unseen (3 days) | `2026-12-28`–`2026-12-30` | F1 `7/8/7`, F2 `6/8/7`, F3 `6/6/5` | **0 / 9** | **2.33** | **4 / 9 (44%)** |

*All 8 puzzles pass `check_puzzle.py` with zero errors, `8/8` unique source articles per puzzle, and `0/24` give-ups overall.*

**Honest assessment**: Yes, meaningfully on stability and calibration, though unseen generalization still has headroom. Compared to the untrained Round 1 baseline (`3.00` loss), training converged cleanly to `0.00` loss (`6/6/6` in R5, `1.60` training mean, `0/15` give-ups), and unseen average loss improved **22%** (`3.00 -> 2.33`, `0/9` give-ups, with `final-3` hitting **`6/6/5`** / `0.00` loss). However, `final-1` (`7/8/7`) and `final-2` (`6/8/7`) still ran ~1 word too easy: on rich-body unseen days, holding `3/3/2` with `gemini-3.5-flash-lite` as Creator allowed encyclopedic clues (`TYRES`, `HAMLET`) to be solved out-of-beat from pretrained world knowledge, while `final-3` had one `0/3` clue (`POLLSTERS`). Running Creator/Optimizer on a stronger primary model (once daily quota resets) and enforcing a stricter non-dictionary test on `beat_deep` clues would tighten the upper tail.

## Where the Player Is Unlike a Real Person
- **Pretrained world-knowledge leakage**: Even when restricted to headlines on out-of-beat topics, an LLM solves encyclopedic definitions (`TYRES`, `HAMLET`, `CHIPS`, `INDIA`, `COWBOYS`) from parametric memory without needing the article body—turning intended `beat_deep` clues into universal `3/3` solves.
- **Verbatim headline recall**: Human readers skimming ~25 headlines forget exact phrasing minutes later; the LLM attends directly to every headline token in context at once.
- **Literal pattern matching without crossword intuition**: The player never feels fatigue or frustration beyond its streak counter, yet misses subtle editorial angles (e.g., `0/3` on `POLLSTERS` in `final-3`) that a human solver with crossings would infer via lateral wordplay.
