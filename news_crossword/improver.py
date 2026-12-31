"""Autonomous 5-round self-improvement loop and reflective LLM policy optimizer."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

import check_puzzle

from .creator import create_puzzle
from .grid_builder import count_intersections, word_crossing_counts
from .llm_client import LLMClient
from .models import (
    CreatorPolicy,
    PERSONA_BEAT,
    PERSONA_LIMITS,
    PERSONA_ORDER,
    PlacedWord,
    TIERS,
    TOPICS,
    WORD_COUNT,
)
from .player import simulate_all_personas

OPTIMIZER_SYSTEM_PROMPT = """You are the autonomous self-improvement optimizer for a daily-news 9x9 crossword creator agent.
After each round, you inspect ONLY the puzzle you created and how the three fixed, stateless personas played it.
Your goal is to calibrate the Creator's structured policy AND concise adaptive editorial guidelines so that on FUTURE
unseen days, EVERY persona solves 5 or 6 of the 8 words (fewer = too hard; more = too easy), without giving up early.

HOW AN 8-WORD PUZZLE HITS 5–6 FOR ALL THREE PERSONAS:
- True beat differentiation comes from clean, unambiguous BODY-ONLY `beat_deep` clues (1 per beat: sports, entertainment,
  current_affairs) that FAIL the dictionary test (specific body names/clubs/facts — NOT generic synonyms like "Early morning
  meal" -> BREAKFAST or "Small vessel" -> BOAT!), paired with 2–3 crisp `headline_accessible` footholds and 2–3 `bridge` clues.
- NOTE on `sports_fan` give-up: when `sports_fan` solves 5/8 and misses the final 3 words, `gave_up=True` is mathematically
  inevitable and STILL ON TARGET (5/8)! Only treat `gave_up=True` as a failure when `words_solved < 5`.
- Keep `max_proper_nouns` at 3–4 when you need true body-only `beat_deep` separation (forcing common-only nouns causes
  dictionary giveaways!).
- Avoid wild bang-bang swings: move `tier_targets` gradually (±1 slot per round, or ±2 only after a severe crash/sweep)
  and keep `clue_specificity` in a healthy, readable range (typically 0.45–0.68).

CONTROL LOGIC — READ THE DIAGNOSTIC VERDICTS CAREFULLY AND NEVER REVERSE THE SIGN:
- Target band: 5 to 6 solved words per persona (mean ~5.5/8), zero give-ups.
- IF overall_verdict is TOO_HARD or MUCH_TOO_HARD (mean < 5.0 or personas scoring 0-4):
  * The puzzle was TOO HARD! Make it MORE ACCESSIBLE:
    - INCREASE `headline_accessible` and/or `bridge` by 1–2 slots; DECREASE `beat_deep` by 1–2 slots.
    - LOWER `clue_specificity` by 0.05–0.10 (make clues clearer, more direct, everyday vocabulary — NOT tighter!).
    - DROP `other` topic slots (shift to 3/2/3, 3/3/2, or 2/3/3 across sports/entertainment/current_affairs) because nobody reads `other` in full!
    - RAISE `crossing_weight` slightly so early solves reveal more crossing letters.
    - LOWER `max_proper_nouns` by 1 if obscure names caused 0/3 misses.
- IF overall_verdict is TOO_EASY (mean > 6.0 or personas scoring 7-8):
  * The puzzle was TOO EASY! Make it SLIGHTLY MORE SELECTIVE without breaking clarity:
    - DROP `other` topic slots if any remain (since `other` words are solved equally by all 3 personas).
    - DECREASE `headline_accessible` by 1 (or 2 if mean >= 7.0); INCREASE `beat_deep` by 1 (up to 3–4 max, true body-only facts!).
    - RAISE `clue_specificity` gently (+0.05 to +0.10, staying <= 0.70 so in-beat readers still solve cleanly).
- IF ONE persona is below 5 while another is at 6-8:
  * Rebalance `topic_targets` by +1 toward the struggling persona's beat (and -1 from the overshooting beat or `other`).
  * Inspect which clues the struggling persona missed in-beat and add ONE concise clarity guideline.
- IF ALL 3 personas hit 5-6 with zero early give-ups:
  * Hold parameters steady!
- DISTINGUISH CLARITY FAILURES FROM TIER FAILURES:
  * If a round had 1+ unsolvable `0/3` words or `in_beat_solve_rate < 0.85`, the problem was **unclear/ambiguous clue wording**, NOT necessarily too many `beat_deep` slots! Fix clue clarity/specificity instead of abandoning the `3/2/3` tier structure that produces beat separation.
  * Remember prior rounds (`prior_rounds_history`): never undo a tier structure that already worked well across multiple rounds because of one noisy day!

INCREMENTAL EDITORIAL GUIDELINES RULES:
- Core craft rules (concise prose, zero leaks, POS match, recognizable words) are ALREADY fixed in the Creator's base prompt.
- `editorial_guidelines` must contain 3 to 5 short, concrete, actionable adaptive rules (under 25 words each).
- PRESERVE WORKING MEMORY: Keep existing guidelines verbatim when they are still useful, and add/modify/retire AT MOST 1–2 guidelines per round rather than rewriting the entire list from scratch.
- Never ask the Creator to "simulate" or "pre-test" a player, and never contradict `topic_targets` or `tier_targets` inside prose.

Return ONLY a valid JSON object matching this exact schema:
{
  "diagnosis": "2-4 crisp sentences citing exact persona scores, specific missed/solved words, and why.",
  "hypothesis": "1-2 sentences stating the exact adjustment and expected effect next round.",
  "topic_targets": {"sports": 3, "entertainment": 2, "current_affairs": 3, "other": 0},
  "tier_targets": {"headline_accessible": 3, "bridge": 2, "beat_deep": 3},
  "clue_specificity": 0.50,
  "crossing_weight": 0.70,
  "max_proper_nouns": 2,
  "editorial_guidelines": [
    "Short actionable rule 1",
    "Short actionable rule 2",
    "Short actionable rule 3"
  ]
}
Constraints:
- topic_targets must sum to 8; tier_targets must sum to 8.
- clue_specificity in [0.25, 0.72], crossing_weight in [0.25, 1.50], max_proper_nouns in [1, 4].
- editorial_guidelines must have 3 to 5 short, non-redundant rules."""


def _max_miss_streak(attempts: Sequence[Dict[str, str]], truth: Dict[str, str]) -> int:
    best, cur = 0, 0
    for a in attempts:
        if a["guess"] == truth[a["word"]]:
            cur = 0
        else:
            cur += 1
            best = max(best, cur)
    return best


def compute_round_diagnostics(
    placed_words: Sequence[PlacedWord],
    plays: Sequence[Dict[str, object]],
) -> Dict[str, Any]:
    """Compute transparent quantitative diagnostics from a round's play transcripts."""
    truth = {w.id: w.answer for w in placed_words}
    crossings = word_crossing_counts(placed_words)
    play_by_p = {str(p["persona"]): p for p in plays}

    persona_stats: Dict[str, Dict[str, Any]] = {}
    total_loss = 0.0
    in_target_count = 0

    for pname in PERSONA_ORDER:
        p = play_by_p[pname]
        solved_n = int(p["words_solved"])
        gave_up = bool(p["gave_up"])
        attempts = list(p["attempts"])  # type: ignore[arg-type]
        streak = _max_miss_streak(attempts, truth)
        if 5 <= solved_n <= 6:
            gap = 0
            verdict = "ON_TARGET"
            in_target_count += 1
        elif solved_n < 5:
            gap = solved_n - 5  # negative => too hard
            verdict = f"TOO_HARD ({gap} below target 5-6)"
        else:
            gap = solved_n - 6  # positive => too easy
            verdict = f"TOO_EASY (+{gap} above target 5-6)"
        # Only penalize gave_up when it cut the player off BELOW target (<5); solving 5/8 then missing the last 3 is on-target
        early_give_up = gave_up and solved_n < 5
        total_loss += abs(gap) + (1.5 if early_give_up else 0.0)
        persona_stats[pname] = {
            "words_solved": solved_n,
            "gave_up": gave_up,
            "max_miss_streak": streak,
            "miss_limit": PERSONA_LIMITS[pname],
            "attempts_count": len(attempts),
            "target_gap": gap,
            "verdict": verdict,
        }

    # Build per-word solve matrix
    word_matrix: List[Dict[str, Any]] = []
    in_beat_hits, in_beat_total = 0, 0
    out_beat_by_tier: Dict[str, List[int]] = {tr: [0, 0] for tr in TIERS}

    for w in placed_words:
        solved_by: List[str] = []
        missed_by: Dict[str, str] = {}
        not_reached: List[str] = []

        for pname in PERSONA_ORDER:
            attempts = play_by_p[pname]["attempts"]  # type: ignore[index]
            found = None
            for a in attempts:
                if a["word"] == w.id:
                    found = a["guess"]
                    break
            is_in_beat = (PERSONA_BEAT[pname] == w.topic)
            if found is None:
                not_reached.append(pname)
            elif found == w.answer:
                solved_by.append(pname)
                if is_in_beat:
                    in_beat_hits += 1
                    in_beat_total += 1
                else:
                    out_beat_by_tier[w.tier][0] += 1
                    out_beat_by_tier[w.tier][1] += 1
            else:
                missed_by[pname] = found if found else "(pass)"
                if is_in_beat:
                    in_beat_total += 1
                else:
                    out_beat_by_tier[w.tier][1] += 1

        sc = len(solved_by)
        sig = (
            "universal (3/3)" if sc == 3
            else "bridge (2/3)" if sc == 2
            else "selective (1/3)" if sc == 1
            else "unsolvable (0/3)"
        )
        word_matrix.append({
            "id": w.id,
            "answer": w.answer,
            "topic": w.topic,
            "tier": w.tier,
            "in_headline": w.in_headline,
            "is_proper_noun": w.is_proper_noun,
            "crossings": crossings[w.id],
            "clue": w.clue,
            "solved_count": sc,
            "signature": sig,
            "solved_by": solved_by,
            "missed_by": missed_by,
            "not_reached": not_reached,
        })

    mean_solved = round(
        sum(persona_stats[p]["words_solved"] for p in PERSONA_ORDER) / len(PERSONA_ORDER), 2
    )
    if in_target_count == 3 and not any(persona_stats[p]["gave_up"] and persona_stats[p]["words_solved"] < 5 for p in PERSONA_ORDER):
        overall_verdict = "ON_TARGET (all 3 personas solved 5-6 with zero early give-ups)"
    elif mean_solved < 3.8:
        overall_verdict = "MUCH_TOO_HARD (increase headline_accessible/bridge, reduce beat_deep, LOWER clue_specificity)"
    elif mean_solved < 5.0:
        overall_verdict = "TOO_HARD (add accessible footholds, LOWER clue_specificity, reduce obscure words)"
    elif mean_solved > 6.2:
        overall_verdict = "TOO_EASY (reduce headline_accessible, add true body-only beat_deep clues, RAISE clue_specificity)"
    else:
        overall_verdict = "MIXED_BALANCE (rebalance topics/tiers for the out-of-band persona)"

    return {
        "mean_words_solved": mean_solved,
        "overall_verdict": overall_verdict,
        "loss": round(total_loss, 2),
        "in_target_personas": in_target_count,
        "unsolvable_words_0_of_3": sum(1 for w in word_matrix if w["solved_count"] == 0),
        "universal_words_3_of_3": sum(1 for w in word_matrix if w["solved_count"] == 3),
        "total_intersections": count_intersections(placed_words),
        "topic_mix": {t: sum(1 for w in placed_words if w.topic == t) for t in TOPICS},
        "tier_mix": {tr: sum(1 for w in placed_words if w.tier == tr) for tr in TIERS},
        "in_beat_solve_rate": round(in_beat_hits / max(1, in_beat_total), 2),
        "out_of_beat_solve_by_tier": {
            tr: f"{v[0]}/{v[1]}" for tr, v in out_beat_by_tier.items()
        },
        "personas": persona_stats,
        "word_matrix": word_matrix,
    }


def _damp_count_update(
    old_counts: Dict[str, int],
    proposed_counts: Dict[str, Any],
    keys: Tuple[str, ...],
    max_moved_slots: int,
    bounds: Dict[str, Tuple[int, int]] | None = None,
) -> Dict[str, int]:
    """Damp discrete slot transfers so policy targets move smoothly without bang-bang oscillation."""
    cur = {k: int(old_counts.get(k, 0)) for k in keys}
    if not isinstance(proposed_counts, dict):
        return cur
    target = {k: max(0, int(proposed_counts.get(k, cur[k]))) for k in keys}
    if bounds:
        for k, (lo, hi) in bounds.items():
            if k in target:
                target[k] = max(lo, min(hi, target[k]))
    # Normalize target to WORD_COUNT while respecting bounds where possible
    while sum(target.values()) < WORD_COUNT:
        cands = [k for k in keys if not bounds or target[k] < bounds.get(k, (0, WORD_COUNT))[1]]
        pick = min(cands or list(keys), key=lambda k: target[k])
        target[pick] += 1
    while sum(target.values()) > WORD_COUNT:
        cands = [k for k in keys if not bounds or target[k] > bounds.get(k, (0, WORD_COUNT))[0]]
        pick = max(cands or list(keys), key=lambda k: target[k])
        target[pick] -= 1

    result = dict(cur)
    moved = 0
    while moved < max_moved_slots:
        neg = [k for k in keys if target[k] < result[k] and (not bounds or result[k] > bounds.get(k, (0, WORD_COUNT))[0])]
        pos = [k for k in keys if target[k] > result[k] and (not bounds or result[k] < bounds.get(k, (0, WORD_COUNT))[1])]
        if not neg or not pos:
            break
        src = min(neg, key=lambda k: target[k] - result[k])
        dst = max(pos, key=lambda k: target[k] - result[k])
        result[src] -= 1
        result[dst] += 1
        moved += 1
    return result


def _compute_policy_diffs(old: CreatorPolicy, new: CreatorPolicy) -> List[str]:
    diffs: List[str] = []
    if old.topic_targets != new.topic_targets:
        diffs.append(f"`topic_targets`: {old.topic_targets} -> {new.topic_targets}")
    if old.tier_targets != new.tier_targets:
        diffs.append(f"`tier_targets`: {old.tier_targets} -> {new.tier_targets}")
    if old.clue_specificity != new.clue_specificity:
        diffs.append(f"`clue_specificity`: {old.clue_specificity:.2f} -> {new.clue_specificity:.2f}")
    if old.crossing_weight != new.crossing_weight:
        diffs.append(f"`crossing_weight`: {old.crossing_weight:.2f} -> {new.crossing_weight:.2f}")
    if old.max_proper_nouns != new.max_proper_nouns:
        diffs.append(f"`max_proper_nouns`: {old.max_proper_nouns} -> {new.max_proper_nouns}")

    old_set = set(old.editorial_guidelines)
    new_set = set(new.editorial_guidelines)
    added = [g for g in new.editorial_guidelines if g not in old_set]
    removed = [g for g in old.editorial_guidelines if g not in new_set]
    for g in added:
        diffs.append(f"Added guideline: \"{g}\"")
    for g in removed:
        diffs.append(f"Retired guideline: \"{g}\"")

    if not diffs:
        diffs.append("Held policy steady (all personas within target band).")
    return diffs


def reflect_and_update_policy(
    round_num: int,
    news_date: str,
    puzzle_id: str,
    placed_words: Sequence[PlacedWord],
    plays: Sequence[Dict[str, object]],
    policy: CreatorPolicy,
    llm: LLMClient,
) -> Tuple[CreatorPolicy, Dict[str, Any], str]:
    """Use the reflective Optimizer LLM to diagnose play results and update CreatorPolicy."""
    diag = compute_round_diagnostics(placed_words, plays)

    prior_summary = [
        {
            "round": h["round"],
            "date": h["news_date"],
            "scores": h["scores"],
            "gave_up": h["gave_up"],
            "loss": h["loss"],
            "hypothesis": h.get("hypothesis", ""),
            "diffs": h.get("diffs", []),
        }
        for h in policy.history[-4:]
    ]

    user_prompt = json.dumps(
        {
            "round_num": round_num,
            "news_date": news_date,
            "current_policy": {
                "topic_targets": policy.topic_targets,
                "tier_targets": policy.tier_targets,
                "clue_specificity": policy.clue_specificity,
                "crossing_weight": policy.crossing_weight,
                "max_proper_nouns": policy.max_proper_nouns,
                "editorial_guidelines": policy.editorial_guidelines,
            },
            "round_diagnostics": diag,
            "prior_rounds_history": prior_summary,
        },
        indent=2,
        ensure_ascii=False,
    )

    resp = llm.generate_json(
        role="optimizer",
        system_prompt=OPTIMIZER_SYSTEM_PROMPT,
        user_prompt=user_prompt,
        temperature=0.2,
        max_tokens=2048,
    )
    if not isinstance(resp, dict):
        resp = {}

    # Damped control-step update across ALL levers (prevents bang-bang oscillation & sign reversals)
    mean_solved = float(diag["mean_words_solved"])
    any_early_give_up = any(
        diag["personas"][p]["gave_up"] and diag["personas"][p]["words_solved"] < 5
        for p in PERSONA_ORDER
    )

    # Continuous parameters: tight per-round step caps + readable operating bands
    raw_spec = float(resp.get("clue_specificity", policy.clue_specificity))
    clamped_spec = max(policy.clue_specificity - 0.10, min(policy.clue_specificity + 0.10, raw_spec))
    clamped_spec = round(max(0.25, min(0.72, clamped_spec)), 2)

    raw_cw = float(resp.get("crossing_weight", policy.crossing_weight))
    clamped_cw = max(policy.crossing_weight - 0.25, min(policy.crossing_weight + 0.25, raw_cw))
    clamped_cw = round(max(0.25, min(1.50, clamped_cw)), 2)

    raw_pn = int(resp.get("max_proper_nouns", policy.max_proper_nouns))
    clamped_pn = max(2, min(5, max(policy.max_proper_nouns - 1, min(policy.max_proper_nouns + 1, raw_pn))))

    # Sign-consistency guard on specificity
    if mean_solved < 4.5 and clamped_spec > policy.clue_specificity:
        clamped_spec = max(0.25, round(policy.clue_specificity - 0.06, 2))
    elif mean_solved > 6.3 and clamped_spec < policy.clue_specificity:
        clamped_spec = min(0.72, round(policy.clue_specificity + 0.06, 2))

    # Discrete topic & tier targets: damped slot transfers (max 2 moved for topics, 1-2 for tiers)
    topic_step = 2
    damped_topics = _damp_count_update(
        policy.topic_targets,
        resp.get("topic_targets", policy.topic_targets),
        TOPICS,
        max_moved_slots=topic_step,
        bounds={"sports": (2, 4), "entertainment": (2, 4), "current_affairs": (2, 4), "other": (0, 2)},
    )

    tier_step = 2 if (mean_solved < 3.8 or mean_solved > 7.1 or any_early_give_up) else 1
    proposed_tiers = resp.get("tier_targets", policy.tier_targets)
    if isinstance(proposed_tiers, dict):
        proposed_tiers = dict(proposed_tiers)
        # Sign-consistency guard on beat_deep
        old_deep = policy.tier_targets.get("beat_deep", 2)
        if mean_solved < 4.5 and int(proposed_tiers.get("beat_deep", old_deep)) > old_deep:
            proposed_tiers["beat_deep"] = max(1, old_deep - 1)
        elif mean_solved > 6.3 and int(proposed_tiers.get("beat_deep", old_deep)) < old_deep:
            proposed_tiers["beat_deep"] = min(4, old_deep + 1)

    damped_tiers = _damp_count_update(
        policy.tier_targets,
        proposed_tiers,
        TIERS,
        max_moved_slots=tier_step,
        bounds={"headline_accessible": (1, 5), "bridge": (1, 5), "beat_deep": (1, 4)},
    )

    candidate = CreatorPolicy(
        round_num=round_num,
        topic_targets=damped_topics,
        tier_targets=damped_tiers,
        clue_specificity=clamped_spec,
        crossing_weight=clamped_cw,
        max_proper_nouns=clamped_pn,
        editorial_guidelines=resp.get("editorial_guidelines", policy.editorial_guidelines),
        history=list(policy.history),
    ).normalized()

    diagnosis = str(resp.get("diagnosis", "")).strip() or "Reviewed persona solve counts and per-word solve matrix."
    hypothesis = str(resp.get("hypothesis", "")).strip() or "Adjusted puzzle composition toward 5-6 solves per persona."
    diffs = _compute_policy_diffs(policy, candidate)

    record: Dict[str, Any] = {
        "round": round_num,
        "puzzle_id": puzzle_id,
        "news_date": news_date,
        "scores": {p: diag["personas"][p]["words_solved"] for p in PERSONA_ORDER},
        "gave_up": {p: diag["personas"][p]["gave_up"] for p in PERSONA_ORDER},
        "max_streaks": {p: diag["personas"][p]["max_miss_streak"] for p in PERSONA_ORDER},
        "loss": diag["loss"],
        "in_target_personas": diag["in_target_personas"],
        "topic_mix": diag["topic_mix"],
        "tier_mix": diag["tier_mix"],
        "total_intersections": diag["total_intersections"],
        "in_beat_solve_rate": diag["in_beat_solve_rate"],
        "out_of_beat_solve_by_tier": diag["out_of_beat_solve_by_tier"],
        "word_matrix": diag["word_matrix"],
        "diagnosis": diagnosis,
        "hypothesis": hypothesis,
        "diffs": diffs,
        "policy_after": {
            "topic_targets": candidate.topic_targets,
            "tier_targets": candidate.tier_targets,
            "clue_specificity": candidate.clue_specificity,
            "crossing_weight": candidate.crossing_weight,
            "max_proper_nouns": candidate.max_proper_nouns,
            "editorial_guidelines": candidate.editorial_guidelines,
        },
    }
    candidate.history.append(record)

    # Render clean Markdown log section for improvement_log.md
    p_stats = diag["personas"]
    lines = [
        f"## Round {round_num} — {news_date} (`{puzzle_id}`)",
        "",
        f"- **Composition**: topics `{diag['topic_mix']}`, tiers `{diag['tier_mix']}`, crossings `{diag['total_intersections']}`",
        f"- **Play results** (target **5–6/8**, loss `{diag['loss']}`):",
    ]
    for pname in PERSONA_ORDER:
        st = p_stats[pname]
        lines.append(
            f"  - `{pname}`: **{st['words_solved']}/8** solved, `gave_up={st['gave_up']}`, "
            f"max miss streak={st['max_miss_streak']}/{st['miss_limit']}"
        )
    lines.append(
        f"- **Diagnostic rates**: in-beat solve rate `{diag['in_beat_solve_rate']:.0%}`, "
        f"out-of-beat solve by tier `{diag['out_of_beat_solve_by_tier']}`"
    )
    lines.append("- **Per-word solve matrix**:")
    for wm in diag["word_matrix"]:
        solved_str = ", ".join(wm["solved_by"]) if wm["solved_by"] else "none"
        lines.append(
            f"  - `{wm['id']}` **{wm['answer']}** ({wm['topic']}, `{wm['tier']}`, {wm['crossings']}x): "
            f"**{wm['solved_count']}/3** [{solved_str}]"
        )
    lines.extend([
        f"- **Creator diagnosis**: {diagnosis}",
        f"- **Hypothesis**: {hypothesis}",
        "- **Autonomous changes applied**:",
    ])
    for d in diffs:
        lines.append(f"  - {d}")
    lines.append("")
    return candidate, record, "\n".join(lines)


def run_training_loop(
    dates: Sequence[str],
    output_dir: Path,
    state_path: Path,
    log_path: Path,
    cache_dir: Path,
    llm: LLMClient,
    refresh_news: bool = False,
    resume: bool = False,
    verbose: bool = True,
) -> CreatorPolicy:
    """Run all 5 autonomous self-improving rounds with zero manual intervention."""
    output_dir.mkdir(parents=True, exist_ok=True)
    model_info = llm.describe()

    start_idx = 1
    if resume and state_path.exists() and log_path.exists():
        policy = CreatorPolicy.from_dict(json.loads(state_path.read_text(encoding="utf-8"))).normalized()
        start_idx = policy.round_num + 1
        log_sections = [log_path.read_text(encoding="utf-8").rstrip() + "\n"]
        if verbose:
            print(f"Resuming autonomous training from Round {start_idx}/{len(dates)}...", flush=True)
    else:
        policy = CreatorPolicy(round_num=0).normalized()
        log_sections = [
            "# Daily-News Crossword — Autonomous Improvement Log",
            "",
            f"Target: every persona solves **5 or 6 of 8** words (`sports_fan` limit 3, "
            f"`entertainment_fan` limit 4, `current_affairs_fan` limit 6).",
            f"Models: provider=`{model_info['provider']}`, creator=`{model_info['creator_model']}`, "
            f"player=`{model_info['player_model']}`, optimizer=`{model_info['optimizer_model']}`.",
            "",
        ]

    for idx, news_date in enumerate(dates, start=1):
        if idx < start_idx:
            continue
        puzzle_id = f"round-{idx}"
        if verbose:
            print(f"[Round {idx}/{len(dates)}] Building puzzle for {news_date}...", flush=True)
        puzzle, placed_words, daily_edition = create_puzzle(
            news_date=news_date,
            puzzle_id=puzzle_id,
            policy=policy,
            llm=llm,
            cache_dir=cache_dir,
            refresh_news=refresh_news,
        )
        if verbose:
            print(f"[Round {idx}/{len(dates)}] Simulating 3 stateless personas...", flush=True)
        puzzle["plays"] = simulate_all_personas(puzzle, daily_edition, llm=llm)

        errs = check_puzzle.check(puzzle)
        if errs:
            raise RuntimeError(f"{puzzle_id} ({news_date}) failed check_puzzle.py: {errs}")

        out_file = output_dir / f"{puzzle_id}.json"
        out_file.write_text(json.dumps(puzzle, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

        if verbose:
            scores_str = ", ".join(
                f"{p['persona']}={p['words_solved']}/8(gave_up={p['gave_up']})"
                for p in puzzle["plays"]  # type: ignore[union-attr]
            )
            print(f"[Round {idx}/{len(dates)}] Results: {scores_str} -> reflecting...", flush=True)

        policy, _, entry_md = reflect_and_update_policy(
            round_num=idx,
            news_date=news_date,
            puzzle_id=puzzle_id,
            placed_words=placed_words,
            plays=puzzle["plays"],  # type: ignore[arg-type]
            policy=policy,
            llm=llm,
        )
        log_sections.append(entry_md)
        state_path.write_text(json.dumps(policy.to_dict(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        log_path.write_text("\n".join(log_sections), encoding="utf-8")

    # Append actual served-model audit footer so improvement_log.md reflects any runtime fallbacks transparently
    served = {role: dict(counts) for role, counts in llm.used_models.items() if counts}
    if served:
        log_sections.append(f"---\n*Actual models served during training*: `{served}`\n")
        log_path.write_text("\n".join(log_sections), encoding="utf-8")

    return policy


def run_final_evaluation(
    dates: Sequence[str],
    output_dir: Path,
    state_path: Path,
    cache_dir: Path,
    llm: LLMClient,
    refresh_news: bool = False,
    verbose: bool = True,
) -> List[Path]:
    """Run the frozen final Creator policy on unseen dates and validate every puzzle."""
    if not state_path.exists():
        raise FileNotFoundError(f"Missing learned creator state at {state_path}; run training first.")
    policy = CreatorPolicy.from_dict(json.loads(state_path.read_text(encoding="utf-8"))).normalized()
    output_dir.mkdir(parents=True, exist_ok=True)

    written: List[Path] = []
    for idx, news_date in enumerate(dates, start=1):
        puzzle_id = f"final-{idx}"
        if verbose:
            print(f"[Final {idx}/{len(dates)}] Building unseen puzzle for {news_date}...", flush=True)
        puzzle, _, daily_edition = create_puzzle(
            news_date=news_date,
            puzzle_id=puzzle_id,
            policy=policy,
            llm=llm,
            cache_dir=cache_dir,
            refresh_news=refresh_news,
        )
        if verbose:
            print(f"[Final {idx}/{len(dates)}] Simulating 3 stateless personas...", flush=True)
        puzzle["plays"] = simulate_all_personas(puzzle, daily_edition, llm=llm)

        errs = check_puzzle.check(puzzle)
        if errs:
            raise RuntimeError(f"{puzzle_id} ({news_date}) failed check_puzzle.py: {errs}")

        out_file = output_dir / f"{puzzle_id}.json"
        out_file.write_text(json.dumps(puzzle, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        written.append(out_file)
        if verbose:
            scores_str = ", ".join(
                f"{p['persona']}={p['words_solved']}/8(gave_up={p['gave_up']})"
                for p in puzzle["plays"]  # type: ignore[union-attr]
            )
            print(f"[Final {idx}/{len(dates)}] PASS {out_file.name}: {scores_str}", flush=True)
    return written
