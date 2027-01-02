"""Combinatorial 9x9 connected 8-word crossword grid builder and policy-guided selector."""
from __future__ import annotations

import random
from typing import Dict, List, Optional, Sequence, Tuple

from .models import ClueCandidate, CreatorPolicy, GRID_SIZE, PlacedWord, TIERS, TOPICS, WORD_COUNT


def compute_grid_numbering(grid: Sequence[str]) -> Dict[str, Tuple[str, int, int, str]]:
    """Compute standard crossword numbering & runs identically to check_puzzle.py."""
    at = lambda r, c: grid[r][c] if 0 <= r < GRID_SIZE and 0 <= c < GRID_SIZE else "#"
    runs: Dict[str, Tuple[str, int, int, str]] = {}
    n = 0
    for r in range(GRID_SIZE):
        for c in range(GRID_SIZE):
            if at(r, c) == "#":
                continue
            starts = []
            for d, dr, dc in (("across", 0, 1), ("down", 1, 0)):
                if at(r - dr, c - dc) == "#" and at(r + dr, c + dc) != "#":
                    w, y, x = "", r, c
                    while at(y, x) != "#":
                        w += at(y, x)
                        y += dr
                        x += dc
                    starts.append((d, w))
            if starts:
                n += 1
                for d, w in starts:
                    runs[f"{n}{d[0].upper()}"] = (d, r + 1, c + 1, w)
    return runs


def is_connected(grid: Sequence[str]) -> bool:
    cells = {(r, c) for r in range(GRID_SIZE) for c in range(GRID_SIZE) if grid[r][c] != "#"}
    if not cells:
        return False
    seen = set()
    todo = [next(iter(cells))]
    while todo:
        r, c = todo.pop()
        if (r, c) in seen or (r, c) not in cells:
            continue
        seen.add((r, c))
        todo.extend([(r + 1, c), (r - 1, c), (r, c + 1), (r, c - 1)])
    return seen == cells


def count_intersections(placed: Sequence[PlacedWord]) -> int:
    usage = [[0] * GRID_SIZE for _ in range(GRID_SIZE)]
    for w in placed:
        dr, dc = (0, 1) if w.direction == "across" else (1, 0)
        for i in range(len(w.answer)):
            usage[w.row - 1 + i * dr][w.col - 1 + i * dc] += 1
    return sum(1 for r in range(GRID_SIZE) for c in range(GRID_SIZE) if usage[r][c] >= 2)


def word_crossing_counts(placed: Sequence[PlacedWord]) -> Dict[str, int]:
    usage = [[0] * GRID_SIZE for _ in range(GRID_SIZE)]
    for w in placed:
        dr, dc = (0, 1) if w.direction == "across" else (1, 0)
        for i in range(len(w.answer)):
            usage[w.row - 1 + i * dr][w.col - 1 + i * dc] += 1
    out: Dict[str, int] = {}
    for w in placed:
        dr, dc = (0, 1) if w.direction == "across" else (1, 0)
        out[w.id] = sum(1 for i in range(len(w.answer)) if usage[w.row - 1 + i * dr][w.col - 1 + i * dc] >= 2)
    return out


