"""Stateless, unchanging, answer-blind three-persona LLM crossword player.

Reading scope (strictly enforced via context isolation):
- sports_fan:          full articles on sports;          headlines only on everything else; limit 3 misses in a row.
- entertainment_fan:   full articles on entertainment;   headlines only on everything else; limit 4 misses in a row.
- current_affairs_fan: full articles on current_affairs; headlines only on everything else; limit 6 misses in a row.

Personas NEVER see answers, topics, tiers, or source citations, have NO memory
between puzzles, and NEVER change across rounds.
"""
from __future__ import annotations

import concurrent.futures
import re
from dataclasses import dataclass
from typing import Dict, List, Sequence, Tuple

from .llm_client import LLMClient
from .models import ARTICLE_BODY_MAX_CHARS, NewsArticle, PERSONA_BEAT, PERSONA_LIMITS, PERSONA_ORDER

PERSONA_PROFILES: Dict[str, Tuple[str, str]] = {
    "sports_fan": (
        "Sports Fan",
        "You avidly read full articles on cricket, football, and other sports, and you only skim headlines for everything else.",
    ),
    "entertainment_fan": (
        "Entertainment Fan",
        "You avidly read full articles on films, music, and celebrities, and you only skim headlines for everything else.",
    ),
    "current_affairs_fan": (
        "Current Affairs Fan",
        "You avidly read full articles on politics, business, and technology, and you only skim headlines for everything else.",
    ),
}

FROZEN_PLAYER_SYSTEM_PROMPT = """You are playing a daily 9x9 news crossword as a specific reader persona.
You NEVER see the answer key. You solve the puzzle across iterative crossing-aware passes just like a human solver:
- Pass 1: attempt ONLY the clues you are highly confident about first (typically 3 to 5 clues directly supported by your full articles or clear headlines, ordered highest confidence first). Leave uncertain clues for later passes so crossing letters help!
- Passes 2-3: inspect the updated 9x9 board with newly revealed crossing letters and attempt the next highest-confidence clues unlocked by those crossings (leaving still-uncertain clues for the final pass if other crossings may yet unlock them).
- Final Pass: submit an attempt (guess or "" to pass) for EVERY remaining unattempted clue, ordered highest confidence first.

RULES:
1. Read ONLY your provided news digest below (full articles in your beat + headlines only for all other topics).
2. Double-check EVERY guess letter-by-letter before outputting it:
   - Exact uppercase A-Z letter count matching the clue's stated length.
   - Matches EVERY already-revealed crossing letter in the pattern (e.g., for `_ R _ _ L _ R`, letter 2 MUST be `R` and letter 5 MUST be `L`). NEVER output a word that contradicts a revealed crossing letter!
   - A valid crossword answer NEVER already appears inside the clue text itself — look for the matching word in your articles/headlines that the clue is describing!
3. HONEST UNCERTAINTY: Ground your answers in your reading digest, revealed crossing letters, and ordinary everyday vocabulary.
   - If a clue asks for a specific person, place, or body detail from an article you did NOT read in full (absent from your full articles and headlines) and crossing letters do NOT clearly pin it down, do NOT invent obscure guesses — set "guess" to "" (pass).
   - Never repeat a clue ID that was already solved or missed.
4. NATURAL SOLVING ORDER & STREAK AWARENESS:
   - ALWAYS place every clue you have a real guess for BEFORE any empty "" passes — never output blank "" passes ahead of clues you want to try (especially clues from your own full-article beat!).
   - Watch your consecutive miss streak: hitting your miss limit ends your game immediately.

Respond ONLY with a valid JSON object:
{
  "attempts": [
    {"word": "2D", "guess": "WICKET"},
    {"word": "5D", "guess": ""}
  ]
}"""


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
    masked_grid: List[str]  # '#' and '_' only — zero answer letters
    clues: List[PublicClueView]


def make_public_view(puzzle: Dict[str, object]) -> PublicPuzzleView:
    """Strip answers, topics, tiers, and sources before passing a puzzle to any player."""
    masked_grid = [
        "".join("#" if ch == "#" else "_" for ch in row)
        for row in puzzle["grid"]  # type: ignore[index]
    ]
    clues = [
        PublicClueView(
            id=str(w["id"]),
            direction=str(w["direction"]),
            row=int(w["row"]),
            col=int(w["col"]),
            length=len(str(w["answer"])),
            clue=str(w["clue"]),
        )
        for w in puzzle["words"]  # type: ignore[index]
    ]
    return PublicPuzzleView(
        news_date=str(puzzle["news_date"]),
        masked_grid=masked_grid,
        clues=clues,
    )


