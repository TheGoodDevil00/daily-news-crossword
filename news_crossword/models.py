"""Core data models, constants, and learnable CreatorPolicy."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List

GRID_SIZE = 9
WORD_COUNT = 8
MIN_WORD_LEN = 3
MAX_WORD_LEN = 9
ARTICLE_BODY_MAX_CHARS = 520

TOPICS = ("sports", "entertainment", "current_affairs", "other")
TIERS = ("headline_accessible", "bridge", "beat_deep")

PERSONA_LIMITS: Dict[str, int] = {
    "sports_fan": 3,
    "entertainment_fan": 4,
    "current_affairs_fan": 6,
}

PERSONA_BEAT: Dict[str, str] = {
    "sports_fan": "sports",
    "entertainment_fan": "entertainment",
    "current_affairs_fan": "current_affairs",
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

DEFAULT_EDITORIAL_GUIDELINES: List[str] = [
    "Write concise, crisp mini-crossword clues (5 to 14 words) in natural editorial prose — never fill-in-the-blank quotes or truncated snippets.",
    "Ground every clue in a concrete fact from its source article published that day so the puzzle feels timely and news-driven.",
    "Prefer vivid, recognizable single-word answers (3 to 9 letters, A-Z only) central to the story rather than generic filler words or obscure interviewees.",
    "Never leak the answer or any consecutive substring matching the answer anywhere in the clue.",
]


@dataclass
class NewsArticle:
    title: str
    description: str
    url: str
    published_date: str
    topic: str
    source_name: str = ""
    article_id: str = ""

    @property
    def full_text(self) -> str:
        if self.description and self.description.lower() != self.title.lower():
            return f"{self.title}. {self.description}"
        return self.title

    def to_cache_dict(self) -> Dict[str, str]:
        return {
            "title": self.title,
            "description": self.description,
            "url": self.url,
            "published_date": self.published_date,
            "topic": self.topic,
            "source_name": self.source_name,
        }


@dataclass
class ClueCandidate:
    answer: str
    clue: str
    topic: str
    article: NewsArticle
    tier: str  # "headline_accessible", "bridge", "beat_deep"
    is_proper_noun: bool = False
    quality_score: float = 0.8
    in_headline: bool = True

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
    # Internal metadata for creator diagnostics (stripped from puzzle JSON)
    tier: str = "bridge"
    is_proper_noun: bool = False
    quality_score: float = 0.8
    in_headline: bool = True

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
    """Self-updatable creator parameters and evolving editorial prompt rules."""

    round_num: int = 0
    topic_targets: Dict[str, int] = field(
        default_factory=lambda: {
            "sports": 2,
            "entertainment": 2,
            "current_affairs": 2,
            "other": 2,
        }
    )
    tier_targets: Dict[str, int] = field(
        default_factory=lambda: {
            "headline_accessible": 5,
            "bridge": 2,
            "beat_deep": 1,
        }
    )
    clue_specificity: float = 0.35
    crossing_weight: float = 0.45
    max_proper_nouns: int = 4
    editorial_guidelines: List[str] = field(
        default_factory=lambda: [
            "Focus on recognizable headline stories and familiar everyday vocabulary across all four topics.",
            "Keep every clue unambiguous so a reader who saw the source story lands on the exact target word.",
        ]
    )
    history: List[Dict[str, Any]] = field(default_factory=list)

    def normalized(self) -> "CreatorPolicy":
        """Return a copy with valid, clamped parameters summing cleanly to WORD_COUNT."""
        p = CreatorPolicy.from_dict(self.to_dict())
        p.topic_targets = _normalize_counts(p.topic_targets, TOPICS, WORD_COUNT)
        p.tier_targets = _normalize_counts(p.tier_targets, TIERS, WORD_COUNT)
        p.clue_specificity = round(max(0.1, min(0.95, float(p.clue_specificity))), 2)
        p.crossing_weight = round(max(0.0, min(2.0, float(p.crossing_weight))), 2)
        p.max_proper_nouns = max(0, min(6, int(p.max_proper_nouns)))
        clean_rules = [str(r).strip() for r in p.editorial_guidelines if str(r).strip()]
        p.editorial_guidelines = clean_rules[:6] if clean_rules else [
            "Balance familiar everyday news nouns with a handful of major headline names.",
            "Keep every clue unambiguous so a reader who saw the source story lands on the exact target word.",
        ]
        return p

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "CreatorPolicy":
        known = {
            "round_num",
            "topic_targets",
            "tier_targets",
            "clue_specificity",
            "crossing_weight",
            "max_proper_nouns",
            "editorial_guidelines",
            "history",
        }
        filtered = {k: v for k, v in data.items() if k in known}
        return cls(**filtered)


def _normalize_counts(
    raw: Dict[str, Any],
    keys: tuple[str, ...],
    total_target: int,
) -> Dict[str, int]:
    counts = {k: max(0, int(raw.get(k, 0))) for k in keys}
    cur = sum(counts.values())
    if cur == 0:
        base = total_target // len(keys)
        rem = total_target % len(keys)
        for i, k in enumerate(keys):
            counts[k] = base + (1 if i < rem else 0)
        return counts
    while cur < total_target:
        # Increment smallest non-other slot first (or first key)
        preferred = [k for k in keys if k != "other"] or list(keys)
        best_k = min(preferred, key=lambda k: counts[k])
        counts[best_k] += 1
        cur += 1
    while cur > total_target:
        best_k = max(keys, key=lambda k: counts[k])
        counts[best_k] -= 1
        cur -= 1
    return counts
