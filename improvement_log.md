# Daily-News Crossword — Autonomous Improvement Log

Target: every persona solves **5 or 6 of 8** words (`sports_fan` limit 3, `entertainment_fan` limit 4, `current_affairs_fan` limit 6).
Models: provider=`gemini`, creator=`gemini-3-flash-preview`, player=`gemini-3.5-flash-lite`, optimizer=`gemini-3-flash-preview`.

## Round 1 — 2026-12-25 (`round-1`)

- **Composition**: topics `{'sports': 2, 'entertainment': 2, 'current_affairs': 2, 'other': 2}`, tiers `{'headline_accessible': 5, 'bridge': 2, 'beat_deep': 1}`, crossings `8`, unique articles `8/8`
- **Play results** (target **5–6/8**, loss `0.0`):
  - `sports_fan`: **6/8** solved, `gave_up=False`, max miss streak=2/3
  - `entertainment_fan`: **5/8** solved, `gave_up=False`, max miss streak=2/4
  - `current_affairs_fan`: **5/8** solved, `gave_up=False`, max miss streak=3/6
- **Diagnostic rates**: in-beat solve rate `100%`, out-of-beat solve by tier `{'headline_accessible': '10/11', 'bridge': '0/5', 'beat_deep': '0/2'}`
- **Per-word solve matrix**:
  - `1D` **THREATS** (current_affairs, `headline_accessible`, 2x): **2/3** [entertainment_fan, current_affairs_fan]
  - `2A` **GAS** (current_affairs, `headline_accessible`, 1x): **3/3** [sports_fan, entertainment_fan, current_affairs_fan]
  - `3D` **ABYSS** (entertainment, `headline_accessible`, 2x): **3/3** [sports_fan, entertainment_fan, current_affairs_fan]
  - `4D` **SCROOGE** (other, `bridge`, 3x): **0/3** [none]
  - `5D` **CHAOS** (sports, `bridge`, 1x): **1/3** [sports_fan]
  - `6A` **STREAM** (entertainment, `headline_accessible`, 3x): **3/3** [sports_fan, entertainment_fan, current_affairs_fan]
  - `7A` **COAST** (other, `headline_accessible`, 2x): **3/3** [sports_fan, entertainment_fan, current_affairs_fan]
  - `8A` **STAKE** (sports, `beat_deep`, 2x): **1/3** [sports_fan]
- **Creator diagnosis**: All personas hit the 5-6 target (Mean 5.33), but bridge clues (0/5 out-of-beat) were too difficult, effectively acting as beat-deep barriers. SCROOGE (0/3) failed due to vague phrasing and lack of helpful intersections despite being a bridge word.
- **Hypothesis**: Increasing crossing weight and clue specificity will help personas solve bridge words through intersections, maintaining the 5-6 solve range while reducing the risk of unsolvable words.
- **Autonomous changes applied**:
  - `topic_targets`: {'sports': 2, 'entertainment': 2, 'current_affairs': 2, 'other': 2} -> {'sports': 2, 'entertainment': 2, 'current_affairs': 3, 'other': 1}
  - `clue_specificity`: 0.35 -> 0.45
  - `crossing_weight`: 0.45 -> 0.65
  - Added guideline: "Ensure bridge clues contain a secondary synonym to assist out-of-beat players."
  - Added guideline: "Prioritize intersections for bridge and beat_deep words to ensure at least 30% of letters are crossed."
  - Added guideline: "Avoid 'other' topic words that rely on obscure trivia; stick to universal general knowledge."
  - Retired guideline: "Focus on recognizable headline stories and familiar everyday vocabulary across all four topics."

## Round 2 — 2026-12-26 (`round-2`)

- **Composition**: topics `{'sports': 2, 'entertainment': 2, 'current_affairs': 3, 'other': 1}`, tiers `{'headline_accessible': 5, 'bridge': 2, 'beat_deep': 1}`, crossings `7`, unique articles `8/8`
- **Play results** (target **5–6/8**, loss `1.0`):
  - `sports_fan`: **6/8** solved, `gave_up=False`, max miss streak=2/3
  - `entertainment_fan`: **6/8** solved, `gave_up=False`, max miss streak=2/4
  - `current_affairs_fan`: **7/8** solved, `gave_up=False`, max miss streak=1/6
