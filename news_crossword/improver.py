"""Code-driven 5-round self-improvement loop and feedback policy updater."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, List, Tuple

import check_puzzle

from .creator import create_puzzle
from .models import CreatorPolicy, PlacedWord, TOPICS
from .player import simulate_all_personas


def _max_miss_streak(attempts: List[Dict[str, str]], truth: Dict[str, str]) -> int:
    best, cur = 0, 0
    for a in attempts:
        if a["guess"] == truth[a["word"]]:
            cur = 0
        else:
            cur += 1
            best = max(best, cur)
    return best


def analyze_and_update_policy(
    round_num: int,
    news_date: str,
    puzzle_id: str,
    placed_words: List[PlacedWord],
    plays: List[Dict[str, object]],
    policy: CreatorPolicy,
) -> Tuple[CreatorPolicy, str]:
    """Read play results (never editing code by hand), diagnose issues, and update policy."""
    new_policy = CreatorPolicy.from_dict(policy.to_dict())
    new_policy.round_num = round_num

    truth = {w.answer and w.id: w.answer for w in placed_words}
    word_by_id = {w.id: w for w in placed_words}
    play_by_persona = {p["persona"]: p for p in plays}

    sf = play_by_persona["sports_fan"]
    ef = play_by_persona["entertainment_fan"]
    cf = play_by_persona["current_affairs_fan"]

    sf_solved = int(sf["words_solved"])
    ef_solved = int(ef["words_solved"])
    cf_solved = int(cf["words_solved"])

    sf_streak = _max_miss_streak(sf["attempts"], truth)  # type: ignore[arg-type]
    ef_streak = _max_miss_streak(ef["attempts"], truth)  # type: ignore[arg-type]
    cf_streak = _max_miss_streak(cf["attempts"], truth)  # type: ignore[arg-type]

    # Count in-scope misses (diagnostic signal that clues weren't clear enough to readers)
    in_scope_misses = 0
    for pname, scope_topic in (
        ("sports_fan", "sports"),
        ("entertainment_fan", "entertainment"),
        ("current_affairs_fan", "current_affairs"),
    ):
        for a in play_by_persona[pname]["attempts"]:  # type: ignore[index]
            w = word_by_id[a["word"]]
            if w.topic == scope_topic and a["guess"] != w.answer:
                in_scope_misses += 1

    changes: List[str] = []

    # 1. Eliminate "other" topic slots if they hurt out-of-scope personas
    if new_policy.allow_other_topic and (ef_solved < 5 or cf_solved < 5 or sf_solved < 5):
        new_policy.allow_other_topic = False
        new_policy.topic_targets = {"sports": 2, "entertainment": 3, "current_affairs": 3, "other": 0}
        changes.append(
            "Dropped `other` topic slots (2 -> 0) and shifted topic mix to "
            "`{sports: 2, entertainment: 3, current_affairs: 3}` because `other` words "
            "are out-of-scope for both entertainment and current affairs fans."
        )

    # 2. Sports fan diagnostics (target 5-6, miss limit 3)
    if sf["gave_up"] and sf_solved < 5:
        if not new_policy.streak_guard_enabled:
            new_policy.streak_guard_enabled = True
            changes.append(
                f"Enabled `streak_guard_enabled=True` because `sports_fan` gave up early "
                f"after {sf_solved} solves (3 consecutive misses)."
            )
        if new_policy.non_sports_headline_target < 4:
            old_hl = new_policy.non_sports_headline_target
            new_policy.non_sports_headline_target = min(4, old_hl + 2)
            changes.append(
                f"Raised `non_sports_headline_target` ({old_hl} -> {new_policy.non_sports_headline_target}) "
                f"so `sports_fan` finds more non-sports footholds from headlines before hitting 3 misses."
            )
    elif sf_solved < 5:
        old_hl = new_policy.non_sports_headline_target
        new_policy.non_sports_headline_target = min(5, old_hl + 1)
        if new_policy.non_sports_headline_target != old_hl:
            changes.append(
                f"Raised `non_sports_headline_target` ({old_hl} -> {new_policy.non_sports_headline_target}) "
                f"because `sports_fan` solved only {sf_solved}/8 (target 5-6)."
            )
    elif sf_solved > 6:
        old_hl = new_policy.non_sports_headline_target
        new_policy.non_sports_headline_target = max(1, old_hl - 1)
        if new_policy.non_sports_headline_target != old_hl:
            changes.append(
                f"Reduced `non_sports_headline_target` ({old_hl} -> {new_policy.non_sports_headline_target}) "
                f"because `sports_fan` solved {sf_solved}/8 (too easy; using more body-anchored non-sports clues)."
            )

    # 3. Entertainment & Current Affairs fan diagnostics (target 5-6)
    under_out = (ef_solved < 5) or (cf_solved < 5)
    over_out = (ef_solved > 6) or (cf_solved > 6)

    if under_out and not over_out:
        old_eb = new_policy.easy_bridge_target
        step = 2 if (ef_solved <= 3 or cf_solved <= 3) else 1
        new_policy.easy_bridge_target = min(4, old_eb + step)
        if new_policy.easy_bridge_target != old_eb:
            changes.append(
                f"Increased `easy_bridge_target` ({old_eb} -> {new_policy.easy_bridge_target}) "
                f"to add general-lexicon cross-topic clues (ef={ef_solved}, cf={cf_solved}, target 5-6)."
            )
            if sf_solved >= 6 and new_policy.non_sports_headline_target > 3:
                old_hl = new_policy.non_sports_headline_target
                new_policy.non_sports_headline_target = 3
                changes.append(
                    f"Trimmed `non_sports_headline_target` ({old_hl} -> 3) while adding easy bridges "
                    f"so `sports_fan` (already at {sf_solved}/8) stays within 5-6."
                )
        old_cr = new_policy.prefer_crossings
        new_policy.prefer_crossings = round(min(1.0, old_cr + 0.3), 2)
        if new_policy.prefer_crossings != old_cr:
            changes.append(
                f"Increased `prefer_crossings` ({old_cr} -> {new_policy.prefer_crossings}) "
                f"to give out-of-scope solvers more intersecting letter hints."
            )
    elif over_out and not under_out:
        old_eb = new_policy.easy_bridge_target
        new_policy.easy_bridge_target = max(1, old_eb - 1)
        if new_policy.easy_bridge_target != old_eb:
            changes.append(
                f"Decreased `easy_bridge_target` ({old_eb} -> {new_policy.easy_bridge_target}) "
                f"because a persona overshot target (ef={ef_solved}, cf={cf_solved})."
            )

    # Balance sports vs entertainment vs current_affairs if skewed
    if ef_solved < 5 and cf_solved >= 6 and new_policy.topic_targets["entertainment"] < 4:
        if new_policy.topic_targets["current_affairs"] > 2:
            new_policy.topic_targets["entertainment"] += 1
            new_policy.topic_targets["current_affairs"] -= 1
            changes.append(
                f"Shifted 1 slot from `current_affairs` to `entertainment` "
                f"(now {new_policy.topic_targets}) because ef={ef_solved} < 5 while cf={cf_solved}."
            )
    elif cf_solved < 5 and ef_solved >= 6 and new_policy.topic_targets["current_affairs"] < 4:
        if new_policy.topic_targets["entertainment"] > 2:
            new_policy.topic_targets["current_affairs"] += 1
            new_policy.topic_targets["entertainment"] -= 1
            changes.append(
                f"Shifted 1 slot from `entertainment` to `current_affairs` "
                f"(now {new_policy.topic_targets}) because cf={cf_solved} < 5 while ef={ef_solved}."
            )
    elif cf_solved > 6 and new_policy.topic_targets["current_affairs"] > 3 and new_policy.topic_targets["entertainment"] < 3:
        new_policy.topic_targets["current_affairs"] -= 1
        new_policy.topic_targets["entertainment"] += 1
        changes.append(
            f"Rebalanced 1 slot from `current_affairs` back to `entertainment` "
            f"(now {new_policy.topic_targets}) because cf={cf_solved} > 6."
        )
    elif ef_solved > 6 and new_policy.topic_targets["entertainment"] > 3 and new_policy.topic_targets["current_affairs"] < 3:
        new_policy.topic_targets["entertainment"] -= 1
        new_policy.topic_targets["current_affairs"] += 1
        changes.append(
            f"Rebalanced 1 slot from `entertainment` back to `current_affairs` "
            f"(now {new_policy.topic_targets}) because ef={ef_solved} > 6."
        )

    # 4. In-scope clarity check
    if in_scope_misses > 0 and new_policy.min_in_scope_overlap < 3:
        old_ov = new_policy.min_in_scope_overlap
        new_policy.min_in_scope_overlap += 1
        changes.append(
            f"Raised `min_in_scope_overlap` ({old_ov} -> {new_policy.min_in_scope_overlap}) "
            f"after {in_scope_misses} in-scope miss(es) to ensure clues anchor clearly to source text."
        )

    if not changes:
        changes.append(
            f"No parameter change needed: all personas hit the 5-6 target "
            f"(sports_fan={sf_solved}, entertainment_fan={ef_solved}, current_affairs_fan={cf_solved})."
        )

    # Format round log entry
    topic_summary = {t: sum(1 for w in placed_words if w.topic == t) for t in TOPICS if any(w.topic == t for w in placed_words)}
    entry_lines = [
        f"## Round {round_num} — {news_date} (`{puzzle_id}`)",
        "",
        f"- **Topic mix placed**: {topic_summary}",
        f"- **Play results**:",
        f"  - `sports_fan`: **{sf_solved}/8** solved, `gave_up={sf['gave_up']}`, max miss streak={sf_streak}",
        f"  - `entertainment_fan`: **{ef_solved}/8** solved, `gave_up={ef['gave_up']}`, max miss streak={ef_streak}",
        f"  - `current_affairs_fan`: **{cf_solved}/8** solved, `gave_up={cf['gave_up']}`, max miss streak={cf_streak}",
        f"- **Creator changes & rationale**:",
    ]
    for ch in changes:
        entry_lines.append(f"  - {ch}")
    entry_lines.append("")
    return new_policy, "\n".join(entry_lines)


def run_training_loop(
    dates: List[str],
    output_dir: Path,
    state_path: Path,
    log_path: Path,
    cache_dir: Path,
    refresh_news: bool = False,
) -> CreatorPolicy:
    """Run 5 sequential self-improving rounds on `dates`, persisting state and improvement_log.md."""
    output_dir.mkdir(parents=True, exist_ok=True)
    policy = CreatorPolicy(round_num=0)

    log_sections = [
        "# Daily-News Crossword — Creator Improvement Log",
        "",
        "Target difficulty: each persona solves **5 or 6 of 8** words (`sports_fan` limit 3, "
        "`entertainment_fan` limit 4, `current_affairs_fan` limit 6).",
        "",
    ]

    for idx, news_date in enumerate(dates, start=1):
        puzzle_id = f"round-{idx}"
        puzzle, placed_words, articles = create_puzzle(
            news_date=news_date,
            puzzle_id=puzzle_id,
            policy=policy,
            cache_dir=cache_dir,
            refresh_news=refresh_news,
        )
        puzzle["plays"] = simulate_all_personas(puzzle, articles)

        errs = check_puzzle.check(puzzle)
        if errs:
            raise RuntimeError(f"{puzzle_id} ({news_date}) failed check_puzzle.py: {errs}")

        out_file = output_dir / f"{puzzle_id}.json"
        out_file.write_text(json.dumps(puzzle, indent=2, ensure_ascii=False), encoding="utf-8")

        policy, entry_md = analyze_and_update_policy(
            round_num=idx,
            news_date=news_date,
            puzzle_id=puzzle_id,
            placed_words=placed_words,
            plays=puzzle["plays"],  # type: ignore[arg-type]
            policy=policy,
        )
        log_sections.append(entry_md)
        state_path.write_text(json.dumps(policy.to_dict(), indent=2), encoding="utf-8")
        log_path.write_text("\n".join(log_sections), encoding="utf-8")

    return policy


def run_final_evaluation(
    dates: List[str],
    output_dir: Path,
    state_path: Path,
    cache_dir: Path,
    refresh_news: bool = False,
) -> List[Path]:
    """Run the frozen final Creator policy on unseen dates and validate every output."""
    if not state_path.exists():
        raise FileNotFoundError(f"Missing learned creator state at {state_path}; run training first.")
    policy = CreatorPolicy.from_dict(json.loads(state_path.read_text(encoding="utf-8")))
    output_dir.mkdir(parents=True, exist_ok=True)

    written: List[Path] = []
    for idx, news_date in enumerate(dates, start=1):
        puzzle_id = f"final-{idx}"
        puzzle, _, articles = create_puzzle(
            news_date=news_date,
            puzzle_id=puzzle_id,
            policy=policy,
            cache_dir=cache_dir,
            refresh_news=refresh_news,
        )
        puzzle["plays"] = simulate_all_personas(puzzle, articles)

        errs = check_puzzle.check(puzzle)
        if errs:
            raise RuntimeError(f"{puzzle_id} ({news_date}) failed check_puzzle.py: {errs}")

        out_file = output_dir / f"{puzzle_id}.json"
        out_file.write_text(json.dumps(puzzle, indent=2, ensure_ascii=False), encoding="utf-8")
        written.append(out_file)
    return written
