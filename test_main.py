#!/usr/bin/env python3
"""Run main.py on all synthetic cases in cases/, report per-case results.
Usage: python3 test_main.py [--twice]  (twice = determinism check)
Pass/fail: label correct; for a change label, onset within 4 days of the
bracketing interval [onset_lo, onset_hi] (distance to interval <= 4).
Timing must be < 1.2 s/case.
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from collections import Counter, defaultdict

BASE = os.path.dirname(os.path.abspath(__file__))
CASES = os.path.join(BASE, "cases")
IN_DIR = os.path.join(BASE, ".test_in")
OUT_DIR = os.path.join(BASE, ".test_out")


def run_once():
    for d in (IN_DIR, OUT_DIR):
        shutil.rmtree(d, ignore_errors=True)
        os.makedirs(d)
    for name in os.listdir(CASES):
        if name.endswith(".in"):
            shutil.copy(os.path.join(CASES, name), os.path.join(IN_DIR, name))
    env = dict(os.environ, MAKEFUN_INPUT_DIR=IN_DIR, MAKEFUN_OUTPUT_DIR=OUT_DIR)
    t0 = time.time()
    r = subprocess.run([sys.executable, os.path.join(BASE, "main.py")],
                       env=env, capture_output=True, text=True, timeout=120)
    total = time.time() - t0
    if r.returncode != 0:
        print("main.py FAILED:", r.stdout, r.stderr)
        sys.exit(1)
    results = {}
    for name in sorted(os.listdir(OUT_DIR)):
        if name.endswith(".out"):
            with open(os.path.join(OUT_DIR, name), encoding="utf-8") as f:
                results[name[:-4]] = json.loads(f.read())
    return results, total


def main():
    with open(os.path.join(CASES, "expected.json"), encoding="utf-8") as f:
        expected = json.load(f)
    results, total = run_once()
    n = len(expected)
    per_case = []
    label_ok = 0
    onset_ok = 0
    onset_cases = 0
    by_label = defaultdict(lambda: [0, 0])  # label -> [total, label_ok]
    for stem in sorted(expected):
        exp = expected[stem]
        got = results.get(stem)
        if got is None:
            per_case.append((stem, exp["label"], None, None, False, False))
            continue
        lok = got["label"] == exp["label"]
        label_ok += lok
        by_label[exp["label"]][0] += 1
        by_label[exp["label"]][1] += lok
        ook = None
        if exp["onset_lo"] is not None and exp["label"] in (
                "step_stable", "sustained_rise", "spike_recovery"):
            onset_cases += 1
            o = got.get("onset_time")
            if o is not None:
                dist = 0.0 if exp["onset_lo"] <= o <= exp["onset_hi"] else min(
                    abs(o - exp["onset_lo"]), abs(o - exp["onset_hi"]))
                ook = dist <= 4.0
            else:
                ook = False
                dist = None
            onset_ok += bool(ook)
            per_case.append((stem, exp["label"], got["label"], o, lok, ook))
        else:
            # no onset expected: onset_time must be null
            ook = got.get("onset_time") is None
            per_case.append((stem, exp["label"], got["label"], got.get("onset_time"), lok, ook))
    print(f"cases: {n}  total time: {total:.2f}s  mean/case: {total / max(n, 1):.3f}s")
    print(f"label accuracy: {label_ok}/{n} = {100.0 * label_ok / n:.1f}%")
    if onset_cases:
        print(f"onset within 4d (change cases): {onset_ok}/{onset_cases} = "
              f"{100.0 * onset_ok / onset_cases:.1f}%")
    print("per-label label accuracy:")
    for lab in sorted(by_label):
        tot, ok = by_label[lab]
        print(f"  {lab:18s} {ok}/{tot}")
    print("failures (label or onset):")
    bad = 0
    for stem, exp_lab, got_lab, onset, lok, ook in per_case:
        if not (lok and ook):
            bad += 1
            print(f"  {stem:28s} exp={exp_lab:18s} got={got_lab} onset={onset} "
                  f"label_ok={lok} onset_ok={ook}")
    if bad == 0:
        print("  none")
    if "--twice" in sys.argv:
        results2, _ = run_once()
        h1 = {k: hashlib.sha256(json.dumps(v, sort_keys=True).encode()).hexdigest()
              for k, v in results.items()}
        h2 = {k: hashlib.sha256(json.dumps(v, sort_keys=True).encode()).hexdigest()
              for k, v in results2.items()}
        print("determinism (two runs identical):", h1 == h2)
    # timing per case is total/n here (main.py processes all in one run);
    # also report worst single-case time via a spot check is in README.
    return 0 if label_ok == n else 1


if __name__ == "__main__":
    sys.exit(main())
