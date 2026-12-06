#!/usr/bin/env python3
"""Undervisited Radar - offline breakout ranker (fitted v2).

Reads the single /input/<id>.in file, writes /output/<id>.out.
Deterministic: no randomness, no network, no files outside input/output.
Stdlib only, so it runs in the grading sandbox as-is.

Approach (fitted on the kit's 12 practice snapshots, leave-one-case-out
validated at 10/12 passing the 0.4 bar):
  1. Eligibility: only games with visits < 25,000 and days_since_release
     < 60 can break out (68/68 practice breakouts are <= 59 days old;
     0/868 games aged >= 61 broke out).
  2. Week gate: if the whole platform's daily visits are flat or falling
     (platform log-growth < 0.08 AND platform log-slope < 0.010), the week
     is a no-breakout week: output an empty list. On practice data this
     separates the 3 no-breakout weeks from all 9 breakout weeks with
     a wide margin (growth <= 0.044 vs >= 0.129).
  3. Otherwise rank eligible games by P(breakout) from a regularized
     logistic model (12 features, fitted on the practice snapshots) and
     output every game with P >= 0.25, at most 10, best first. The list
     length adapts to the week: quiet weeks yield short lists (listing
     10 picks when only 2 games break out caps the score below 0.4),
     viral weeks yield long ones. Games whose last-3-day mean jumped
     >= e^2 (~7.4x) over their earlier mean are dropped before ranking:
     0/27 such practice candidates ever broke out, so those jumps are
     one-off spikes, not breakouts.

Why the features are zero-aware: a game released 3 days ago has 11 zeros
then ~3 real days in its 14-day window. Computing growth/slope over all
14 days makes every newborn's slope saturate at the +0.5 clip, so the
ranking drowns in indistinguishable newborns. Growth and slope are
therefore computed over non-zero days only; games with 1-2 non-zero days
get neutral growth/slope/R^2 and are ranked on level alone.
"""
import json
import math
import os
import sys

IN_DIR = "/input"
OUT_DIR = "/output"

MAX_VISITS = 25000      # hard rule: only games below this may be picked
MAX_AGE = 60            # hard rule: no practice breakout is 60+ days old
TARGET = 100000         # breakout threshold
MAX_PICKS = 10
P_THRESH = 0.25         # output games with P(breakout) >= this
FLASH_GROWTH = 2.0      # drop games whose last-3-day mean jumped >= e^2 (~7.4x)
                        # over the earlier mean: 0/27 practice candidates at
                        # growth >= 1.8 ever broke out (vs 3/6 at 1.5-1.8),
                        # so such jumps are one-off spikes, not breakouts
GATE_GROWTH = 0.08      # week gate: platform log-growth below this ...
GATE_SLOPE = 0.010       # ... AND platform log-slope below this => []

# Logistic model P(breakout), fitted on the 12 practice snapshots
# (regularized logistic regression, lambda=10; features standardized).
# Feature order: proj, growth, slope, sustain, spike, fav, sess, r2,
# peak_late, logrecent, age, n_nonzero.
INTERCEPT = -3.978906
W = [0.495013, -0.144533, 0.63038, 0.17679, -0.427467, 0.323802,
     0.300919, 0.19026, 0.103756, 0.582023, 0.222347, -0.1533]
MU = [-0.925913, 0.061559, 0.012091, 0.325075, 0.048176, 0.053105,
      13.696215, 0.541541, 0.483827, 0.307098, -0.726026, 0.763593]
SD = [0.554204, 0.600627, 0.091502, 0.412683, 0.214138, 0.030532,
      7.265694, 0.308849, 0.499738, 0.491033, 0.242387, 0.333889]


def clip(x, lo, hi):
    return lo if x < lo else hi if x > hi else x


