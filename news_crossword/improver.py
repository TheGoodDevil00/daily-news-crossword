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
    MAX_BEAT_DEEP,
    MAX_CLUE_SPECIFICITY,
    MAX_CROSSING_WEIGHT,
    MAX_PROPER_NOUNS,
    MIN_BEAT_DEEP,
    MIN_CLUE_SPECIFICITY,
    MIN_CROSSING_WEIGHT,
    MIN_PROPER_NOUNS,
    PERSONA_BEAT,
    PERSONA_LIMITS,
    PERSONA_ORDER,
    PlacedWord,
    TIERS,
    TOPICS,
    WORD_COUNT,
)
from .player import simulate_all_personas

OPTIMIZER_SYSTEM_PROMPT = f"""You are the autonomous self-improvement optimizer for a daily-news 9x9 crossword creator agent.
After each round, you inspect ONLY the puzzle you created and how the three fixed, stateless personas played it.
Your goal is to calibrate the Creator's structured policy AND concise adaptive editorial guidelines so that on FUTURE
unseen days, EVERY persona solves 5 or 6 of the 8 words (fewer = too hard; more = too easy), without giving up early.

HOW THE SYSTEM WORKS:
- Each puzzle has 8 words across topics (`sports`, `entertainment`, `current_affairs`, `other`) and difficulty tiers:
  * `headline_accessible`: anchored to today's headlines (generally solvable by all 3 personas).
  * `bridge`: story in headline, solvable with 1-2 crossing letters or beat familiarity.
  * `beat_deep`: strictly body-only facts absent from headlines and not solvable from general dictionary knowledge alone.
- Personas read full articles ONLY for their own beat (`sports_fan`, `entertainment_fan`, `current_affairs_fan`) and
  headlines only for all other topics, with consecutive-miss give-up limits of 3, 4, and 6 respectively.
- Note on `gave_up`: solving 5/8 and missing the final 3 clues triggers `sports_fan`'s limit mathematically while still
  hitting the 5-6 target band; treat `gave_up=True` as a failure only when `words_solved < 5`.

DIAGNOSTIC PRINCIPLES:
- Ground every adjustment in the actual per-word solve matrix, in-beat vs. out-of-beat solve rates, and `prior_rounds_history`.
- Check `composition_mismatch`: if the grid solver fell back from your requested `topic_targets` or `tier_targets`,
  account for what was ACTUALLY built rather than misattributing a fallback grid's score to your target policy.
- Separate **clue clarity failures** (0/3 unsolvable words or low `in_beat_solve_rate`) from **tier-balance failures**
  (too many universal 3/3 solves or beat_deep clues leaking out-of-beat via world knowledge).
- Prefer gradual, stable adjustments over abrupt jumps, and hold parameters steady whenever all 3 personas hit 5-6
  with zero early give-ups.
- `editorial_guidelines` must contain 3 to 5 short, concrete, actionable rules (under 25 words each). Keep working
  guidelines verbatim and refine/add/retire at most 1-2 per round rather than rewriting from scratch. Never ask the
  Creator to simulate a player or contradict the numeric targets.

Return ONLY a valid JSON object matching this exact schema:
{{
  "diagnosis": "2-4 crisp sentences citing exact persona scores, specific missed/solved words, and why.",
  "hypothesis": "1-2 sentences stating the exact adjustment and expected effect next round.",
  "topic_targets": {{"sports": 3, "entertainment": 2, "current_affairs": 3, "other": 0}},
  "tier_targets": {{"headline_accessible": 3, "bridge": 3, "beat_deep": 2}},
  "clue_specificity": 0.50,
  "crossing_weight": 0.70,
  "max_proper_nouns": 3,
  "editorial_guidelines": [
    "Short actionable rule 1",
    "Short actionable rule 2",
    "Short actionable rule 3"
  ]
}}
Constraints:
- topic_targets must sum to 8; tier_targets must sum to 8 (`beat_deep` in [{MIN_BEAT_DEEP}, {MAX_BEAT_DEEP}]).
- clue_specificity in [{MIN_CLUE_SPECIFICITY:.2f}, {MAX_CLUE_SPECIFICITY:.2f}], crossing_weight in [{MIN_CROSSING_WEIGHT:.2f}, {MAX_CROSSING_WEIGHT:.2f}], max_proper_nouns in [{MIN_PROPER_NOUNS}, {MAX_PROPER_NOUNS}].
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
    policy: CreatorPolicy | None = None,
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
        overall_verdict = "ON_TARGET"
    elif mean_solved < 3.8:
        overall_verdict = "MUCH_TOO_HARD"
    elif mean_solved < 5.0:
        overall_verdict = "TOO_HARD"
    elif mean_solved > 6.2:
        overall_verdict = "TOO_EASY"
    else:
        overall_verdict = "MIXED_BALANCE"

    topic_mix = {t: sum(1 for w in placed_words if w.topic == t) for t in TOPICS}
    tier_mix = {tr: sum(1 for w in placed_words if w.tier == tr) for tr in TIERS}
    unique_urls = len({w.source.get("url", "") for w in placed_words if w.source.get("url")})
    mismatch_notes: List[str] = []
    if policy is not None:
        if topic_mix != policy.topic_targets:
            mismatch_notes.append(f"topics actual={topic_mix} vs target={policy.topic_targets}")
        if tier_mix != policy.tier_targets:
            mismatch_notes.append(f"tiers actual={tier_mix} vs target={policy.tier_targets}")
    if unique_urls < len(placed_words):
        mismatch_notes.append(f"unique_source_urls={unique_urls}/{len(placed_words)}")

    return {
        "mean_words_solved": mean_solved,
        "overall_verdict": overall_verdict,
        "loss": round(total_loss, 2),
        "in_target_personas": in_target_count,
        "unsolvable_words_0_of_3": sum(1 for w in word_matrix if w["solved_count"] == 0),
        "universal_words_3_of_3": sum(1 for w in word_matrix if w["solved_count"] == 3),
        "total_intersections": count_intersections(placed_words),
        "unique_source_urls": unique_urls,
        "topic_mix": topic_mix,
        "tier_mix": tier_mix,
        "composition_mismatch": mismatch_notes,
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
    is_final_round: bool = False,
) -> Tuple[CreatorPolicy, Dict[str, Any], str]:
    """Use the reflective Optimizer LLM to diagnose play results and update CreatorPolicy."""
    diag = compute_round_diagnostics(placed_words, plays, policy=policy)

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
        max_tokens=4096,
    )
    if not isinstance(resp, dict):
        resp = {}

    # Damped control-step update across ALL levers (prevents bang-bang oscillation & sign reversals)
    mean_solved = float(diag["mean_words_solved"])
    any_early_give_up = any(
        diag["personas"][p]["gave_up"] and diag["personas"][p]["words_solved"] < 5
        for p in PERSONA_ORDER
    )

    # Continuous parameters: tight per-round step caps + readable operating bands (extra smoothing on final round)
    spec_step = 0.06 if is_final_round else 0.10
    raw_spec = float(resp.get("clue_specificity", policy.clue_specificity))
    clamped_spec = max(policy.clue_specificity - spec_step, min(policy.clue_specificity + spec_step, raw_spec))
    clamped_spec = round(max(MIN_CLUE_SPECIFICITY, min(MAX_CLUE_SPECIFICITY, clamped_spec)), 2)

    cw_step = 0.15 if is_final_round else 0.25
    raw_cw = float(resp.get("crossing_weight", policy.crossing_weight))
    clamped_cw = max(policy.crossing_weight - cw_step, min(policy.crossing_weight + cw_step, raw_cw))
    clamped_cw = round(max(MIN_CROSSING_WEIGHT, min(MAX_CROSSING_WEIGHT, clamped_cw)), 2)

    raw_pn = int(resp.get("max_proper_nouns", policy.max_proper_nouns))
    clamped_pn = max(
        MIN_PROPER_NOUNS,
        min(MAX_PROPER_NOUNS, max(policy.max_proper_nouns - 1, min(policy.max_proper_nouns + 1, raw_pn))),
    )

    # Sign-consistency guard on specificity
    if mean_solved < 4.5 and clamped_spec > policy.clue_specificity:
        clamped_spec = max(MIN_CLUE_SPECIFICITY, round(policy.clue_specificity - 0.05, 2))
    elif mean_solved > 6.3 and clamped_spec < policy.clue_specificity:
        clamped_spec = min(MAX_CLUE_SPECIFICITY, round(policy.clue_specificity + 0.05, 2))

    # Discrete topic & tier targets: damped slot transfers (never jump aggressively on the unvalidated final round)
    topic_step = 1 if is_final_round else 2
    damped_topics = _damp_count_update(
        policy.topic_targets,
        resp.get("topic_targets", policy.topic_targets),
        TOPICS,
        max_moved_slots=topic_step,
        bounds={"sports": (2, 4), "entertainment": (2, 4), "current_affairs": (2, 4), "other": (0, 2)},
    )

    tier_step = 1 if is_final_round else (2 if (mean_solved < 3.8 or mean_solved > 7.1 or any_early_give_up) else 1)
    proposed_tiers = resp.get("tier_targets", policy.tier_targets)
    if isinstance(proposed_tiers, dict):
        proposed_tiers = dict(proposed_tiers)
        old_deep = policy.tier_targets.get("beat_deep", 2)
        if mean_solved < 4.5 and int(proposed_tiers.get("beat_deep", old_deep)) > old_deep:
            proposed_tiers["beat_deep"] = max(MIN_BEAT_DEEP, old_deep - 1)
        elif mean_solved > 6.3 and int(proposed_tiers.get("beat_deep", old_deep)) < old_deep:
            proposed_tiers["beat_deep"] = min(MAX_BEAT_DEEP, old_deep + 1)

    damped_tiers = _damp_count_update(
        policy.tier_targets,
        proposed_tiers,
        TIERS,
        max_moved_slots=tier_step,
        bounds={"headline_accessible": (1, 5), "bridge": (1, 5), "beat_deep": (MIN_BEAT_DEEP, MAX_BEAT_DEEP)},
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
        "unique_source_urls": diag["unique_source_urls"],
        "composition_mismatch": diag["composition_mismatch"],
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
        f"- **Composition**: topics `{diag['topic_mix']}`, tiers `{diag['tier_mix']}`, crossings `{diag['total_intersections']}`, unique articles `{diag['unique_source_urls']}/8`",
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
            is_final_round=(idx == len(dates)),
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
