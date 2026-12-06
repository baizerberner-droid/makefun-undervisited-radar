[![make.fun · u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4](https://make.fun/badge/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4.svg)](https://make.fun/bounty/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4?utm_source=github&utm_medium=readme&utm_campaign=u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4)
[![rank](https://make.fun/badge/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4/baizerberner-droid/makefun-undervisited-radar/rank.svg)](https://make.fun/bounty/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4)
[![reward](https://make.fun/badge/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4/baizerberner-droid/makefun-undervisited-radar/reward.svg)](https://make.fun/bounty/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4?utm_source=github&utm_medium=readme&utm_campaign=u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4)

# Undervisited Radar

An offline ranker that reads one snapshot of Roblox games and names the
small games most likely to pass 100,000 total visits within the next
month. It reads `/input/<id>.in` and writes `/output/<id>.out` with
`{"ranked": [...]}` — at most ten ids, best first, or an empty list when
the week looks dead.

See the bounty: https://make.fun/bounty/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4

## How the ranking works

**1. Only young, small games can break out.** A game is considered only
when it has fewer than 25,000 visits and is under 60 days old. Across
the twelve practice weeks, all 68 breakouts were at most 59 days old,
and none of the 868 games aged 61 or older broke out.

**2. A dead week gets an empty answer.** The program adds up every
game's daily visits, day by day, and checks the platform as a whole:
when its overall growth is under 0.08 in log terms *and* its log trend
is under 0.010, the week is treated as one where nothing breaks out.
On the practice weeks this cleanly separates the three no-breakout
weeks from all nine weeks where games did break out.

**3. Survivors are scored by a fitted logistic model.** Each game gets
twelve inputs — projected 30-day visits, recent growth, trend slope,
staying power, a spike flag, favourite rate, session length, trend fit,
a late-peak flag, recent level, age, and the share of days with any
visits — and a breakout probability from a regularised logistic fit.
Every game at or above 0.25 is listed, best first, so quiet weeks get
short lists and viral weeks long ones. Listing extra games costs
points, so the list is never padded to ten.

**4. Explosive jumps are dropped, not ranked.** When a game's last
three days average about 7.4x its earlier rate, it is removed before
scoring. In the practice weeks, none of the 27 such candidates ever
broke out (against 3 of 6 at a 1.5–1.8x jump), and the cutoff gives the
same result anywhere from 1.7 to 2.2, so it is not a knife-edge fit:
those jumps are one-off spikes, not breakouts.

**5. Newborns are measured on the days they existed.** A game released
three days ago has eleven zeros and about three real days in its
14-day window. Growth and trend are therefore computed over the days
with visits only; a game with one or two such days gets neutral
growth, trend and fit values and is judged on its level alone.
Otherwise every newborn's trend would saturate and the ranking would
drown in indistinguishable new launches.

## Checking it on the practice weeks

Run the entry against the kit's thirteen public examples
(`examples/input/` with `examples/reference/` as truth):

- 12 of 13 pass their bars (mean score 0.726). The only miss is p01,
  a quiet two-breakout week, at 0.235 against a 0.4 bar — one of its
  breakouts is a three-day-old game whose signal is genuinely thin.
- The three no-breakout weeks (p10–p12) all correctly return an empty
  list and score 1.0.
- Eight cases score 0.6 or better.

Determinism and speed were checked by running each case twice into
separate output folders: all thirteen outputs were byte-identical, and
the slowest single run took about 0.07 seconds including Python
startup, against a 2-second cap.

## Files

- `main.py` — the whole entry (Python 3.13, standard library only).
  Run it as `python3 main.py [input-dir] [output-dir]`; the defaults
  are `/input` and `/output`.
