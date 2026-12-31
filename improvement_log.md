# Daily-News Crossword — Creator Improvement Log

Target difficulty: each persona solves **5 or 6 of 8** words (`sports_fan` limit 3, `entertainment_fan` limit 4, `current_affairs_fan` limit 6).

## Round 1 — 2026-12-23 (`round-1`)

- **Topic mix placed**: {'sports': 2, 'entertainment': 2, 'current_affairs': 2, 'other': 2}
- **Play results**:
  - `sports_fan`: **1/8** solved, `gave_up=True`, max miss streak=3
  - `entertainment_fan`: **0/8** solved, `gave_up=True`, max miss streak=4
  - `current_affairs_fan`: **2/8** solved, `gave_up=False`, max miss streak=5
- **Creator changes & rationale**:
  - Dropped `other` topic slots (2 -> 0) and shifted topic mix to `{sports: 2, entertainment: 3, current_affairs: 3}` because `other` words are out-of-scope for both entertainment and current affairs fans.
  - Enabled `streak_guard_enabled=True` because `sports_fan` gave up early after 1 solves (3 consecutive misses).
  - Raised `non_sports_headline_target` (2 -> 4) so `sports_fan` finds more non-sports footholds from headlines before hitting 3 misses.
  - Increased `easy_bridge_target` (0 -> 2) to add general-lexicon cross-topic clues (ef=0, cf=2, target 5-6).
  - Increased `prefer_crossings` (0.0 -> 0.3) to give out-of-scope solvers more intersecting letter hints.
  - Raised `min_in_scope_overlap` (2 -> 3) after 1 in-scope miss(es) to ensure clues anchor clearly to source text.

## Round 2 — 2026-12-24 (`round-2`)

- **Topic mix placed**: {'sports': 2, 'entertainment': 3, 'current_affairs': 3}
- **Play results**:
  - `sports_fan`: **6/8** solved, `gave_up=False`, max miss streak=1
  - `entertainment_fan`: **4/8** solved, `gave_up=False`, max miss streak=3
  - `current_affairs_fan`: **5/8** solved, `gave_up=False`, max miss streak=2
- **Creator changes & rationale**:
  - Increased `easy_bridge_target` (2 -> 3) to add general-lexicon cross-topic clues (ef=4, cf=5, target 5-6).
  - Trimmed `non_sports_headline_target` (4 -> 3) while adding easy bridges so `sports_fan` (already at 6/8) stays within 5-6.
  - Increased `prefer_crossings` (0.3 -> 0.6) to give out-of-scope solvers more intersecting letter hints.

## Round 3 — 2026-12-25 (`round-3`)

- **Topic mix placed**: {'sports': 2, 'entertainment': 3, 'current_affairs': 3}
- **Play results**:
  - `sports_fan`: **5/8** solved, `gave_up=False`, max miss streak=1
  - `entertainment_fan`: **4/8** solved, `gave_up=False`, max miss streak=3
  - `current_affairs_fan`: **3/8** solved, `gave_up=False`, max miss streak=2
- **Creator changes & rationale**:
  - Increased `easy_bridge_target` (3 -> 4) to add general-lexicon cross-topic clues (ef=4, cf=3, target 5-6).
  - Increased `prefer_crossings` (0.6 -> 0.9) to give out-of-scope solvers more intersecting letter hints.

## Round 4 — 2026-12-26 (`round-4`)

- **Topic mix placed**: {'sports': 2, 'entertainment': 3, 'current_affairs': 3}
- **Play results**:
  - `sports_fan`: **5/8** solved, `gave_up=False`, max miss streak=2
  - `entertainment_fan`: **6/8** solved, `gave_up=False`, max miss streak=1
  - `current_affairs_fan`: **5/8** solved, `gave_up=False`, max miss streak=1
- **Creator changes & rationale**:
  - No parameter change needed: all personas hit the 5-6 target (sports_fan=5, entertainment_fan=6, current_affairs_fan=5).

## Round 5 — 2026-12-27 (`round-5`)

- **Topic mix placed**: {'sports': 2, 'entertainment': 3, 'current_affairs': 3}
- **Play results**:
  - `sports_fan`: **5/8** solved, `gave_up=False`, max miss streak=2
  - `entertainment_fan`: **6/8** solved, `gave_up=False`, max miss streak=2
  - `current_affairs_fan`: **6/8** solved, `gave_up=False`, max miss streak=1
- **Creator changes & rationale**:
  - No parameter change needed: all personas hit the 5-6 target (sports_fan=5, entertainment_fan=6, current_affairs_fan=6).
