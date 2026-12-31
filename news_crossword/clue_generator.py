"""News-derived clue synthesis and strict answer-leak sanitization."""
from __future__ import annotations

import re
from typing import Dict, List, Set, Tuple

from .lexicon import GENERAL_LEXICON, STOPWORDS, content_tokens
from .models import ClueCandidate, MAX_WORD_LEN, MIN_WORD_LEN, NewsArticle

# Extra generic words that make poor standalone crossword answers
BORING_ANSWERS: Set[str] = STOPWORDS | {
    "think", "looks", "seems", "means", "shows", "gives", "takes", "comes",
    "makes", "needs", "wants", "calls", "turns", "keeps", "holds", "finds",
    "tells", "asked", "going", "doing", "using", "based", "known", "given",
    "shown", "taken", "found", "added", "named", "tried", "moved", "asked",
    "noted", "later", "today", "never", "often", "maybe", "quite", "thing",
    "things", "place", "point", "group", "issue", "story", "state", "month",
    "times", "world", "people", "person", "woman", "women", "young", "child",
    "other", "first", "third", "fourth", "fifth", "sixth", "night", "daily",
    "photo", "image", "video", "audio", "check", "click", "share", "follow",
}

TOPIC_PREFIXES: Dict[str, str] = {
    "sports": "In today's sports news",
    "entertainment": "In today's entertainment coverage",
    "current_affairs": "In today's news",
    "other": "In today's headlines",
}


def extract_pure_words(text: str) -> List[str]:
    """Extract standalone A-Z words (len 3..9) with no digits, hyphens, or spaces."""
    raw = re.findall(r"(?<![A-Za-z0-9'-])[A-Za-z]{3,9}(?![A-Za-z0-9'-])", text)
    return [w.upper() for w in raw if MIN_WORD_LEN <= len(w) <= MAX_WORD_LEN]


def split_sentences(text: str) -> List[str]:
    """Split article description into clean readable sentences without truncated snippets."""
    if not text:
        return []
    # Split on sentence-ending punctuation followed by whitespace + capital/quote, or newlines
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z\"'‘“(])|\n+", text.strip())
    cleaned: List[str] = []
    for p in parts:
        p = re.sub(r"\s+", " ", p).strip()
        if len(p) >= 22 and not p.endswith("...") and not p.endswith("…"):
            cleaned.append(p)
    return cleaned


def contains_answer_leak(clue: str, answer: str) -> bool:
    """Exact mirror of check_puzzle.py line 45."""
    stripped = re.sub(r"[^a-z]", "", clue.lower())
    return answer.lower() in stripped


def mask_answer_in_text(text: str, answer: str, replacement: str = "___") -> str:
    """Replace any word containing `answer` (case-insensitive) with `replacement`."""
    ans_low = answer.lower()
    tokens = re.findall(r"[A-Za-z0-9'’-]+|[^A-Za-z0-9'’-]+", text)
    out: List[str] = []
    for tok in tokens:
        if re.search(r"[A-Za-z]", tok) and ans_low in re.sub(r"[^a-z]", "", tok.lower()):
            if not out or out[-1] != replacement:
                out.append(replacement)
        else:
            out.append(tok)
    masked = "".join(out)
    masked = re.sub(r"(?:___\s*){2,}", "___ ", masked)
    masked = re.sub(r"\s+", " ", masked).strip()
    return masked


def fix_cross_boundary_leak(clue: str, answer: str) -> str:
    """If adjacent words concatenated form `answer` (e.g. 'fine tuning' -> NET), break it."""
    if not contains_answer_leak(clue, answer):
        return clue
    words = clue.split()
    cleaned: List[str] = []
    for w in words:
        candidate = " ".join(cleaned + [w])
        if contains_answer_leak(candidate, answer):
            if not cleaned or cleaned[-1] != "___":
                cleaned.append("___")
        else:
            cleaned.append(w)
    return " ".join(cleaned)


def _clean_clue_text(clue: str, answer: str) -> str | None:
    clue = fix_cross_boundary_leak(clue, answer)
    clue = re.sub(r"\s+", " ", clue).strip()
    if contains_answer_leak(clue, answer):
        return None
    non_blank = re.sub(r"[^a-zA-Z ]", " ", clue.replace("___", " "))
    real_words = [w for w in non_blank.split() if len(w) >= 3 and w.lower() not in STOPWORDS]
    if len(real_words) < 3 or len(clue) < 22 or len(clue) > 210:
        return None
    return clue