- **Diagnostic rates**: in-beat solve rate `86%`, out-of-beat solve by tier `{'headline_accessible': '11/11', 'bridge': '2/4', 'beat_deep': '0/2'}`
- **Per-word solve matrix**:
  - `1D` **DOKU** (sports, `headline_accessible`, 1x): **3/3** [sports_fan, entertainment_fan, current_affairs_fan]
  - `2A` **GONGS** (current_affairs, `bridge`, 2x): **1/3** [current_affairs_fan]
  - `3D` **SURVEY** (current_affairs, `headline_accessible`, 3x): **2/3** [sports_fan, entertainment_fan]
  - `4D` **AGENTIC** (current_affairs, `beat_deep`, 1x): **1/3** [current_affairs_fan]
  - `5A` **DRIVER** (entertainment, `headline_accessible`, 2x): **3/3** [sports_fan, entertainment_fan, current_affairs_fan]
  - `6D` **MARIO** (entertainment, `bridge`, 2x): **3/3** [sports_fan, entertainment_fan, current_affairs_fan]
  - `7A` **SALES** (sports, `headline_accessible`, 2x): **3/3** [sports_fan, entertainment_fan, current_affairs_fan]
  - `8A` **STORMS** (other, `headline_accessible`, 1x): **3/3** [sports_fan, entertainment_fan, current_affairs_fan]
- **Creator diagnosis**: The Current Affairs fan solved 7/8, exceeding the 5-6 target, while others hit the ceiling at 6. Five words were solved by everyone (universal), indicating the headline_accessible count (5) is too high and the beat_deep count (1) is too low.
- **Hypothesis**: Shifting one word from headline_accessible to beat_deep will lower the universal solve rate and bring the Current Affairs fan back into the 5-6 range.
- **Autonomous changes applied**:
  - `topic_targets`: {'sports': 2, 'entertainment': 2, 'current_affairs': 3, 'other': 1} -> {'sports': 3, 'entertainment': 2, 'current_affairs': 3, 'other': 0}
  - `tier_targets`: {'headline_accessible': 5, 'bridge': 2, 'beat_deep': 1} -> {'headline_accessible': 4, 'bridge': 2, 'beat_deep': 2}
  - `clue_specificity`: 0.45 -> 0.50
  - `crossing_weight`: 0.65 -> 0.75
  - `max_proper_nouns`: 4 -> 3
  - Added guideline: "Limit proper nouns in the Bridge tier to those requiring specific beat knowledge rather than global icons."
  - Added guideline: "Use specific phrasing from source headlines to prevent ambiguous synonyms for common nouns."
  - Retired guideline: "Avoid 'other' topic words that rely on obscure trivia; stick to universal general knowledge."
  - Retired guideline: "Keep every clue unambiguous so a reader who saw the source story lands on the exact target word."

## Round 3 — 2026-12-27 (`round-3`)

- **Composition**: topics `{'sports': 3, 'entertainment': 2, 'current_affairs': 3, 'other': 0}`, tiers `{'headline_accessible': 3, 'bridge': 3, 'beat_deep': 2}`, crossings `7`, unique articles `8/8`
- **Play results** (target **5–6/8**, loss `4.5`):
  - `sports_fan`: **6/8** solved, `gave_up=False`, max miss streak=2/3
  - `entertainment_fan`: **4/8** solved, `gave_up=True`, max miss streak=4/4
  - `current_affairs_fan`: **3/8** solved, `gave_up=False`, max miss streak=4/6
- **Diagnostic rates**: in-beat solve rate `88%`, out-of-beat solve by tier `{'headline_accessible': '4/6', 'bridge': '2/6', 'beat_deep': '0/4'}`
- **Per-word solve matrix**:
  - `1A` **MEMORY** (current_affairs, `bridge`, 1x): **0/3** [none]
  - `2D` **MILITARY** (entertainment, `beat_deep`, 3x): **1/3** [entertainment_fan]
  - `3A` **ALBUMS** (entertainment, `headline_accessible`, 2x): **2/3** [sports_fan, entertainment_fan]
  - `4D` **SHAW** (sports, `beat_deep`, 2x): **1/3** [sports_fan]
  - `5D` **PEDRO** (sports, `headline_accessible`, 1x): **2/3** [sports_fan, current_affairs_fan]
  - `6D` **CLEAR** (sports, `bridge`, 1x): **1/3** [sports_fan]
  - `7A` **FRAUD** (current_affairs, `bridge`, 2x): **3/3** [sports_fan, entertainment_fan, current_affairs_fan]
  - `8A` **ARREST** (current_affairs, `headline_accessible`, 2x): **3/3** [sports_fan, entertainment_fan, current_affairs_fan]
