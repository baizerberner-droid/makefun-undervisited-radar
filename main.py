#!/usr/bin/env python3
"""Rank Roblox games by their chance of passing 100,000 visits in a month.

Usage: main.py [input-dir] [output-dir]   (defaults: /input /output)

The program reads the one snapshot file in the input directory and writes
a ranked shortlist of at most ten game ids to the matching output file.
Everything is deterministic: the same input always produces the same
bytes. There is no randomness, no clock, no network, and no file access
outside the two directories. Only the standard library is used.

How the picks are made: a game first has to be young and small enough to
plausibly break out at all; then the week itself has to look alive (when
the whole platform is flat or falling, nothing breaks out and the answer
is an empty list); then every surviving game is scored by a logistic
model fitted on the kit's twelve practice weeks, and every game whose
breakout chance clears a quarter is listed, best first. A game whose last
three days exploded many times over its earlier rate is dropped outright:
in the practice weeks those jumps never turned into breakouts.

The daily series are read with their zeros kept in mind: a game released
three days ago has eleven zeros followed by about three real days, so
growth and trend are measured over the days the game actually had visits.
A game with only one or two such days is scored on its level alone.
"""

import json
import math
import statistics
import sys
from pathlib import Path

INPUT_FOLDER = Path("/input")
OUTPUT_FOLDER = Path("/output")

VISIT_CEILING = 25000        # a game at or above this can never be picked
AGE_CEILING = 60             # no practice breakout is this old or older
BREAKOUT_MARK = 100000       # visits a game must reach within 30 days
RANK_LIMIT = 10              # never list more than this many games
CHANCE_FLOOR = 0.25          # list a game only if P(breakout) >= this
JUMP_CEILING = 2.0           # drop a game whose log growth reaches this
PLATFORM_DRIFT = 0.08        # week gate: platform growth below this ...
PLATFORM_TREND = 0.010       # ... and platform trend below this -> empty

# Fitted logistic model. Each row is (weight, centre, scale) for one
# input, in this order: projected visits, recent growth, trend slope,
# staying power, spike flag, favourite rate, session length, trend fit,
# late peak flag, recent level, age, share of days with visits.
MODEL = [
    (0.495013, -0.925913, 0.554204),
    (-0.144533, 0.061559, 0.600627),
    (0.63038, 0.012091, 0.091502),
    (0.17679, 0.325075, 0.412683),
    (-0.427467, 0.048176, 0.214138),
    (0.323802, 0.053105, 0.030532),
    (0.300919, 13.696215, 7.265694),
    (0.19026, 0.541541, 0.308849),
    (0.103756, 0.483827, 0.499738),
    (0.582023, 0.307098, 0.491033),
    (0.222347, -0.726026, 0.242387),
    (-0.1533, 0.763593, 0.333889),
]
BIAS = -3.978906
INPUT_NAMES = (
    "projection", "jump", "trend", "staying", "spike", "favour",
    "session", "fit", "late_peak", "recent_level", "age", "active_share",
)


def _clamp(value, low, high):
    return max(low, min(high, value))


def _line_fit(points):
    """Least-squares slope and R^2 of y on x for a list of (x, y) pairs."""
    count = len(points)
    mean_x = sum(p[0] for p in points) / count
    mean_y = sum(p[1] for p in points) / count
    spread = sum((p[0] - mean_x) ** 2 for p in points)
    if spread <= 0:
        return 0.0, 0.5
    slope = sum((p[0] - mean_x) * (p[1] - mean_y) for p in points) / spread
    leftover = sum(
        (p[1] - (mean_y + slope * (p[0] - mean_x))) ** 2 for p in points
    )
    total = sum((p[1] - mean_y) ** 2 for p in points)
    fit = 1.0 - leftover / total if total > 0 else 0.5
    return slope, fit


class DaySeries:
    """One game's daily visits, with the days it actually existed."""

    def __init__(self, raw_days):
        self.days = [max(0.0, float(v)) for v in (raw_days or [])]
        self.live = [(pos, val) for pos, val in enumerate(self.days) if val > 0]

    def __len__(self):
        return len(self.days)

    def recent_level(self):
        """Mean visits over the last three days the game had any."""
        tail = self.live[-3:]
        return sum(val for _, val in tail) / len(tail)

    def earlier_values(self):
        """Visits on live days before the final three calendar slots."""
        return [val for pos, val in self.live if pos < len(self.days) - 3]

    def trend(self):
        """Slope and R^2 of log-visits against day number, live days only.

        Returns (0.0, 0.5) when there are too few live days to fit a line.
        """
        points = [(float(pos), math.log1p(val)) for pos, val in self.live]
        if len(points) < 4:
            return 0.0, 0.5
        return _line_fit(points)


