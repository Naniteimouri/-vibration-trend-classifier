# Vibration Trend Classification — Practice Entry (PRACTICE ONLY)

> **PRACTICE ONLY — NOT SUBMITTED. No make.fun account, wallet, login,
> API call, GitHub push, or reward claim was used or attempted.**
> This is a local practice build for the make.fun bounty
> "Vibration Trend Classification and Onset Estimation"
> (slug `u-quick-pika-95-7579-vibration-trend-classification-8b5c2a08`,
> $20, 1 place, entries close 2026-12-06T14:00:00Z).
> It was built only from the bounty rules as summarised in the task spec.
> It must not be submitted as-is without re-checking it against the
> real public dev examples, which were not available here.

> **فقط تمرینی — ارسال نشده است.** هیچ حساب make.fun، کیف پول، لاگین،
> تماس API، پوش گیت‌هاب یا درخواست جایزه‌ای انجام نشده است.

## Files

- `main.py` — the classifier (Python 3.13 target, standard library only,
  deterministic). Reads `*.in` (one JSON line
  `{"timestamps": [...], "values": [...]}`) from `MAKEFUN_INPUT_DIR`
  (default `/input`), writes `*.out` with one JSON line
  `{"label": ..., "onset_time": number|null}` to `MAKEFUN_OUTPUT_DIR`
  (default `/output`), same stem.
- `main.min.py` — minified copy of `main.py` (comments/docstring removed
  via `ast.unparse`); verified to produce byte-identical outputs on all
  56 synthetic cases.
- `gen_tests.py` — synthetic generator (deterministic, seed 20261201).
  Builds 56 cases in `cases/` (`*.in` + `expected.json` with the known
  label and the true-onset bracketing interval).
- `test_main.py` — test runner: runs `main.py` on all cases, reports
  label accuracy, onset accuracy (within 4 days of the bracketing
  interval), per-label results, timing, and (with `--twice`) determinism.

## Approach

Work in log space (`y = log(value)`): levels, shifts and noise are
multiplicative, so log ratios are scale-free.

1. **Floor / inactive readings.** Inactive periods log low floor values.
   Threshold `0.20 × 75th percentile` of all values; readings at or below
   it are inactive and excluded from level analysis. If that rule would
   eat >70% of the series it is treated as wrong and all readings are kept.
2. **Rules A / B (take precedence).**
   - A: fewer than 15 *active* readings → `insufficient_data`.
     Glitches during active periods still count (they are in the active set).
   - B: last active time − first active time < 14 days → `insufficient_data`.
     Glitch timestamps are kept for this span.
3. **Glitches.** An active reading is a glitch when its log value differs
   by > 1.0 from the median of up to 3 readings on each side. The window
   median stays at baseline even for two adjacent glitches. Glitch values
   are removed for level fitting; their timestamps stay in the active set.
4. **Noise scale.** Robust σ from successive log-differences (MAD/√2),
   clipped to [0.03, 0.30]. Elevation threshold
   `thr = max(0.28, 2.6σ)` log units.
5. **Spike first.** A median-3-smoothed block elevated above baseline is a
   `spike_recovery` only if: ≥ 4 clean readings in the block, block median
   > baseline + max(0.35, 3σ), ≥ 4 readings individually elevated,
   ≥ 6 readings / ≥ 10 days before, ≥ 7 readings / ≥ 14 days after onset,
   ≥ 5 recovery readings back at baseline, no second elevated block
   (recurring levels), and not a restart transient (short decaying block
   right after a long gap).
6. **Single changepoint (step vs rise).** Prefix sums give O(1) segment
   SSEs, so all candidate splits are scored in O(n): flat-vs-flat (step)
   and flat-vs-linear (rise), compared with the flat null model by BIC.
   Candidates must satisfy pre ≥ 6 readings / ≥ 10 days and
   post ≥ 7 readings / ≥ 14 days.
7. **Rise-onset refinement.** The BIC split for a gradual rise lands
   mid-rise. A *continuous* rise model is then tried (flat pre level,
   then a line through (onset, pre level) rising to a plateau); a late
   onset is penalised because the first rising readings already sit far
   above the line at that onset. It is accepted only if its BIC beats the
   best step/rise BIC by > 5.
8. **Step vs rise.** At the chosen onset: immediate jump vs total shift
   and post slope. A large immediate jump with a flat post → `step_stable`;
   a small jump with a sustained positive slope and most of the shift
   accumulated gradually → `sustained_rise`.
