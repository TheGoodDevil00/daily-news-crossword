"""LLM-powered Creator Agent that turns one day's news into a 9x9 8-word crossword."""
from __future__ import annotations

import hashlib
import random
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .grid_builder import solve_crossword
from .llm_client import LLMClient
from .models import (
    ARTICLE_BODY_MAX_CHARS,
    ClueCandidate,
    CreatorPolicy,
    NewsArticle,
    PlacedWord,
    TIERS,
    TOPICS,
    WORD_COUNT,
)
from .news_fetcher import fetch_news_for_date, select_daily_edition
from .validation import is_clean_answer, is_clean_clue, word_in_text

CREATOR_SYSTEM_PROMPT = """You are an expert daily-news mini-crossword editor (in the crisp style of the NYT Mini).
Your job is to read today's verified news edition and propose a rich, diverse pool of candidate (answer, clue) entries
that a combinatorial 9x9 grid solver will interlock into an enjoyable 8-word crossword.

IMMUTABLE CRAFT RULES:
1. Every answer MUST be a single uppercase A-Z word (3 to 9 letters, NO spaces, NO hyphens, NO digits) that appears
   VERBATIM as a standalone word inside the cited article's title or description.
2. ENJOYABLE, RECOGNIZABLE ANSWERS: Choose vivid everyday English nouns/verbs (e.g. TRAILER, WICKET, BUDGET, MERGER,
   ALBUM, DERBY, STRIKE, MEDAL, SINGER, GOAL) or major headline figures/places.
   NEVER choose obscure foreign words, minor interviewees, interviewees' relatives, or cryptic abbreviations.
3. Every clue MUST be concise, crisp, family-friendly (NYT Mini newspaper tone), unambiguous, standalone crossword prose (5 to 14 words).
   - Good examples:
     - Answer: TRAILER | Clue: "Two-minute preview that broke a one-day viewing record"
     - Answer: WICKET  | Clue: "It fell on the last ball to seal a one-run win"
     - Answer: MERGER  | Clue: "Deal turning two rival airlines into one"
   - STRICT GRAMMAR & PART-OF-SPEECH MATCH: The clue must directly define the exact word and match its part of speech and number (singular noun for singular noun, plural for plural, adjective for adjective). Never write a declarative news sentence that fails to define the answer (e.g., BAD: "Coach criticised the squad's forwards for missing chances" for STRIKERS; GOOD: "Forwards criticised by their coach for missing late chances").
   - ZERO AMBIGUITY ON MULTI-WORD NAMES: Never clue one half of a two-word name (e.g., "Silver Pine") with a vague clue like "Name of the project". Either specify "Second word of the startup's cloud platform" or choose a crisp unambiguous single-word concept instead. Never write garbled phrases like "Second word of the author's surname" for a single-word surname.
   - NO META-PHRASING OR OBSCURE BYLINES: NEVER use fill-in-the-blank underscores ("___"), "In today's news:", "Word for...", "Adjective used by...", "per headline", "per body", "per the article body", "in the article body", truncated "..." snippets, or obscure journalist/columnist names.
   - AVOID SAME-LENGTH DISTRACTOR OPENERS: Don't open a clue with a prominent word of the exact same length as the answer (e.g., avoid "Deluxe studio collections..." for 6-letter ALBUMS).
4. ZERO ANSWER LEAK: The answer MUST NOT appear anywhere inside the clue (even inside another word or across adjacent words,
   e.g. if the answer is NET, avoid both "internet" and "fine tuning").
5. Respect the three clue tiers STRICTLY:
   - "headline_accessible": Answer MUST appear in the HEADLINE, and the clue is anchored directly to the headline fact so any reader who skimmed today's headlines solves it cleanly.
   - "bridge": Story appears in the headline; clue pairs a clean everyday definition with today's story context so full-beat readers solve it immediately and headline-skimmers solve it once 1-2 crossing letters appear.
   - "beat_deep": Answer MUST NOT appear in the HEADLINE (strictly BODY-ONLY!). CRITICAL DICTIONARY-TEST RULE: a `beat_deep` clue MUST NOT be solvable from a generic dictionary definition or general encyclopedia trivia alone!
     * BAD beat_deep (NEVER do this — dictionary/trivia giveaways!): BREAKFAST ("Early morning meal shared at..."), BOAT ("Small vessel used in a harbor crossing"), SHAKESPEARE ("Playwright behind Romeo and Juliet"). Any reader solves these without reading the article!
     * GOOD beat_deep (true article-body specificity): specific people, clubs, venues, nicknames, policies, or story-specific body facts that ONLY a reader of the full article body knows, yet are 100% unambiguous once you read the body (e.g., PORTLAND = "Host city chosen for next autumn's championship semifinals"; MONSOON = "Seasonal weather system blamed for delaying port construction"; HARBOR = "Waterfront district where the director filmed the opening scene").
6. Prefer common interlocking letters (E, A, R, I, O, T, N, S, L) and lengths 4-7 so the 9x9 grid solver can cross them cleanly.
7. Propose at most 2 candidates per article so the grid solver can build an 8-word puzzle from 8 DISTINCT news articles.

Return ONLY a valid JSON object matching:
{
  "candidates": [
    {
      "article_id": "A01",
      "answer": "WICKET",
      "clue": "It fell on the last ball to seal a one-run win",
      "tier": "headline_accessible",
      "is_proper_noun": false,
      "quality_score": 0.92
    }
  ]
}"""


