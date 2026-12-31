# Daily-News Crossword

Automated daily-news 9×9 crossword generator, stateless three-persona player simulator, and code-driven 5-round self-improvement loop.

Requires **Python 3.10+** (standard library only — zero `pip` dependencies).

## Quickstart from a Clean Checkout

```bash
git clone https://github.com/TheGoodDevil00/daily-news-crossword.git
cd daily-news-crossword
```

### 1. Run the full pipeline (5 training rounds + 3 unseen final days + validator)

```bash
python3 -m news_crossword.cli run-all
python3 check_puzzle.py output/training/*.json output/final/*.json
python3 -m unittest discover -s tests -v
```

- Uses cached news snapshots in `data/news_cache/` if present, or fetches live RSS feeds if missing.
- Pass `--refresh` to force live re-fetching from BBC, The Guardian, NYT, ESPN, and Google News RSS:

```bash
python3 -m news_crossword.cli run-all --refresh
```

### 2. Run training and final evaluation separately

```bash
# Run 5 self-improving rounds (writes output/training/round-1..5.json, creator_state.json, improvement_log.md)
python3 -m news_crossword.cli train --train-dates 2026-12-23 2026-12-24 2026-12-25 2026-12-26 2026-12-27

# Run frozen final creator on 3 unseen days (writes output/final/final-1..3.json)
python3 -m news_crossword.cli final --final-dates 2026-12-28 2026-12-29 2026-12-30

# Validate all generated puzzles against the ground-truth validator
python3 check_puzzle.py output/training/*.json output/final/*.json
```

## Key Deliverables

- `check_puzzle.py` — Ground-truth puzzle validator (standard library only)
- `output/final/final-1.json`, `final-2.json`, `final-3.json` — Three unseen final puzzles (`2026-12-28`, `2026-12-29`, `2026-12-30`) with full play records
- `improvement_log.md` — Round-by-round log of scores, parameter updates, and rationale
- `creator_state.json` — Learned creator policy state after Round 5
- `SUMMARY.md` — One-page summary of key choices, rejected approaches, creator learnings, improvement results, and persona limitations

## Repository Layout

```text
news_crossword/
  models.py           Dataclasses, constants, and learnable CreatorPolicy
  lexicon.py          Static general crossword lexicon and stopwords
  news_fetcher.py     Live RSS + Google News fetcher with strict UTC published_date check
  clue_generator.py   News clue synthesis (easy/medium/hard) and answer-leak guard
  grid_builder.py     Deterministic 9x9 8-word connected backtracking placer
  player.py           Stateless, unchanging, answer-blind three-persona simulator
  creator.py          Policy-driven puzzle selector and grid scorer
  improver.py         Code-driven 5-round feedback analyzer and updater
  cli.py              CLI entrypoint (train, final, run-all)
tests/
  test_pipeline.py    Unit and integration tests
```
