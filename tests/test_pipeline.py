"""Unit and mock-LLM integration tests for the daily-news crossword engine."""
from __future__ import annotations

import json
import random
import tempfile
import unittest
from pathlib import Path
from typing import Any, Dict, List

import check_puzzle
from news_crossword.creator import _verify_candidates, create_puzzle
from news_crossword.grid_builder import compute_grid_numbering, is_connected, solve_crossword
from news_crossword.improver import _damp_count_update, compute_round_diagnostics, reflect_and_update_policy
from news_crossword.llm_client import LLMClient, extract_json_object
from news_crossword.models import ARTICLE_BODY_MAX_CHARS, ClueCandidate, CreatorPolicy, NewsArticle, TIERS, TOPICS
from news_crossword.news_fetcher import _is_promo_url, _url_date_mismatch, normalize_article_topic, select_daily_edition
from news_crossword.player import build_persona_news_digest, make_public_view, simulate_all_personas
from news_crossword.validation import contains_answer_leak, is_clean_answer, is_clean_clue, word_in_text

ROOT = Path(__file__).resolve().parent.parent


class FakeLLMClient:
    """Deterministic in-memory mock LLM for offline unit/integration testing."""

    def __init__(self, answers_by_persona: Dict[str, Dict[str, str]] | None = None) -> None:
        self.calls: List[str] = []
        self.answers_by_persona = answers_by_persona or {}

    def describe(self) -> Dict[str, str]:
        return {"provider": "mock", "creator_model": "mock", "player_model": "mock", "optimizer_model": "mock"}

    def generate_json(
        self,
        role: str,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.0,
        max_tokens: int = 4096,
    ) -> Any:
        self.calls.append(role)
        if role == "creator":
            # Map each synthetic answer to whichever Axx ID was assigned to its article
            ans_specs = [
                ("WICKET", "Last-ball dismissal sealing a thriller", "headline_accessible", 0.92),
                ("MEDAL", "First podium prize for teenage sprinter", "beat_deep", 0.90),
                ("TRAILER", "Two-minute preview setting a viewing mark", "headline_accessible", 0.91),
                ("ALBUM", "Surprise midnight drop with eleven tracks", "bridge", 0.89),
                ("ACTOR", "Performer stepping behind the camera", "beat_deep", 0.88),
                ("SINGER", "Vocalist adding five extra arena nights", "bridge", 0.87),
                ("BUDGET", "Annual spending plan boosting school funds", "headline_accessible", 0.93),
                ("MERGER", "Deal combining two rival air carriers", "beat_deep", 0.90),
                ("ORBIT", "Satellite path tracked by space monitors", "bridge", 0.85),
                ("STORM", "Coastal gale forcing ferry cancellations", "headline_accessible", 0.84),
            ]
            # Parse article blocks from prompt
            blocks = user_prompt.split("\n[A")
            a_texts: Dict[str, str] = {}
            for b in blocks[1:]:
                aid = "A" + b.split("]", 1)[0]
                a_texts[aid] = b.lower()
            cands = []
            for ans, clue, tier, q in ans_specs:
                matched_id = next((aid for aid, txt in a_texts.items() if ans.lower() in txt), None)
                if matched_id:
                    cands.append({
                        "article_id": matched_id,
                        "answer": ans,
                        "clue": clue,
                        "tier": tier,
                        "is_proper_noun": False,
                        "quality_score": q,
                    })
            # Also inject one hallucinated answer and one leaked clue to ensure Creator rejects them
            if a_texts:
                first_id = next(iter(a_texts))
                cands.append({"article_id": first_id, "answer": "ZEBRA", "clue": "Striped mammal nowhere in the news", "tier": "bridge", "is_proper_noun": False, "quality_score": 0.99})
                cands.append({"article_id": first_id, "answer": "WICKET", "clue": "Last-ball wicket sealing victory", "tier": "headline_accessible", "is_proper_noun": False, "quality_score": 0.99})
            return {"candidates": cands}
        if role == "player":
            # Parse all remaining clue IDs from prompt and submit wave attempts
            rem_ids = []
            for line in user_prompt.splitlines():
                if line.strip().startswith("- ") and "letters, pattern:" in line:
                    rem_ids.append(line.strip().split()[1])
            mapping: Dict[str, str] = {}
            for pname, mp in self.answers_by_persona.items():
                if pname.replace("_", " ").lower() in user_prompt.splitlines()[0].lower():
                    mapping = mp
                    break
            return {"attempts": [{"word": wid, "guess": mapping.get(wid, "")} for wid in rem_ids]}
        if role == "optimizer":
            return {
                "diagnosis": "All personas struggled on other-topic slots.",
                "hypothesis": "Shift slots to core beats and increase crossing density.",
                "topic_targets": {"sports": 2, "entertainment": 3, "current_affairs": 3, "other": 0},
                "tier_targets": {"headline_accessible": 3, "bridge": 2, "beat_deep": 3},
                "clue_specificity": 0.6,
                "crossing_weight": 0.8,
                "max_proper_nouns": 2,
                "editorial_guidelines": [
                    "Keep clues crisp and concise.",
                    "Anchor beat-deep clues strictly to article body facts absent from headlines.",
                    "Choose vivid, recognizable single-word answers.",
                    "Never leak the answer or any substring in the clue.",
                ],
            }
        return {}


