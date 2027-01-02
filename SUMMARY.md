# Daily-News Crossword Engine — One-Page ADR & Summary

## Key Choices (Tools, Models, Algorithms & Rate-Limit Engineering)
- **Zero-dependency Python stdlib + combinatorial 9×9 solver**: Rather than letting an LLM hallucinate 9×9 grid geometry, `news_crossword/grid_builder.py` runs an intersection-indexed, multi-start MRV backtracking solver that guarantees `check_puzzle.py` validity, **8/8 distinct source articles**, and **per-beat tier symmetry** (scoring + monopoly penalties so one beat cannot hoard all `headline_accessible` or `beat_deep` slots).
- **Role-separated lightweight models under strict rate limits**: Creator and Optimizer use `gemini-3-flash-preview` (`thinkingLevel=MEDIUM` on Optimizer), while the Player is pinned to a frozen `gemini-3.5-flash-lite` (`seed=42`, `thinkingLevel=MINIMAL`) so evaluation never drifts. A thread-safe, provider-agnostic `APIKeyPool` distributes requests evenly via 4-key round-robin with per-`(key, model)` 429 cooldown and zero-sleep failover.
- **Deliberate sequential execution over stateless concurrency hooks**: Although personas (`simulate_all_personas(..., parallel=True)`) and frozen final days are stateless and trivially parallelizable, we intentionally ran LLM calls **sequentially** across the 4-key pool to avoid burst-RPM `429` throttling and silent model degradation on constrained free-tier/lightweight models. Result across the entire 8-day `run-all` (`5m 32s`): **111/111 calls served on primary target models with 0 fallbacks** (`34/34` Creator, `5/5` Optimizer, `72/72` Player; balanced key slots `29 / 28 / 26 / 28`).
- **Strict isolation & NYT-Mini clue craft**: `make_public_view` strips answers, topics, tiers, and URLs before play; `build_persona_news_digest` exposes full bodies *only* on-beat and headlines *only* off-beat, sharing one `ARTICLE_BODY_MAX_CHARS = 520` window with the Creator. Deterministic guards verify verbatim grounding, exact UTC/URL date alignment, `not in_headline` on `beat_deep`, and zero substring leaks; a Creator-side headline-only audit demotes dictionary giveaways before grid packing, followed by a copy-edit pass that enforces part-of-speech alignment and multi-word/same-length disambiguation.
- **Damped autonomous Optimizer loop**: After each round, the Optimizer sees only quantitative play diagnostics, realized-vs-target composition mismatches, and the per-word solve matrix (never future days), updating structured levers (`topic_targets`, `tier_targets`, `clue_specificity`, `crossing_weight`, `max_proper_nouns`) under bounded step caps plus 3–5 incremental editorial guidelines.

## What Was Rejected
- **Heuristic templates / dictionary players**: Rule-based fill-in-the-blank clues and heuristic scorers collude on shared rules and produce flat, unplayable puzzles.
- **Parallelizing all 3 personas × 3 final days on free-tier keys**: Burst concurrency risks hitting per-key RPM caps and triggering weaker fallback models, confounding calibration signal; keeping sequential execution over round-robin keys preserved 100% primary-model fidelity.
- **Undamped policy jumps & wholesale prompt rewrites**: Unconstrained tier swings caused bang-bang oscillations; discrete slot damping (`±1` transfer) and incremental guideline edits stabilized learning.
- **Weak per-beat tier-spread weights & duplicate-article packing**: Early runs let one beat absorb all `headline_accessible` words (skewing persona scores by 4+ words) or pack multiple clues from one story; enforcing unique URLs and beat-monopoly penalties fixed both structurally.

## What the Creator Learned
- **Eliminate `other` slots & stabilize at `3 / 2 / 3` beats**: In Rounds 1–2, `other`-topic words (`SCROOGE` 0/3, `STORMS` 3/3) added noise without beat separation; by Round 2 the Optimizer drove `other -> 0` and held `{'sports': 3, 'entertainment': 2, 'current_affairs': 3}` through Round 5.
- **Move from `5/2/1` to `3/3/2` tiers with `crossing_weight = 1.00`**: Lowering `headline_accessible` (`5 -> 3`) and adding a second `beat_deep` slot curbed universal sweeps (Round 4 `7/7/7`), while raising `crossing_weight` (`0.45 -> 1.00`), easing `clue_specificity` (`0.52 -> 0.48`), and adding categorical/synonym bridge hints after Round 5's `4*/4*/5` crash completely eliminated give-ups on unseen news.
- **Genuine body-only beat separation**: Verified `beat_deep` entries cleanly isolated specialist readers (`STAKE`, `AGENTIC`, `MILITARY`, `SHAW`, `CADRE`, `YORKER`, `HEDONIST`, `GRIST`, `VALOREM`).

## Did It Improve?
| Split | Dates | Persona Scores (`S / E / CA`) | Early Give-Ups (`<5`) | Avg Loss | In-Target (5–6) |
|---|---|---|---:|---:|---:|
| Training (5 rounds) | `2026-12-25`–`2026-12-29` | R1 `6/5/5`, R2 `6/6/7`, R3 `6/4*/3`, R4 `7/7/7`, R5 `4*/4*/5` | 3 / 15 | **2.70** | 7 / 15 (47%) |
| Final Unseen (3 days) | `2026-12-30`–`2027-01-01` | F1 `7/6/8`, F2 `6/4/7`, F3 `7/6/5` | **0 / 9** | **2.00** | 4 / 9 (44%) |

*\*`gave_up=True`. All 8 puzzles pass `check_puzzle.py` with `8/8` unique verified articles and crisp NYT-Mini clues (`TRAITORS`, `OVEN`, `BARBS`, `BURGER`, `SOUL`, `REFEREE`, `PUZZLE`, `GLASS`, `VALOREM`).*

**Honest assessment**: Yes, on both calibration loss and crash prevention, with honest day-to-day variance remaining. Unseen average loss dropped **26%** versus training (`2.70 -> 2.00`), and **every single give-up vanished** (`3/15` training crashes → **`0/9` give-ups of any kind** on unseen days), culminating in `final-3` (`2027-01-01`, the day before submission) scoring **`7/6/5` (loss `1.0`)**. Remaining variance is visible in `final-1` (`7/6/8`), where high crossing density (`1.00`) plus recognizable world-knowledge hooks (`CLAUDE`, `SOUL`, `REFEREE`) lifted non-beat readers above 6, and `final-2` (`6/4/7`), where `entertainment_fan` missed its own beat clue `SINGER` by echoing the artist's name from the clue (`DLEESA`).

## Where the Player Is Unlike a Real Person
- **Pretrained world-knowledge leakage**: Even with headlines only on out-of-beat topics, an LLM solves encyclopedic entries (`CLAUDE`, `GLASS`, `SOUL`) from parametric memory without needing the article body.
- **Verbatim headline recall**: Humans skimming ~25 headlines forget exact wording minutes later; the LLM attends directly to every headline token in context at once.
- **Literal pattern slips without crossword intuition**: The player feels no fatigue outside its streak counter, yet makes un-human surface errors—copying a proper name from the clue (`DLEESA` for `SINGER`), truncating Latin phrases (`ADVALOR` for `VALOREM`), or latching onto the wrong noun in an idiom (`MILLS` instead of `GRIST` for *"Material for the mill"*).
