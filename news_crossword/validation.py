"""Clue verification, grounding checks, and leak guards matching check_puzzle.py."""
from __future__ import annotations

import re
from typing import Set

from .models import MAX_WORD_LEN, MIN_WORD_LEN

# Generic filler words that make weak crossword answers
BORING_ANSWERS: Set[str] = {
    "THE", "AND", "FOR", "ARE", "BUT", "NOT", "YOU", "ALL", "CAN", "HER", "WAS",
    "ONE", "OUR", "OUT", "HAS", "HAD", "HIS", "HOW", "ITS", "MAY", "NEW", "NOW",
    "OLD", "SEE", "TWO", "WAY", "WHO", "DID", "GET", "LET", "PUT", "SAY", "SHE",
    "TOO", "USE", "THAT", "WITH", "HAVE", "THIS", "WILL", "YOUR", "FROM", "THEY",
    "BEEN", "WERE", "SAID", "EACH", "THEM", "THEN", "THAN", "INTO", "JUST", "LIKE",
    "OVER", "SUCH", "MAKE", "MORE", "MOST", "ONLY", "SOME", "VERY", "WHEN", "WHAT",
    "ALSO", "BACK", "EVEN", "GOOD", "MUCH", "WELL", "DOWN", "ONLY", "MANY", "BEING",
    "ABOUT", "AFTER", "COULD", "WOULD", "THEIR", "THERE", "THESE", "THOSE", "WHERE",
    "WHICH", "WHILE", "OTHER", "STILL", "UNDER", "NEVER", "OFTEN", "AGAIN", "FIRST",
    "THREE", "YEARS", "TODAY", "GOING", "DOING", "USING", "KNOWN", "GIVEN", "TAKEN",
    "FOUND", "ADDED", "NAMED", "MOVED", "ASKED", "NOTED", "LATER", "QUITE", "THING",
    "THINGS", "PLACE", "PEOPLE", "PERSON", "UNABLE", "WAYS", "NEWS", "SAID", "TOLD",
    "MADE", "CAME", "WENT", "LOOKS", "SEEMS", "MEANS", "SHOWS", "GIVES", "TAKES",
    "COMES", "MAKES", "NEEDS", "WANTS", "CALLS", "TURNS", "KEEPS", "HOLDS", "FINDS",
    "SPECIAL", "DIFFERENT", "SEVERAL", "VARIOUS", "CERTAIN", "GENERAL", "ANOTHER",
    "WITHOUT", "HOWEVER", "BECAUSE", "THROUGH", "BETWEEN", "AGAINST", "DURING",
    "BEFORE", "AROUND", "REALLY", "ACTUALLY", "LIKELY", "NEARLY", "MAINLY",
}

BANNED_CLUE_PATTERNS = (
    "___",
    "in today's news:",
    "in today's sports news:",
    "in today's entertainment coverage:",
    "detail from today's coverage:",
    "per headline",
    "per body",
    "per today's newsletter",
    "word for how",
    "adjective used by",
    "...",
    "…",
)

BANNED_CLUE_REGEXES = (
    re.compile(r"\bper\s+(?:the\s+)?(?:article|body|headline|text|report|story|newsletter|piece)\b", re.IGNORECASE),
    re.compile(r"\b(?:in|from)\s+the\s+article(?:'s)?\s+body\b", re.IGNORECASE),
    re.compile(r"\b(?:first|second)\s+word\s+of\s+the\b[^.,;]{0,40}\bsurname\b", re.IGNORECASE),
    re.compile(r"\b(?:word|adjective|verb|noun|term|phrase)\s+(?:for\s+how|used\s+(?:by|in|to\s+describe))\b", re.IGNORECASE),
)


def contains_answer_leak(clue: str, answer: str) -> bool:
    """Exact mirror of check_puzzle.py's answer-in-clue check."""
    stripped = re.sub(r"[^a-z]", "", clue.lower())
    return answer.lower() in stripped


def word_in_text(answer: str, text: str) -> bool:
    """Return True if `answer` appears as a standalone alphabetic word in `text`."""
    if not answer or not text:
        return False
    pattern = rf"(?<![A-Za-z]){re.escape(answer)}(?![A-Za-z])"
    return bool(re.search(pattern, text, re.IGNORECASE))


def is_clean_answer(answer: str) -> bool:
    """Validate that an answer is pure uppercase A-Z, 3..9 letters, and non-filler."""
    if not re.fullmatch(r"[A-Z]+", answer):
        return False
    if not (MIN_WORD_LEN <= len(answer) <= MAX_WORD_LEN):
        return False
    if answer in BORING_ANSWERS:
        return False
    return True


def is_clean_clue(clue: str, answer: str) -> bool:
    """Validate clue craft, length, and zero answer leak."""
    text = re.sub(r"\s+", " ", (clue or "")).strip()
    if len(text) < 16 or len(text) > 140:
        return False
    words = text.split()
    if len(words) < 3 or len(words) > 22:
        return False
    low = text.lower()
    if any(pat in low for pat in BANNED_CLUE_PATTERNS):
        return False
    if any(rx.search(text) for rx in BANNED_CLUE_REGEXES):
        return False
    if contains_answer_leak(text, answer):
        return False
    return True