EDITORIAL_POLISH_SYSTEM_PROMPT = """You are a senior NYT Mini copy-editor reviewing 8 finished daily-news crossword clues BEFORE publication.
Your job is ONLY to polish awkward, ambiguous, or ungrammatical clues while keeping every answer, fact, and difficulty tier intact.

CHECK EVERY CLUE FOR THESE 5 DEFECTS AND REWRITE IF NEEDED:
1. GRAMMAR & PART-OF-SPEECH: Clue must directly define the answer with matching part of speech and singular/plural form. Never leave a full declarative sentence that doesn't define the answer (e.g. fix "Coach criticised the forwards..." -> "Forwards criticised by their coach for missing late chances"; fix "Local ones..." for VOTERS -> "Residents who cast ballots in Tuesday's runoff").
2. MULTI-WORD AMBIGUITY: If the source article names a two-word term (e.g. "Silver Pine") and the answer is only one of those words, explicitly specify "First word of..." or "Second word of..." and double-check the exact word order against the article text (never say "First word" for the second word). If a headline contains two adjacent same-length words that could both fit the clue, disambiguate clearly so only the exact answer fits. Never say "Second word of the ... surname" for a single-word surname.
3. NO META-PHRASING / OBSCURE BYLINES: Remove "Word for...", "Adjective used by...", "per headline", "per body", "per the article body", "in the article body", or obscure columnist names; replace with crisp news phrasing.
4. PRESERVE DIFFICULTY TIER & DICTIONARY-TEST RULE:
   - For "beat_deep" clues: keep the clue anchored to a BODY-only detail so someone who read the body solves it unmistakably, while someone who ONLY saw the headline CANNOT solve it via a generic dictionary synonym (never turn a beat_deep clue into a plain definition like "Early morning meal..." or "Small vessel...").
   - For "headline_accessible" clues: keep the clue crisp and unmistakably tied to the headline.
5. ZERO ANSWER LEAK, PG TONE & NO DISTRACTOR OPENERS: The answer MUST NOT appear anywhere inside the clue (even across word boundaries). Keep clues newspaper-clean (NYT Mini tone) and avoid putting a prominent same-length distractor word (like a person's 5-letter first name for a 5-letter surname) in the clue. Keep clues 5-14 words.

If a clue is already sharp, grammatical, unambiguous, and matches its tier, return it unchanged.
Return ONLY valid JSON:
{
  "clues": [
    {"id": "1A", "clue": "Polished crisp clue"}
  ]
}"""


