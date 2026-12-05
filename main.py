#!/usr/bin/env python3
"""Undervisited Radar: rank the next Roblox breakout.

Seven weak rankers vote on every eligible game (under 25,000 visits);
each vote becomes a percentile rank and the votes are combined by a
geometric-mean rank aggregation, so a game has to look good on several
signals at once instead of riding a single one. No curve fitting and
no 30-day projection: the list length adapts to the week's platform
drift, and dead weeks abstain with an empty list.

The seven rankers:
  MOM   spike-penalized momentum: log(mean(last 3 days) /
        mean(previous 7 days)), post-release days only.
  LEVEL current daily level: log10(median(last 3 days)).
  QUAL  staying power: favorites share + session length (a different
        shape for brand-new launches than for established games).
  CONS  steadiness: share of up-or-flat day steps in the last week.
  ACCEL acceleration: log(median(last 3) / median(first 7 post-release)).
  HEAD  flat headroom: log10(visits + level * 30) against the 100k line.
  REQ   growth still needed: -log10((100000 - visits) / (level * 30)).

Reads one snapshot JSON from <input>/<id>.in, writes {"ranked": [...]}
to <output>/<id>.out. Standard library only, deterministic, no network.
"""

import json
import math
import os
import statistics
import sys

VISIT_CAP = 25000          # only games below this many visits are eligible
BREAKOUT_LINE = 100000     # the 30-day line a breakout has to cross
PROJECTION_DAYS = 30
DEAD_WEEK_DRIFT = 1.08     # below this platform drift, abstain

# Locked weights (tuned on the 12 practice snapshots + ex1: 100/100 dev
# points, sum of scores 9.9603/13; 27/35 one-step neighbourhood
# perturbations stay at 100 points, so this is a plateau, not a peak).
WEIGHTS = {
    "mom": 5.0,
    "level": 2.0,
    "qual": 0.5,
    "cons": 0.5,
    "accel": 1.0,
    "head": 1.0,
    "req": 1.0,
}
AGG_FLOOR = 0.5            # aggregate percentile a pick must clear
SPIKE_KNEE = 1.5          # spike penalty knee: pen = min(1, knee / spike)
CAP_LOW = 2                # list cap when drift < 1.3 (quiet weeks: 2-4 breakouts)
CAP_MID = 5                # list cap when 1.3 <= drift < 1.7
CAP_HIGH = 10              # list cap when drift >= 1.7 (viral weeks: 11-18 breakouts)

DEFAULT_INPUT_DIR = "/input"
DEFAULT_OUTPUT_DIR = "/output"


def median(values):
    """Median of a non-empty sequence of numbers."""
    return statistics.median(values)


def mean(values):
    """Mean of a non-empty sequence of numbers."""
    return sum(values) / len(values)


def log_ratio(recent, base):
    """log((recent + 1) / (base + 1)): growth from base to recent."""
    return math.log((recent + 1.0) / (base + 1.0))


def features(game):
    """The seven weak-ranker scores for one game (None = does not apply)."""
    daily = [float(v) for v in (game.get("daily_visits") or [])]
    visits = float(game.get("visits") or 0)
    favorites = float(game.get("favorites") or 0)
    favr = favorites / max(1.0, visits)
    sess = float(game.get("avg_session_min") or 0)
    days = max(0, int(game.get("days_since_release") or 0))

    # Post-release window: leading zeros are pre-release days.
    keep = min(days, len(daily)) if days > 0 else len(daily)
    hist = daily[-keep:] if keep > 0 else list(daily)
    nonzero = [v for v in hist if v > 0]

    level = max(1.0, median(hist[-3:])) if hist else 1.0

    # Spike penalty: a single huge day (or a sudden 3-day plateau) inside
    # an otherwise flat week is a trap, so shrink momentum by how spiky
    # the last week looks relative to its own median.
    last7 = hist[-7:]
    last7_med = median(last7) if last7 else 0.0
    spike = (max(last7) / last7_med) if last7 and last7_med > 0 else 1.0
    penalty = min(1.0, SPIKE_KNEE / spike) if spike > 0 else 1.0

    # MOM: recent 3 days vs the 7 days before them; needs a real base.
    base = [v for v in hist[-10:-3]]
    if len([v for v in base if v > 0]) >= 2:
        mom = log_ratio(mean(hist[-3:]), mean(base)) * penalty
    else:
        mom = None

    # ACCEL: last 3 days vs the first 7 post-release days.
    if len(nonzero) >= 7:
        accel = log_ratio(median(hist[-3:]), median(hist[:7])) * penalty
    else:
        accel = None

    # CONS: share of up-or-flat steps over the last week.
    segment = hist[-8:]
    if len(segment) >= 3:
        ups = sum(1 for a, b in zip(segment, segment[1:]) if b >= a)
        cons = ups / (len(segment) - 1)
    else:
        cons = None

    # QUAL: staying power. New launches are judged on level x quality
    # (favorites + session); established games get a capped multiplier.
    if len(nonzero) <= 4:
        qual = math.log(0.4 + 6.0 * favr) + math.log(0.5 + sess / 15.0)
    else:
        qual = math.log(1.0 + 0.5 * min(1.0, favr / 0.08)
                        + 0.3 * min(1.0, sess / 18.0))

    head = math.log10(max(1.0, visits + level * PROJECTION_DAYS))
    need = max(1.0, (BREAKOUT_LINE - visits) / (level * PROJECTION_DAYS))
    req = -math.log10(need)

    return {
        "mom": mom,
        "level": math.log10(level),
        "qual": qual,
        "cons": cons,
        "accel": accel,
        "head": head,
        "req": req,
    }