def _synthetic_articles(news_date: str = "2026-12-30") -> List[NewsArticle]:
    rows = [
        ("sports", "Last-ball wicket seals one-run win", "A dramatic final over ended with a decisive wicket off the final delivery to clinch the test match by one run in front of a packed crowd."),
        ("sports", "Teenage sprinter stuns field in finals", "The seventeen-year-old runner surged past veterans in the closing meters to claim her first gold medal on the international circuit."),
        ("entertainment", "Space drama trailer breaks viewing record", "The two-minute trailer for the sci-fi epic drew over eighty million views within twenty-four hours across streaming platforms."),
        ("entertainment", "Band drops surprise album at midnight", "Fans woke to an unannounced eleven-track album recorded secretly over the autumn with orchestral arrangements."),
        ("entertainment", "Veteran star makes directing debut", "After two decades on screen, the award-winning actor stepped behind the camera to helm an independent thriller set in Lisbon."),
        ("entertainment", "Pop headliner extends stadium tour", "Following instant sell-outs across Europe, the Grammy-winning singer added five extra arena dates for the spring schedule."),
        ("current_affairs", "City budget raises school funding", "Lawmakers approved an annual budget expanding classroom grants and transit maintenance while holding property tax rates steady."),
        ("current_affairs", "Rival airlines agree historic deal", "Regulators will review a proposed merger combining two major carriers into a single domestic network serving forty hubs."),
        ("other", "Telescope tracks new comet path", "Astronomers calculated a steep elliptical orbit carrying the icy visitor past the inner planets before returning to deep space."),
        ("other", "Winter storm halts coastal ferries", "Forecasters warned that a fast-moving storm would bring heavy rain and gale-force gusts along southern ports overnight."),
    ]
    arts = [
        NewsArticle(
            title=t,
            description=d,
            url=f"https://example.com/{topic}/2026/12/30/story-{i}",
            published_date=news_date,
            topic=topic,
            source_name="TestNews",
        )
        for i, (topic, t, d) in enumerate(rows, start=1)
    ]
    return select_daily_edition(arts)