GIVEAWAY_AUDIT_SYSTEM_PROMPT = """You are auditing candidate body-only crossword clues for an editor.
You are given ONLY today's headlines (NO article bodies) and a list of numbered clues with their exact letter lengths.
Try to guess each entry using ONLY the provided headlines and general English/world knowledge.
- If you can confidently deduce the exact answer from the clue + headlines + general knowledge alone, output that uppercase A-Z word.
- If the clue genuinely depends on an article body detail you cannot see, output "" (empty string).

Return ONLY valid JSON:
{
  "guesses": [
    {"idx": 0, "guess": "BREAKFAST"},
    {"idx": 1, "guess": ""}
  ]
}"""


def _visible_article_text(art: NewsArticle) -> str:
    body = art.description[:ARTICLE_BODY_MAX_CHARS].strip() if art.description else ""
    if body and body.lower() != art.title.lower():
        return f"{art.title}. {body}"
    return art.title


def _format_edition_for_creator(articles: Sequence[NewsArticle]) -> str:
    lines: List[str] = []
    for art in articles:
        body = art.description[:ARTICLE_BODY_MAX_CHARS].strip() if art.description else ""
        if body and body.lower() != art.title.lower():
            lines.append(
                f"[{art.article_id}] ({art.topic}) HEADLINE: {art.title}\n"
                f"    BODY: {body}"
            )
        else:
            lines.append(f"[{art.article_id}] ({art.topic}) HEADLINE: {art.title}")
    return "\n".join(lines)


def _format_creator_user_prompt(
    news_date: str,
    articles: Sequence[NewsArticle],
    policy: CreatorPolicy,
    target_counts: Dict[str, int],
    extra_note: str = "",
) -> str:
    guidelines_md = "\n".join(f"- {g}" for g in policy.editorial_guidelines)
    spec_desc = (
        "broad and approachable"
        if policy.clue_specificity < 0.35
        else "moderately specific to today's stories"
        if policy.clue_specificity < 0.65
        else "tightly anchored to specific news facts rather than generic dictionary definitions"
    )
    total_requested = sum(target_counts.values())
    prompt = f"""Date: {news_date}

ACTIVE CREATOR POLICY (learned through Round {policy.round_num}):
- Final puzzle topic targets (8 words): {policy.topic_targets}
- Final puzzle tier targets (8 words): {policy.tier_targets}
- Clue specificity level: {policy.clue_specificity:.2f} ({spec_desc})
- Max proper nouns in final 8-word puzzle: {policy.max_proper_nouns}

ACTIVE EDITORIAL GUIDELINES (follow every rule carefully):
{guidelines_md}

CANDIDATE POOL REQUEST:
Generate {total_requested} verified candidates distributed approximately as:
- sports: {target_counts.get('sports', 0)}
- entertainment: {target_counts.get('entertainment', 0)}
- current_affairs: {target_counts.get('current_affairs', 0)}
- other: {target_counts.get('other', 0)}

Within each requested beat topic, include a healthy spread of "headline_accessible", "bridge", and "beat_deep" candidates
(proportional to tier targets {policy.tier_targets}). Remember: for "beat_deep", draw the clue detail from BODY (not HEADLINE)!
{extra_note}

TODAY'S VERIFIED NEWS EDITION ({len(articles)} articles):
{_format_edition_for_creator(articles)}
"""
    return prompt


def _clean_clue_text(raw: Any) -> str:
    """Collapse whitespace and strip only balanced outer double quotes."""
    text = re.sub(r"\s+", " ", str(raw or "")).strip()
    if len(text) >= 2 and text.startswith('"') and text.endswith('"'):
        text = text[1:-1].strip()
    return text


