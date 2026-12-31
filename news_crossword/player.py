"""Stateless, answer-blind simulated crossword players (three fixed personas).

Personas:
- sports_fan: reads sports full coverage + headlines only for everything else; limit 3.
- entertainment_fan: reads films, music, and celebrity full coverage only; limit 4.
- current_affairs_fan: reads politics, business, and technology full coverage only; limit 6.

Personas NEVER see answers, topics, or source citations. They are stateless across
puzzles and never change across training rounds.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Dict, List, Set, Tuple

from .clue_generator import extract_pure_words, split_sentences
from .lexicon import GENERAL_LEXICON, STOPWORDS, content_tokens, normalize_token
from .models import GRID_SIZE, NewsArticle, PERSONA_LIMITS, PERSONA_ORDER


@dataclass(frozen=True)
class PublicClueView:
    id: str
    direction: str
    row: int      # 1-indexed
    col: int      # 1-indexed
    length: int
    clue: str


@dataclass(frozen=True)
class PublicPuzzleView:
    news_date: str
    masked_grid: List[str]  # '#' and '_' only — no answer letters
    clues: List[PublicClueView]


def make_public_view(puzzle: Dict[str, object]) -> PublicPuzzleView:
    """Strip answers, topics, and sources from a puzzle dict before handing to players."""
    masked_grid = [
        "".join("#" if ch == "#" else "_" for ch in row)
        for row in puzzle["grid"]  # type: ignore[index]
    ]
    clues = [
        PublicClueView(
            id=w["id"],
            direction=w["direction"],
            row=w["row"],
            col=w["col"],
            length=len(w["answer"]),
            clue=w["clue"],
        )
        for w in puzzle["words"]  # type: ignore[index]
    ]
    return PublicPuzzleView(
        news_date=str(puzzle["news_date"]),
        masked_grid=masked_grid,
        clues=clues,
    )


def _matches_pattern(word: str, pattern: str) -> bool:
    if len(word) != len(pattern):
        return False
    return all(p == "_" or p == ch for ch, p in zip(word, pattern))


class PersonaSolver:
    """Fixed, stateless crossword solver for one persona on one day's scoped news."""

    def __init__(self, name: str, articles: List[NewsArticle]) -> None:
        self.name = name
        self.miss_limit = PERSONA_LIMITS[name]
        self.scoped_units: List[Tuple[Set[str], List[str], bool, float]] = []
        self._lex_cues: Dict[str, Set[str]] = {
            w: set(cues) | content_tokens(gloss)
            for w, (gloss, cues) in GENERAL_LEXICON.items()
        }
        self._load_scoped_news(articles)

    def _load_scoped_news(self, articles: List[NewsArticle]) -> None:
        """Filter day's news strictly to this persona's reading scope."""
        for art in articles:
            if self.name == "sports_fan":
                if art.topic == "sports":
                    self._index_article_text(art.title, full_read=True, unit_weight=1.0)
                    for sent in split_sentences(art.description):
                        self._index_article_text(sent, full_read=True, unit_weight=1.0)
                    self._index_article_text(art.full_text, full_read=True, unit_weight=0.72)
                else:
                    # Reads headlines ONLY for non-sports coverage
                    self._index_article_text(art.title, full_read=False, unit_weight=1.0)
            elif self.name == "entertainment_fan":
                if art.topic == "entertainment":
                    self._index_article_text(art.title, full_read=True, unit_weight=1.0)
                    for sent in split_sentences(art.description):
                        self._index_article_text(sent, full_read=True, unit_weight=1.0)
                    self._index_article_text(art.full_text, full_read=True, unit_weight=0.72)
            elif self.name == "current_affairs_fan":
                if art.topic == "current_affairs":
                    self._index_article_text(art.title, full_read=True, unit_weight=1.0)
                    for sent in split_sentences(art.description):
                        self._index_article_text(sent, full_read=True, unit_weight=1.0)
                    self._index_article_text(art.full_text, full_read=True, unit_weight=0.72)

    def _index_article_text(self, text: str, full_read: bool, unit_weight: float = 1.0) -> None:
        if not text:
            return
        toks = content_tokens(text)
        cands = [
            w for w in extract_pure_words(text)
            if w.lower() not in STOPWORDS
        ]
        if cands and toks:
            self.scoped_units.append((toks, cands, full_read, unit_weight))

    def guess_clue(
        self,
        clue_view: PublicClueView,
        pattern: str,
        already_solved: Set[str],
    ) -> str:
        """Return uppercase guess (or '' to pass) using ONLY clue, pattern, and scoped news."""
        clue_toks = content_tokens(clue_view.clue)
        stripped_clue = re.sub(r"[^a-z]", "", clue_view.clue.lower())
        known_letters = sum(1 for ch in pattern if ch != "_")
        target_len = clue_view.length

        # Track best score per candidate word
        scores: Dict[str, float] = {}

        # 1. Score candidates from persona's scoped news reading
        for unit_toks, unit_cands, full_read, unit_weight in self.scoped_units:
            shared = clue_toks & unit_toks
            if not shared:
                continue
            min_shared = 2 if full_read else 3
            if len(shared) < min_shared:
                continue
            denom = max(3, min(len(clue_toks), len(unit_toks)))
            ctx_score = ((len(shared) / denom) + 0.12 * len(shared)) * unit_weight
            if not full_read:
                ctx_score *= 0.88

            for w in unit_cands:
                if len(w) != target_len or w in already_solved:
                    continue
                if w.lower() in stripped_clue or not _matches_pattern(w, pattern):
                    continue
                # Bonus if candidate is NOT in clue_toks (because it was the masked target!)
                w_norm = normalize_token(w)
                unseen_bonus = 0.20 if (w.lower() not in clue_toks and w_norm not in clue_toks) else -0.35
                # Additional disambiguation if candidate's lexicon cues match the clue
                lex_hits = len(clue_toks & self._lex_cues.get(w, set()))
                total = ctx_score + unseen_bonus + 0.18 * lex_hits + 0.15 * known_letters
                if total > scores.get(w, 0.0):
                    scores[w] = total

        # 2. Score general English / crossword vocabulary (independent of news reading)
        for w, lex_cues in self._lex_cues.items():
            if len(w) != target_len or w in already_solved:
                continue
            if w.lower() in stripped_clue or not _matches_pattern(w, pattern):
                continue
            lex_hits = len(clue_toks & lex_cues)
            # Without reading the article, need strong semantic cues (e.g. >= 2 cues, or >=1 + 2 crossings)
            if lex_hits >= 2 or (lex_hits >= 1 and known_letters >= 2):
                gen_score = 0.34 * lex_hits + 0.22 * known_letters
                if gen_score > scores.get(w, 0.0):
                    scores[w] = gen_score

        if not scores:
            return ""

        best_word, best_score = max(scores.items(), key=lambda kv: (kv[1], kv[0]))
        # Thresholds tuned to reflect realistic confidence vs guessing
        if best_score >= 0.85:
            return best_word
        if best_score >= 0.62 and known_letters >= 1:
            return best_word
        return ""


