"""Unit and integration tests for the daily-news crossword pipeline."""
from __future__ import annotations

import json
import unittest
from pathlib import Path

import check_puzzle
from news_crossword.clue_generator import (
    _clean_clue_text,
    contains_answer_leak,
    extract_pure_words,
    mask_answer_in_text,
)
from news_crossword.news_fetcher import _url_date_mismatch
from news_crossword.player import make_public_view

ROOT = Path(__file__).resolve().parent.parent


class PipelineTests(unittest.TestCase):
    def test_sample_puzzle_passes_validator(self) -> None:
        sample = json.loads((ROOT / "examples" / "sample_puzzle.json").read_text(encoding="utf-8"))
        self.assertEqual(check_puzzle.check(sample), [])

    def test_answer_leak_guard(self) -> None:
        self.assertTrue(contains_answer_leak("Global internet outage", "NET"))
        self.assertTrue(contains_answer_leak("Fine tuning the engine", "NET"))
        masked = mask_answer_in_text("Global internet outage", "NET")
        self.assertFalse(contains_answer_leak(masked, "NET"))
        cleaned = _clean_clue_text("Fine tuning the major new engine system", "NET")
        if cleaned is not None:
            self.assertFalse(contains_answer_leak(cleaned, "NET"))

    def test_pure_az_word_extraction(self) -> None:
        words = extract_pure_words("G20 talks, five-goal thriller, and 2026 budget plan")
        self.assertIn("TALKS", words)
        self.assertIn("BUDGET", words)
        self.assertIn("PLAN", words)
        self.assertNotIn("FIVE", words)  # hyphenated compound dropped
        self.assertNotIn("GOAL", words)  # hyphenated compound dropped

    def test_url_date_mismatch(self) -> None:
        self.assertTrue(
            _url_date_mismatch(
                "https://www.theguardian.com/sport/2026/dec/29/match-report",
                "2026-12-30",
            )
        )
        self.assertFalse(
            _url_date_mismatch(
                "https://www.theguardian.com/sport/2026/dec/30/match-report",
                "2026-12-30",
            )
        )

    def test_public_view_hides_answers_topics_and_sources(self) -> None:
        sample = json.loads((ROOT / "examples" / "sample_puzzle.json").read_text(encoding="utf-8"))
        pub = make_public_view(sample)
        for row in pub.masked_grid:
            self.assertRegex(row, r"^[#_]{9}$")
        for c in pub.clues:
            self.assertFalse(hasattr(c, "answer"))
            self.assertFalse(hasattr(c, "topic"))
            self.assertFalse(hasattr(c, "source"))

    def test_generated_puzzles_valid_and_disjoint_dates(self) -> None:
        train_files = sorted((ROOT / "output" / "training").glob("round-*.json"))
        final_files = sorted((ROOT / "output" / "final").glob("final-*.json"))
        self.assertEqual(len(train_files), 5)
        self.assertEqual(len(final_files), 3)

        train_dates = set()
        final_dates = set()
        for f in train_files:
            data = json.loads(f.read_text(encoding="utf-8"))
            self.assertEqual(check_puzzle.check(data), [], f"{f} failed check_puzzle.py")
            train_dates.add(data["news_date"])
        for f in final_files:
            data = json.loads(f.read_text(encoding="utf-8"))
            self.assertEqual(check_puzzle.check(data), [], f"{f} failed check_puzzle.py")
            final_dates.add(data["news_date"])

        self.assertEqual(len(train_dates), 5)
        self.assertEqual(len(final_dates), 3)
        self.assertEqual(train_dates & final_dates, set())


if __name__ == "__main__":
    unittest.main()
