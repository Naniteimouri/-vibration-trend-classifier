# Vibration Trend Classification and Onset Estimation

A classifier for irregularly sampled vibration series, built for the
make.fun bounty "Vibration Trend Classification and Onset Estimation"
(slug `u-quick-pika-95-7579-vibration-trend-classification-8b5c2a08`,
$20, 1 place, entries close 2026-12-06T14:00:00Z).
It was built from the bounty rules and retuned against the 8 public
dev examples from the bounty kit (see `DEV_TEST.md`, 8/8 pass).

## Files

- `main.py` — the classifier (Python 3.13 target, standard library only,
  deterministic). Reads `*.in` (one JSON line
  `{"timestamps": [...], "values": [...]}`) from `MAKEFUN_INPUT_DIR`
  (default `/input`), writes `*.out` with one JSON line
  `{"label": ..., "onset_time": number|null}` to `MAKEFUN_OUTPUT_DIR`
  (default `/output`), same stem.
- `main.min.py` — minified copy of `main.py` (comments/docstring removed
  via `ast.unparse`); verified to produce byte-identical outputs on all
  56 synthetic cases and all 8 dev cases.
- `gen_tests.py` — synthetic generator (deterministic, seed 20261201).
  Builds 56 cases in `cases/` (`*.in` + `expected.json` with the known
  label and the true-onset bracketing interval).
- `test_main.py` — test runner: runs `main.py` on all cases, reports
  label accuracy, onset accuracy (within 4 days of the bracketing
  interval), per-label results, timing, and (with `--twice`) determinism.
- `DEV_TEST.md` — the record of the classifier scored against the real
  public dev examples with the kit's own checker: 8/8 pass.
- `dev-kit/` — **local only, not part of the repo push.** A small copy
  of the public dev kit (dev inputs, reference outputs, checker) kept
  here so the dev test is reproducible without the 49 MB kit download.
- `dev-out/` — **local only, not part of the repo push.** The
  classifier's outputs on the 8 dev cases from the latest run.

## Approach

Work in log space (`y = log(value)`): levels, shifts and noise are
multiplicative, so log ratios are scale-free.

1. **Floor / inactive readings.** Inactive periods log low floor values.
   Base rule: threshold `0.20 × 75th percentile` of all values; readings
   at or below it are inactive and excluded from level analysis. If that
   rule would eat >70% of the series it is treated as wrong and all
   readings are kept.
   Gap rule: a low cluster separated from the main body by a log gap
   (> 0.35), small vs the median (cluster max <= 0.5 × median), with at
   least 4 readings and 8% of the series (and at most half the series),
   and interleaved in time with the main body (many time-adjacent crossings), is floor even when it
   straddles the base threshold. A pre-step level fails the interleaving
   test (it is one contiguous time block), so it is never eaten. This
   fixes dev-7, whose floor readings (~0.07) sit right on the base
   threshold while the baseline is ~0.28.
2. **Rules A / B (take precedence).**
   - A: fewer than 15 *active* readings → `insufficient_data`.
     Glitches during active periods still count (they are in the active set).
   - B: last active time − first active time < 14 days → `insufficient_data`.
     Glitch timestamps are kept for this span.
3. **Glitches.** An active reading is a glitch when its log value differs
   by > 1.0 from the median of up to 3 readings on each side. The window
   median stays at baseline even for two adjacent glitches. Glitch values
   are removed for level fitting; their timestamps stay in the active set.
   If fewer than 15 clean readings remain after glitch removal, the
   series is `insufficient_data` (the pre/post confirmation counts in
   §5–§6 need clean readings).
4. **Noise scale.** Robust σ from successive log-differences (MAD/√2),
   clipped to [0.03, 0.30]. Two elevation thresholds:
   `thr = max(0.18, 2.6σ)` for change gates (small real steps can be
   ~0.22 log, dev-4) and `thr_spike = max(0.28, 2.6σ)` for spike
   start / second-block bars (lowering the spike bar lets noise clusters
   count as a second block and kills real spikes).
   `thr_small = max(0.18, 1.8σ)`.
5. **Spike first.** A median-3-smoothed block elevated above baseline is a
   `spike_recovery` only if: ≥ 4 clean readings in the block, block median
   > baseline + max(0.35, 3σ), ≥ 4 readings individually elevated,
   ≥ 6 readings / ≥ 10 days before, ≥ 7 readings / ≥ 14 days after onset,
   ≥ 5 recovery readings back at baseline, no second *spike-like* block
   (a second block must pass the same run/median/count bar; a few noisy
   readings at the top of the baseline range are not a second spike).
   Short blocks never reach this check: a restart transient is only a
   few readings long, and the ≥ 4-reading bar already excludes it.