- **Creator diagnosis**: Entertainment (4/8) and Current Affairs (3/8) fans failed due to a composition mismatch (3 headline words vs 4 targeted) and low out-of-beat solve rates on bridge words (33%). 1A (MEMORY) was unsolvable even for its beat fan, indicating a clue clarity issue.
- **Hypothesis**: Increasing crossing weight to 0.90 and adding direct definitions to bridge clues will stabilize out-of-beat performance while the 4-word headline floor is restored.
- **Autonomous changes applied**:
  - `clue_specificity`: 0.50 -> 0.48
  - `crossing_weight`: 0.75 -> 0.90
  - Added guideline: "Include a direct dictionary-style definition in Bridge clues to anchor the news-based context."
  - Added guideline: "Prioritize intersections for bridge and beat_deep words to ensure at least 40% of letters are crossed."
  - Retired guideline: "Ensure bridge clues contain a secondary synonym to assist out-of-beat players."
  - Retired guideline: "Prioritize intersections for bridge and beat_deep words to ensure at least 30% of letters are crossed."

## Round 4 — 2026-12-28 (`round-4`)

- **Composition**: topics `{'sports': 3, 'entertainment': 2, 'current_affairs': 3, 'other': 0}`, tiers `{'headline_accessible': 4, 'bridge': 3, 'beat_deep': 1}`, crossings `9`, unique articles `8/8`
- **Play results** (target **5–6/8**, loss `3.0`):
  - `sports_fan`: **7/8** solved, `gave_up=False`, max miss streak=1/3
  - `entertainment_fan`: **7/8** solved, `gave_up=False`, max miss streak=1/4
  - `current_affairs_fan`: **7/8** solved, `gave_up=False`, max miss streak=1/6
- **Diagnostic rates**: in-beat solve rate `100%`, out-of-beat solve by tier `{'headline_accessible': '7/8', 'bridge': '6/6', 'beat_deep': '0/2'}`
- **Per-word solve matrix**:
  - `1D` **BITCOIN** (current_affairs, `headline_accessible`, 1x): **3/3** [sports_fan, entertainment_fan, current_affairs_fan]
  - `2D` **REFORMS** (current_affairs, `headline_accessible`, 3x): **3/3** [sports_fan, entertainment_fan, current_affairs_fan]
  - `3A` **CADRE** (sports, `beat_deep`, 2x): **1/3** [sports_fan]
  - `3D` **CHART** (entertainment, `headline_accessible`, 2x): **2/3** [entertainment_fan, current_affairs_fan]
  - `4A` **CHATSHOW** (entertainment, `bridge`, 4x): **3/3** [sports_fan, entertainment_fan, current_affairs_fan]
  - `5D` **STUMPS** (sports, `bridge`, 3x): **3/3** [sports_fan, entertainment_fan, current_affairs_fan]
  - `6A` **MESS** (sports, `headline_accessible`, 2x): **3/3** [sports_fan, entertainment_fan, current_affairs_fan]
  - `7A` **STORM** (current_affairs, `bridge`, 1x): **3/3** [sports_fan, entertainment_fan, current_affairs_fan]