class GridState:
    def __init__(self) -> None:
        self.chars: List[List[str]] = [["#"] * GRID_SIZE for _ in range(GRID_SIZE)]
        # bitmask: 1 = across, 2 = down
        self.dirs: List[List[int]] = [[0] * GRID_SIZE for _ in range(GRID_SIZE)]
        self.placements: List[Tuple[ClueCandidate, str, int, int]] = []

    def can_place(self, word: str, direction: str, r0: int, c0: int, require_intersect: bool) -> int:
        """Return number of intersections if placement is valid, else -1."""
        length = len(word)
        dr, dc = (0, 1) if direction == "across" else (1, 0)
        dir_bit = 1 if direction == "across" else 2

        if r0 < 0 or c0 < 0 or r0 + (length - 1) * dr >= GRID_SIZE or c0 + (length - 1) * dc >= GRID_SIZE:
            return -1

        # Cells immediately before and after word must be '#' or out of bounds
        br, bc = r0 - dr, c0 - dc
        if 0 <= br < GRID_SIZE and 0 <= bc < GRID_SIZE and self.chars[br][bc] != "#":
            return -1
        ar, ac = r0 + length * dr, c0 + length * dc
        if 0 <= ar < GRID_SIZE and 0 <= ac < GRID_SIZE and self.chars[ar][ac] != "#":
            return -1

        intersections = 0
        for i, ch in enumerate(word):
            y, x = r0 + i * dr, c0 + i * dc
            existing = self.chars[y][x]
            if existing == "#":
                # Perpendicular neighbors must be empty so no stray 2+ letter runs form
                for py, px in ((y - dc, x - dr), (y + dc, x + dr)):
                    if 0 <= py < GRID_SIZE and 0 <= px < GRID_SIZE and self.chars[py][px] != "#":
                        return -1
            else:
                if existing != ch:
                    return -1
                if self.dirs[y][x] & dir_bit:
                    return -1
                intersections += 1

        if require_intersect and intersections == 0:
            return -1
        return intersections

    def place(self, cand: ClueCandidate, direction: str, r0: int, c0: int) -> List[Tuple[int, int, str, int]]:
        dr, dc = (0, 1) if direction == "across" else (1, 0)
        dir_bit = 1 if direction == "across" else 2
        undo: List[Tuple[int, int, str, int]] = []
        for i, ch in enumerate(cand.answer):
            y, x = r0 + i * dr, c0 + i * dc
            undo.append((y, x, self.chars[y][x], self.dirs[y][x]))
            self.chars[y][x] = ch
            self.dirs[y][x] |= dir_bit
        self.placements.append((cand, direction, r0, c0))
        return undo

    def unplace(self, undo: List[Tuple[int, int, str, int]]) -> None:
        self.placements.pop()
        for y, x, old_c, old_d in undo:
            self.chars[y][x] = old_c
            self.dirs[y][x] = old_d

    def to_grid_rows(self) -> List[str]:
        return ["".join(row) for row in self.chars]


def build_placed_words(state: GridState) -> Optional[Tuple[List[str], List[PlacedWord]]]:
    """Convert completed GridState into standard numbered PlacedWords, verifying all invariants."""
    grid = state.to_grid_rows()
    runs = compute_grid_numbering(grid)
    if len(runs) != WORD_COUNT or not is_connected(grid):
        return None

    by_pos: Dict[Tuple[str, int, int, str], ClueCandidate] = {
        (direction, r0 + 1, c0 + 1, cand.answer): cand
        for cand, direction, r0, c0 in state.placements
    }

    def sort_key(wid: str) -> Tuple[int, int]:
        return (int(wid[:-1]), 0 if wid.endswith("A") else 1)

    placed: List[PlacedWord] = []
    for wid in sorted(runs.keys(), key=sort_key):
        d, r1, c1, ans = runs[wid]
        cand = by_pos.get((d, r1, c1, ans))
        if cand is None:
            return None
        placed.append(
            PlacedWord(
                id=wid,
                direction=d,
                row=r1,
                col=c1,
                answer=ans,
                clue=cand.clue,
                topic=cand.topic,
                source=cand.to_source_dict(),
                tier=cand.tier,
                is_proper_noun=cand.is_proper_noun,
                quality_score=cand.quality_score,
                in_headline=cand.in_headline,
            )
        )
    if len({w.answer for w in placed}) != WORD_COUNT:
        return None
    return grid, placed