def _verify_candidates(
    raw_items: Any,
    articles_by_id: Dict[str, NewsArticle],
) -> List[ClueCandidate]:
    """Programmatically verify every LLM candidate for grounding, format, and zero leaks."""
    if not isinstance(raw_items, list):
        return []

    verified: List[ClueCandidate] = []
    seen_pairs: set[Tuple[str, str]] = set()

    for item in raw_items:
        if not isinstance(item, dict):
            continue
        aid = str(item.get("article_id", "")).strip()
        art = articles_by_id.get(aid)
        if art is None:
            continue

        raw_ans = re.sub(r"[^A-Za-z]", "", str(item.get("answer", ""))).upper()
        if not is_clean_answer(raw_ans):
            continue

        # Must appear verbatim within the exact text window visible to in-beat players
        if not word_in_text(raw_ans, _visible_article_text(art)):
            continue

        clue = _clean_clue_text(item.get("clue", ""))
        if not is_clean_clue(clue, raw_ans):
            continue

        tier = str(item.get("tier", "bridge")).strip().lower()
        if tier not in TIERS:
            tier = "bridge"

        has_rich_body = bool(
            art.description
            and len(art.description) >= 140
            and art.description.lower() != art.title.lower()
        )
        in_headline = word_in_text(raw_ans, art.title)

        # Strictly enforce honest tier labels relative to headline vs article body
        if tier == "beat_deep" and (not has_rich_body or in_headline):
            tier = "bridge"
        if tier == "headline_accessible" and not in_headline:
            tier = "bridge"

        is_proper = bool(item.get("is_proper_noun", False))
        try:
            q_score = max(0.1, min(1.0, float(item.get("quality_score", 0.8))))
        except (TypeError, ValueError):
            q_score = 0.8

        key = (raw_ans, tier)
        if key in seen_pairs:
            continue
        seen_pairs.add(key)

        verified.append(
            ClueCandidate(
                answer=raw_ans,
                clue=clue,
                topic=art.topic,
                article=art,
                tier=tier,
                is_proper_noun=is_proper,
                quality_score=q_score,
                in_headline=in_headline,
            )
        )

    # Deduplicate same answer keeping highest quality (or matching preferred tier diversity)
    by_ans: Dict[str, ClueCandidate] = {}
    for c in sorted(verified, key=lambda x: x.quality_score, reverse=True):
        if c.answer not in by_ans:
            by_ans[c.answer] = c
    return list(by_ans.values())


def _desired_pool_counts(policy: CreatorPolicy) -> Dict[str, int]:
    """Request ~4-5x candidates per active topic so the 9x9 grid solver has rich intersections."""
    counts: Dict[str, int] = {}
    for t in TOPICS:
        tgt = policy.topic_targets.get(t, 0)
        counts[t] = max(tgt * 5, 4) if tgt > 0 else 2
    return counts