- **Creator diagnosis**: All personas scored 7/8, exceeding the 5-6 target. Bridge words like STUMPS and STORM were solved universally, indicating they lacked sufficient beat-specific friction, while a composition mismatch resulted in only one Beat Deep word being generated.
- **Hypothesis**: Increasing the Beat Deep target and requiring Bridge clues to incorporate specific news-body facts will reduce out-of-beat leakage and bring scores back to the 5-6 range.
- **Autonomous changes applied**:
  - `tier_targets`: {'headline_accessible': 4, 'bridge': 2, 'beat_deep': 2} -> {'headline_accessible': 3, 'bridge': 3, 'beat_deep': 2}
  - `clue_specificity`: 0.48 -> 0.52
  - `crossing_weight`: 0.90 -> 0.85
  - Added guideline: "Require specific news-body facts for Bridge clues to prevent them from being solved via general knowledge."
  - Added guideline: "Ensure Beat Deep clues use terminology found only in the body of the article."
  - Retired guideline: "Include a direct dictionary-style definition in Bridge clues to anchor the news-based context."
  - Retired guideline: "Use specific phrasing from source headlines to prevent ambiguous synonyms for common nouns."

## Round 5 — 2026-12-29 (`round-5`)

- **Composition**: topics `{'sports': 3, 'entertainment': 2, 'current_affairs': 3, 'other': 0}`, tiers `{'headline_accessible': 3, 'bridge': 3, 'beat_deep': 2}`, crossings `7`, unique articles `8/8`
- **Play results** (target **5–6/8**, loss `5.0`):
  - `sports_fan`: **4/8** solved, `gave_up=True`, max miss streak=3/3
  - `entertainment_fan`: **4/8** solved, `gave_up=True`, max miss streak=4/4
  - `current_affairs_fan`: **5/8** solved, `gave_up=False`, max miss streak=3/6
- **Diagnostic rates**: in-beat solve rate `100%`, out-of-beat solve by tier `{'headline_accessible': '5/6', 'bridge': '0/6', 'beat_deep': '0/3'}`
- **Per-word solve matrix**:
  - `1D` **FINCH** (current_affairs, `bridge`, 1x): **1/3** [current_affairs_fan]
  - `2A` **THUMB** (sports, `headline_accessible`, 1x): **3/3** [sports_fan, entertainment_fan, current_affairs_fan]
  - `3D` **MADRID** (entertainment, `headline_accessible`, 2x): **2/3** [entertainment_fan, current_affairs_fan]
  - `4D` **WATER** (sports, `bridge`, 1x): **1/3** [sports_fan]
  - `5D` **YORKER** (sports, `beat_deep`, 3x): **1/3** [sports_fan]
  - `6A` **HEDONIST** (entertainment, `beat_deep`, 4x): **1/3** [entertainment_fan]
  - `7A` **SHANKS** (current_affairs, `bridge`, 1x): **1/3** [current_affairs_fan]
  - `8A` **DIARIES** (current_affairs, `headline_accessible`, 1x): **3/3** [sports_fan, entertainment_fan, current_affairs_fan]
- **Creator diagnosis**: Sports and Entertainment fans missed the 5-6 target (both 4/8) because Bridge words were effectively beat-locked (0/6 out-of-beat solve rate). While Current Affairs hit the target (5/8), the low intersection count (7) and restrictive guidelines prevented out-of-beat players from solving any Bridge or Beat Deep words.
- **Hypothesis**: Increasing crossing weight to 1.10 and adding categorical hints to Bridge clues will provide the 1-2 extra solves needed for out-of-beat personas to reach the 5-6 range.
- **Autonomous changes applied**:
  - `clue_specificity`: 0.52 -> 0.48
  - `crossing_weight`: 0.85 -> 1.00
  - Added guideline: "Prioritize intersections for bridge and beat_deep words to ensure at least 50% of letters are crossed."
  - Added guideline: "Include categorical hints (e.g., 'Minister', 'City') in Bridge clues for proper nouns to assist out-of-beat players."
  - Added guideline: "Add a secondary synonym to Bridge clues to allow solving via general vocabulary if the news context is unknown."
  - Retired guideline: "Require specific news-body facts for Bridge clues to prevent them from being solved via general knowledge."
  - Retired guideline: "Prioritize intersections for bridge and beat_deep words to ensure at least 40% of letters are crossed."
  - Retired guideline: "Limit proper nouns in the Bridge tier to those requiring specific beat knowledge rather than global icons."

---
*Actual models served during training*: `{'creator': {'gemini:gemini-3-flash-preview': 23}, 'player': {'gemini:gemini-3.5-flash-lite': 44}, 'optimizer': {'gemini:gemini-3-flash-preview': 5}}`