def score_grid(grid: Sequence[str], placed: Sequence[PlacedWord], policy: CreatorPolicy) -> float:
    """Evaluate a valid 9x9 grid purely against CreatorPolicy (never touching Player)."""
    score = 0.0

    # 1. Topic distribution alignment
    actual_topics = {t: sum(1 for w in placed if w.topic == t) for t in TOPICS}
    for t in TOPICS:
        score -= 9.0 * abs(actual_topics[t] - policy.topic_targets.get(t, 0))

    # 2. Clue tier distribution alignment (strict enough that solver honors Optimizer tier targets)
    actual_tiers = {tr: sum(1 for w in placed if w.tier == tr) for tr in TIERS}
    for tr in TIERS:
        score -= 8.5 * abs(actual_tiers[tr] - policy.tier_targets.get(tr, 0))

    # 2b. Per-beat balance of beat_deep AND headline_accessible words (symmetric footholds & deep clues across beats)
    active_beats = [t for t in ("sports", "entertainment", "current_affairs") if policy.topic_targets.get(t, 0) > 0]
    deep_by_beat = {t: sum(1 for w in placed if w.tier == "beat_deep" and w.topic == t) for t in active_beats}
    hl_by_beat = {t: sum(1 for w in placed if w.tier == "headline_accessible" and w.topic == t) for t in active_beats}
    deep_topics = sum(1 for c in deep_by_beat.values() if c > 0)
    hl_topics = sum(1 for c in hl_by_beat.values() if c > 0)
    score += 5.0 * deep_topics + 5.0 * hl_topics
    # Penalize stacking multiple beat_deep or headline_accessible words in one beat while another active beat gets 0
    if active_beats:
        if actual_tiers["beat_deep"] <= len(active_beats):
            score -= 6.0 * sum(max(0, c - 1) for c in deep_by_beat.values())
        if actual_tiers["headline_accessible"] <= len(active_beats):
            score -= 6.0 * sum(max(0, c - 1) for c in hl_by_beat.values())
        elif hl_topics < len(active_beats):
            score -= 6.0 * (len(active_beats) - hl_topics)

    # 3. Crossing density
    intersections = count_intersections(placed)
    score += (1.5 + 3.0 * policy.crossing_weight) * intersections

    # 4. Balanced Across / Down orientation
    across_cnt = sum(1 for w in placed if w.direction == "across")
    if 3 <= across_cnt <= 5:
        score += 3.0
    else:
        score -= 2.5 * abs(across_cnt - 4)

    # 5. Distinct source article diversity (strongly prefer 8 unique stories, penalize duplicates)
    unique_urls = len({w.source["url"] for w in placed})
    duplicate_urls = len(placed) - unique_urls
    score += 3.5 * unique_urls - 12.0 * duplicate_urls

    # 6. Proper noun cap
    proper_cnt = sum(1 for w in placed if w.is_proper_noun)
    if proper_cnt > policy.max_proper_nouns:
        score -= 4.0 * (proper_cnt - policy.max_proper_nouns)

    # 7. Average clue quality score from Creator
    mean_q = sum(w.quality_score for w in placed) / max(1, len(placed))
    score += 4.0 * mean_q

    # 8. Grid spread aesthetic (avoid squishing all words into one corner)
    rows_used = {r for r in range(GRID_SIZE) if any(ch != "#" for ch in grid[r])}
    cols_used = {c for c in range(GRID_SIZE) if any(grid[r][c] != "#" for r in range(GRID_SIZE))}
    score += 0.35 * (len(rows_used) + len(cols_used))

    return score