def create_puzzle(
    news_date: str,
    puzzle_id: str,
    policy: CreatorPolicy,
    llm: LLMClient,
    cache_dir: Optional[Path] = None,
    refresh_news: bool = False,
) -> Tuple[Dict[str, object], List[PlacedWord], List[NewsArticle]]:
    """Build a valid 9x9 8-word daily-news puzzle following `policy`."""
    policy = policy.normalized()
    all_articles = fetch_news_for_date(news_date, cache_dir=cache_dir, refresh=refresh_news)
    daily_edition = select_daily_edition(all_articles)
    articles_by_id = {a.article_id: a for a in daily_edition}

    pool_counts = _desired_pool_counts(policy)
    user_prompt = _format_creator_user_prompt(news_date, daily_edition, policy, pool_counts)

    resp = llm.generate_json(
        role="creator",
        system_prompt=CREATOR_SYSTEM_PROMPT,
        user_prompt=user_prompt,
        temperature=0.35,
        max_tokens=4096,
    )
    candidates = _verify_candidates(
        resp.get("candidates", []) if isinstance(resp, dict) else resp,
        articles_by_id,
    )
    candidates = _audit_beat_deep_giveaways(candidates, daily_edition, llm)

    # Replenish if any active topic OR required tier (especially true body-only beat_deep) is thin
    deficits: Dict[str, int] = {}
    for t in TOPICS:
        need = policy.topic_targets.get(t, 0)
        have = sum(1 for c in candidates if c.topic == t)
        if need > 0 and have < need + 4:
            deficits[t] = max(6, (need + 5) - have)

    need_deep = policy.tier_targets.get("beat_deep", 0)
    have_deep = sum(1 for c in candidates if c.tier == "beat_deep")
    deep_deficit = max(0, (need_deep + 4) - have_deep) if need_deep > 0 else 0

    need_hl = policy.tier_targets.get("headline_accessible", 0)
    have_hl = sum(1 for c in candidates if c.tier == "headline_accessible")
    hl_deficit = max(0, (need_hl + 3) - have_hl) if need_hl > 0 else 0

    if deficits or deep_deficit > 0 or hl_deficit > 0 or len(candidates) < 24:
        if not deficits:
            deficits = {t: 5 for t in TOPICS if policy.topic_targets.get(t, 0) > 0}
        existing_ans = sorted({c.answer for c in candidates})
        tier_notes: List[str] = []
        if deep_deficit > 0:
            tier_notes.append(
                f"URGENT: We need at least {deep_deficit} more TRUE 'beat_deep' candidates across active beats "
                f"(answer MUST appear in BODY and MUST NOT appear in HEADLINE, from articles with full BODY text)."
            )
        if hl_deficit > 0:
            tier_notes.append(
                f"Also include at least {hl_deficit} crisp 'headline_accessible' candidates whose answer appears verbatim in HEADLINE."
            )
        extra_note = (
            f"\nREPLENISHMENT PASS: Do NOT repeat these answers: {', '.join(existing_ans[:45])}. "
            + " ".join(tier_notes)
            + " Prioritize short-to-medium (4-7 letter) vivid words with common vowels/consonants (A,E,I,O,R,S,T,N,L) "
            f"for clean 9x9 grid intersections."
        )
        rep_prompt = _format_creator_user_prompt(
            news_date, daily_edition, policy, deficits, extra_note=extra_note
        )
        rep_resp = llm.generate_json(
            role="creator",
            system_prompt=CREATOR_SYSTEM_PROMPT,
            user_prompt=rep_prompt,
            temperature=0.45,
            max_tokens=3072,
        )
        extra_cands = _verify_candidates(
            rep_resp.get("candidates", []) if isinstance(rep_resp, dict) else rep_resp,
            articles_by_id,
        )
        extra_cands = _audit_beat_deep_giveaways(extra_cands, daily_edition, llm)
        existing_set = {c.answer for c in candidates}
        for c in extra_cands:
            if c.answer not in existing_set:
                candidates.append(c)
                existing_set.add(c.answer)

    if len(candidates) < WORD_COUNT:
        raise RuntimeError(
            f"Insufficient verified clue candidates ({len(candidates)}) for {news_date}"
        )

    seed_bytes = hashlib.sha256(f"{news_date}:{puzzle_id}:{policy.round_num}".encode()).digest()
    rng = random.Random(int.from_bytes(seed_bytes[:8], "big"))

    best_grid, best_placed = solve_crossword(candidates, policy, rng)
    best_placed = _polish_placed_clues(best_placed, daily_edition, llm)

    puzzle_dict: Dict[str, object] = {
        "puzzle_id": puzzle_id,
        "news_date": news_date,
        "grid": best_grid,
        "words": [w.to_json_dict() for w in best_placed],
        "plays": [],
    }
    return puzzle_dict, best_placed, daily_edition