def _describe(record):
    """The twelve model inputs for one game, or None if it is unusable.

    Returns None for games with fewer than four days of history, with no
    visits at all, and for games whose last three days exploded: those
    jumps never became breakouts in the practice weeks, so the game is
    dropped before scoring instead of being ranked on a meaningless
    steep trend.
    """
    history = DaySeries(record.get("daily_visits"))
    if len(history) < 4 or not history.live:
        return None
    total = float(record.get("visits", 0))
    recent = history.recent_level()
    earlier = history.earlier_values()
    if earlier:
        base = sum(earlier) / len(earlier)
        jump = _clamp(math.log((recent + 1.0) / (base + 1.0)), -1.0, 3.0)
    else:
        jump = 0.0
    if jump >= JUMP_CEILING:
        return None
    slope, fit = history.trend()
    slope = _clamp(slope, -0.3, 0.5)
    middle = statistics.median(earlier) if earlier else 0.0
    staying = sum(1 for v in history.days[-3:] if v > 1.5 * middle + 5) / 3.0
    top = max(history.days)
    rest = sorted(history.days)[:-1]
    rest_middle = statistics.median(rest) if rest else 0.0
    spike = 1.0 if (top > 4.0 * rest_middle + 20.0 and recent < 0.5 * top) else 0.0
    boost = _clamp(math.exp(slope * 10.0), 0.5, 4.0)
    projected = total + 30.0 * recent * boost
    projection = math.log10(max(projected, 1.0) / BREAKOUT_MARK)
    favour = _clamp(float(record.get("favorites", 0)) / max(total, 1.0), 0.0, 0.2)
    session = _clamp(float(record.get("avg_session_min", 0.0)), 0.0, 30.0)
    late_peak = 1.0 if history.days.index(top) >= len(history) - 3 else 0.0
    age = float(record.get("days_since_release", 0))
    return {
        "projection": projection,
        "jump": jump,
        "trend": slope,
        "staying": staying,
        "spike": spike,
        "favour": favour,
        "session": session,
        "fit": fit,
        "late_peak": late_peak,
        "recent_level": _clamp(math.log10(recent + 1.0) - 2.0, -1.0, 1.0),
        "age": _clamp(math.log10(age + 1.0) - 2.0, -1.0, 1.0),
        "active_share": len(history.live) / 14.0,
    }


def _chance(profile):
    """P(breakout) from the fitted logistic model."""
    total = BIAS
    for name, (weight, centre, scale) in zip(INPUT_NAMES, MODEL):
        total += weight * (profile[name] - centre) / scale
    total = _clamp(total, -30.0, 30.0)
    return 1.0 / (1.0 + math.exp(-total))


def _platform_quiet(records):
    """True when the platform as a whole is flat or falling.

    Adds up every game's daily visits day by day, then looks at the drift
    of those totals and at their log trend. Malformed data means "not
    quiet": a broken snapshot should still be ranked, not emptied.
    """
    try:
        if not records:
            return False
        width = len(records[0].get("daily_visits") or [])
        if width < 4:
            return False
        totals = [0.0] * width
        for record in records:
            series = record.get("daily_visits") or [0] * width
            for day in range(width):
                totals[day] += series[day]
        logged = [math.log1p(t) for t in totals]
        drift = math.log(
            (sum(totals[-3:]) / 3.0 + 1.0) / (sum(totals[:3]) / 3.0 + 1.0)
        )
        trend, _ = _line_fit(
            [(float(day), val) for day, val in enumerate(logged)]
        )
        return drift < PLATFORM_DRIFT and trend < PLATFORM_TREND
    except (TypeError, ValueError, KeyError, IndexError):
        return False


def rank_games(snapshot):
    """The ranked shortlist for one snapshot, best first."""
    records = snapshot.get("games", [])
    if _platform_quiet(records):
        return []
    scored = []
    for record in records:
        try:
            total = float(record.get("visits", 0))
            age = float(record.get("days_since_release", 10 ** 9))
            if total >= VISIT_CEILING or age >= AGE_CEILING:
                continue
            profile = _describe(record)
            if profile is None:
                continue
            scored.append((_chance(profile), str(record["id"])))
        except (TypeError, ValueError, KeyError):
            continue
    scored.sort(key=lambda pair: (-pair[0], pair[1]))
    picked = [gid for chance, gid in scored if chance >= CHANCE_FLOOR]
    return picked[:RANK_LIMIT]


def _load_first(folder):
    """(stem, snapshot) for the first .in file in folder, or (None, None)."""
    candidates = sorted(Path(folder).glob("*.in"))
    if not candidates:
        return None, None
    first = candidates[0]
    with first.open("r", encoding="utf-8") as handle:
        return first.stem, json.load(handle)


def main(argv):
    in_dir = Path(argv[1]) if len(argv) > 1 else INPUT_FOLDER
    out_dir = Path(argv[2]) if len(argv) > 2 else OUTPUT_FOLDER
    stem, snapshot = _load_first(in_dir)
    if snapshot is None:
        return 0
    try:
        picks = rank_games(snapshot)
    except Exception:
        picks = []
    out_dir.mkdir(parents=True, exist_ok=True)
    with (out_dir / (stem + ".out")).open("w", encoding="utf-8") as handle:
        json.dump({"ranked": picks}, handle)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
