"""Unit and mock-LLM integration tests for the daily-news crossword engine."""
from __future__ import annotations

import io
import json
import os
import tempfile
import unittest
import urllib.error
from pathlib import Path
from typing import Any, Dict, List, Tuple
from unittest import mock

import check_puzzle
from news_crossword.creator import (
    CREATOR_SYSTEM_PROMPT,
    EDITORIAL_POLISH_SYSTEM_PROMPT,
    _audit_beat_deep_giveaways,
    _clean_clue_text,
    _polish_placed_clues,
    _verify_candidates,
    create_puzzle,
)
from news_crossword.grid_builder import compute_grid_numbering, is_connected
from news_crossword.improver import (
    _damp_count_update,
    compute_round_diagnostics,
    reflect_and_update_policy,
    run_final_evaluation,
    run_training_loop,
)
from news_crossword.llm_client import LLMClient, extract_json_object
from news_crossword.models import (
    ARTICLE_BODY_MAX_CHARS,
    ClueCandidate,
    CreatorPolicy,
    NewsArticle,
    PlacedWord,
    TIERS,
)
from news_crossword.news_fetcher import (
    _is_promo_url,
    _url_date_mismatch,
    normalize_article_topic,
    select_daily_edition,
)
from news_crossword.player import (
    _matches_pattern,
    build_persona_news_digest,
    make_public_view,
    simulate_all_personas,
)
from news_crossword.validation import contains_answer_leak, is_clean_answer, is_clean_clue, word_in_text

ROOT = Path(__file__).resolve().parent.parent


class FakeLLMClient:
    """Deterministic in-memory mock LLM for offline unit/integration testing."""

    def __init__(self, answers_by_persona: Dict[str, Dict[str, str]] | None = None) -> None:
        self.calls: List[str] = []
        self.answers_by_persona = answers_by_persona or {}
        self.used_models: Dict[str, Dict[str, int]] = {"creator": {"mock:creator": 1}, "player": {}, "optimizer": {}}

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
            if "CLUES TO AUDIT:" in user_prompt:
                return {"guesses": []}
            if "Review and polish these 8" in user_prompt:
                return {"clues": []}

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
            if a_texts:
                first_id = next(iter(a_texts))
                cands.append({"article_id": first_id, "answer": "ZEBRA", "clue": "Striped mammal nowhere in the news", "tier": "bridge", "is_proper_noun": False, "quality_score": 0.99})
                cands.append({"article_id": first_id, "answer": "WICKET", "clue": "Last-ball wicket sealing victory", "tier": "headline_accessible", "is_proper_noun": False, "quality_score": 0.99})
            return {"candidates": cands}
        if role == "player":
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
                "clue_specificity": 0.50,
                "crossing_weight": 0.80,
                "max_proper_nouns": 3,
                "editorial_guidelines": [
                    "Keep clues crisp and concise.",
                    "Anchor beat-deep clues strictly to article body facts absent from headlines.",
                    "Choose vivid, recognizable single-word answers.",
                ],
            }
        return {}


