"""Command-line entrypoints for training, final unseen evaluation, and full pipeline runs."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import List

import check_puzzle

from .improver import run_final_evaluation, run_training_loop
from .llm_client import LLMClient
from .models import DEFAULT_FINAL_DATES, DEFAULT_TRAIN_DATES


def _print_summary(files: List[Path]) -> None:
    for f in files:
        data = json.loads(f.read_text(encoding="utf-8"))
        errs = check_puzzle.check(data)
        status = "PASS" if not errs else f"FAIL ({errs})"
        plays = ", ".join(
            f"{p['persona']}={p['words_solved']}/8(gave_up={p['gave_up']})"
            for p in data["plays"]
        )
        print(f"[{status}] {f} ({data['news_date']}): {plays}")


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Daily-News Crossword autonomous agent pipeline")
    sub = parser.add_subparsers(dest="cmd", required=True)

    for name in ("train", "final", "run-all"):
        p = sub.add_parser(name)
        p.add_argument("--cache-dir", type=Path, default=Path("data/news_cache"))
        p.add_argument("--state-path", type=Path, default=Path("creator_state.json"))
        p.add_argument("--provider", type=str, default=None, help="LLM provider override (gemini/openai/anthropic/openrouter/groq)")
        p.add_argument("--model", type=str, default=None, help="Model name override for all roles")
        p.add_argument("--refresh", action="store_true", help="Re-fetch live RSS instead of using cache")
        if name in ("train", "run-all"):
            p.add_argument("--train-dates", nargs=5, default=DEFAULT_TRAIN_DATES)
            p.add_argument("--train-dir", type=Path, default=Path("output/training"))
            p.add_argument("--log-path", type=Path, default=Path("improvement_log.md"))
            p.add_argument("--resume", action="store_true", help="Resume from saved creator_state.json if interrupted")
        if name in ("final", "run-all"):
            p.add_argument("--final-dates", nargs=3, default=DEFAULT_FINAL_DATES)
            p.add_argument("--final-dir", type=Path, default=Path("output/final"))

    args = parser.parse_args(argv)
    llm = LLMClient(
        provider=args.provider,
        creator_model=args.model,
        player_model=args.model,
        optimizer_model=args.model,
    )
    print(f"Initialized LLM client: {llm.describe()}", flush=True)

    if args.cmd in ("train", "run-all"):
        if args.cmd == "run-all":
            overlap = set(args.train_dates) & set(args.final_dates)
            if overlap:
                print(f"ERROR: Training and final dates overlap: {sorted(overlap)}", file=sys.stderr)
                return 2
        run_training_loop(
            dates=args.train_dates,
            output_dir=args.train_dir,
            state_path=args.state_path,
            log_path=args.log_path,
            cache_dir=args.cache_dir,
            llm=llm,
            refresh_news=args.refresh,
            resume=args.resume,
        )
        print("\n=== Training Rounds ===")
        _print_summary([args.train_dir / f"round-{i}.json" for i in range(1, 6)])

    if args.cmd in ("final", "run-all"):
        files = run_final_evaluation(
            dates=args.final_dates,
            output_dir=args.final_dir,
            state_path=args.state_path,
            cache_dir=args.cache_dir,
            llm=llm,
            refresh_news=args.refresh,
        )
        print("\n=== Final Unseen Run ===")
        _print_summary(files)

    print(
        f"\nLLM usage: {llm.usage.calls} calls | "
        f"{llm.usage.prompt_tokens:,} prompt tokens | "
        f"{llm.usage.completion_tokens:,} completion tokens\n"
        f"Models served: {llm.used_models}\n"
        f"Key slots used: {llm.key_usage}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