6. **Single-changepoint search (step vs rise).** Prefix sums give O(1)
   segment SSEs, so all candidate splits are scored in O(n): flat-vs-flat
   (step) and flat-vs-linear (rise), compared with the flat null model by
   BIC. Candidates must satisfy pre ≥ 6 readings / ≥ 10 days and
   post ≥ 7 readings / ≥ 14 days, and must beat the flat null by more
   than 10 BIC. Candidates are validated **in BIC
   order** and the first one that is a real sustained change wins: a
   single best split can be a drift split (dev-4: a flat+linear fit at
   t=32 beats the real step at t=74 by 3.5 BIC, but its shift is only
   0.10 log). Only the first 15 candidates by BIC are considered. A candidate passes only if its total shift
   (median of the last 10 post readings − pre median) exceeds `thr`
   and at least 60% of post readings sit above baseline + `thr_small`.
7. **Rise-onset refinement.** The BIC split for a gradual rise lands
   mid-rise (a free-intercept line fits the late rise well).
   A *continuous* rise model is then tried (flat pre level, then a line
   through (onset, pre level) rising to a plateau); a late onset is
   penalised because the first rising readings already sit far above
   the line at that onset. It is accepted only if its BIC beats the
   candidate's BIC by > 20. The refinement always runs: a step candidate
   can hide a rise (synthetic -01/-05) and a rise candidate can hide a
   step with a short ramp (dev-6).
8. **Step vs rise — transition duration.** At the chosen onset: immediate
   jump vs total shift and post slope, plus how long the smoothed series
   takes to reach the late level. A step can have a finite ramp, but it
   is short (dev-6: ~2 days); a genuine rise takes weeks. A transition
   under 5 days is a `step_stable` even if a line fits it. Otherwise a
   large immediate jump with a flat post → `step_stable`; a small jump
   with a sustained positive slope and most of the shift accumulated
   gradually → `sustained_rise`.
9. **Departure onset (rises only).** The BIC / continuous split for a
   slow rise lands early (the fit cannot tell a flat baseline from a
   rise still inside the noise). The first sustained departure of the
   median-3-smoothed series above the pre level + 0.15 log (3 consecutive
   readings) is the observable start of the rise. It is used only when
   it is later than the split onset but within 12 days of it: a much
   later departure belongs to a slow rise whose onset the split already
   brackets, and an earlier one is noise / a cycle before the change.
   A fixed 0.15-log bar is used: a 2σ bar pushes the departure days
   late on slow rises, and a 0.10 bar fires on pre-onset drift (dev-1).
10. **Rule C (tail).** If no confirmed change exists and the last 2–5
    clean readings are clearly elevated, with the midpoint between the
    last pre-departure active timestamp and the first elevated tail
    timestamp < 7 days before the last active timestamp (using full active
    timestamps, glitches included), → `insufficient_data`. A restart
    transient, a return to an earlier high regime, or a lone glitch does
    not trigger C. An earlier confirmed change outranks C.
11. **Onset output.** Midpoint between the last pre-onset and first
    post-onset clean readings — it lies inside the bracketing interval
    when the split index is right. Clamped into the input time range.
    `onset_time` is `null` for `no_change` and `insufficient_data`.

## Test results

### Real dev examples (kit's own checker, node): 8/8 pass

```
dev-1 sustained_rise 42.09  got 42.09  PASS
dev-2 no_change                 got no_change          PASS
dev-3 insufficient_data         got insufficient_data  PASS
dev-4 step_stable    74.09  got 74.09  PASS
dev-5 no_change                 got no_change          PASS
dev-6 step_stable    50.99  got 49.89  PASS (1.11 d early)
dev-7 spike_recovery 38.99 got 38.71  PASS (0.29 d early)
dev-8 no_change                 got no_change          PASS
```

See `DEV_TEST.md` for the full per-case record and how to reproduce.
The first version scored 5/8 on this set; the retune (gap floor,
0.18 change gate, candidate validation, transition duration, departure
onset) fixed dev-1, dev-4 and dev-7 without breaking the other five.

### Synthetic (my own generator — not the hidden tests)

```
cases: 56  total time: 0.10s  mean/case: 0.002s
label accuracy: 56/56 = 100.0%
onset within 4d (change cases): 21/24 = 87.5%
per-label label accuracy:
  insufficient_data  24/24
  no_change           8/8
  spike_recovery      8/8
  step_stable         8/8
  sustained_rise      8/8
determinism (two runs identical): True
```

Onset failures (all `sustained_rise`, labels correct):
- `sustained_rise-01`: onset 43.7 vs true interval 32.9–33.4
  (accelerating rise; the detectable departure only appears well after
  the true onset).
- `sustained_rise-04`: onset 42.5 vs true interval 48.2–49.0
  (6 days early — a noisy early segment pulled the split forward).
- `sustained_rise-05`: onset 50.7 vs true interval 34.9–44.4
  (two-stage rise; the first stage is almost flat, so the split lands
  in the second stage).