def median(xs):
    s = sorted(xs)
    n = len(s)
    if n == 0:
        return 0.0
    return s[n // 2] if n % 2 else 0.5 * (s[n // 2 - 1] + s[n // 2])


def features(g):
    """Zero-aware feature vector (list of 12 floats), or None."""
    d = [max(0.0, float(x)) for x in (g.get("daily_visits") or [])]
    n = len(d)
    visits = float(g.get("visits", 0))
    if n < 4:
        return None
    nz = [i for i, x in enumerate(d) if x > 0]
    if not nz:
        return None
    # recent level: mean of the last up-to-3 NON-ZERO days
    last_nz = nz[-3:]
    recent = sum(d[i] for i in last_nz) / len(last_nz)
    # growth: last 3 vs non-zero days before the last 3 (neutral if none)
    before = [d[i] for i in nz if i < n - 3]
    if before:
        base = sum(before) / len(before)
        growth = clip(math.log((recent + 1.0) / (base + 1.0)), -1.0, 3.0)
    else:
        growth = 0.0
    # Flash-jump filter: a >= 7.4x jump in the last 3 days is a one-off
    # spike the simulation never sustains (0/27 practice candidates at
    # growth >= 1.8 broke out), so the game cannot break out: drop it
    # outright instead of letting the logistic model rank it on its
    # (meaningless) steep slope. See README Validation.
    if growth >= FLASH_GROWTH:
        return None
    # log-linear slope / R^2 over non-zero days only (neutral if too few)
    if len(nz) >= 4:
        ys = [math.log1p(d[i]) for i in nz]
        xs = [float(i) for i in nz]
        xm = sum(xs) / len(xs)
        ym = sum(ys) / len(ys)
        sxx = sum((x - xm) ** 2 for x in xs)
        slope = (sum((x - xm) * (y - ym) for x, y in zip(xs, ys)) / sxx
                 if sxx > 0 else 0.0)
        ss_res = sum((y - (ym + slope * (x - xm))) ** 2
                     for x, y in zip(xs, ys))
        ss_tot = sum((y - ym) ** 2 for y in ys)
        r2 = 1.0 - ss_res / ss_tot if ss_tot > 0 else 0.5
    else:
        slope, r2 = 0.0, 0.5
    slope_c = clip(slope, -0.3, 0.5)
    # sustain: last-3 days above 1.5x median of earlier non-zero days
    med_b = median(before) if before else 0.0
    sustain = sum(1 for x in d[-3:] if x > 1.5 * med_b + 5) / 3.0
    # spike: peak far above the rest and the recent days did not follow
    peak = max(d)
    rest = sorted(d)[:-1]
    rest_med = median(rest)
    spike = 1.0 if (peak > 4.0 * rest_med + 20 and recent < 0.5 * peak) else 0.0
    # 30-day projection: recent rate, grown by a damped version of the trend
    g_fac = clip(math.exp(slope_c * 10.0), 0.5, 4.0)
    proj = visits + 30.0 * recent * g_fac
    proj_f = math.log10(max(proj, 1.0) / TARGET)
    fav = clip(float(g.get("favorites", 0)) / max(visits, 1.0), 0.0, 0.2)
    sess = clip(float(g.get("avg_session_min", 0.0)), 0.0, 30.0)
    peak_late = 1.0 if d.index(peak) >= n - 3 else 0.0
    days = float(g.get("days_since_release", 0))
    return [proj_f, growth, slope_c, sustain, spike, fav, sess, r2,
            peak_late,
            clip(math.log10(recent + 1.0) - 2.0, -1.0, 1.0),
            clip(math.log10(days + 1.0) - 2.0, -1.0, 1.0),
            len(nz) / 14.0]


def prob(f):
    """P(breakout) from the fitted logistic model."""
    z = INTERCEPT
    for wi, xi, mu, sd in zip(W, f, MU, SD):
        z += wi * (xi - mu) / sd
    z = clip(z, -30.0, 30.0)
    return 1.0 / (1.0 + math.exp(-z))


def week_dead(snapshot):
    """True when the platform as a whole is flat/falling: a no-breakout
    week. Uses every game's daily visits, not just the eligible ones."""
    try:
        games = snapshot.get("games", [])
        if not games:
            return False
        n = len(games[0].get("daily_visits") or [])
        if n < 4:
            return False
        totals = [sum((g.get("daily_visits") or [0] * n)[i] for g in games)
                  for i in range(n)]
        ys = [math.log1p(t) for t in totals]
        xm = (n - 1) / 2.0
        ym = sum(ys) / n
        sxx = sum((i - xm) ** 2 for i in range(n))
        slope = (sum((i - xm) * (y - ym) for i, y in enumerate(ys)) / sxx
                 if sxx > 0 else 0.0)
        growth = math.log((sum(totals[-3:]) / 3.0 + 1.0) /
                          (sum(totals[:3]) / 3.0 + 1.0))
        return growth < GATE_GROWTH and slope < GATE_SLOPE
    except (TypeError, ValueError, KeyError, IndexError):
        return False


def rank(snapshot):
    if week_dead(snapshot):
        return []
    cands = []
    for g in snapshot.get("games", []):
        try:
            if float(g.get("visits", 0)) >= MAX_VISITS:
                continue
            if float(g.get("days_since_release", 10 ** 9)) >= MAX_AGE:
                continue
            f = features(g)
            if f is None:
                continue
            cands.append((prob(f), str(g["id"])))
        except (TypeError, ValueError, KeyError):
            continue
    # sort by probability desc, id asc for a deterministic tie-break
    cands.sort(key=lambda t: (-t[0], t[1]))
    return [gid for p, gid in cands if p >= P_THRESH][:MAX_PICKS]


def main():
    in_dir = sys.argv[1] if len(sys.argv) > 1 else IN_DIR
    out_dir = sys.argv[2] if len(sys.argv) > 2 else OUT_DIR
    files = sorted(f for f in os.listdir(in_dir) if f.endswith(".in"))
    if not files:
        return
    name = files[0]
    cid = name[:-3]
    with open(os.path.join(in_dir, name), "r", encoding="utf-8") as fh:
        snap = json.load(fh)
    try:
        picks = rank(snap)
    except Exception:
        picks = []
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, cid + ".out"), "w", encoding="utf-8") as fh:
        json.dump({"ranked": picks}, fh)


if __name__ == "__main__":
    main()