def _synthetic_articles(news_date: str = "2026-06-15") -> List[NewsArticle]:
    y, m, d = news_date.split("-")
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
            description=desc,
            url=f"https://example.com/{topic}/{y}/{m}/{d}/story-{i}",
            published_date=news_date,
            topic=topic,
            source_name="TestNews",
        )
        for i, (topic, t, desc) in enumerate(rows, start=1)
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
            client = LLMClient(load_env=False)
            self.assertEqual(client.endpoints["creator"].provider, "openrouter")
            self.assertEqual(client.endpoints["creator"].model, "prime-intellect/intellect-4:free")
            self.assertEqual(client.endpoints["player"].provider, "gemini")
            self.assertEqual(client.endpoints["player"].model, "gemini-3.5-flash-lite")
            self.assertEqual(client.endpoints["optimizer"].provider, "openrouter")
            desc = client.describe()
            self.assertEqual(desc["provider"], "openrouter+gemini")

    def test_llm_client_429_circuit_breaker(self) -> None:
        env = {
            "GEMINI_API_KEY": "fake-gem-key",
            "LLM_PROVIDER": "gemini",
            "LLM_CREATOR_MODEL": "gemini-3-flash-preview",
            "LLM_CREATOR_FALLBACK_MODELS": "gemini:gemini-3.5-flash-lite",
        }
        called_models: List[str] = []

        def fake_dispatch(self_client: Any, role: str, endpoint: Any, *args: Any, **kwargs: Any) -> Any:
            called_models.append(endpoint.model)
            if endpoint.model == "gemini-3-flash-preview":
                raise urllib.error.HTTPError(
                    url="https://example.com",
                    code=429,
                    msg="Too Many Requests",
                    hdrs={},
                    fp=io.BytesIO(b"quota exceeded"),
                )
            return '{"ok": true}', 10, 5

        with mock.patch.dict(os.environ, env, clear=True):
            client = LLMClient(load_env=False)
            with mock.patch.object(LLMClient, "_dispatch", fake_dispatch), mock.patch("time.sleep", return_value=None):
                res1 = client.generate_json("creator", "sys", "usr")
                res2 = client.generate_json("creator", "sys", "usr")
        self.assertEqual(res1, {"ok": True})
        self.assertEqual(res2, {"ok": True})
        # First call tried primary 3 times then fell back; second call skipped exhausted primary immediately!
        self.assertEqual(called_models.count("gemini-3-flash-preview"), 3)
        self.assertEqual(called_models.count("gemini-3.5-flash-lite"), 2)

    def test_multi_key_round_robin_and_429_failover(self) -> None:
        env = {
            "GEMINI_API_KEY": "key-alpha",
            "GEMINI_API_KEYS": "key-alpha,key-beta, key-gamma",
            "GEMINI_API_KEY_2": "key-delta",
            "GEMINI_API_KEY_1": "key-beta",  # duplicate should be deduplicated
            "LLM_PROVIDER": "gemini",
            "LLM_CREATOR_MODEL": "gemini-3-flash-preview",
            "LLM_CREATOR_FALLBACK_MODELS": "gemini:gemini-3.5-flash-lite",
        }
        seen_keys: List[str] = []

        def ok_dispatch(self_client: Any, role: str, endpoint: Any, *args: Any, **kwargs: Any) -> Any:
            seen_keys.append(endpoint.api_key)
            return '{"ok": true}', 5, 5

        with mock.patch.dict(os.environ, env, clear=True):
            client = LLMClient(load_env=False)
            desc = client.describe()
            self.assertEqual(desc["api_keys"], "gemini=4")
            # Ensure actual secrets never leak into describe()
            for secret in ("key-alpha", "key-beta", "key-gamma", "key-delta"):
                self.assertNotIn(secret, json.dumps(desc))

            with mock.patch.object(LLMClient, "_dispatch", ok_dispatch):
                for _ in range(6):
                    self.assertEqual(client.generate_json("creator", "sys", "usr"), {"ok": True})

        self.assertEqual(
            seen_keys,
            ["key-alpha", "key-beta", "key-gamma", "key-delta", "key-alpha", "key-beta"],
        )
        self.assertEqual(client.key_usage["gemini"], {1: 2, 2: 2, 3: 1, 4: 1})

        # Now test zero-sleep instant failover when key-alpha hits HTTP 429 and key-beta hits daily quota
        failover_calls: List[Tuple[str, str]] = []
        sleep_calls: List[float] = []

        def flaky_dispatch(self_client: Any, role: str, endpoint: Any, *args: Any, **kwargs: Any) -> Any:
            failover_calls.append((endpoint.model, endpoint.api_key))
            if endpoint.model == "gemini-3-flash-preview" and endpoint.api_key == "key-alpha":
                raise urllib.error.HTTPError(
                    url="https://example.com",
                    code=429,
                    msg="Too Many Requests",
                    hdrs={},
                    fp=io.BytesIO(b"rate limit exceeded"),
                )
            if endpoint.model == "gemini-3-flash-preview" and endpoint.api_key == "key-beta":
                raise urllib.error.HTTPError(
                    url="https://example.com",
                    code=429,
                    msg="Too Many Requests",
                    hdrs={},
                    fp=io.BytesIO(b"GenerateRequestsPerDayPerProjectPerModel exhausted"),
                )
            return '{"ok": true}', 5, 5

        with mock.patch.dict(os.environ, env, clear=True):
            client2 = LLMClient(load_env=False)
            with (
                mock.patch.object(LLMClient, "_dispatch", flaky_dispatch),
                mock.patch("time.sleep", side_effect=lambda s: sleep_calls.append(s)),
            ):
                # Call 1: key-alpha 429 -> key-beta daily 429 -> key-gamma succeeds with ZERO sleeps!
                self.assertEqual(client2.generate_json("creator", "sys", "usr"), {"ok": True})
                # Call 2: next round-robin is key-delta -> succeeds immediately
                self.assertEqual(client2.generate_json("creator", "sys", "usr"), {"ok": True})
                # Call 3: key-alpha is cooling down, key-beta is exhausted -> skips both to key-gamma!
                self.assertEqual(client2.generate_json("creator", "sys", "usr"), {"ok": True})

        self.assertEqual(sleep_calls, [])
        self.assertEqual(
            failover_calls,
            [
                ("gemini-3-flash-preview", "key-alpha"),
                ("gemini-3-flash-preview", "key-beta"),
                ("gemini-3-flash-preview", "key-gamma"),
                ("gemini-3-flash-preview", "key-delta"),
                ("gemini-3-flash-preview", "key-gamma"),
            ],
        )

    def test_multi_key_round_robin_is_provider_agnostic(self) -> None:
        # Verify OpenRouter, OpenAI, Anthropic, and Groq all support multi-key round-robin & 402/429 failover
        for prov, plural_var, single_var in (
            ("openrouter", "OPENROUTER_API_KEYS", "OPENROUTER_API_KEY"),
            ("openai", "OPENAI_API_KEYS", "OPENAI_API_KEY"),
            ("anthropic", "ANTHROPIC_API_KEYS", "ANTHROPIC_API_KEY"),
            ("groq", "GROQ_API_KEYS", "GROQ_API_KEY"),
        ):
            env = {
                "LLM_PROVIDER": prov,
                single_var: f"{prov}-k1",
                plural_var: f"{prov}-k1,{prov}-k2,{prov}-k3",
            }
            seen: List[str] = []

            def dispatch_stub(self_client: Any, role: str, endpoint: Any, *args: Any, **kwargs: Any) -> Any:
                seen.append(endpoint.api_key)
                if endpoint.api_key.endswith("-k1"):
                    raise urllib.error.HTTPError(
                        url="https://example.com",
                        code=402 if prov == "openrouter" else 429,
                        msg="Limit",
                        hdrs={},
                        fp=io.BytesIO(b"insufficient_quota"),
                    )
                return '{"ok": true}', 4, 4

            with mock.patch.dict(os.environ, env, clear=True):
                client = LLMClient(load_env=False)
                self.assertEqual(client.describe()["api_keys"], f"{prov}=3")
                with mock.patch.object(LLMClient, "_dispatch", dispatch_stub), mock.patch("time.sleep", return_value=None):
                    self.assertEqual(client.generate_json("creator", "sys", "usr"), {"ok": True})
                    self.assertEqual(client.generate_json("player", "sys", "usr"), {"ok": True})
                    self.assertEqual(client.generate_json("optimizer", "sys", "usr"), {"ok": True})
            # k1 failed over immediately to k2, then rotated k3 -> k2 (skipping dead/exhausted k1)
            self.assertEqual(seen, [f"{prov}-k1", f"{prov}-k2", f"{prov}-k3", f"{prov}-k2"])

    def test_validation_guards(self) -> None:
        self.assertTrue(contains_answer_leak("Global internet outage", "NET"))
        self.assertTrue(contains_answer_leak("Fine tuning the engine", "NET"))
        self.assertFalse(is_clean_clue("In today's news: Something ___ happened", "GOAL"))
        self.assertFalse(is_clean_clue("Truncated snippet...", "GOAL"))
        self.assertFalse(is_clean_clue("Processing power possessed by AI models per the article body", "COMPUTE"))
        self.assertFalse(is_clean_clue("Detail described in the article body today", "MERGER"))
        self.assertFalse(is_clean_clue("Second word of the reviewer's surname behind the column", "SMITH"))
        self.assertTrue(is_clean_clue("Last-ball dismissal sealing a one-run win", "WICKET"))
        self.assertTrue(word_in_text("WICKET", "Last-ball wicket seals win"))
        self.assertFalse(word_in_text("NET", "Internet outage hits region"))
        self.assertTrue(is_clean_answer("MERGER"))
        self.assertFalse(is_clean_answer("UNABLE"))
        # Preserve trailing title quotes while stripping balanced outer quotes
        self.assertEqual(_clean_clue_text('French farewell bid by "Emily in Paris"'), 'French farewell bid by "Emily in Paris"')
        self.assertEqual(_clean_clue_text('"Wrapped outer quote clue"'), "Wrapped outer quote clue")

    def test_url_date_and_topic_normalization(self) -> None:
        self.assertTrue(_url_date_mismatch("https://example.com/sport/2026/jun/14/match", "2026-06-15"))
        self.assertFalse(_url_date_mismatch("https://example.com/sport/2026/jun/15/match", "2026-06-15"))
        self.assertTrue(_is_promo_url("https://www.bbc.co.uk/iplayer/episode/m0000001?at_medium=display_ad"))
        sport_from_world = NewsArticle(
            title="National team wins dramatic cricket test match",
            description="Cricket highlights...",
            url="https://example.com/world/2026/jun/15/cricket-win",
            published_date="2026-06-15",
            topic="current_affairs",
        )
        self.assertEqual(normalize_article_topic(sport_from_world), "sports")
        concert_in_sports = NewsArticle(
            title="Singer performs award-winning album with a live orchestra",
            description="Live concert coverage",
            url="https://example.com/news/concert-live",
            published_date="2026-06-15",
            topic="sports",
        )
        self.assertEqual(normalize_article_topic(concert_in_sports), "entertainment")
        film_url = NewsArticle(
            title="Director unveils festival premiere",
            description="Festival coverage...",
            url="https://example.com/film/2026/jun/15/festival-premiere",
            published_date="2026-06-15",
            topic="current_affairs",
        )
        self.assertEqual(normalize_article_topic(film_url), "entertainment")
        tech_in_ent = NewsArticle(
            title="OpenAI unveils next semiconductor partnership amid tariff talks",
            description="Business and tech news...",
            url="https://example.com/technology/2026/jun/15/chip-deal",
            published_date="2026-06-15",
            topic="entertainment",
        )
        self.assertEqual(normalize_article_topic(tech_in_ent), "current_affairs")

    def test_beat_deep_strictly_rejects_headline_words_and_truncation_blindspots(self) -> None:
        art = NewsArticle(
            title="Oil prices surge amid regional tensions",
            description=("A" * 160) + " Analysts cited sanctions as the primary driver. " + ("B" * 400) + " FARWORD",
            url="https://example.com/business/2026/06/15/oil",
            published_date="2026-06-15",
            topic="current_affairs",
            article_id="A01",
        )
        raw = [
            {"article_id": "A01", "answer": "PRICES", "clue": "Market costs surging amid tensions", "tier": "beat_deep", "quality_score": 0.9},
            {"article_id": "A01", "answer": "SANCTIONS", "clue": "Economic measures cited by analysts", "tier": "beat_deep", "quality_score": 0.9},
            {"article_id": "A01", "answer": "FARWORD", "clue": "Word appearing past the shared body window", "tier": "beat_deep", "quality_score": 0.9},
        ]
        cands = {c.answer: c for c in _verify_candidates(raw, {"A01": art})}
        self.assertEqual(cands["PRICES"].tier, "bridge")
        self.assertEqual(cands["SANCTIONS"].tier, "beat_deep")
        self.assertNotIn("FARWORD", cands)
        self.assertGreaterEqual(ARTICLE_BODY_MAX_CHARS, 500)

    def test_creator_giveaway_audit_and_polish(self) -> None:
        arts = _synthetic_articles("2026-06-15")
        cands = [
            ClueCandidate(
                answer="MEDAL",
                clue="Olympic prize awarded to top finishers",
                topic="sports",
                article=arts[1],
                tier="beat_deep",
                in_headline=False,
            ),
            ClueCandidate(
                answer="LISBON",
                clue="European capital where the thriller was filmed",
                topic="entertainment",
                article=arts[4],
                tier="beat_deep",
                in_headline=False,
            ),
        ]

        class AuditMockLLM:
            def generate_json(self, role: str, system_prompt: str, user_prompt: str, **kwargs: Any) -> Any:
                if "CLUES TO AUDIT:" in user_prompt:
                    # Easily guesses dictionary giveaway MEDAL, cannot guess body-only LISBON
                    return {"guesses": [{"idx": 0, "guess": "MEDAL"}, {"idx": 1, "guess": ""}]}
                return {
                    "clues": [
                        {"id": "1A", "clue": "Clean crisp polished clue for the entry"},
                        {"id": "2D", "clue": "Bad meta clue per the article body"},
                    ]
                }

        audited = _audit_beat_deep_giveaways(cands, arts, AuditMockLLM())  # type: ignore[arg-type]
        self.assertEqual(audited[0].tier, "bridge")  # giveaway demoted
        self.assertEqual(audited[1].tier, "beat_deep")  # true body-only preserved

        placed = [
            PlacedWord(id="1A", direction="across", row=1, col=1, answer="WICKET", clue="Original first clue", topic="sports", source=arts[0].to_cache_dict()),
            PlacedWord(id="2D", direction="down", row=1, col=1, answer="MERGER", clue="Original second clue", topic="current_affairs", source=arts[7].to_cache_dict()),
        ]
        polished = _polish_placed_clues(placed, arts, AuditMockLLM())  # type: ignore[arg-type]
        self.assertEqual(polished[0].clue, "Clean crisp polished clue for the entry")
        # Meta-phrasing rewrite must be rejected by is_clean_clue, preserving original clue
        self.assertEqual(polished[1].clue, "Original second clue")

    def test_player_multi_wave_crossing_and_pattern_enforcement(self) -> None:
        self.assertTrue(_matches_pattern("WICKET", "W_C___"))
        self.assertFalse(_matches_pattern("WINKS", "W_C___"))
        self.assertFalse(_matches_pattern("WALKER", "W_C___"))

        sample = json.loads((ROOT / "examples" / "sample_puzzle.json").read_text(encoding="utf-8"))
        arts = _synthetic_articles(sample["news_date"])
        truth = {w["id"]: w["answer"] for w in sample["words"]}
        first_id, second_id = sample["words"][0]["id"], sample["words"][1]["id"]
        wave_counts: Dict[str, int] = {}

        class MultiWaveMockLLM:
            def generate_json(self, role: str, system_prompt: str, user_prompt: str, **kwargs: Any) -> Any:
                who = user_prompt.splitlines()[0]
                wave_counts[who] = wave_counts.get(who, 0) + 1
                w = wave_counts[who]
                rem_ids = [
                    line.strip().split()[1]
                    for line in user_prompt.splitlines()
                    if line.strip().startswith("- ") and "letters, pattern:" in line
                ]
                if w == 1:
                    # Submit 1 correct word + 1 wrong-length draft that should be deferred to wave 2
                    return {
                        "attempts": [
                            {"word": first_id, "guess": truth[first_id]},
                            {"word": second_id, "guess": "TOOLONGGUESS"},
                        ]
                    }
                if w == 2:
                    # Verify deferral note appeared on second_id, now submit correct second_id
                    self.saw_note = "did not match visible pattern" in user_prompt
                    return {"attempts": [{"word": second_id, "guess": truth[second_id]}]}
                # Final wave: submit an explicit wrong-length guess on first remaining word (must NOT be wiped to "")
                out = []
                for idx, wid in enumerate(rem_ids):
                    out.append({"word": wid, "guess": "WRONGLEN" if idx == 0 else truth[wid]})
                return {"attempts": out}

        mock_llm = MultiWaveMockLLM()
        plays = simulate_all_personas(sample, arts, llm=mock_llm, parallel=False)  # type: ignore[arg-type]
        self.assertTrue(getattr(mock_llm, "saw_note", False))
        # Verify wrong-length guess on final wave was preserved verbatim rather than silently blanked to ""
        sports_guesses = [a["guess"] for a in plays[0]["attempts"]]
        self.assertIn("WRONGLEN", sports_guesses)
        sample_copy = dict(sample)
        sample_copy["plays"] = plays
        self.assertEqual(check_puzzle.check(sample_copy), [])

    def test_optimizer_damping_prevents_bang_bang_tier_swings(self) -> None:
        old = {"headline_accessible": 1, "bridge": 4, "beat_deep": 3}
        proposed = {"headline_accessible": 5, "bridge": 2, "beat_deep": 1}
        damped = _damp_count_update(
            old,
            proposed,
            TIERS,
            max_moved_slots=1,
            bounds={"headline_accessible": (1, 5), "bridge": (1, 5), "beat_deep": (1, 3)},
        )
        self.assertEqual(sum(damped.values()), 8)
        self.assertEqual(sum(abs(damped[k] - old[k]) for k in TIERS) // 2, 1)
        self.assertEqual(damped["headline_accessible"], 2)  # moved by at most 1 slot, not 4!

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

    def test_full_training_loop_and_final_evaluation_offline(self) -> None:
        train_dates = ["2026-06-15", "2026-06-16"]
        final_dates = ["2026-06-17"]
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            cache_dir = tmp_path / "cache"
            cache_dir.mkdir()
            for d in train_dates + final_dates:
                arts = _synthetic_articles(d)
                (cache_dir / f"{d}.json").write_text(
                    json.dumps([a.to_cache_dict() for a in arts]), encoding="utf-8"
                )
            fake_llm = FakeLLMClient()
            policy = run_training_loop(
                dates=train_dates,
                output_dir=tmp_path / "training",
                state_path=tmp_path / "creator_state.json",
                log_path=tmp_path / "improvement_log.md",
                cache_dir=cache_dir,
                llm=fake_llm,  # type: ignore[arg-type]
                verbose=False,
            )
            self.assertEqual(policy.round_num, 2)
            self.assertEqual(len(policy.history), 2)
            log_text = (tmp_path / "improvement_log.md").read_text(encoding="utf-8")
            self.assertIn("Round 1 — 2026-06-15", log_text)
            self.assertIn("Round 2 — 2026-06-16", log_text)

            final_files = run_final_evaluation(
                dates=final_dates,
                output_dir=tmp_path / "final",
                state_path=tmp_path / "creator_state.json",
                cache_dir=cache_dir,
                llm=fake_llm,  # type: ignore[arg-type]
                verbose=False,
            )
            self.assertEqual(len(final_files), 1)
            final_data = json.loads(final_files[0].read_text(encoding="utf-8"))
            self.assertEqual(check_puzzle.check(final_data), [])

    def test_prompts_have_no_held_out_leakage(self) -> None:
        combined_prompts = (CREATOR_SYSTEM_PROMPT + "\n" + EDITORIAL_POLISH_SYSTEM_PROMPT).lower()
        # Guard against regression: no named entities or clue phrases from the 2026-12-28..30 held-out final dates
        for forbidden in ("chiesa", "umber finch", "fleming", "havana", "bayer", "raúl castro", "forecast 2026", "tyres"):
            self.assertNotIn(forbidden, combined_prompts)

    def test_generated_output_files_and_state_consistency(self) -> None:
        train_files = sorted((ROOT / "output" / "training").glob("round-*.json"))
        final_files = sorted((ROOT / "output" / "final").glob("final-*.json"))
        if not train_files or not final_files:
            return
        self.assertEqual(len(train_files), 5)
        self.assertEqual(len(final_files), 3)
        train_dates, final_dates = set(), set()
        train_scores: List[Dict[str, int]] = []
        for f in train_files:
            data = json.loads(f.read_text(encoding="utf-8"))
            self.assertEqual(check_puzzle.check(data), [], f"{f} failed check_puzzle.py")
            train_dates.add(data["news_date"])
            train_scores.append({p["persona"]: p["words_solved"] for p in data["plays"]})
        for f in final_files:
            data = json.loads(f.read_text(encoding="utf-8"))
            self.assertEqual(check_puzzle.check(data), [], f"{f} failed check_puzzle.py")
            final_dates.add(data["news_date"])
        self.assertEqual(len(train_dates), 5)
        self.assertEqual(len(final_dates), 3)
        self.assertEqual(train_dates & final_dates, set())

        # Verify creator_state.json and improvement_log.md match output/training/round-*.json
        state_path = ROOT / "creator_state.json"
        log_path = ROOT / "improvement_log.md"
        if state_path.exists() and log_path.exists():
            state = json.loads(state_path.read_text(encoding="utf-8"))
            log_md = log_path.read_text(encoding="utf-8")
            self.assertEqual(len(state.get("history", [])), 5)
            for idx, (rec, actual_scores) in enumerate(zip(state["history"], train_scores), start=1):
                self.assertEqual(rec["round"], idx)
                self.assertEqual(rec["scores"], actual_scores)
                self.assertIn(f"## Round {idx} — {rec['news_date']}", log_md)


if __name__ == "__main__":
    unittest.main()