def _build_slot_plan(policy: CreatorPolicy, rng: random.Random) -> List[Tuple[str, str]]:
    """Expand policy topic_targets and tier_targets into 8 balanced (topic, desired_tier) pairs."""
    # Round-robin active beats so BOTH beat_deep and headline_accessible spread fairly across all 3 beats
    beat_order = [t for t in ("sports", "entertainment", "current_affairs") if policy.topic_targets.get(t, 0) > 0]
    rng.shuffle(beat_order)
    rem_counts = {t: policy.topic_targets.get(t, 0) for t in TOPICS}

    topics_list: List[str] = []
    while sum(rem_counts[t] for t in beat_order) > 0:
        for t in beat_order:
            if rem_counts[t] > 0:
                topics_list.append(t)
                rem_counts[t] -= 1
    topics_list.extend(["other"] * rem_counts.get("other", 0))
    topics_list = topics_list[:WORD_COUNT]

    tiers_list: List[str] = []
    for tr in TIERS:
        tiers_list.extend([tr] * policy.tier_targets.get(tr, 0))
    tiers_list = tiers_list[:WORD_COUNT]

    # Assign beat_deep first (slots 0,1,2 -> 1 per beat), then headline_accessible (next round-robin cycle -> 1 per beat), then bridge
    tier_priority = {"beat_deep": 0, "headline_accessible": 1, "bridge": 2}
    tiers_sorted = sorted(tiers_list, key=lambda x: tier_priority.get(x, 2))

    return list(zip(topics_list, tiers_sorted))


def _find_grids_for_pools(
    candidates: Sequence[ClueCandidate],
    policy: CreatorPolicy,
    rng: random.Random,
    strict_topic: bool,
    max_solutions: int,
    restarts: int,
    steps_per_restart: int,
    require_unique_urls: bool = False,
) -> List[Tuple[List[str], List[PlacedWord]]]:
    solutions: List[Tuple[List[str], List[PlacedWord]]] = []
    seen_sigs = set()

    for restart_idx in range(restarts):
        if len(solutions) >= max_solutions:
            break

        slot_plan = _build_slot_plan(policy, rng)
        # Build ranked candidate pools per slot
        slot_pools: List[List[ClueCandidate]] = []
        for want_topic, want_tier in slot_plan:
            scored: List[Tuple[float, ClueCandidate]] = []
            for c in candidates:
                if strict_topic and c.topic != want_topic:
                    continue
                s = c.quality_score * 3.0 + rng.uniform(0.0, 1.4)
                if c.topic == want_topic:
                    s += 6.0
                if c.tier == want_tier:
                    s += 5.5
                if 4 <= len(c.answer) <= 7:
                    s += 1.0
                scored.append((s, c))
            scored.sort(key=lambda x: x[0], reverse=True)
            pool = [c for _, c in scored[:16]]
            if not pool:
                pool = list(candidates[:16])
            slot_pools.append(pool)

        # Place slots with smallest pools / longest words first (MRV heuristic)
        slot_order = list(range(WORD_COUNT))
        slot_order.sort(
            key=lambda idx: (
                len(slot_pools[idx]),
                -max((len(c.answer) for c in slot_pools[idx]), default=0),
            )
        )
        if restart_idx % 3 == 2:
            rng.shuffle(slot_order)

        ordered_pools = [slot_pools[i] for i in slot_order]
        state = GridState()
        used_answers: set[str] = set()
        used_urls: set[str] = set()
        steps = [0]

        def backtrack(depth: int) -> bool:
            if steps[0] >= steps_per_restart:
                return False
            steps[0] += 1
            if depth == WORD_COUNT:
                built = build_placed_words(state)
                if built is not None:
                    sig = tuple(built[0])
                    if sig not in seen_sigs:
                        seen_sigs.add(sig)
                        solutions.append(built)
                        return True
                return False

            pool = ordered_pools[depth]
            if depth == 0:
                anchors = [
                    ("across", 4, 1), ("down", 1, 4), ("across", 3, 1),
                    ("down", 1, 3), ("across", 2, 1), ("down", 1, 2),
                    ("across", 4, 2), ("down", 2, 4),
                ]
                rng.shuffle(anchors)
                for cand in pool[:6]:
                    if cand.answer in used_answers:
                        continue
                    for d, r0, c0 in anchors[:4]:
                        if state.can_place(cand.answer, d, r0, c0, require_intersect=False) >= 0:
                            undo = state.place(cand, d, r0, c0)
                            used_answers.add(cand.answer)
                            added_url = cand.article.url not in used_urls
                            used_urls.add(cand.article.url)
                            if backtrack(depth + 1):
                                return True
                            if added_url:
                                used_urls.discard(cand.article.url)
                            used_answers.remove(cand.answer)
                            state.unplace(undo)
                return False

            # Index currently placed letters that can accept a perpendicular crossing
            occupied_by_char: Dict[str, List[Tuple[int, int, int]]] = {}
            for y in range(GRID_SIZE):
                row_c = state.chars[y]
                row_d = state.dirs[y]
                for x in range(GRID_SIZE):
                    ch = row_c[x]
                    if ch != "#" and row_d[x] != 3:
                        occupied_by_char.setdefault(ch, []).append((y, x, row_d[x]))

            placements: List[Tuple[float, ClueCandidate, str, int, int]] = []
            seen_try: set[Tuple[str, str, int, int]] = set()
            for cand in pool:
                if cand.answer in used_answers:
                    continue
                if require_unique_urls and cand.article.url in used_urls:
                    continue
                url_bonus = 3.0 if cand.article.url not in used_urls else -6.0
                word = cand.answer
                for i, ch in enumerate(word):
                    anchors_here = occupied_by_char.get(ch)
                    if not anchors_here:
                        continue
                    for y, x, dmask in anchors_here:
                        # Cross perpendicular to existing word direction
                        if dmask == 2:  # existing is down -> try across
                            d, r0, c0 = "across", y, x - i
                        elif dmask == 1:  # existing is across -> try down
                            d, r0, c0 = "down", y - i, x
                        else:
                            continue
                        key_try = (word, d, r0, c0)
                        if key_try in seen_try:
                            continue
                        seen_try.add(key_try)
                        hits = state.can_place(word, d, r0, c0, require_intersect=True)
                        if hits > 0:
                            priority = hits * (1.0 + policy.crossing_weight) + url_bonus + rng.uniform(0.0, 0.5)
                            placements.append((priority, cand, d, r0, c0))

            if not placements:
                return False
            placements.sort(key=lambda x: x[0], reverse=True)
            for _, cand, d, r0, c0 in placements[:12]:
                undo = state.place(cand, d, r0, c0)
                used_answers.add(cand.answer)
                added_url = cand.article.url not in used_urls
                used_urls.add(cand.article.url)
                if backtrack(depth + 1):
                    return True
                if added_url:
                    used_urls.discard(cand.article.url)
                used_answers.remove(cand.answer)
                state.unplace(undo)
            return False

        backtrack(0)

    return solutions


