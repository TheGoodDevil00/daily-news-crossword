# Daily-News Crossword — Autonomous Improvement Log

Target: every persona solves **5 or 6 of 8** words (`sports_fan` limit 3, `entertainment_fan` limit 4, `current_affairs_fan` limit 6).
Models: provider=`gemini`, creator=`gemini-3-flash-preview`, player=`gemini-3.5-flash-lite`, optimizer=`gemini-3-flash-preview`.

## Round 1 — 2026-12-23 (`round-1`)

- **Composition**: topics `{'sports': 2, 'entertainment': 2, 'current_affairs': 2, 'other': 2}`, tiers `{'headline_accessible': 5, 'bridge': 2, 'beat_deep': 1}`, crossings `8`, unique articles `8/8`
- **Play results** (target **5–6/8**, loss `2.0`):
  - `sports_fan`: **5/8** solved, `gave_up=True`, max miss streak=3/3
  - `entertainment_fan`: **6/8** solved, `gave_up=False`, max miss streak=1/4
  - `current_affairs_fan`: **8/8** solved, `gave_up=False`, max miss streak=0/6
- **Diagnostic rates**: in-beat solve rate `100%`, out-of-beat solve by tier `{'headline_accessible': '9/11', 'bridge': '2/5', 'beat_deep': '2/2'}`
- **Per-word solve matrix**:
  - `1A` **ISLAND** (other, `headline_accessible`, 1x): **1/3** [current_affairs_fan]
  - `2D` **SCARS** (other, `bridge`, 2x): **2/3** [entertainment_fan, current_affairs_fan]
  - `3A` **WAGES** (sports, `headline_accessible`, 2x): **3/3** [sports_fan, entertainment_fan, current_affairs_fan]
  - `3D` **WERWULF** (entertainment, `headline_accessible`, 3x): **3/3** [sports_fan, entertainment_fan, current_affairs_fan]
  - `4D` **SCROOGE** (current_affairs, `headline_accessible`, 2x): **3/3** [sports_fan, entertainment_fan, current_affairs_fan]
  - `5A` **STRIKER** (sports, `beat_deep`, 3x): **3/3** [sports_fan, entertainment_fan, current_affairs_fan]
  - `6A` **ALBUMS** (entertainment, `headline_accessible`, 2x): **3/3** [sports_fan, entertainment_fan, current_affairs_fan]
  - `7D` **SPY** (current_affairs, `bridge`, 1x): **1/3** [current_affairs_fan]
- **Creator diagnosis**: The puzzle was too easy (6.33 mean), with 5 universal solves and the Current Affairs fan scoring 8/8. The beat_deep word 'STRIKER' was solved by all personas, failing to provide beat-specific resistance, while the Sports fan gave up early due to a miss streak on 'other' and 'current_affairs' clues.
- **Hypothesis**: Shifting the tier balance from 5 to 3 headline words and increasing clue specificity will reduce universal solves, while removing the 'other' topic will focus difficulty on the primary beats.
- **Autonomous changes applied**:
  - `topic_targets`: {'sports': 2, 'entertainment': 2, 'current_affairs': 2, 'other': 2} -> {'sports': 3, 'entertainment': 2, 'current_affairs': 3, 'other': 0}
  - `tier_targets`: {'headline_accessible': 5, 'bridge': 2, 'beat_deep': 1} -> {'headline_accessible': 4, 'bridge': 3, 'beat_deep': 1}
  - `clue_specificity`: 0.35 -> 0.45
  - `crossing_weight`: 0.45 -> 0.60
  - `max_proper_nouns`: 4 -> 3
  - Added guideline: "Ensure beat_deep clues require specific details from the article body that cannot be guessed via general knowledge."
  - Added guideline: "Increase the difficulty of headline_accessible clues by referencing specific entities or quotes rather than generic definitions."
  - Added guideline: "Distribute difficult out-of-beat words across the grid to prevent personas with low miss-limits from giving up early."
  - Added guideline: "Avoid using common dictionary definitions for sports or entertainment roles when they are intended as beat-specific challenges."
  - Retired guideline: "Focus on recognizable headline stories and familiar everyday vocabulary across all four topics."
  - Retired guideline: "Keep every clue unambiguous so a reader who saw the source story lands on the exact target word."

