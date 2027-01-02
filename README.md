# Daily-News Crossword Engine

An autonomous, self-improving daily-news crossword engine that converts a single day's verified news into a playable `9×9`, 8-word crossword puzzle, evaluates it against three fixed, answer-blind reader personas, and calibrates its puzzle-creation policy across rounds without manual intervention.

## Architecture

| Module | Responsibility |
|---|---|
| `news_crossword/news_fetcher.py` | Fetches and caches live RSS news articles, enforces strict UTC `published_date == news_date` and URL-date checks, normalizes topic tags, and selects a deterministic daily edition. |
| `news_crossword/creator.py` | LLM-backed Creator Agent that proposes grounded `(answer, clue, tier)` candidates across `headline_accessible`, `bridge`, and `beat_deep` tiers, verifies verbatim grounding and `not in_headline` on `beat_deep`, runs a Creator-side headline-only giveaway audit to demote dictionary giveaways before packing, and runs a final copy-edit pass over the 8 placed clues. |
| `news_crossword/grid_builder.py` | Intersection-indexed, multi-start backtracking solver that packs 8 connected words (from 8 unique articles whenever available) into a valid `9×9` crossword grid maximizing policy alignment, per-beat tier symmetry (with beat-monopoly penalties), and crossing density. |
| `news_crossword/player.py` | Stateless, unchanging, answer-blind Player Agent simulating three personas (`sports_fan`, `entertainment_fan`, `current_affairs_fan`) with strict context isolation (full articles on beat, headlines only elsewhere), crossing-pattern checks, and iterative multi-pass solving. |
| `news_crossword/improver.py` | Reflective LLM Optimizer that analyzes play diagnostics, realized-vs-target composition mismatches, and per-word solve matrices after each round, updating structured policy parameters (with damped discrete slot transfers, unified bounds, and final-round smoothing) and incremental editorial guidelines in `creator_state.json`, while writing `improvement_log.md`. |
| `news_crossword/llm_client.py` | Multi-provider JSON LLM client supporting per-role provider/model routing (`gemini`, `openrouter`, `openai`, `anthropic`, `groq`), multi-key round-robin rotation with per-key 429 cooldown/failover, fallback chains (`LLM_<ROLE>_FALLBACK_MODELS`), session quota circuit-breaking, retry/backoff, and truncated-array recovery. |
| `main.py` & `web/` | Local interactive studio to play generated puzzles, replay persona turns step by step, inspect calibration trajectories, and review learned guidelines. |

## Setup

1. Python 3.10+ (uses only the Python standard library — no third-party packages required).
2. Copy `.env.example` to `.env` and add at least one API key:

```bash
cp .env.example .env
```

Supported providers and active defaults:
- **Gemini**: `GEMINI_API_KEY` (`creator/optimizer=gemini-3-flash-preview`, `player=gemini-3.5-flash-lite`)
- **OpenRouter**: `OPENROUTER_API_KEY` (`prime-intellect/intellect-4:free` / `openrouter/free`)
- **OpenAI**: `OPENAI_API_KEY` (`gpt-6.1-terra` / `gpt-6-luna`)
- **Anthropic**: `ANTHROPIC_API_KEY` (`claude-sonnet-5-6` / `claude-haiku-5-5`)
- **Groq**: `GROQ_API_KEY` (`openai/gpt-oss-120b` / `openai/gpt-oss-20b`)

You can also mix providers or models per role in `.env` (for example, `gemini-3-flash-preview` for `creator`/`optimizer` and a fixed `gemini-3.5-flash-lite` model for `player`), and supply multiple keys per provider for round-robin rotation and automatic 429 failover (`<PROVIDER>_API_KEYS=k1,k2,...`, comma-separated `<PROVIDER>_API_KEY`, or `<PROVIDER>_API_KEY_1`, `<PROVIDER>_API_KEY_2`, ...):

```env
GEMINI_API_KEY=...
# Optional comma-separated key pool for round-robin rotation:
GEMINI_API_KEYS=key1,key2,key3
LLM_CREATOR_PROVIDER=gemini
LLM_CREATOR_MODEL=gemini-3-flash-preview
LLM_OPTIMIZER_PROVIDER=gemini
LLM_OPTIMIZER_MODEL=gemini-3-flash-preview
LLM_PLAYER_PROVIDER=gemini
LLM_PLAYER_MODEL=gemini-3.5-flash-lite
# Optional comma-separated fallback chain per role:
LLM_CREATOR_FALLBACK_MODELS=gemini:gemini-3.5-flash-lite
LLM_OPTIMIZER_FALLBACK_MODELS=gemini:gemini-3.5-flash-lite
```

## Running the Pipeline

Run all 5 autonomous training rounds (`2026-12-25` to `2026-12-29`) followed by the frozen final evaluation on 3 unseen days (`2026-12-30` to `2027-01-01`) in a single command:

```bash
python -m news_crossword.cli run-all
```

Other CLI commands:

```bash
# Run only the 5-round self-improvement training loop
python -m news_crossword.cli train

# Run only the frozen final Creator on 3 unseen dates
python -m news_crossword.cli final

# Resume an interrupted training run from creator_state.json
python -m news_crossword.cli run-all --resume

# Re-fetch fresh live RSS instead of using cached editions in data/news_cache/
python -m news_crossword.cli run-all --refresh
```

## Validation & Tests

Validate any generated puzzle JSON against the structural and grounding specification:

```bash
# macOS / Linux (bash/zsh)
python check_puzzle.py output/training/*.json output/final/*.json
```

```powershell
# Windows PowerShell (does not auto-expand * for native commands)
python check_puzzle.py (Get-Item output\training\*.json, output\final\*.json)
```

Run the unit and offline integration test suite:

```bash
python -m unittest discover -s tests -v
```

## Interactive Studio

Launch the local web studio to play the puzzles interactively and inspect persona replays and training logs:

```bash
python main.py
```

Then open `http://127.0.0.1:8080` in your browser (or set `PORT` to override).

## Key Artifacts

- `output/training/round-1.json` … `round-5.json`: Training puzzles with embedded persona play transcripts.
- `output/final/final-1.json` … `final-3.json`: Final unseen-day puzzles generated by the frozen Creator.
- `improvement_log.md`: Code-generated per-round calibration log.
- `creator_state.json`: Persisted learned policy and per-round diagnostic history.
- `SUMMARY.md`: One-page summary of design choices, lessons learned, evaluation results, and player limitations.