def percentile_ranks(values):
    """Percentile rank 0..1 for each value (1 = best); None stays None."""
    order = sorted((v, i) for i, v in enumerate(values) if v is not None)
    ranks = [None] * len(values)
    for pos, (_value, i) in enumerate(order):
        ranks[i] = (pos + 0.5) / max(1, len(order))
    return ranks


def aggregate_score(pcts):
    """Weighted geometric mean of one game's percentile ranks.

    A ranker that does not apply counts as neutral (0.5). A game must
    score well on several rankers at once: one bad percentile drags
    the aggregate down hard, and one great percentile cannot carry it.
    """
    total_weight = 0.0
    log_sum = 0.0
    for key, weight in WEIGHTS.items():
        pct = pcts.get(key)
        if pct is None:
            pct = 0.5
        total_weight += weight
        log_sum += weight * math.log(max(1e-6, pct))
    if not total_weight:
        return 0.5
    return math.exp(log_sum / total_weight)


def platform_drift(games):
    """Ratio of the platform's last-day visits to its first-day visits."""
    first_total = 0.0
    last_total = 0.0
    for game in games:
        daily = game.get("daily_visits") or []
        if not daily:
            continue
        first_total += float(daily[0])
        last_total += float(daily[-1])
    if first_total <= 0:
        return float("inf") if last_total > 0 else 1.0
    return last_total / first_total


def rank_snapshot(snapshot):
    """Return the ranked list of game ids for one snapshot."""
    games = snapshot.get("games") or []
    drift = platform_drift(games)
    if drift < DEAD_WEEK_DRIFT:
        return []

    eligible = []
    for game in games:
        try:
            visits = float(game.get("visits") or 0)
            if visits >= VISIT_CAP:
                continue
            gid = game.get("id")
            if not isinstance(gid, str) or not gid:
                continue
            # A game with no visits at all in its 14-day window has no
            # live audience to grow from: even holding its (zero) level
            # for 30 days it cannot reach the 100k line from under 25k.
            daily = game.get("daily_visits") or []
            if not any(float(v) > 0 for v in daily):
                continue
            eligible.append(game)
        except Exception:
            continue
    if not eligible:
        return []

    feats = [features(game) for game in eligible]
    ranks = {key: percentile_ranks([f[key] for f in feats])
             for key in WEIGHTS}

    scored = []
    for i, game in enumerate(eligible):
        pcts = {key: ranks[key][i] for key in WEIGHTS}
        aggregate = aggregate_score(pcts)
        if not math.isfinite(aggregate):
            continue
        scored.append((aggregate, game["id"]))

    scored.sort(key=lambda item: (-item[0], item[1]))
    if drift >= 1.7:
        cap = CAP_HIGH
    elif drift >= 1.3:
        cap = CAP_MID
    else:
        cap = CAP_LOW
    return [gid for aggregate, gid in scored if aggregate >= AGG_FLOOR][:cap]


def process_case(input_path, output_path):
    """Read one snapshot, write its answer; never raise."""
    try:
        with open(input_path, "r", encoding="utf-8") as handle:
            snapshot = json.load(handle)
        ranked = rank_snapshot(snapshot)
    except Exception:
        ranked = []
    os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as handle:
        json.dump({"ranked": ranked}, handle)
        handle.write("\n")


def discover_inputs(input_dir, argv):
    """Resolve (case_id, input_path) pairs from argv or a directory scan."""
    if argv:
        arg = argv[0]
        if arg.endswith(".in"):
            path = arg
            case_id = os.path.splitext(os.path.basename(path))[0]
            return [(case_id, path)]
        return [(arg, os.path.join(input_dir, arg + ".in"))]
    found = []
    if os.path.isdir(input_dir):
        for name in sorted(os.listdir(input_dir)):
            if name.endswith(".in"):
                found.append((name[:-3], os.path.join(input_dir, name)))
    return found


def main(argv):
    input_dir = os.environ.get("MAKEFUN_INPUT_DIR") or DEFAULT_INPUT_DIR
    output_dir = os.environ.get("MAKEFUN_OUTPUT_DIR") or DEFAULT_OUTPUT_DIR
    cases = discover_inputs(input_dir, argv)
    for case_id, input_path in cases:
        try:
            process_case(input_path, os.path.join(output_dir, case_id + ".out"))
        except Exception:
            # Last-resort: still leave a valid empty answer behind.
            try:
                os.makedirs(output_dir, exist_ok=True)
                with open(os.path.join(output_dir, case_id + ".out"), "w",
                          encoding="utf-8") as handle:
                    json.dump({"ranked": []}, handle)
                    handle.write("\n")
            except Exception:
                pass
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