class CrosswordEngineTests(unittest.TestCase):
    def test_sample_puzzle_passes_validator(self) -> None:
        sample = json.loads((ROOT / "examples" / "sample_puzzle.json").read_text(encoding="utf-8"))
        self.assertEqual(check_puzzle.check(sample), [])

    def test_json_extractor(self) -> None:
        self.assertEqual(extract_json_object('```json\n{"a": 1}\n```'), {"a": 1})
        self.assertEqual(extract_json_object('Result: {"word": "1A", "guess": "GOAL"} done'), {"word": "1A", "guess": "GOAL"})
        malformed_attempts = '{"attempts": [{"word": "7A", "movies", "guess": "FILMS"}, {"word": "2A", "guess": ""}]}'
        self.assertEqual(
            extract_json_object(malformed_attempts),
            {"attempts": [{"word": "7A", "guess": "FILMS"}, {"word": "2A", "guess": ""}]},
        )

    def test_per_role_multi_provider_routing(self) -> None:
        import os
        from unittest import mock

        env = {
            "GEMINI_API_KEY": "fake-gem-key",
            "OPENROUTER_API_KEY": "fake-or-key",
            "LLM_CREATOR_PROVIDER": "openrouter",
            "LLM_CREATOR_MODEL": "prime-intellect/intellect-4:free",
            "LLM_OPTIMIZER_PROVIDER": "openrouter",
            "LLM_OPTIMIZER_MODEL": "prime-intellect/intellect-4:free",
            "LLM_PLAYER_PROVIDER": "gemini",
            "LLM_PLAYER_MODEL": "gemini-3.5-flash-lite",
        }
        with mock.patch.dict(os.environ, env, clear=True):
            client = LLMClient()
            self.assertEqual(client.endpoints["creator"].provider, "openrouter")
            self.assertEqual(client.endpoints["creator"].model, "prime-intellect/intellect-4:free")
            self.assertEqual(client.endpoints["player"].provider, "gemini")
            self.assertEqual(client.endpoints["player"].model, "gemini-3.5-flash-lite")
            self.assertEqual(client.endpoints["optimizer"].provider, "openrouter")
            desc = client.describe()
            self.assertEqual(desc["provider"], "openrouter+gemini")

    def test_validation_guards(self) -> None:
        self.assertTrue(contains_answer_leak("Global internet outage", "NET"))
        self.assertTrue(contains_answer_leak("Fine tuning the engine", "NET"))
        self.assertFalse(is_clean_clue("In today's news: Something ___ happened", "GOAL"))
        self.assertFalse(is_clean_clue("Truncated snippet...", "GOAL"))
        self.assertTrue(is_clean_clue("Last-ball dismissal sealing a one-run win", "WICKET"))
        self.assertTrue(word_in_text("WICKET", "Last-ball wicket seals win"))
        self.assertFalse(word_in_text("NET", "Internet outage hits region"))
        self.assertTrue(is_clean_answer("MERGER"))
        self.assertFalse(is_clean_answer("UNABLE"))

    def test_url_date_and_topic_normalization(self) -> None:
        self.assertTrue(_url_date_mismatch("https://www.theguardian.com/sport/2026/dec/29/match", "2026-12-30"))
        self.assertFalse(_url_date_mismatch("https://www.theguardian.com/sport/2026/dec/30/match", "2026-12-30"))
        self.assertTrue(_is_promo_url("https://www.bbc.co.uk/iplayer/episode/m0035zls?at_medium=display_ad"))
        moto = NewsArticle(
            title="South African spinners taking motorsport to new heights",
            description="Motorsport stars...",
            url="https://www.theguardian.com/world/2026/dec/28/south-africa-spinning-motorsport",
            published_date="2026-12-28",
            topic="current_affairs",
        )
        self.assertEqual(normalize_article_topic(moto), "sports")
        raye = NewsArticle(
            title="RAYE performs her Mercury Prize-winning album with a live orchestra",
            description="RAYE live at the Royal Albert Hall",
            url="https://www.bbc.co.uk/news/entertainment/raye-live",
            published_date="2026-12-23",
            topic="sports",
        )
        self.assertEqual(normalize_article_topic(raye), "entertainment")
        bollywood = NewsArticle(
            title="Scene cut from Bollywood blockbuster after protests",
            description="A scene was cut...",
            url="https://www.theguardian.com/film/2026/dec/27/scene-cut-bollywood",
            published_date="2026-12-27",
            topic="current_affairs",
        )
        self.assertEqual(normalize_article_topic(bollywood), "entertainment")

    def test_beat_deep_strictly_rejects_headline_words_and_truncation_blindspots(self) -> None:
        art = NewsArticle(
            title="Oil prices surge amid Iran tensions",
            description=("A" * 160) + " Analysts cited sanctions as the primary driver. " + ("B" * 400) + " FARWORD",
            url="https://example.com/business/2026/12/30/oil",
            published_date="2026-12-30",
            topic="current_affairs",
            article_id="A01",
        )
        raw = [
            {"article_id": "A01", "answer": "IRAN", "clue": "Middle Eastern nation in oil tensions", "tier": "beat_deep", "quality_score": 0.9},
            {"article_id": "A01", "answer": "SANCTIONS", "clue": "Economic measures cited by analysts", "tier": "beat_deep", "quality_score": 0.9},
            {"article_id": "A01", "answer": "FARWORD", "clue": "Word appearing past the shared body window", "tier": "beat_deep", "quality_score": 0.9},
        ]
        cands = {c.answer: c for c in _verify_candidates(raw, {"A01": art})}
        # IRAN is in headline -> must be demoted from beat_deep to bridge
        self.assertEqual(cands["IRAN"].tier, "bridge")
        # SANCTIONS is strictly body-only inside ARTICLE_BODY_MAX_CHARS -> stays beat_deep
        self.assertEqual(cands["SANCTIONS"].tier, "beat_deep")
        # Word past ARTICLE_BODY_MAX_CHARS is rejected so Player never faces invisible facts
        self.assertNotIn("FARWORD", cands)
        self.assertGreaterEqual(ARTICLE_BODY_MAX_CHARS, 500)

    def test_optimizer_damping_prevents_bang_bang_tier_swings(self) -> None:
        old = {"headline_accessible": 1, "bridge": 2, "beat_deep": 5}
        proposed = {"headline_accessible": 4, "bridge": 3, "beat_deep": 1}
        damped = _damp_count_update(
            old,
            proposed,
            TIERS,
            max_moved_slots=1,
            bounds={"headline_accessible": (1, 5), "bridge": (1, 5), "beat_deep": (1, 4)},
        )
        self.assertEqual(sum(damped.values()), 8)
        self.assertEqual(damped["beat_deep"], 4)  # moved by at most 1 slot, not 4!

    def test_persona_digest_enforces_exact_spec_reading_scope(self) -> None:
        arts = _synthetic_articles()
        for persona, own_body_snippet, other_body_snippet, other_headline in (
            ("sports_fan", "decisive wicket off the final delivery", "recorded secretly over the autumn", "Band drops surprise album at midnight"),
            ("entertainment_fan", "recorded secretly over the autumn", "decisive wicket off the final delivery", "Last-ball wicket seals one-run win"),
            ("current_affairs_fan", "expanding classroom grants", "decisive wicket off the final delivery", "Last-ball wicket seals one-run win"),
        ):
            digest = build_persona_news_digest(persona, arts)
            self.assertIn(own_body_snippet, digest, f"{persona} should see full articles in its beat")
            self.assertNotIn(other_body_snippet, digest, f"{persona} must NOT see body text of out-of-beat articles")
            self.assertIn(other_headline, digest, f"{persona} MUST see headlines of out-of-beat articles")

    def test_public_view_hides_answers_topics_and_sources(self) -> None:
        sample = json.loads((ROOT / "examples" / "sample_puzzle.json").read_text(encoding="utf-8"))
        pub = make_public_view(sample)
        for row in pub.masked_grid:
            self.assertRegex(row, r"^[#_]{9}$")
        for c in pub.clues:
            self.assertFalse(hasattr(c, "answer"))
            self.assertFalse(hasattr(c, "topic"))
            self.assertFalse(hasattr(c, "source"))

    def test_end_to_end_mock_creator_player_and_optimizer(self) -> None:
        arts = _synthetic_articles("2026-12-30")
        with tempfile.TemporaryDirectory() as tmp:
            cache_dir = Path(tmp)
            (cache_dir / "2026-12-30.json").write_text(
                json.dumps([a.to_cache_dict() for a in arts]), encoding="utf-8"
            )
            policy = CreatorPolicy(round_num=0).normalized()
            fake_llm = FakeLLMClient()
            puzzle, placed, edition = create_puzzle(
                news_date="2026-12-30",
                puzzle_id="round-1",
                policy=policy,
                llm=fake_llm,  # type: ignore[arg-type]
                cache_dir=cache_dir,
            )
            self.assertTrue(is_connected(puzzle["grid"]))  # type: ignore[arg-type]
            self.assertEqual(len(compute_grid_numbering(puzzle["grid"])), 8)  # type: ignore[arg-type]

            # Give mock personas realistic partial answers and verify give-up / validator rules
            truth = {w.id: w.answer for w in placed}
            wids = list(truth.keys())
            fake_llm.answers_by_persona = {
                "sports_fan": {wid: truth[wid] for wid in wids[:5]},
                "entertainment_fan": {wid: truth[wid] for wid in wids[:6]},
                "current_affairs_fan": {wid: truth[wid] for wid in wids[:5]},
            }
            puzzle["plays"] = simulate_all_personas(puzzle, edition, llm=fake_llm, parallel=False)  # type: ignore[arg-type]
            self.assertEqual(check_puzzle.check(puzzle), [])

            diag = compute_round_diagnostics(placed, puzzle["plays"])  # type: ignore[arg-type]
            self.assertEqual(diag["in_target_personas"], 3)

            new_policy, record, md = reflect_and_update_policy(
                round_num=1,
                news_date="2026-12-30",
                puzzle_id="round-1",
                placed_words=placed,
                plays=puzzle["plays"],  # type: ignore[arg-type]
                policy=policy,
                llm=fake_llm,  # type: ignore[arg-type]
            )
            self.assertEqual(sum(new_policy.topic_targets.values()), 8)
            self.assertEqual(sum(new_policy.tier_targets.values()), 8)
            self.assertIn("Round 1", md)
            self.assertEqual(record["round"], 1)

    def test_generated_output_files_if_present(self) -> None:
        train_files = sorted((ROOT / "output" / "training").glob("round-*.json"))
        final_files = sorted((ROOT / "output" / "final").glob("final-*.json"))
        if not train_files or not final_files:
            return
        self.assertEqual(len(train_files), 5)
        self.assertEqual(len(final_files), 3)
        train_dates, final_dates = set(), set()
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
