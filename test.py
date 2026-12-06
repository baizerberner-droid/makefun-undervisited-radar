#!/usr/bin/env python3
"""Local scorer for main.py against the kit's real practice snapshots.

Usage:
  python3 test.py                                   # kit examples (default)
  python3 test.py --input-dir DIR --ref-dir DIR     # other input/reference dirs
  python3 test.py --synth                           # smoke test on generated
                                                    # synthetic snapshots (format/timing only)

Ground truth comes from examples/reference/<id>.out, which holds the true
breakouts, the bar for that case ("pass_at") and every game's visits 30
days after the snapshot ("outcomes"). The score is the RULES.txt formula:
a pick at rank i earns 1/log2(i+1) if it is a breakout, divided by the sum
of 1/log2(i+1) over ranks 1..max(len(picks), len(breakouts)); an empty list
scores 1 iff nothing broke out, else 0.
"""
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
KIT = ("/home/hatch/workspace/makefun-radar/"
       "u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4-kit")
DEFAULT_IN = os.path.join(KIT, "examples", "input")
DEFAULT_REF = os.path.join(KIT, "examples", "reference")


def ndcg(picks, truth):
    truth = list(truth)
    if not picks and not truth:
        return 1.0
    if not picks or not truth:
        return 0.0
    tset = set(truth)
    got = sum(1 / math.log2(i + 1) for i, p in enumerate(picks, 1)
              if p in tset and i <= 10)
    m = min(10, max(len(picks), len(truth)))
    den = sum(1 / math.log2(i + 1) for i in range(1, m + 1))
    return got / den


def valid(picks, snap):
    games = {g["id"]: g for g in snap["games"]}
    if len(picks) > 10 or len(set(picks)) != len(picks):
        return False
    return all(p in games and games[p]["visits"] < 25000 for p in picks)


def run(in_path):
    cid = os.path.basename(in_path)[:-3]
    tmp = tempfile.mkdtemp()
    try:
        din, dout = os.path.join(tmp, "in"), os.path.join(tmp, "out")
        os.makedirs(din)
        shutil.copy(in_path, os.path.join(din, cid + ".in"))
        t = time.time()
        subprocess.run([sys.executable, os.path.join(HERE, "main.py"), din, dout],
                       check=True, timeout=10)
        dt = time.time() - t
        with open(os.path.join(dout, cid + ".out")) as fh:
            return json.load(fh)["ranked"], dt
    finally:
        shutil.rmtree(tmp)


def synth(dirpath):
    """Deterministic fake snapshots: quiet noise plus a few planted risers."""
    import random
    rnd = random.Random(7)
    os.makedirs(dirpath, exist_ok=True)
    ref = {}
    for c, nb in enumerate([0, 3, 6, 14]):
        games, truth = [], []
        for i in range(300):
            base = rnd.randint(20, 400)
            d = [max(0, int(base * rnd.uniform(0.6, 1.4))) for _ in range(14)]
            games.append(dict(id=f"g{c}_{i}", name="x", creator="c", visits=rnd.randint(500, 24000),
                              favorites=rnd.randint(0, 800), avg_session_min=rnd.uniform(2, 20),
                              days_since_release=rnd.randint(5, 900), daily_visits=d))
        for j in range(nb):
            g = games[j]
            g["daily_visits"] = [int(300 * 1.35 ** k) for k in range(14)]
            truth.append(g["id"])
        pid = f"s{c}"
        with open(os.path.join(dirpath, pid + ".in"), "w") as fh:
            json.dump(dict(snapshot_date="2026-11-20", games=games), fh)
        ref[pid] = truth
    return ref


def parse_args(argv):
    in_dir, ref_dir, synth_flag = DEFAULT_IN, DEFAULT_REF, False
    i = 0
    while i < len(argv):
        if argv[i] == "--input-dir" and i + 1 < len(argv):
            in_dir = argv[i + 1]
            i += 2
        elif argv[i] == "--ref-dir" and i + 1 < len(argv):
            ref_dir = argv[i + 1]
            i += 2
        elif argv[i] == "--synth":
            synth_flag = True
            i += 1
        else:
            i += 1
    return in_dir, ref_dir, synth_flag


def main():
    in_dir, ref_dir, synth_flag = parse_args(sys.argv[1:])
    if synth_flag:
        d = tempfile.mkdtemp()
        ref = synth(d)
        cases = [(k, os.path.join(d, k + ".in"), ref[k], 0.4)
                 for k in sorted(ref)]
    else:
        if not os.path.isdir(in_dir):
            sys.exit(f"input dir not found: {in_dir}")
        cases = []
        for f in sorted(os.listdir(in_dir)):
            if f.endswith(".in"):
                cid = f[:-3]
                rp = os.path.join(ref_dir, cid + ".out")
                if os.path.exists(rp):
                    r = json.load(open(rp))
                    truth = r.get("breakouts", r.get("ranked", []))
                    bar = r.get("pass_at", 0.2)
                else:
                    truth, bar = [], 0.2
                cases.append((cid, os.path.join(in_dir, f), truth, bar))
    scores = []
    npass = 0
    for cid, path, truth, bar in cases:
        picks, dt = run(path)
        snap = json.load(open(path))
        ok = valid(picks, snap)
        s = ndcg(picks, truth) if ok else 0.0
        passed = ok and s >= bar
        npass += passed
        scores.append(s)
        print(f"{cid:5s} score={s:.3f} bar={bar:.1f} "
              f"{'PASS' if passed else 'fail'} {'OK ' if ok else 'INVALID '}"
              f"{dt:.2f}s truth={len(truth)} picks={picks}")
    print(f"mean={sum(scores) / len(scores):.3f}  "
          f"pass={npass}/{len(scores)}  >=0.6:{sum(s >= .6 for s in scores)} "
          f">=0.4:{sum(s >= .4 for s in scores)} >=0.2:{sum(s >= .2 for s in scores)}")


if __name__ == "__main__":
    main()
