# Daily-News Crossword — Autonomous Improvement Log

Target: every persona solves **5 or 6 of 8** words (`sports_fan` limit 3, `entertainment_fan` limit 4, `current_affairs_fan` limit 6).
Models: provider=`gemini`, creator=`gemini-3-flash-preview`, player=`gemini-3.5-flash-lite`, optimizer=`gemini-3-flash-preview`.

## Round 1 — 2026-12-23 (`round-1`)

- **Composition**: topics `{'sports': 2, 'entertainment': 2, 'current_affairs': 2, 'other': 2}`, tiers `{'headline_accessible': 5, 'bridge': 2, 'beat_deep': 1}`, crossings `8`
- **Play results** (target **5–6/8**, loss `3.0`):
  - `sports_fan`: **6/8** solved, `gave_up=False`, max miss streak=2/3
  - `entertainment_fan`: **8/8** solved, `gave_up=False`, max miss streak=0/4
  - `current_affairs_fan`: **7/8** solved, `gave_up=False`, max miss streak=1/6
- **Diagnostic rates**: in-beat solve rate `100%`, out-of-beat solve by tier `{'headline_accessible': '11/12', 'bridge': '2/4', 'beat_deep': '2/2'}`
- **Per-word solve matrix**:
  - `1A` **SATIRICAL** (entertainment, `bridge`, 1x): **1/3** [entertainment_fan]
  - `2D` **ALTMAN** (entertainment, `headline_accessible`, 2x): **3/3** [sports_fan, entertainment_fan, current_affairs_fan]
  - `3A` **TRUMP** (current_affairs, `headline_accessible`, 2x): **3/3** [sports_fan, entertainment_fan, current_affairs_fan]
  - `4D` **MADISON** (current_affairs, `beat_deep`, 4x): **3/3** [sports_fan, entertainment_fan, current_affairs_fan]
  - `5D` **BLUES** (other, `headline_accessible`, 2x): **3/3** [sports_fan, entertainment_fan, current_affairs_fan]
  - `6A` **DEBUT** (other, `headline_accessible`, 2x): **2/3** [entertainment_fan, current_affairs_fan]
  - `7A` **COSMOS** (sports, `headline_accessible`, 2x): **3/3** [sports_fan, entertainment_fan, current_affairs_fan]
  - `8A` **PENALTY** (sports, `bridge`, 1x): **3/3** [sports_fan, entertainment_fan, current_affairs_fan]
- **Creator diagnosis**: Round 1 was too easy with a mean of 7.0 solved words, as entertainment_fan (8) and current_affairs_fan (7) cleared nearly the entire grid due to excess headline-accessible slots and low clue specificity.
- **Hypothesis**: Reducing headline-accessible slots, eliminating 'other' topics, increasing beat-deep true body clues, and raising clue specificity will rein in universal solves and achieve the 5-6 target range for all personas.
- **Autonomous changes applied**:
  - `topic_targets`: {'sports': 2, 'entertainment': 2, 'current_affairs': 2, 'other': 2} -> {'sports': 3, 'entertainment': 2, 'current_affairs': 3, 'other': 0}
  - `tier_targets`: {'headline_accessible': 5, 'bridge': 2, 'beat_deep': 1} -> {'headline_accessible': 4, 'bridge': 2, 'beat_deep': 2}
  - `clue_specificity`: 0.35 -> 0.45
  - `max_proper_nouns`: 4 -> 3
  - Added guideline: "Focus on recognizable headline stories and familiar everyday vocabulary across topics."
  - Added guideline: "Incorporate specific body-only beat_deep clues for sports and current affairs to increase selectivity."
  - Retired guideline: "Focus on recognizable headline stories and familiar everyday vocabulary across all four topics."

## Round 2 — 2026-12-24 (`round-2`)

- **Composition**: topics `{'sports': 3, 'entertainment': 2, 'current_affairs': 3, 'other': 0}`, tiers `{'headline_accessible': 4, 'bridge': 2, 'beat_deep': 2}`, crossings `8`
- **Play results** (target **5–6/8**, loss `1.0`):
  - `sports_fan`: **5/8** solved, `gave_up=False`, max miss streak=2/3
  - `entertainment_fan`: **5/8** solved, `gave_up=False`, max miss streak=1/4
  - `current_affairs_fan`: **4/8** solved, `gave_up=False`, max miss streak=1/6