9. **Rule C (tail).** If no confirmed change exists and the last 2–5
   clean readings are clearly elevated, with the midpoint between the
   last pre-departure active timestamp and the first elevated tail
   timestamp < 7 days before the last active timestamp (using full active
   timestamps, glitches included), → `insufficient_data`. A restart
   transient, a return to an earlier high regime, or a lone glitch does
   not trigger C. An earlier confirmed change outranks C.
10. **Onset output.** Midpoint between the last pre-onset and first
    post-onset clean readings — it lies inside the bracketing interval
    when the split index is right. Clamped into the input time range.
    `onset_time` is `null` for `no_change` and `insufficient_data`.

## Test results (synthetic, my own generator — not the hidden tests)

```
cases: 56  total time: 0.09s  mean/case: 0.002s
label accuracy: 54/56 = 96.4%
onset within 4d (change cases): 20/24 = 83.3%
per-label label accuracy:
  insufficient_data  24/24
  no_change           8/8
  spike_recovery      8/8
  step_stable         8/8
  sustained_rise      6/8
determinism (two runs identical): True
```

Failures (all `sustained_rise` onset/label):
- `sustained_rise-01`, `-05`: classified `step_stable`, onset ~18–28 days late
  (slow-start accelerating rises; the detectable departure only appears
  well after the true onset).
- `sustained_rise-04`: label right, onset 42.5 vs true interval 48.2–49.0
  (6 days early — a noisy early segment pulled the split forward).
- `sustained_rise-06`: label right, onset 19.8 vs true 27.4–28.4
  (very slow rise, ~0.017 log/day: a 7-day shift is ~0.12 log, inside
  the noise — onset is near-unidentifiable from the data alone).

Extra checks:
- 30,000-point pure-noise series (5 seeds): all `no_change`, 0.35 s each
  (< 1.2 s cap). An earlier version falsely fired `spike_recovery` on a
  3-point noise cluster in a 30k series; the spike bar in §5 was
  tightened to fix it (see Limitations).
- Edge cases: < 4 readings → `insufficient_data`; constant series →
  `no_change`.

## Sizes (tie-break: smaller compressed size wins)

| file | bytes | gzip -9 |
|---|---|---|
| `main.py` | 15,330 | 5,113 |
| `main.min.py` | 11,268 | 3,398 |

`main.min.py` produces identical outputs to `main.py` on all 56 cases.
Further manual minification (shorter identifiers) was deliberately not
done: it risks breaking correctness for a small extra saving.

## Limitations / biggest hidden-test risks

1. **Onset of slow rises is the weakest part** (83% on my set, and my
   accelerating cases are arguably harder than a fair hidden test: a
   pure quadratic start is indistinguishable from baseline for ~2 weeks).
   If the hidden rises are steeper / less noisy, this will be better;
   if they are slow with sparse sampling, no solver can locate the onset
   within 4 days.
2. **Floor level is inferred, not given.** If the hidden floor is close
   to the active baseline (e.g. floor ≈ 30% of baseline) or floor
   readings dominate the series, the 0.20 × q75 rule can misclassify.
   If the hidden floor is e.g. exactly 0 / a fixed low constant, the
   rule works well.
3. **Drift vs rise.** A slow whole-series drift in a `no_change` case
   larger than ~0.3 log could be read as a rise. My generator's drift
   is ≤ 0.08 log; the hidden drift magnitude is unknown.
4. **Spike vs restart transient / recurring levels.** The distinction
   rests on block length, decay, and a long preceding gap; a long
   transient or a spike that sits right after a gap could be confused.
5. **No public dev examples were available here**, so thresholds
   (0.28 log elevation, glitch 1.0 log, BIC margin 10) were calibrated
   only on my own synthetic generator. The hidden generator's shift
   sizes, noise, cycle amplitudes, floor values and sampling gaps may
   differ. Recalibrate against the 8 public dev examples before any
   real submission.
6. **Ambiguous cases are excluded by design** (6 post-onset readings,
   or post span 7–14 days): the classifier returns `insufficient_data`
   for an unconfirmed tail change, which is a guess for those cases.

## Ambiguous interpretations chosen (brief-literal)

- "Active readings" = non-floor readings, glitches included for
  counts/spans, excluded for levels.
- Rule C's two time calculations use full active timestamps (glitches
  included), as stated.
- "Confirmed change" post group for a spike must contain both the
  elevation and the recovery.
- A change whose post group fails the 7-reading / 14-day rule is treated
  as `insufficient_data`, not `no_change`.

## How to run

```bash
python3 gen_tests.py        # rebuild cases/ (56 cases)
python3 test_main.py --twice
# single case, harness style:
MAKEFUN_INPUT_DIR=/path/in MAKEFUN_OUTPUT_DIR=/path/out python3 main.py
```