## Round 2 — 2026-12-24 (`round-2`)

- **Composition**: topics `{'sports': 3, 'entertainment': 2, 'current_affairs': 3, 'other': 0}`, tiers `{'headline_accessible': 4, 'bridge': 3, 'beat_deep': 1}`, crossings `8`, unique articles `8/8`
- **Play results** (target **5–6/8**, loss `1.0`):
  - `sports_fan`: **7/8** solved, `gave_up=False`, max miss streak=1/3
  - `entertainment_fan`: **5/8** solved, `gave_up=False`, max miss streak=2/4
  - `current_affairs_fan`: **6/8** solved, `gave_up=False`, max miss streak=2/6
- **Diagnostic rates**: in-beat solve rate `88%`, out-of-beat solve by tier `{'headline_accessible': '6/8', 'bridge': '4/6', 'beat_deep': '1/2'}`
- **Per-word solve matrix**:
  - `1A` **HEARING** (sports, `bridge`, 1x): **3/3** [sports_fan, entertainment_fan, current_affairs_fan]
  - `2D` **GLASSES** (current_affairs, `headline_accessible`, 2x): **3/3** [sports_fan, entertainment_fan, current_affairs_fan]
  - `3D` **TRAFFIC** (current_affairs, `beat_deep`, 2x): **2/3** [sports_fan, current_affairs_fan]
  - `4D` **NUMBERS** (sports, `bridge`, 2x): **1/3** [sports_fan]
  - `5A` **SUPERSUBS** (sports, `headline_accessible`, 5x): **3/3** [sports_fan, entertainment_fan, current_affairs_fan]
  - `5D` **SEQUEL** (entertainment, `bridge`, 1x): **3/3** [sports_fan, entertainment_fan, current_affairs_fan]
  - `6D` **PICKED** (entertainment, `headline_accessible`, 1x): **0/3** [none]
  - `7A` **CASH** (current_affairs, `headline_accessible`, 2x): **3/3** [sports_fan, entertainment_fan, current_affairs_fan]
- **Creator diagnosis**: Sports_fan over-performed (7/8) by solving out-of-beat bridge and deep words (SEQUEL, TRAFFIC), while 6D (PICKED) was unsolvable (0/3) due to an oblique clue. Universal solves (5/8) remain too high, indicating headline and bridge clues are still too guessable for out-of-beat personas.
- **Hypothesis**: Increasing beat_deep count to 2 and raising clue_specificity will convert universal solves into beat-specific ones, while higher crossing_weight will help personas navigate the harder grid without giving up.
- **Autonomous changes applied**:
  - `tier_targets`: {'headline_accessible': 4, 'bridge': 3, 'beat_deep': 1} -> {'headline_accessible': 3, 'bridge': 3, 'beat_deep': 2}
  - `clue_specificity`: 0.45 -> 0.52
  - `crossing_weight`: 0.60 -> 0.75
  - Added guideline: "Ensure bridge and beat_deep clues for entertainment/sports avoid using globally famous titles that leak the answer to non-fans."
  - Added guideline: "Verify that short, common words (like PICKED) have direct, non-oblique clues to avoid 0/3 unsolvable scenarios."
  - Retired guideline: "Avoid using common dictionary definitions for sports or entertainment roles when they are intended as beat-specific challenges."

## Round 3 — 2026-12-25 (`round-3`)

- **Composition**: topics `{'sports': 3, 'entertainment': 2, 'current_affairs': 3, 'other': 0}`, tiers `{'headline_accessible': 4, 'bridge': 3, 'beat_deep': 1}`, crossings `8`, unique articles `8/8`
- **Play results** (target **5–6/8**, loss `3.5`):
  - `sports_fan`: **5/8** solved, `gave_up=True`, max miss streak=3/3
  - `entertainment_fan`: **3/8** solved, `gave_up=True`, max miss streak=4/4
  - `current_affairs_fan`: **6/8** solved, `gave_up=False`, max miss streak=2/6
