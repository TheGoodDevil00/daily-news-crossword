"""Puzzle creator that builds 9x9 8-word news crosswords according to CreatorPolicy."""
from __future__ import annotations

import hashlib
import random
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from .clue_generator import build_candidates_for_articles
from .grid_builder import find_candidate_grids
from .lexicon import content_tokens
from .models import ClueCandidate, CreatorPolicy, NewsArticle, PlacedWord, TOPICS, WORD_COUNT
from .news_fetcher import fetch_news_for_date


def _slot_specs_from_policy(policy: CreatorPolicy) -> List[Tuple[str, bool, bool]]:
    """Return 8 slot requirements: (topic, want_easy_bridge, want_headline_visible_for_non_sports)."""
    specs: List[Tuple[str, bool, bool]] = []
    # Normalize topic counts to sum to 8
    counts = dict(policy.topic_targets)
    total = sum(counts.values())
    if total != WORD_COUNT:
        diff = WORD_COUNT - total
        counts["entertainment"] = max(0, counts.get("entertainment", 0) + diff)

    topic_list: List[str] = []
    for t in TOPICS:
        topic_list.extend([t] * counts.get(t, 0))
    topic_list = topic_list[:WORD_COUNT]

    # Decide which slots should be easy general-lexicon bridges
    # Prefer distributing easy bridges across topics so every persona gets cross-topic footholds
    easy_slots = set()
    easy_needed = max(0, min(WORD_COUNT, policy.easy_bridge_target))
    by_topic_idxs: Dict[str, List[int]] = {t: [] for t in TOPICS}
    for i, t in enumerate(topic_list):
        by_topic_idxs[t].append(i)

    # Round-robin across topics so easy bridges aren't all in one topic
    order_topics = ["sports", "entertainment", "current_affairs", "other"]
    ptr = 0
    while len(easy_slots) < easy_needed and ptr < 32:
        t = order_topics[ptr % len(order_topics)]
        for idx in by_topic_idxs[t]:
            if idx not in easy_slots:
                easy_slots.add(idx)
                break
        ptr += 1

    # Decide which non-sports slots should be headline-visible (solvable by sports_fan)
    non_sports_idxs = [i for i, t in enumerate(topic_list) if t != "sports"]
    # Easy slots that are in headlines naturally count; prioritize easy slots first, then others
    non_sports_sorted = sorted(non_sports_idxs, key=lambda i: (0 if i in easy_slots else 1, i))
    headline_slots = set(non_sports_sorted[: max(0, min(len(non_sports_idxs), policy.non_sports_headline_target))])

    for i, t in enumerate(topic_list):
        specs.append((t, i in easy_slots, i in headline_slots))
    return specs


def _rank_candidates_for_slot(
    candidates: List[ClueCandidate],
    topic: str,
    want_easy: bool,
    want_headline: bool,
    policy: CreatorPolicy,
) -> List[ClueCandidate]:
    """Rank all ClueCandidates by suitability for a specific slot specification."""
    scored: List[Tuple[float, ClueCandidate]] = []
    for c in candidates:
        ctx_overlap = len(content_tokens(c.clue) & content_tokens(c.article.full_text))
        if ctx_overlap < policy.min_in_scope_overlap:
            continue

        score = c.salience
        if c.topic == topic:
            score += 10.0
        else:
            score -= 6.0  # fallback only if exact topic lacks packable words

        if want_easy:
            if c.difficulty == "easy" and c.in_lexicon:
                score += 6.0
            elif c.in_lexicon:
                score += 2.0
            else:
                score -= 3.0
        else:
            if c.difficulty == "easy":
                score -= 2.5

        if topic != "sports":
            if want_headline:
                if c.in_headline and c.uses_headline_context:
                    score += 4.5
                elif c.in_headline:
                    score += 1.5
                else:
                    score -= 3.0
            else:
                # Prefer body-only or hard body-anchored clues so sports_fan doesn't sweep all 8
                if not c.in_headline:
                    score += 4.5
                elif not c.uses_headline_context:
                    score += 3.0
                else:
                    score -= 2.0
                if not want_easy and c.in_lexicon:
                    score -= 3.5

        # Prefer mid-length words (4..7) that intersect cleanly on a 9x9 grid
        if 4 <= len(c.answer) <= 7:
            score += 1.0

        scored.append((score, c))

    scored.sort(key=lambda x: (x[0], x[1].answer), reverse=True)
    # Deduplicate by answer keeping highest-scoring clue variant per slot
    out: List[ClueCandidate] = []
    seen_ans = set()
    for _, c in scored:
        if c.answer not in seen_ans:
            seen_ans.add(c.answer)
            out.append(c)
    return out