def build_persona_news_digest(persona_name: str, articles: Sequence[NewsArticle]) -> str:
    """Build strictly scoped news context: full articles for beat, headlines-only for everything else."""
    beat = PERSONA_BEAT[persona_name]
    full_lines: List[str] = []
    headline_lines: List[str] = []

    for art in articles:
        if art.topic == beat:
            body = art.description[:ARTICLE_BODY_MAX_CHARS].strip() if art.description else ""
            if body and body.lower() != art.title.lower():
                full_lines.append(f"- {art.title}\n  {body}")
            else:
                full_lines.append(f"- {art.title}")
        else:
            # Strictly HEADLINE ONLY for all non-beat topics
            headline_lines.append(f"- {art.title}")

    return (
        f"=== FULL ARTICLES YOU READ ({beat.replace('_', ' ').upper()}) ===\n"
        + ("\n".join(full_lines) if full_lines else "(None today)")
        + "\n\n=== HEADLINES ONLY YOU SKIMMED (ALL OTHER TOPICS) ===\n"
        + ("\n".join(headline_lines) if headline_lines else "(None today)")
    )


def _pattern_for_clue(board: List[List[str]], cview: PublicClueView) -> str:
    dr, dc = (0, 1) if cview.direction == "across" else (1, 0)
    r0, c0 = cview.row - 1, cview.col - 1
    return "".join(board[r0 + i * dr][c0 + i * dc] for i in range(cview.length))


def _matches_pattern(word: str, pattern: str) -> bool:
    if len(word) != len(pattern):
        return False
    return all(p == "_" or p == ch for ch, p in zip(word, pattern))


def _parse_wave_attempts(resp: object) -> List[Tuple[str, str]]:
    """Extract ordered (word_id, guess) pairs from either wave list or single-turn JSON."""
    out: List[Tuple[str, str]] = []
    if isinstance(resp, dict):
        if isinstance(resp.get("attempts"), list):
            for item in resp["attempts"]:
                if isinstance(item, dict):
                    wid = str(item.get("word", "")).strip().upper()
                    guess = re.sub(r"[^A-Z]", "", str(item.get("guess", "")).strip().upper())
                    if wid:
                        out.append((wid, guess))
        elif resp.get("word"):
            wid = str(resp.get("word", "")).strip().upper()
            guess = re.sub(r"[^A-Z]", "", str(resp.get("guess", "")).strip().upper())
            if wid:
                out.append((wid, guess))
    return out