def simulate_all_personas(
    puzzle: Dict[str, object],
    articles: List[NewsArticle],
) -> List[Dict[str, object]]:
    """Run all three stateless personas on `puzzle` without exposing answers."""
    public_view = make_public_view(puzzle)
    # Ground-truth answers stay strictly inside the referee/scorer dict
    truth_answers: Dict[str, str] = {
        w["id"]: w["answer"] for w in puzzle["words"]  # type: ignore[index]
    }
    clue_by_id: Dict[str, PublicClueView] = {c.id: c for c in public_view.clues}

    # Standard crossword order: numeric ID ascending, Across before Down
    ordered_ids = sorted(
        clue_by_id.keys(),
        key=lambda wid: (int(wid[:-1]), 0 if wid.endswith("A") else 1),
    )

    plays: List[Dict[str, object]] = []
    for persona_name in PERSONA_ORDER:
        solver = PersonaSolver(persona_name, articles)
        limit = PERSONA_LIMITS[persona_name]

        # Blank 9x9 player board (no answers prefilled!)
        board = [list(row) for row in public_view.masked_grid]
        solved: Set[str] = set()
        streak = 0
        attempts: List[Dict[str, str]] = []

        for wid in ordered_ids:
            if streak >= limit:
                break
            cview = clue_by_id[wid]
            dr, dc = (0, 1) if cview.direction == "across" else (1, 0)
            r0, c0 = cview.row - 1, cview.col - 1
            pattern = "".join(board[r0 + i * dr][c0 + i * dc] for i in range(cview.length))

            guess = solver.guess_clue(cview, pattern, solved)
            attempts.append({"word": wid, "guess": guess})

            if guess == truth_answers[wid]:
                solved.add(wid)
                streak = 0
                # Fill verified correct letters into player's board for crossing help
                for i, ch in enumerate(truth_answers[wid]):
                    board[r0 + i * dr][c0 + i * dc] = ch
            else:
                streak += 1

        plays.append(
            {
                "persona": persona_name,
                "attempts": attempts,
                "gave_up": streak >= limit,
                "words_solved": len(solved),
            }
        )

    return plays
