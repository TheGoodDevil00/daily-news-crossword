"""Deterministic backtracking 9x9 crossword builder for 8 connected words."""
from __future__ import annotations

import random
from typing import Dict, List, Optional, Tuple

from .models import ClueCandidate, GRID_SIZE, PlacedWord, WORD_COUNT


def compute_grid_numbering(grid: List[str]) -> Dict[str, Tuple[str, int, int, str]]:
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


def is_connected(grid: List[str]) -> bool:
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


class GridState:
    def __init__(self) -> None:
        self.chars: List[List[str]] = [["#"] * GRID_SIZE for _ in range(GRID_SIZE)]
        # bitmask: 1 = across, 2 = down
        self.dirs: List[List[int]] = [[0] * GRID_SIZE for _ in range(GRID_SIZE)]
        self.placements: List[Tuple[ClueCandidate, str, int, int]] = []  # (cand, dir, r0, c0)

    def can_place(self, word: str, direction: str, r0: int, c0: int, require_intersect: bool) -> int:
        """Return number of intersections if valid, else -1."""
        L = len(word)
        dr, dc = (0, 1) if direction == "across" else (1, 0)
        dir_bit = 1 if direction == "across" else 2

        if r0 < 0 or c0 < 0 or r0 + (L - 1) * dr >= GRID_SIZE or c0 + (L - 1) * dc >= GRID_SIZE:
            return -1

        # Cells immediately before and after word must be '#' or out of bounds
        br, bc = r0 - dr, c0 - dc
        if 0 <= br < GRID_SIZE and 0 <= bc < GRID_SIZE and self.chars[br][bc] != "#":
            return -1
        ar, ac = r0 + L * dr, c0 + L * dc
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
                    return -1  # Collinear overlap forbidden
                intersections += 1

        if require_intersect and intersections == 0:
            return -1
        return intersections

    def place(self, cand: ClueCandidate, direction: str, r0: int, c0: int) -> List[Tuple[int, int, str, int]]:
        """Place word and return undo log."""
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
    """Convert a completed GridState into standard numbered PlacedWords, verifying invariants."""
    grid = state.to_grid_rows()
    runs = compute_grid_numbering(grid)
    if len(runs) != WORD_COUNT or not is_connected(grid):
        return None

    by_pos: Dict[Tuple[str, int, int, str], ClueCandidate] = {
        (direction, r0 + 1, c0 + 1, cand.answer): cand
        for cand, direction, r0, c0 in state.placements
    }

    placed: List[PlacedWord] = []
    # Sort runs in standard crossword order (numeric ID, Across before Down)
    def sort_key(wid: str) -> Tuple[int, int]:
        return (int(wid[:-1]), 0 if wid.endswith("A") else 1)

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
                difficulty=cand.difficulty,
                in_headline=cand.in_headline,
                uses_headline_context=cand.uses_headline_context,
                in_lexicon=cand.in_lexicon,
            )
        )
    if len({w.answer for w in placed}) != WORD_COUNT:
        return None
    return grid, placed


def find_candidate_grids(
    selected_pools: List[List[ClueCandidate]],
    rng: random.Random,
    max_solutions: int = 12,
    steps_per_restart: int = 400,
    restarts: int = 45,
) -> List[Tuple[List[str], List[PlacedWord]]]:
    """Given 8 slot pools (one ClueCandidate picked per slot), find valid connected 9x9 grids."""
    assert len(selected_pools) == WORD_COUNT
    solutions: List[Tuple[List[str], List[PlacedWord]]] = []
    seen_sigs = set()

    for restart_idx in range(restarts):
        if len(solutions) >= max_solutions:
            break
        # Order slots for placement: longest/highest-degree first helps packing
        slot_order = list(range(WORD_COUNT))
        rng.shuffle(slot_order)
        slot_order.sort(
            key=lambda idx: max((len(c.answer) for c in selected_pools[idx]), default=0),
            reverse=(restart_idx % 2 == 0),
        )

        # Sample a small subset per slot for each restart to keep branching fast
        slot_cands: List[List[ClueCandidate]] = []
        for idx in slot_order:
            pool = list(selected_pools[idx])
            rng.shuffle(pool)
            slot_cands.append(pool[:12])

        state = GridState()
        used_answers = set()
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

            cands = slot_cands[depth]
            if depth == 0:
                anchors = [
                    ("across", 4, 1), ("down", 1, 4), ("across", 2, 1),
                    ("down", 1, 2), ("across", 3, 2), ("down", 0, 3), ("across", 0, 2),
                ]
                rng.shuffle(anchors)
                for cand in cands[:5]:
                    if cand.answer in used_answers:
                        continue
                    for d, r0, c0 in anchors[:4]:
                        if state.can_place(cand.answer, d, r0, c0, require_intersect=False) >= 0:
                            undo = state.place(cand, d, r0, c0)
                            used_answers.add(cand.answer)
                            if backtrack(depth + 1):
                                return True
                            used_answers.remove(cand.answer)
                            state.unplace(undo)
                return False

            # Find all valid intersecting placements for candidates in this slot
            placements: List[Tuple[int, ClueCandidate, str, int, int]] = []
            for cand in cands:
                if cand.answer in used_answers:
                    continue
                for d in ("across", "down"):
                    max_r = GRID_SIZE - (len(cand.answer) if d == "down" else 1)
                    max_c = GRID_SIZE - (len(cand.answer) if d == "across" else 1)
                    for r0 in range(max_r + 1):
                        for c0 in range(max_c + 1):
                            hits = state.can_place(cand.answer, d, r0, c0, require_intersect=True)
                            if hits > 0:
                                placements.append((hits, cand, d, r0, c0))

            if not placements:
                return False
            rng.shuffle(placements)
            # Prefer placements with intersections while keeping variety
            placements.sort(key=lambda x: x[0], reverse=True)
            for _, cand, d, r0, c0 in placements[:10]:
                undo = state.place(cand, d, r0, c0)
                used_answers.add(cand.answer)
                if backtrack(depth + 1):
                    return True
                used_answers.remove(cand.answer)
                state.unplace(undo)
            return False

        backtrack(0)

    return solutions
