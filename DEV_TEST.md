# Dev-test results — practice entry vs the real public dev examples

> **PRACTICE ONLY — NOT SUBMITTED to make.fun.** No make.fun account,
> wallet, login, API key, or reward claim was used. The kit below was
> downloaded as a guest from the public URL; the classifier was run
> locally against the kit's public dev inputs and scored with the kit's
> own checker. The code **was** pushed to a public GitHub repository
> at the user's request (`Naniteimouri/-vibration-trend-classifier`,
> commit `745361863a5c8d204cc8c591858edbc71d3d7a56`) — that push held
> the first version (dev 5/8). The retuned version recorded here
> (dev 8/8) has not been pushed yet; it is staged locally for review.

Checked: 2026-12-01 ~09:15 Tehran (05:45 UTC) for the first version
(5/8); retuned and re-checked 2026-12-01 ~09:40 Tehran (06:10 UTC)
for this version (8/8), by the local runs described below.
Bounty: "Vibration Trend Classification and Onset Estimation"
(slug `u-quick-pika-95-7579-vibration-trend-classification-8b5c2a08`,
$20, 1 place, entries close 2026-12-06 14:00 UTC).

## How to reproduce

```bash
curl -sSL "https://make.fun/c/u-quick-pika-95-7579-vibration-trend-classification-8b5c2a08/kit" -o makefun-kit.tar.gz
tar xzf makefun-kit.tar.gz   # unpacks to <slug>-kit/, contains examples/ + kit.json
# or use the small local copy kept in this repo's workspace:
#   dev-kit/examples/input/dev-N.in
#   dev-kit/examples/reference/dev-N.out
#   dev-kit/examples/reference/checker/main.ts   (local only, not pushed)
MAKEFUN_INPUT_DIR=dev-kit/examples/input MAKEFUN_OUTPUT_DIR=./dev-out python3 main.py
# score each case with the pack's own checker (node 22+, no login):
node dev-kit/examples/reference/checker/main.ts \
  dev-kit/examples/input/dev-N.in \
  dev-kit/examples/reference/dev-N.out \
  ./dev-out/dev-N.out   # exit 0 = pass, 1 = fail
```

Outputs from this run are saved in `dev-out/` (dev-1.out … dev-8.out,
local only, not pushed).

## Result: 8 of 8 dev cases pass the official checker

Scoring per case is all-or-nothing (the checker's words): the label must
match the reference, and for a change the onset must be within 4 days of
the bracket between the adjacent readings around the reference onset.

| case | reference | got | onset diff vs ref | checker |
|------|-----------|-----|-------------------|---------|
| dev-1 | sustained_rise, 42.09 | sustained_rise, 42.09 | 0.00 d | PASS |
| dev-2 | no_change | no_change | — | PASS |
| dev-3 | insufficient_data | insufficient_data | — | PASS |
| dev-4 | step_stable, 74.09 | step_stable, 74.09 | 0.00 d | PASS |
| dev-5 | no_change | no_change | — | PASS |
| dev-6 | step_stable, 50.99 | step_stable, 49.89 | 1.11 d early | PASS |
| dev-7 | spike_recovery, 38.99 | spike_recovery, 38.71 | 0.29 d early | PASS |
| dev-8 | no_change | no_change | — | PASS |

So: labels 8/8 correct, and all 8 cases fully pass. The first version
scored 5/8 on this set (labels 6/8); the retune fixed all three
failures without breaking the other five.

## What the retune changed (and why)

- **dev-4 — missed step (the clearest calibration signal).** The real
  step is small: baseline ≈ 0.97 → ≈ 1.21, i.e. only ~0.22 log units.
  The first version's elevation threshold was `max(0.28, 2.6σ)`, so a
  0.22-log step never registered as a change at all — and its best BIC
  split was a drift split at t=32 (3.5 BIC better than the real step
  at t=74) whose shift was only 0.10 log. Fix: change gate lowered to
  `max(0.18, 2.6σ)`; candidates are now validated in BIC order and the
  first one with a real sustained shift wins; total shift uses the
  median of the last 10 post readings instead of the last 5.
- **dev-7 — spike read as a step.** The spike starts at the right place
  (onset 38.71 vs 38.99) but the first version called it `step_stable`.
  Two causes: the floor readings (~0.07) straddle the `0.20 × q75`
  threshold while the baseline is ~0.28, so the floor/baseline split
  was muddy; and the "second elevated block" check fired on a dense
  final cluster of ordinary baseline readings. Fix: a gap rule that
  treats an interleaved low cluster separated by a log gap as floor,
  and a second block that counts only if it is spike-like itself
  (same run / median / count bar).
- **dev-1 — slow rise, onset 6.5 days early in the first version.**
  Label was right, but the rise is accelerating from a near-flat start
  (values ≈ 11 at t≈30–40, ≈ 12.5 just after the true onset, ≈ 52 by
  t≈60+), and the BIC split landed at 35.6 instead of 42.1 — the two
  splits differ by 0.1 BIC, so the data barely distinguishes them.
  Fix: a departure rule for rises — the first sustained departure of
  the median-3-smoothed series above the pre level + 0.15 log, used
  only when it is later than the split onset but within 12 days of it.
  It lands exactly on the reference onset here (42.09).

The synthetic self-test also improved with the retune: label accuracy
56/56 (was 54/56) and onset 21/24 within 4 days (was 20/24). The three
remaining synthetic onset failures are all `sustained_rise` cases
(-01, -04, -05) where the onset is near-unidentifiable from the data
alone; see README.md.

## What this does NOT change

- Still practice-only, never submitted; nothing about the sanctions /
  payout warning changes (make.fun screens withdrawals; a prize for
  Bardia in Iran would very likely be blocked at claim).
- Still 5,065 entries, many scoring 100 on dev — even a perfect dev
  score would not make a win likely; the final is 10 hidden cases,
  10 points each, ties broken by smaller compressed code, then earlier
  entry.
- `main.py` / `main.min.py` are the retuned versions; `main.min.py`
  (13,129 bytes, gzip 3,788) produces byte-identical outputs to
  `main.py` (19,942 bytes, gzip 6,587) on all 56 synthetic cases and
  all 8 dev cases.

## Suggested next step (needs Bardia's say-so)

The retuned version is staged locally for review and has not been
pushed yet. If Bardia wants it on GitHub, push `main.py`,
`main.min.py`, `gen_tests.py`, `test_main.py`, `README.md`,
`DEV_TEST.md` and `cases/` (63 files in total: the previous 62 plus
this file) to
`Naniteimouri/-vibration-trend-classifier`, excluding `dev-kit/`,
`dev-out/`, `.test_in/` and `.test_out/`. Only then would it be worth
discussing any real entry, and only via Bardia's own account.