- **Diagnostic rates**: in-beat solve rate `88%`, out-of-beat solve by tier `{'headline_accessible': '6/8', 'bridge': '1/6', 'beat_deep': '0/2'}`
- **Per-word solve matrix**:
  - `1A` **BLAST** (current_affairs, `bridge`, 2x): **1/3** [current_affairs_fan]
  - `2D` **AMBITIONS** (current_affairs, `headline_accessible`, 3x): **1/3** [current_affairs_fan]
  - `3D` **THREAD** (entertainment, `beat_deep`, 2x): **0/3** [none]
  - `4A` **FOG** (sports, `headline_accessible`, 2x): **3/3** [sports_fan, entertainment_fan, current_affairs_fan]
  - `4D` **FOREST** (sports, `headline_accessible`, 1x): **3/3** [sports_fan, entertainment_fan, current_affairs_fan]
  - `5D` **GAPS** (current_affairs, `bridge`, 2x): **2/3** [sports_fan, current_affairs_fan]
  - `6A` **ALTMAN** (entertainment, `headline_accessible`, 3x): **3/3** [sports_fan, entertainment_fan, current_affairs_fan]
  - `7A` **CUSHION** (sports, `bridge`, 1x): **1/3** [sports_fan]
- **Creator diagnosis**: Entertainment_fan failed (3/8) due to a 4-miss streak, while sports_fan (5/8) gave up early despite hitting the target. 3D (THREAD) was unsolvable (0/3), and headline_accessible words like 2D (AMBITIONS) failed to bridge to non-beat personas, indicating clues are currently too restrictive.
- **Hypothesis**: Reducing clue_specificity and increasing crossing_weight will help non-beat personas solve headline_accessible and bridge words, preventing early give-ups while maintaining beat-specific difficulty for beat_deep words.
- **Autonomous changes applied**:
  - `clue_specificity`: 0.52 -> 0.48
  - `crossing_weight`: 0.75 -> 0.90
  - Added guideline: "Ensure headline_accessible clues use terms found directly in headlines to allow non-beat personas to solve them."
  - Added guideline: "Avoid overly abstract or metaphorical clues for common nouns to prevent 0/3 unsolvable scenarios."
  - Added guideline: "Ensure bridge clues provide a clear link to the story's core event, even if the specific word isn't in the headline."
  - Retired guideline: "Increase the difficulty of headline_accessible clues by referencing specific entities or quotes rather than generic definitions."
  - Retired guideline: "Ensure bridge and beat_deep clues for entertainment/sports avoid using globally famous titles that leak the answer to non-fans."
  - Retired guideline: "Verify that short, common words (like PICKED) have direct, non-oblique clues to avoid 0/3 unsolvable scenarios."

## Round 4 — 2026-12-26 (`round-4`)

- **Composition**: topics `{'sports': 4, 'entertainment': 2, 'current_affairs': 2, 'other': 0}`, tiers `{'headline_accessible': 4, 'bridge': 2, 'beat_deep': 2}`, crossings `10`, unique articles `8/8`
- **Play results** (target **5–6/8**, loss `0.0`):
  - `sports_fan`: **5/8** solved, `gave_up=False`, max miss streak=1/3
  - `entertainment_fan`: **6/8** solved, `gave_up=False`, max miss streak=1/4
  - `current_affairs_fan`: **5/8** solved, `gave_up=False`, max miss streak=3/6
- **Diagnostic rates**: in-beat solve rate `88%`, out-of-beat solve by tier `{'headline_accessible': '7/8', 'bridge': '2/4', 'beat_deep': '0/4'}`
- **Per-word solve matrix**:
  - `1A` **PALACE** (sports, `headline_accessible`, 2x): **1/3** [entertainment_fan]
  - `2D` **ABANDON** (entertainment, `bridge`, 3x): **1/3** [entertainment_fan]
  - `3D` **CENTURION** (sports, `bridge`, 4x): **3/3** [sports_fan, entertainment_fan, current_affairs_fan]
  - `4D` **MISSIONS** (entertainment, `headline_accessible`, 2x): **3/3** [sports_fan, entertainment_fan, current_affairs_fan]
  - `5A` **AGENTIC** (current_affairs, `beat_deep`, 3x): **1/3** [current_affairs_fan]
  - `6D` **GRIPE** (sports, `beat_deep`, 1x): **1/3** [sports_fan]
  - `7A` **DOKU** (sports, `headline_accessible`, 2x): **3/3** [sports_fan, entertainment_fan, current_affairs_fan]
  - `8A` **FLOUNCE** (current_affairs, `headline_accessible`, 3x): **3/3** [sports_fan, entertainment_fan, current_affairs_fan]