- **Diagnostic rates**: in-beat solve rate `75%`, out-of-beat solve by tier `{'headline_accessible': '6/8', 'bridge': '0/4', 'beat_deep': '2/4'}`
- **Per-word solve matrix**:
  - `1A` **INCOME** (current_affairs, `headline_accessible`, 1x): **3/3** [sports_fan, entertainment_fan, current_affairs_fan]
  - `1D` **INDEX** (current_affairs, `beat_deep`, 2x): **0/3** [none]
  - `2D` **CYCLING** (entertainment, `bridge`, 1x): **1/3** [entertainment_fan]
  - `3A` **DIESEL** (current_affairs, `headline_accessible`, 3x): **3/3** [sports_fan, entertainment_fan, current_affairs_fan]
  - `4D` **STADIUM** (sports, `headline_accessible`, 3x): **3/3** [sports_fan, entertainment_fan, current_affairs_fan]
  - `5D` **LEAGUE** (sports, `headline_accessible`, 2x): **1/3** [sports_fan]
  - `6A` **BAVARIA** (sports, `beat_deep`, 3x): **3/3** [sports_fan, entertainment_fan, current_affairs_fan]
  - `7A` **DRAMA** (entertainment, `bridge`, 1x): **0/3** [none]
- **Creator diagnosis**: Current affairs fan dropped to 4 words solved while sports and entertainment hit 5, bringing the mean down to 4.67. Two words (INDEX and DRAMA) were completely unsolvable (0/3) due to overly obscure clue framing rather than proper tier separation.
- **Hypothesis**: Reducing beat_deep to 1 and increasing bridge to 3, lowering max proper nouns to 2, and enhancing clue clarity will eliminate dead-end traps and return all personas to the 5-6 target range.
- **Autonomous changes applied**:
  - `tier_targets`: {'headline_accessible': 4, 'bridge': 2, 'beat_deep': 2} -> {'headline_accessible': 4, 'bridge': 3, 'beat_deep': 1}
  - `clue_specificity`: 0.45 -> 0.40
  - `crossing_weight`: 0.45 -> 0.50
  - `max_proper_nouns`: 3 -> 2
  - Added guideline: "Ensure bridge and beat_deep clues rely on clear logical associations rather than obscure trivia."
  - Retired guideline: "Incorporate specific body-only beat_deep clues for sports and current affairs to increase selectivity."

## Round 3 — 2026-12-25 (`round-3`)

- **Composition**: topics `{'sports': 3, 'entertainment': 2, 'current_affairs': 3, 'other': 0}`, tiers `{'headline_accessible': 4, 'bridge': 3, 'beat_deep': 1}`, crossings `8`
- **Play results** (target **5–6/8**, loss `3.0`):
  - `sports_fan`: **7/8** solved, `gave_up=False`, max miss streak=1/3
  - `entertainment_fan`: **6/8** solved, `gave_up=False`, max miss streak=2/4
  - `current_affairs_fan`: **8/8** solved, `gave_up=False`, max miss streak=0/6
- **Diagnostic rates**: in-beat solve rate `100%`, out-of-beat solve by tier `{'headline_accessible': '8/8', 'bridge': '3/6', 'beat_deep': '2/2'}`
- **Per-word solve matrix**:
  - `1A` **PITCH** (sports, `beat_deep`, 1x): **3/3** [sports_fan, entertainment_fan, current_affairs_fan]
  - `1D` **PHOTOS** (sports, `headline_accessible`, 2x): **3/3** [sports_fan, entertainment_fan, current_affairs_fan]
  - `2D` **GAMING** (entertainment, `headline_accessible`, 3x): **3/3** [sports_fan, entertainment_fan, current_affairs_fan]
  - `3D` **MOVIES** (entertainment, `headline_accessible`, 1x): **3/3** [sports_fan, entertainment_fan, current_affairs_fan]
  - `4A` **PANTO** (sports, `headline_accessible`, 2x): **3/3** [sports_fan, entertainment_fan, current_affairs_fan]
  - `5D` **FRIES** (current_affairs, `bridge`, 2x): **3/3** [sports_fan, entertainment_fan, current_affairs_fan]
  - `6A` **SERBIA** (current_affairs, `bridge`, 3x): **2/3** [sports_fan, current_affairs_fan]
  - `7A` **EGGS** (current_affairs, `bridge`, 2x): **1/3** [current_affairs_fan]
- **Creator diagnosis**: Round 3 proved too easy with a mean score of 7.0, as all personas solved 6 to 8 words due to an excess of universal headline-accessible clues. Only EGGS and SERBIA caused misses, indicating that we need slightly more selective body-only phrasing in deeper tiers.
- **Hypothesis**: Decreasing headline_accessible slots to 3, increasing beat_deep to 2, and raising clue specificity to 0.48 will reduce universal solves and return all personas to the 5-6 target range.
- **Autonomous changes applied**:
  - `tier_targets`: {'headline_accessible': 4, 'bridge': 3, 'beat_deep': 1} -> {'headline_accessible': 3, 'bridge': 3, 'beat_deep': 2}
  - `clue_specificity`: 0.40 -> 0.48
  - Added guideline: "Incorporate specific body-only clues in beat_deep tiers to separate specialist readers from casual solvers."

## Round 4 — 2026-12-26 (`round-4`)