def solve_crossword(
    candidates: Sequence[ClueCandidate],
    policy: CreatorPolicy,
    rng: random.Random,
) -> Tuple[List[str], List[PlacedWord]]:
    """Find and select the highest-scoring valid 9x9 connected 8-word crossword."""
    has_distinct_urls = len({c.article.url for c in candidates}) >= WORD_COUNT
    # Pass 1: strict topic-target adherence + strictly distinct source articles
    solutions = _find_grids_for_pools(
        candidates=candidates,
        policy=policy,
        rng=rng,
        strict_topic=True,
        max_solutions=32,
        restarts=75,
        steps_per_restart=450,
        require_unique_urls=has_distinct_urls,
    )

    # Pass 2: supplement with soft-topic packing if strict pass yielded few layouts
    if len(solutions) < 6:
        extra = _find_grids_for_pools(
            candidates=candidates,
            policy=policy,
            rng=rng,
            strict_topic=False,
            max_solutions=20,
            restarts=75,
            steps_per_restart=550,
            require_unique_urls=False,
        )
        seen = {tuple(g) for g, _ in solutions}
        for g, p in extra:
            if tuple(g) not in seen:
                seen.add(tuple(g))
                solutions.append((g, p))

    if not solutions:
        raise RuntimeError(
            f"Unable to pack an 8-word connected 9x9 grid from {len(candidates)} candidates."
        )

    return max(solutions, key=lambda gp: score_grid(gp[0], gp[1], policy))