def _score_grid(
    grid: List[str],
    placed: List[PlacedWord],
    policy: CreatorPolicy,
) -> float:
    """Evaluate a valid grid against CreatorPolicy (without running Player)."""
    score = 0.0

    # 1. Topic match
    actual_topics = {t: sum(1 for w in placed if w.topic == t) for t in TOPICS}
    for t in TOPICS:
        score -= 4.0 * abs(actual_topics[t] - policy.topic_targets.get(t, 0))

    # 2. Easy bridge count match
    actual_easy = sum(1 for w in placed if w.difficulty == "easy" and w.in_lexicon)
    score -= 2.5 * abs(actual_easy - policy.easy_bridge_target)

    # 3. Non-sports headline visibility match
    actual_non_sports_hl = sum(
        1 for w in placed
        if w.topic != "sports" and w.in_headline and w.uses_headline_context
    )
    score -= 2.5 * abs(actual_non_sports_hl - policy.non_sports_headline_target)

    # 4. Crossing density (intersections per word)
    letter_usage = [[0] * 9 for _ in range(9)]
    for w in placed:
        dr, dc = (0, 1) if w.direction == "across" else (1, 0)
        for i in range(len(w.answer)):
            letter_usage[w.row - 1 + i * dr][w.col - 1 + i * dc] += 1
    total_crossings = sum(1 for r in range(9) for c in range(9) if letter_usage[r][c] >= 2)
    score += policy.prefer_crossings * total_crossings

    # 5. Streak guard for sports_fan (only if enabled in policy)
    if policy.streak_guard_enabled:
        likely_sports_solves = []
        for w in placed:
            accessible = (
                w.topic == "sports"
                or (w.in_headline and w.uses_headline_context)
                or (w.difficulty == "easy" and w.in_lexicon)
            )
            likely_sports_solves.append(accessible)

        # Check if 3 consecutive False appear before 5 True have landed
        streak = 0
        solves_before_fail = 0
        failed_early = False
        for ok in likely_sports_solves:
            if ok:
                solves_before_fail += 1
                streak = 0
            else:
                streak += 1
                if streak >= 3 and solves_before_fail < 5:
                    failed_early = True
                    break
        if failed_early:
            score -= 60.0
        else:
            score += 12.0
        # Extra bonus for having an accessible word in slot 1 & slot 2
        if likely_sports_solves[0]:
            score += 3.0
        if likely_sports_solves[1]:
            score += 2.0

    return score


def create_puzzle(
    news_date: str,
    puzzle_id: str,
    policy: CreatorPolicy,
    cache_dir: Optional[Path] = None,
    refresh_news: bool = False,
) -> Tuple[Dict[str, object], List[PlacedWord], List[NewsArticle]]:
    """Build a valid 9x9 8-word puzzle for `news_date` following `policy`."""
    articles = fetch_news_for_date(news_date, cache_dir=cache_dir, refresh=refresh_news)
    all_candidates = build_candidates_for_articles(articles)
    if len(all_candidates) < 20:
        raise RuntimeError(f"Insufficient clue candidates ({len(all_candidates)}) for {news_date}")

    specs = _slot_specs_from_policy(policy)
    slot_pools = [
        _rank_candidates_for_slot(all_candidates, topic, want_easy, want_hl, policy)[:25]
        for topic, want_easy, want_hl in specs
    ]

    # Seed deterministically from news_date + round_num so runs are reproducible
    seed_bytes = hashlib.sha256(f"{news_date}:{puzzle_id}:{policy.round_num}".encode()).digest()
    rng = random.Random(int.from_bytes(seed_bytes[:8], "big"))

    grids = find_candidate_grids(
        slot_pools,
        rng=rng,
        max_solutions=16,
        steps_per_restart=450,
        restarts=60,
    )

    # Fallback: relax slot pools to top general candidates if strict topic pools didn't pack
    if not grids:
        fallback_pool = sorted(all_candidates, key=lambda c: c.salience, reverse=True)
        dedup_fb: List[ClueCandidate] = []
        seen_a = set()
        for c in fallback_pool:
            if c.answer not in seen_a:
                seen_a.add(c.answer)
                dedup_fb.append(c)
        relaxed_pools = [
            (pool + dedup_fb[:30])[:35] for pool in slot_pools
        ]
        grids = find_candidate_grids(
            relaxed_pools,
            rng=rng,
            max_solutions=10,
            steps_per_restart=600,
            restarts=60,
        )

    if not grids:
        raise RuntimeError(f"Failed to pack an 8-word 9x9 grid for {news_date}")

    best_grid, best_placed = max(
        grids,
        key=lambda gp: _score_grid(gp[0], gp[1], policy),
    )

    puzzle_dict: Dict[str, object] = {
        "puzzle_id": puzzle_id,
        "news_date": news_date,
        "grid": best_grid,
        "words": [w.to_json_dict() for w in best_placed],
        "plays": [],
    }
    return puzzle_dict, best_placed, articles