Extra checks:
- 30,000-point pure-noise series (5 seeds): all `no_change`, 0.31–0.35 s each
  (< 1.2 s cap). An earlier version falsely fired `spike_recovery` on a
  3-point noise cluster in a 30k series; the spike bar in §5 was
  tightened to fix it (see Limitations).
- Edge cases: < 4 readings → `insufficient_data`; constant series →
  `no_change`.

## Sizes (tie-break: smaller compressed size wins)

| file | bytes | gzip -9 |
|---|---|---|
| `main.py` | 19,628 | 6,500 |
| `main.min.py` | 12,907 | 3,722 |

`main.min.py` produces identical outputs to `main.py` on all 56 synthetic
cases and all 8 dev cases. The retune grew the code (15,330 → 19,628
bytes for `main.py`); the extra logic bought dev 5/8 → 8/8 and synthetic
label 54/56 → 56/56. Further manual minification (shorter identifiers)
was deliberately not done: it risks breaking correctness for a small
extra saving.

## Limitations / biggest hidden-test risks

1. **Onset of slow rises is the weakest part** (87.5% on my set).
   Accelerating and two-stage rises are the hard cases: a pure
   quadratic start is indistinguishable from baseline for ~2 weeks.
   If the hidden rises are steeper / less noisy, this will be better;
   if they are slow with sparse sampling, no solver can locate the onset
   within 4 days. The departure rule (§9) fixes the dev-1 shape but
   cannot fix a rise whose first stage is almost flat (synthetic -05).
2. **Floor level is inferred, not given.** If the hidden floor is close
   to the active baseline (e.g. floor ≈ 30% of baseline) or floor
   readings dominate the series, the floor rules can misclassify.
   If the hidden floor is e.g. exactly 0 / a fixed low constant, the
   rules work well. The gap rule (§1) was calibrated on dev-7, where
   the floor/baseline gap is only 0.44 log.
3. **Drift vs rise.** A slow whole-series drift in a `no_change` case
   could be read as a rise. Measured on the dev set (linear fit of log
   values vs time): dev-2 drifts 0.06 log over 90 days, dev-5 0.39 log
   over 71 days and dev-8 0.54 log over 90 days — all three still pass
   as `no_change`, because the drift is gradual and the changepoint
   search finds no sustained split that beats the flat null by the
   required margin. My generator's drift is ≤ 0.08 log; the hidden
   drift magnitude is unknown, and a drift concentrated in a short
   window (rather than spread over the whole series) is the risky shape.
4. **Spike vs restart transient / recurring levels.** The distinction
   rests on block length, decay, and a long preceding gap; a long
   transient or a spike that sits right after a gap could be confused.
5. **Thresholds are calibrated on 8 dev + 56 synthetic cases.** The
   hidden generator's shift sizes, noise, cycle amplitudes, floor values
   and sampling gaps may differ from both. The 0.18 change gate, the
   0.15 departure bar, the 5-day transition rule and the 12-day
   departure window are the most tuned numbers; a hidden case sitting
   just across one of them will be misclassified.
6. **Ambiguous cases are excluded by design** (6 post-onset readings,
   or post span 7–14 days): the classifier returns `insufficient_data`
   for an unconfirmed tail change, which is a guess for those cases.
7. **Win probability is very low if submitted:** 5,100 entries already
   exist (live count, 2026-12-01) and many score 100 on the dev examples, so a perfect hidden
   score plus tiny size would be needed.

## Ambiguous interpretations chosen (brief-literal)

- "Active readings" = non-floor readings, glitches included for
  counts/spans, excluded for levels.
- Rule C's two time calculations use full active timestamps (glitches
  included), as stated.
- "Confirmed change" post group for a spike must contain both the
  elevation and the recovery.
- A change whose post group fails the 7-reading / 14-day rule is treated
  as `insufficient_data`, not `no_change`.
- A transition under 5 days is a step, even if a line fits it: the brief
  allows a step "along a finite ramp".

## How to run

```bash
python3 gen_tests.py        # rebuild cases/ (56 cases)
python3 test_main.py --twice
# dev examples with the kit's own checker (node). The kit is NOT in
# this repo: download it first (see DEV_TEST.md), or use a local copy
# of examples/ if you have one. With the kit unpacked to <slug>-kit/:
MAKEFUN_INPUT_DIR=<slug>-kit/examples/input MAKEFUN_OUTPUT_DIR=./dev-out python3 main.py
for i in 1 2 3 4 5 6 7 8; do
  node <slug>-kit/examples/reference/checker/main.ts \
    <slug>-kit/examples/input/dev-$i.in \
    <slug>-kit/examples/reference/dev-$i.out \
    ./dev-out/dev-$i.out   # exit 0 = pass, 1 = fail
done
# single case, harness style:
MAKEFUN_INPUT_DIR=/path/in MAKEFUN_OUTPUT_DIR=/path/out python3 main.py
# Note: if MAKEFUN_INPUT_DIR does not exist, main.py exits silently
# and writes no outputs.
```
