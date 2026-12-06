[![make.fun · u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4](https://make.fun/badge/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4.svg)](https://make.fun/bounty/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4?utm_source=github&utm_medium=readme&utm_campaign=u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4)
[![rank](https://make.fun/badge/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4/baizerberner-droid/makefun-undervisited-radar/rank.svg)](https://make.fun/bounty/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4)
[![reward](https://make.fun/badge/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4/baizerberner-droid/makefun-undervisited-radar/reward.svg)](https://make.fun/bounty/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4?utm_source=github&utm_medium=readme&utm_campaign=u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4)

# Undervisited Radar — entry

Offline program that reads one Roblox snapshot (`/input/<id>.in`) and writes
a ranked shortlist (`/output/<id>.out`, `{"ranked": [...]}`) of the games
under 25,000 visits most likely to pass 100,000 visits within a month.

See the bounty: https://make.fun/bounty/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4

## How it works

1. **Eligibility.** Only games with `visits < 25,000` and
   `days_since_release < 60` are candidates. On the 12 practice snapshots,
   68/68 breakouts are at most 59 days old and 0/868 games aged 61+ broke out.
2. **Week gate.** If the whole platform's daily visits are flat or falling
   (platform log-growth < 0.08 **and** platform log-slope < 0.010), the week
   is a no-breakout week and the program outputs `[]`. This separates the 3
   practice no-breakout weeks from all 9 breakout weeks with a wide margin.
3. **Ranking.** Remaining games are scored by P(breakout) from a regularized
   logistic model (12 features, fitted on the practice snapshots) and every
   game with P >= 0.25 is output, at most 10, best first — so quiet weeks
   get short lists and viral weeks long ones. Before ranking, games whose
   last-3-day mean jumped >= e^2 (~7.4x) over their earlier mean are
   dropped: 0/27 such practice candidates ever broke out, so those jumps
   are one-off spikes, not breakouts.

Features are zero-aware: a game released 3 days ago has 11 zeros then ~3
real days in its 14-day window, so growth and log-slope are computed over
non-zero days only (otherwise every newborn's slope saturates at the clip
and the ranking drowns in indistinguishable newborns). Games with 1–2
non-zero days get neutral growth/slope/R² and are ranked on level alone.

## Validation (practice snapshots, kit `examples/`)

- Claude's draft (reasoning-only weights): mean score 0.091, **0/12** cases
  pass the 0.4 bar.
- This version, leave-one-case-out (fit on 11 cases, test the 12th):
  **10/12** pass the 0.4 bar (p01 0.17 and p04 0.36 miss). Expected hidden
  result if hidden weeks resemble practice: ~11 of 17 tests pass
  (5 bars at 0.2, 5 at 0.4, 5 at 0.6, plus 2 no-breakout weeks).
- In-sample (pooled fit): 11/12 pass; ex1 scores 1.0.
- Verified by executing the shipped entry against the kit's local scorer
  on the 13 examples: **12/13** (only p01 fails at 0.168), mean 0.696;
  outputs byte-identical across two runs; max 0.06 s per case.
- Revision (flash-jump filter, fitted v3): candidates whose last-3-day
  mean jumped >= e^2 over their earlier mean are dropped before ranking —
  0/27 such practice candidates ever broke out (vs 3/6 at growth 1.5–1.8),
  and the cutoff is flat across 1.7–2.2, so it is not a knife-edge fit.
  Re-running the kit's local scorer: still **12/13** pass, mean **0.726**
  (was 0.696), no case regresses — p01 0.168 → 0.235, p05 0.586 → 0.637,
  p06 0.417 → 0.567, p09 0.448 → 0.580; p10–p12 still output `[]`.
  Determinism re-verified (two runs per case byte-identical); slowest
  single-case run 0.12 s (cap 2 s).

## Files

- `main.py` — the entry (Python 3.13, stdlib only, deterministic, <2 s/case).
  Run it with the kit's local grader (`python3 test.py` in the kit) on the
  practice snapshots in `examples/`.
