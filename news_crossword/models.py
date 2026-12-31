"""Core data models and constants matching check_puzzle.py."""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Dict, List, Optional

GRID_SIZE = 9
WORD_COUNT = 8
MIN_WORD_LEN = 3
MAX_WORD_LEN = 9

TOPICS = ("sports", "entertainment", "current_affairs", "other")

PERSONA_LIMITS: Dict[str, int] = {
    "sports_fan": 3,
    "entertainment_fan": 4,
    "current_affairs_fan": 6,
}

PERSONA_ORDER = ("sports_fan", "entertainment_fan", "current_affairs_fan")

DEFAULT_TRAIN_DATES = [
    "2026-12-23",
    "2026-12-24",
    "2026-12-25",
    "2026-12-26",
    "2026-12-27",
]

DEFAULT_FINAL_DATES = [
    "2026-12-28",
    "2026-12-29",
    "2026-12-30",
]


@dataclass
class NewsArticle:
    title: str
    description: str
    url: str
    published_date: str
    topic: str
    source_name: str = ""

    @property
    def full_text(self) -> str:
        if self.description and self.description.lower() != self.title.lower():
            return f"{self.title}. {self.description}"
        return self.title


@dataclass
class ClueCandidate:
    answer: str
    clue: str
    topic: str
    article: NewsArticle
    difficulty: str  # "easy", "medium", "hard"
    in_headline: bool
    uses_headline_context: bool
    in_lexicon: bool
    salience: float = 1.0

    def to_source_dict(self) -> Dict[str, str]:
        return {
            "title": self.article.title,
            "url": self.article.url,
            "published_date": self.article.published_date,
        }


@dataclass
class PlacedWord:
    id: str
    direction: str  # "across" or "down"
    row: int        # 1-indexed
    col: int        # 1-indexed
    answer: str
    clue: str
    topic: str
    source: Dict[str, str]
    # Internal metadata for creator diagnostics (stripped from final JSON)
    difficulty: str = "medium"
    in_headline: bool = True
    uses_headline_context: bool = True
    in_lexicon: bool = False

    def to_json_dict(self) -> Dict[str, object]:
        return {
            "id": self.id,
            "direction": self.direction,
            "row": self.row,
            "col": self.col,
            "answer": self.answer,
            "clue": self.clue,
            "topic": self.topic,
            "source": self.source,
        }


@dataclass
class CreatorPolicy:
    """Self-updatable parameters learned across training rounds."""
    round_num: int = 0
    topic_targets: Dict[str, int] = field(
        default_factory=lambda: {
            "sports": 2,
            "entertainment": 2,
            "current_affairs": 2,
            "other": 2,
        }
    )
    # Target number of "easy" general-lexicon bridge words (helps out-of-scope personas)
    easy_bridge_target: int = 0
    # Target number of non-sports words whose answer & context are visible in headlines
    non_sports_headline_target: int = 2
    # Minimum clue clarity score (context tokens shared with article)
    min_in_scope_overlap: int = 2
    # Enable streak-safe clue ordering (prevents 3 consecutive misses early for sports_fan)
    streak_guard_enabled: bool = False
    # Minimum crossing intersections per word preferred during grid selection
    prefer_crossings: float = 0.0
    # Preferred clue style for out-of-scope accessibility vs news-specific depth
    prefer_body_clues_for_hard: bool = True
    # Preferred difficulty mix weights
    allow_other_topic: bool = True

    def to_dict(self) -> Dict[str, object]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, object]) -> "CreatorPolicy":
        return cls(**data)