def _play_single_persona(
    persona_name: str,
    public_view: PublicPuzzleView,
    truth_answers: Dict[str, str],
    articles: Sequence[NewsArticle],
    llm: LLMClient,
) -> Dict[str, object]:
    """Run one stateless, answer-blind persona through the puzzle in crossing-aware passes."""
    label, bio = PERSONA_PROFILES[persona_name]
    limit = PERSONA_LIMITS[persona_name]
    digest = build_persona_news_digest(persona_name, articles)

    clue_by_id: Dict[str, PublicClueView] = {c.id: c for c in public_view.clues}
    ordered_ids = sorted(
        clue_by_id.keys(),
        key=lambda wid: (int(wid[:-1]), 0 if wid.endswith("A") else 1),
    )

    board = [list(row) for row in public_view.masked_grid]
    remaining: List[str] = list(ordered_ids)
    solved: Dict[str, str] = {}
    missed: List[str] = []
    attempts: List[Dict[str, str]] = []
    deferred_once: set[str] = set()
    pattern_notes: Dict[str, str] = {}
    streak = 0
    max_waves = 4

    for wave_idx in range(1, max_waves + 1):
        if not remaining or streak >= limit:
            break

        rem_lines = []
        for wid in remaining:
            cv = clue_by_id[wid]
            pat = _pattern_for_clue(board, cv)
            note = f" [NOTE: {pattern_notes[wid]}]" if wid in pattern_notes else ""
            rem_lines.append(
                f"  - {wid} ({cv.direction}, {cv.length} letters, pattern: {pat}): {cv.clue}{note}"
            )

        solved_str = ", ".join(f"{k}={v}" for k, v in solved.items()) if solved else "none yet"
        missed_str = ", ".join(missed) if missed else "none"
        board_str = "\n".join("".join(row) for row in board)

        if wave_idx == 1:
            wave_instruction = (
                "PASS 1 (Confident Opening Pass): Submit ONLY the clues you feel confident solving right now "
                "(ordered highest confidence first) so their crossing letters appear on the board before later passes. "
                "Hold uncertain clues for later passes. (If you feel unsure about all clues, submit at least 1 clue.)"
            )
        elif wave_idx < max_waves and len(remaining) > 2:
            wave_instruction = (
                f"PASS {wave_idx} (Crossing-Unlocked Pass): Inspect the updated crossing patterns above. "
                "Submit clues you can now solve (strictly matching every revealed letter and length, ordered highest confidence first). "
                "You may hold still-uncertain clues for the final pass if other crossings might unlock them; if no more crossings can help, submit all remaining clues."
            )
        else:
            wave_instruction = (
                f"PASS {wave_idx} (Final Pass): Use the updated crossing patterns above and "
                "submit an attempt (guess strictly matching the pattern, or \"\" to pass) for EVERY remaining unattempted clue, "
                "ordered from most confident to least confident."
            )

        user_prompt = (
            f"PERSONA: {label} — {bio}\n"
            f"DATE: {public_view.news_date}\n"
            f"CONSECUTIVE MISSES: {streak} / {limit} (reaching {limit} ends the game)\n\n"
            f"{digest}\n\n"
            f"CURRENT 9x9 BOARD ('#' = black square, '_' = blank):\n{board_str}\n\n"
            f"SOLVED SO FAR: {solved_str}\n"
            f"PREVIOUSLY MISSED CLUES: {missed_str}\n\n"
            f"REMAINING UNATTEMPTED CLUES:\n" + "\n".join(rem_lines) + "\n\n"
            f"{wave_instruction}\n"
            'Return JSON: {"attempts": [{"word": "<id>", "guess": "<UPPERCASE_OR_EMPTY>"}, ...]}'
        )

        resp = llm.generate_json(
            role="player",
            system_prompt=FROZEN_PLAYER_SYSTEM_PROMPT,
            user_prompt=user_prompt,
            temperature=0.0,
            max_tokens=1024,
        )

        parsed = _parse_wave_attempts(resp)
        wave_tried = 0
        wave_deferred = 0
        for wid, guess in parsed:
            if streak >= limit:
                break
            if wid not in remaining:
                continue
            cv = clue_by_id[wid]
            cur_pat = _pattern_for_clue(board, cv)

            # Answer-blind self-check against visible grid length and already-revealed crossing letters:
            # On non-final passes, give the persona one chance to reconsider a guess that conflicts with the visible board.
            if guess and not _matches_pattern(guess, cur_pat) and wave_idx < max_waves and wid not in deferred_once:
                deferred_once.add(wid)
                pattern_notes[wid] = (
                    f"your previous draft '{guess}' ({len(guess)} letters) did not match visible pattern {cur_pat} ({cv.length} letters)"
                )
                wave_deferred += 1
                continue

            pattern_notes.pop(wid, None)
            remaining.remove(wid)
            # Preserve exact uppercase guess (including wrong-length guesses) rather than silently blanking it to ""
            attempts.append({"word": wid, "guess": guess})
            wave_tried += 1

            if guess == truth_answers[wid]:
                solved[wid] = guess
                streak = 0
                dr, dc = (0, 1) if cv.direction == "across" else (1, 0)
                r0, c0 = cv.row - 1, cv.col - 1
                for i, ch in enumerate(guess):
                    board[r0 + i * dr][c0 + i * dc] = ch
            else:
                missed.append(wid)
                streak += 1

        # Guard against a wave returning zero valid or deferred remaining IDs
        if wave_tried == 0 and wave_deferred == 0 and remaining and streak < limit:
            wid = remaining.pop(0)
            attempts.append({"word": wid, "guess": ""})
            missed.append(wid)
            streak += 1

    # If any remaining clues weren't covered after final pass and streak < limit, record honest passes
    while remaining and streak < limit:
        wid = remaining.pop(0)
        attempts.append({"word": wid, "guess": ""})
        missed.append(wid)
        streak += 1

    return {
        "persona": persona_name,
        "attempts": attempts,
        "gave_up": streak >= limit,
        "words_solved": len(solved),
    }


def simulate_all_personas(
    puzzle: Dict[str, object],
    articles: Sequence[NewsArticle],
    llm: LLMClient,
    parallel: bool = False,
) -> List[Dict[str, object]]:
    """Run all three fixed, stateless personas on `puzzle` in strict answer-blind isolation."""
    public_view = make_public_view(puzzle)
    truth_answers: Dict[str, str] = {
        str(w["id"]): str(w["answer"]) for w in puzzle["words"]  # type: ignore[index]
    }

    if not parallel:
        return [
            _play_single_persona(name, public_view, truth_answers, articles, llm)
            for name in PERSONA_ORDER
        ]

    results: Dict[str, Dict[str, object]] = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        futs = {
            pool.submit(_play_single_persona, name, public_view, truth_answers, articles, llm): name
            for name in PERSONA_ORDER
        }
        for fut in concurrent.futures.as_completed(futs):
            name = futs[fut]
            results[name] = fut.result()

    return [results[name] for name in PERSONA_ORDER]