def _trim_window(masked: str, limit: int) -> str:
    """Trim long sentences around `___` on clean word boundaries."""
    if len(masked) <= limit:
        return masked
    idx = masked.find("___")
    if idx < 0:
        return masked[: limit - 3].rsplit(" ", 1)[0] + "..."
    half = (limit - 6) // 2
    start = max(0, idx - half)
    if start > 0:
        sp = masked.find(" ", start)
        if 0 <= sp < idx:
            start = sp + 1
    end = start + limit - (3 if start > 0 else 0)
    snippet = masked[start:end]
    if start + len(snippet) < len(masked):
        snippet = snippet.rsplit(" ", 1)[0] + "..."
    if start > 0:
        snippet = "..." + snippet
    return snippet


def build_candidates_for_articles(articles: List[NewsArticle]) -> List[ClueCandidate]:
    """Generate multi-tier ClueCandidates from a day's news articles."""
    doc_freq: Dict[str, int] = {}
    for art in articles:
        seen = set(extract_pure_words(art.full_text))
        for w in seen:
            doc_freq[w] = doc_freq.get(w, 0) + 1

    candidates: List[ClueCandidate] = []
    seen_keys: Set[Tuple[str, str, str, str]] = set()

    for art in articles:
        title_words = set(extract_pure_words(art.title))
        desc_sentences = split_sentences(art.description)
        desc_words = set(extract_pure_words(" ".join(desc_sentences)))
        all_words = title_words | desc_words

        for ans in all_words:
            if ans.lower() in BORING_ANSWERS:
                continue
            in_headline = ans in title_words
            in_lex = ans in GENERAL_LEXICON
            df = doc_freq.get(ans, 1)
            salience = (2.0 if in_headline else 1.0) + (1.2 if in_lex else 0.0) + (1.0 / (1.0 + 0.15 * df))

            # Only pick a body sentence that ACTUALLY contains `ans`
            body_sent = ""
            for s in desc_sentences:
                if ans in extract_pure_words(s):
                    body_sent = s
                    break

            # 1) EASY candidate: requires GENERAL_LEXICON gloss + sentence actually containing ans
            if in_lex and (in_headline or body_sent):
                gloss, _ = GENERAL_LEXICON[ans]
                gloss_cap = gloss[0].upper() + gloss[1:]
                ctx_src = art.title if in_headline else body_sent
                masked = _trim_window(mask_answer_in_text(ctx_src, ans), 145)
                raw_clue = f"{gloss_cap} in today's news: {masked}"
                clue = _clean_clue_text(raw_clue, ans)
                if clue and content_tokens(clue) & content_tokens(art.full_text):
                    key = (ans, "easy", art.url, "easy")
                    if key not in seen_keys:
                        seen_keys.add(key)
                        candidates.append(
                            ClueCandidate(
                                answer=ans,
                                clue=clue,
                                topic=art.topic,
                                article=art,
                                difficulty="easy",
                                in_headline=in_headline,
                                uses_headline_context=in_headline,
                                in_lexicon=True,
                                salience=salience + 0.8,
                            )
                        )

            # 2) MEDIUM candidate: contextual news clue from headline (if in_headline) or body_sent
            if in_headline or body_sent:
                ctx_src = art.title if in_headline else body_sent
                masked = _trim_window(mask_answer_in_text(ctx_src, ans), 155)
                prefix = TOPIC_PREFIXES.get(art.topic, "In today's news")
                raw_clue = f"{prefix}: {masked}"
                clue = _clean_clue_text(raw_clue, ans)
                if clue and len(content_tokens(clue) & content_tokens(art.full_text)) >= 2:
                    key = (ans, "medium", art.url, "medium")
                    if key not in seen_keys:
                        seen_keys.add(key)
                        candidates.append(
                            ClueCandidate(
                                answer=ans,
                                clue=clue,
                                topic=art.topic,
                                article=art,
                                difficulty="medium",
                                in_headline=in_headline,
                                uses_headline_context=in_headline,
                                in_lexicon=in_lex,
                                salience=salience,
                            )
                        )

            # 3) HARD candidate: body-anchored context (hides headline overlap from skimmers!)
            if body_sent and (not in_headline or len(content_tokens(body_sent) - content_tokens(art.title)) >= 3):
                masked = _trim_window(mask_answer_in_text(body_sent, ans), 155)
                raw_clue = f"Detail from today's coverage: {masked}"
                clue = _clean_clue_text(raw_clue, ans)
                if clue and len(content_tokens(clue) & content_tokens(art.full_text)) >= 2:
                    key = (ans, "hard", art.url, "hard")
                    if key not in seen_keys:
                        seen_keys.add(key)
                        candidates.append(
                            ClueCandidate(
                                answer=ans,
                                clue=clue,
                                topic=art.topic,
                                article=art,
                                difficulty="hard",
                                in_headline=in_headline,
                                uses_headline_context=False,
                                in_lexicon=in_lex,
                                salience=salience - (0.3 if in_headline else 0.0),
                            )
                        )

    return candidates