def _audit_beat_deep_giveaways(
    candidates: List[ClueCandidate],
    articles: Sequence[NewsArticle],
    llm: LLMClient,
) -> List[ClueCandidate]:
    """Self-audit beat_deep candidates using ONLY headlines (never bodies) on the Creator's own model.

    If a beat_deep clue is solvable from headlines + general knowledge alone (a dictionary/trivia giveaway),
    demote it to 'bridge' before grid packing so beat_deep slots genuinely require reading the full article.
    """
    deep_indices = [i for i, c in enumerate(candidates) if c.tier == "beat_deep"]
    if not deep_indices:
        return candidates

    headlines_str = "\n".join(f"- {a.title}" for a in articles)
    clue_lines = "\n".join(
        f"  {idx}: ({len(candidates[cand_i].answer)} letters) {candidates[cand_i].clue}"
        for idx, cand_i in enumerate(deep_indices)
    )
    user_prompt = (
        f"TODAY'S HEADLINES ONLY (no article bodies):\n{headlines_str}\n\n"
        f"CLUES TO AUDIT:\n{clue_lines}\n\n"
        'Return JSON: {"guesses": [{"idx": 0, "guess": "<UPPERCASE_OR_EMPTY>"}, ...]}'
    )
    try:
        resp = llm.generate_json(
            role="creator",
            system_prompt=GIVEAWAY_AUDIT_SYSTEM_PROMPT,
            user_prompt=user_prompt,
            temperature=0.0,
            max_tokens=1024,
        )
    except Exception:
        return candidates

    raw_guesses = resp.get("guesses") if isinstance(resp, dict) else None
    if not isinstance(raw_guesses, list):
        return candidates

    for row in raw_guesses:
        if not isinstance(row, dict):
            continue
        try:
            idx = int(row.get("idx", -1))
        except (TypeError, ValueError):
            continue
        if not (0 <= idx < len(deep_indices)):
            continue
        guess = re.sub(r"[^A-Z]", "", str(row.get("guess", "")).strip().upper())
        cand = candidates[deep_indices[idx]]
        if guess and guess == cand.answer:
            cand.tier = "bridge"
    return candidates


def _polish_placed_clues(
    placed: List[PlacedWord],
    articles: Sequence[NewsArticle],
    llm: LLMClient,
) -> List[PlacedWord]:
    """Run a single copy-edit pass on the 8 selected clues to eliminate awkward or ambiguous phrasing."""
    by_url = {a.url: a for a in articles}
    items: List[str] = []
    for w in placed:
        art = by_url.get(w.source.get("url", ""))
        title = art.title if art else w.source.get("title", "")
        body = (art.description[:ARTICLE_BODY_MAX_CHARS].strip() if art and art.description else "")
        items.append(
            f"- {w.id} | answer={w.answer} ({len(w.answer)} letters) | topic={w.topic} | tier={w.tier} | "
            f"in_headline={w.in_headline}\n"
            f"  DRAFT CLUE: {w.clue}\n"
            f"  HEADLINE: {title}\n"
            f"  BODY: {body}"
        )
    user_prompt = (
        "Review and polish these 8 daily-news crossword clues for grammar, part-of-speech alignment, "
        "unambiguity, and crisp NYT-Mini readability while strictly preserving each word's tier:\n\n"
        + "\n".join(items)
    )
    try:
        resp = llm.generate_json(
            role="creator",
            system_prompt=EDITORIAL_POLISH_SYSTEM_PROMPT,
            user_prompt=user_prompt,
            temperature=0.15,
            max_tokens=1536,
        )
    except Exception:
        return placed

    raw_clues = resp.get("clues") if isinstance(resp, dict) else None
    if not isinstance(raw_clues, list):
        return placed

    updates: Dict[str, str] = {}
    for row in raw_clues:
        if isinstance(row, dict) and row.get("id") and row.get("clue"):
            updates[str(row["id"]).strip().upper()] = _clean_clue_text(row["clue"])

    for w in placed:
        new_clue = updates.get(w.id)
        if new_clue and is_clean_clue(new_clue, w.answer):
            w.clue = new_clue
    return placed
