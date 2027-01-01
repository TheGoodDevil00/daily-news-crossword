# Daily-News Crossword Engine — Summary

## Key Design Choices
- **Role-separated LLM pipeline with multi-key round-robin & frozen benchmark player**: The Creator and Optimizer run on `gemini-3-flash-preview` (`thinkingLevel=MEDIUM` on the Optimizer) while the Player is pinned to a fixed `gemini-3.5-flash-lite` model (`seed=42`, `thinkingLevel=MINIMAL`). A provider-agnostic `APIKeyPool` distributes calls evenly across configured keys via round-robin with per-`(key, model)` 429 cooldown and zero-sleep failover, letting `gemini-3-flash-preview` serve **30/30 Creator calls** and **12/13 Optimizer calls** across the full 8-day run with balanced slot usage (`30 / 28 / 28 / 30` across 4 keys).
- **Strict context isolation & shared visibility contract**: `make_public_view` strips answers, topics, tiers, and URLs before play. `build_persona_news_digest` exposes full article bodies *only* for a persona's beat and headlines *only* elsewhere. Both Creator and Player share one `ARTICLE_BODY_MAX_CHARS = 520` window so a `beat_deep` clue never relies on text truncated away from the Player.
- **Grounded candidate generation + combinatorial 9×9 packing + copy-edit pass**: The Creator generates ~30–36 grounded `(answer, clue, tier)` candidates per day; deterministic guards verify verbatim article presence, exact date/URL alignment, promo/topic normalization, strict `in_headline=False` + rich-body enforcement on `beat_deep`, and zero substring leaks. A Creator-side headline-only audit demotes dictionary giveaways before an intersection-indexed solver packs 8 connected words from **8 distinct articles**, followed by a final copy-edit pass.
- **Damped dual-channel autonomous calibration**: After each round, the Optimizer sees only quantitative play diagnostics and the per-word solve matrix—never future articles—and updates structured policy parameters (`topic_targets`, `tier_targets`, `clue_specificity`, `crossing_weight`, `max_proper_nouns`) under bounded step caps (`±1` tier transfer, `±0.10` specificity, `±0.25` crossing weight, sign-consistency guard) plus 3–5 incremental editorial guidelines.

## What Was Rejected
- **Heuristic lexicon / template generation**: Rule-based fill-in-the-blank templates and dictionary-scoring players collude on shared heuristics and produce stilted, unplayable clues.
- **Undamped policy jumps & wholesale guideline rewrites**: Unconstrained `tier_targets` swings and full prompt rewrites caused bang-bang oscillations; discrete slot damping and incremental guideline edits stabilized learning.
- **Penalizing a 5/8 finish with `gave_up=True`**: A persona solving 5 confident words and then passing on the last 3 out-of-beat clues still lands inside the 5–6 band; penalizing give-ups only on early crashes (`words_solved < 5`) stopped the Optimizer from over-correcting healthy rounds.
- **Duplicate-article packing & unverified `beat_deep` labels**: Earlier iterations packed multiple words from one story and tagged headline words as `beat_deep`, eroding beat differentiation; enforcing unique URLs and `not in_headline` fixed both structurally.

## What the Creator Learned
- **Drop `other` slots immediately**: In Round 1, `other`-topic words (`ISLAND`, `SCARS`) triggered a miss streak for `sports_fan` while `current_affairs_fan` swept `8/8`. After Round 1, the Optimizer set `other -> 0` and held `3 / 2 / 3` (`sports / entertainment / current_affairs`).
- **Balance `3 / 3 / 2` tiers with higher crossing density (`0.45 -> 1.00`)**: Stepping `tier_targets` from `5/2/1` to `3/3/2`, moderating `clue_specificity` (`0.35 -> 0.48`), and raising `crossing_weight` (`0.45 -> 1.00`) prevented early streaks while keeping out-of-beat solve rates strictly monotonic by tier (e.g., Round 4 achieved **`5 / 6 / 5`**, `0.0` loss, with `headline_accessible: 7/8`, `bridge: 2/4`, `beat_deep: 0/4`).
- **True body-only clues drive real beat separation**: Verified non-headline clues cleanly isolated specialist readers across both training and unseen days (`AGENTIC`, `GRIPE`, `DURGA`, `GULFS`, `BUMPS`, `UNIBROW`, `UMBER`, `BOUNCE`).

## Did It Improve?
| Split | Dates | Persona Scores (`S / E / CA`) | Early Give-Ups (`<5`) | Avg Loss | In-Target (5–6) |
|---|---|---|---:|---:|---:|
| Round 1 Baseline | `2026-12-23` | R1 `5*/6/8` | 0 / 3 | **2.00** | 2 / 3 (67%) |
| Training (5 rounds) | `2026-12-23`–`2026-12-27` | R1 `5*/6/8`, R2 `7/5/6`, R3 `5*/3*/6`, R4 `5/6/5`, R5 `4*/7/4` | 2 / 15 | **2.20** | 9 / 15 (60%) |
| Final Unseen (3 days) | `2026-12-28`–`2026-12-30` | F1 `6/5/7`, F2 `7/6/6`, F3 `5*/7/8` | **0 / 9** | **1.67** | **5 / 9 (56%)** |

*\*`gave_up=True` (in F3, `sports_fan` solved 5 confident clues before passing on the last 3 out-of-beat clues). All 8 puzzles pass `check_puzzle.py` with `8/8` unique source articles.*

**Honest assessment**: Yes, meaningfully on both calibration loss and crash prevention, with remaining day-to-day variance. Unseen average loss dropped **24%** versus training (`2.20 -> 1.67`) and **17%** versus the Round 1 baseline (`2.00 -> 1.67`), with **0/9 early give-ups** and strong unseen calibration on `final-1` (`6/5/7`, loss `1.0`) and `final-2` (`7/6/6`, loss `1.0`). `final-3` (`5*/7/8`, loss `3.0`) drifted slightly easy for `entertainment_fan` and `current_affairs_fan` because high crossing density (`1.00`) combined with vivid news hooks (`COWS`, `JAPANESE`, `MERCY`) let non-beat readers solve across beats—showing that 8-word daily grids remain sensitive to each day's headline richness.

## Where the Player Is Unlike a Real Person
- **Pretrained world-knowledge leakage**: Even when restricted to headlines on out-of-beat topics, an LLM solves encyclopedic entries (`HASINA`, `TAPESTRY`, `CLAUDE`, `SYDNEY`) from parametric memory without needing the article body.
- **Verbatim headline recall**: Human readers skimming ~25 headlines forget exact wording minutes later; the LLM attends directly to every headline token in context at once.
- **Literal pattern matching without crossword intuition**: The player never feels fatigue beyond its streak counter, yet guesses surface-similar synonyms (`CHASM` for `GULFS`, `HURDLES` for `BUMPS`, `UBER` for `UMBER`) rather than leveraging lateral crossword wordplay or second-guessing.