- **Composition**: topics `{'sports': 3, 'entertainment': 2, 'current_affairs': 3, 'other': 0}`, tiers `{'headline_accessible': 5, 'bridge': 2, 'beat_deep': 1}`, crossings `9`
- **Play results** (target **5–6/8**, loss `1.0`):
  - `sports_fan`: **6/8** solved, `gave_up=False`, max miss streak=2/3
  - `entertainment_fan`: **6/8** solved, `gave_up=False`, max miss streak=1/4
  - `current_affairs_fan`: **4/8** solved, `gave_up=False`, max miss streak=4/6
- **Diagnostic rates**: in-beat solve rate `75%`, out-of-beat solve by tier `{'headline_accessible': '8/10', 'bridge': '2/4', 'beat_deep': '0/2'}`
- **Per-word solve matrix**:
  - `1D` **CACHET** (current_affairs, `headline_accessible`, 1x): **3/3** [sports_fan, entertainment_fan, current_affairs_fan]
  - `2D` **CHOONG** (entertainment, `bridge`, 2x): **1/3** [entertainment_fan]
  - `3A` **BURNHAM** (current_affairs, `beat_deep`, 4x): **1/3** [current_affairs_fan]
  - `3D` **BACKLASH** (current_affairs, `headline_accessible`, 2x): **2/3** [sports_fan, entertainment_fan]
  - `4D` **REUNION** (sports, `headline_accessible`, 2x): **2/3** [sports_fan, entertainment_fan]
  - `5D` **MISSIONS** (entertainment, `headline_accessible`, 2x): **1/3** [sports_fan]
  - `6A` **TALKING** (sports, `bridge`, 4x): **3/3** [sports_fan, entertainment_fan, current_affairs_fan]
  - `7A` **PEGS** (sports, `headline_accessible`, 1x): **3/3** [sports_fan, entertainment_fan, current_affairs_fan]
- **Creator diagnosis**: Round 4 achieved a healthy mean of 5.33 with sports and entertainment fans hitting the 6 target, but current_affairs_fan dipped to 4 after missing deep and bridge items like BURNHAM. Clue phrasing for current affairs requires improved accessibility.
- **Hypothesis**: Lowering clue specificity slightly to 0.45 and increasing crossing weight to 0.55 will improve accessibility for the struggling current affairs persona without inflating universal solves.
- **Autonomous changes applied**:
  - `clue_specificity`: 0.48 -> 0.45
  - `crossing_weight`: 0.50 -> 0.55

## Round 5 — 2026-12-27 (`round-5`)

- **Composition**: topics `{'sports': 3, 'entertainment': 2, 'current_affairs': 3, 'other': 0}`, tiers `{'headline_accessible': 3, 'bridge': 3, 'beat_deep': 2}`, crossings `7`
- **Play results** (target **5–6/8**, loss `0.0`):
  - `sports_fan`: **6/8** solved, `gave_up=False`, max miss streak=1/3
  - `entertainment_fan`: **6/8** solved, `gave_up=False`, max miss streak=1/4
  - `current_affairs_fan`: **6/8** solved, `gave_up=False`, max miss streak=1/6
- **Diagnostic rates**: in-beat solve rate `88%`, out-of-beat solve by tier `{'headline_accessible': '6/6', 'bridge': '4/6', 'beat_deep': '1/4'}`
- **Per-word solve matrix**:
  - `1A` **SEQUEL** (current_affairs, `bridge`, 1x): **0/3** [none]
  - `1D` **SHORTAGES** (current_affairs, `beat_deep`, 2x): **2/3** [sports_fan, current_affairs_fan]
  - `2D` **FRACTURE** (sports, `bridge`, 2x): **3/3** [sports_fan, entertainment_fan, current_affairs_fan]
  - `3D` **CRUSH** (entertainment, `headline_accessible`, 2x): **3/3** [sports_fan, entertainment_fan, current_affairs_fan]
  - `4D` **LAWYERS** (current_affairs, `headline_accessible`, 1x): **3/3** [sports_fan, entertainment_fan, current_affairs_fan]
  - `5A` **DURGA** (entertainment, `beat_deep`, 2x): **1/3** [entertainment_fan]
  - `6A` **ASHES** (sports, `bridge`, 2x): **3/3** [sports_fan, entertainment_fan, current_affairs_fan]
  - `7A` **PLAYERS** (sports, `headline_accessible`, 2x): **3/3** [sports_fan, entertainment_fan, current_affairs_fan]
- **Creator diagnosis**: Round 5 successfully hit the target band, with all three personas solving exactly 6 out of 8 words and zero early give-ups. Although the bridge clue for SEQUEL proved unsolvable across all personas, strong universal solves and consistent in-beat performance kept overall scores perfectly balanced.
- **Hypothesis**: Holding parameters steady will preserve this ideal balance, ensuring stable performance and clean beat differentiation on future puzzles.
- **Autonomous changes applied**:
  - Held policy steady (all personas within target band).

---
*Actual models served during training*: `{'creator': {'gemini:gemini-3.5-flash-lite': 11}, 'player': {'gemini:gemini-3.5-flash-lite': 30}, 'optimizer': {'gemini:gemini-3.5-flash-lite': 5}}`