- **Creator diagnosis**: All personas hit the 5-6 target (Sports 5, Ent 6, CA 5) with zero give-ups. Universal solves (4/8) were slightly high due to a composition mismatch (4 HA instead of 3) and a Bridge word (CENTURION) being too accessible via crossings.
- **Hypothesis**: Increasing clue_specificity slightly while maintaining high crossing_weight will preserve solve rates while making Bridge words more beat-dependent and less prone to universal leakage.
- **Autonomous changes applied**:
  - `clue_specificity`: 0.48 -> 0.50
  - Added guideline: "For Bridge clues, use specific context from the story that requires either the article's lead or at least two crossing letters."
  - Retired guideline: "Ensure bridge clues provide a clear link to the story's core event, even if the specific word isn't in the headline."

## Round 5 — 2026-12-27 (`round-5`)

- **Composition**: topics `{'sports': 3, 'entertainment': 2, 'current_affairs': 3, 'other': 0}`, tiers `{'headline_accessible': 3, 'bridge': 3, 'beat_deep': 2}`, crossings `7`, unique articles `8/8`
- **Play results** (target **5–6/8**, loss `4.5`):
  - `sports_fan`: **4/8** solved, `gave_up=True`, max miss streak=3/3
  - `entertainment_fan`: **7/8** solved, `gave_up=False`, max miss streak=1/4
  - `current_affairs_fan`: **4/8** solved, `gave_up=False`, max miss streak=4/6
- **Diagnostic rates**: in-beat solve rate `88%`, out-of-beat solve by tier `{'headline_accessible': '5/5', 'bridge': '2/6', 'beat_deep': '1/4'}`
- **Per-word solve matrix**:
  - `1D` **BATTLE** (sports, `bridge`, 1x): **1/3** [sports_fan]
  - `2D` **STADIUM** (entertainment, `headline_accessible`, 2x): **3/3** [sports_fan, entertainment_fan, current_affairs_fan]
  - `3A` **ATTACK** (sports, `headline_accessible`, 2x): **3/3** [sports_fan, entertainment_fan, current_affairs_fan]
  - `4D` **PALACE** (sports, `bridge`, 3x): **2/3** [sports_fan, entertainment_fan]
  - `5D` **BOND** (current_affairs, `beat_deep`, 1x): **1/3** [entertainment_fan]
  - `6A` **DURGA** (entertainment, `beat_deep`, 2x): **1/3** [entertainment_fan]
  - `7A` **FRAUD** (current_affairs, `bridge`, 2x): **2/3** [entertainment_fan, current_affairs_fan]
  - `8A` **GREDE** (current_affairs, `headline_accessible`, 1x): **2/3** [entertainment_fan, current_affairs_fan]
- **Creator diagnosis**: Sports fan (4) and current affairs fan (4) fell below the 5-6 target, with sports fan triggering an early give-up, while entertainment fan overperformed at 7. Bridge and beat_deep clues proved too restrictive for non-beat personas despite a high crossing weight.
- **Hypothesis**: Reducing clue_specificity slightly and increasing crossing_weight will improve cross-solver success for struggling personas, lifting sports and current affairs fans into the 5-6 target band.
- **Autonomous changes applied**:
  - `clue_specificity`: 0.50 -> 0.48
  - `crossing_weight`: 0.90 -> 1.00

---
*Actual models served during training*: `{'creator': {'gemini:gemini-3-flash-preview': 19}, 'player': {'gemini:gemini-3.5-flash-lite': 46}, 'optimizer': {'gemini:gemini-3-flash-preview': 12, 'gemini:gemini-3.5-flash-lite': 1}}`
