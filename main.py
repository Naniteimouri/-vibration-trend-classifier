#!/usr/bin/env python3
"""Practice-only vibration classifier. Stdlib only, deterministic.
Reads *.in (one JSON line {"timestamps": [...], "values": [...]}) from
MAKEFUN_INPUT_DIR (default /input), writes *.out with one JSON line
{"label": ..., "onset_time": number|null} to MAKEFUN_OUTPUT_DIR.
Labels: sustained_rise, step_stable, spike_recovery, no_change,
insufficient_data. See README.md for the interpretation used.
"""
import json
import math
import os
from statistics import median

LABELS = ("sustained_rise", "step_stable", "spike_recovery", "no_change", "insufficient_data")


def pct(sorted_v, q):
    if not sorted_v:
        return 0.0
    i = q * (len(sorted_v) - 1)
    lo = int(math.floor(i))
    hi = min(lo + 1, len(sorted_v) - 1)
    f = i - lo
    return sorted_v[lo] * (1 - f) + sorted_v[hi] * f


def med3(vals):
    out = []
    n = len(vals)
    for i in range(n):
        w = vals[max(0, i - 1):min(n, i + 2)]
        out.append(median(w))
    return out


def flat_sse(sy, syy, n):
    if n <= 0:
        return 0.0
    v = syy - sy * sy / n
    return v if v > 0 else 0.0


def lin_sse(st, sy, stt, sty, syy, n):
    # SSE of y ~ a + b*t on a segment, from prefix sums.
    if n <= 2:
        return flat_sse(sy, syy, n)
    den = n * stt - st * st
    if den <= 1e-12:
        return flat_sse(sy, syy, n)
    b = (n * sty - st * sy) / den
    a = (sy - b * st) / n
    v = syy - a * sy - b * sty
    return v if v > 0 else 0.0


def classify(t, v):
    n = len(t)
    if n < 4:
        return "insufficient_data", None
    # ---- floor / inactive readings -------------------------------------
    sv = sorted(v)
    q75 = pct(sv, 0.75)
    floor_thr = 0.20 * q75 if q75 > 0 else 0.0
    # Gap rule: a low cluster separated from the main body by a log gap,
    # small vs the median, and interleaved in time with the main body
    # (floor readings mixed in with baseline readings, e.g. dev-7) is
    # floor even when it straddles the 0.20*q75 line. A pre-step level
    # fails the interleaving test (it is one contiguous time block).
    ly = sorted(math.log(max(x, 1e-12)) for x in v)
    med_v = median(v)
    n_all = len(ly)
    best_gap = None
    for j in range(int(0.6 * n_all) - 1):
        below = j + 1
        if below < max(4, int(math.ceil(0.08 * n_all))) or below > 0.5 * n_all:
            continue
        gap = ly[j + 1] - ly[j]
        if gap <= 0.35:
            continue
        if math.exp(ly[j]) > 0.5 * med_v:
            continue
        thr_c = math.exp(0.5 * (ly[j] + ly[j + 1]))
        cross = 0
        prev_b = v[0] <= thr_c
        for x in v[1:]:
            b = x <= thr_c
            if b != prev_b:
                cross += 1
            prev_b = b
        if cross < 0.35 * below:
            continue
        if best_gap is None or gap > best_gap[0]:
            best_gap = (gap, thr_c)
    if best_gap is not None:
        floor_thr = best_gap[1]
    act_t, act_v = [], []
    for ti, vi in zip(t, v):
        if vi > floor_thr:
            act_t.append(ti)
            act_v.append(vi)
    # If the floor rule ate almost everything, it was wrong: fall back.
    if len(act_t) < max(4, int(0.3 * n)):
        act_t, act_v = list(t), list(v)
    na = len(act_t)
    # Rule A: fewer than 15 active readings (glitches count: they are in act_*).
    if na < 15:
        return "insufficient_data", None
    # Rule B: active span < 14 days (glitch timestamps kept in act_t).
    if act_t[-1] - act_t[0] < 14.0:
        return "insufficient_data", None

    # ---- isolated glitches (value outliers, single point) ---------------
    ay = [math.log(max(vi, 1e-12)) for vi in act_v]
    glitch = [False] * na
    for i in range(na):
        # median of up to 3 readings on each side: robust even when two
        # glitches sit next to each other (a window median stays at baseline)
        nb = []
        for j in (i - 3, i - 2, i - 1, i + 1, i + 2, i + 3):
            if 0 <= j < na and j != i:
                nb.append(ay[j])
        if len(nb) < 3:
            continue
        nm = median(nb)
        if abs(ay[i] - nm) > 1.0:
            glitch[i] = True
    ct = [act_t[i] for i in range(na) if not glitch[i]]
    cv = [act_v[i] for i in range(na) if not glitch[i]]
    if len(ct) < 15:
        return "insufficient_data", None
    cy = [math.log(max(vi, 1e-12)) for vi in cv]
    nc = len(ct)
    t0 = ct[0]
    tc = [x - t0 for x in ct]

    # ---- noise scale from successive log-differences --------------------
    diffs = []
    gaps = [ct[i + 1] - ct[i] for i in range(nc - 1)]
    med_gap = median(gaps) if gaps else 1.0
    for i in range(nc - 1):
        if gaps[i] <= max(3.0 * med_gap, 1.0):
            diffs.append(abs(cy[i + 1] - cy[i]))
    if diffs:
        sigma = median(diffs) / 0.6745 / math.sqrt(2.0)
    else:
        sigma = 0.10
    sigma = min(max(sigma, 0.03), 0.30)
    # thr_step: change gate. Small real steps can be ~0.22 log (dev-4),
    # so the floor is 0.18, gated by the noise estimate.
    thr = max(0.18, 2.6 * sigma)          # elevation threshold, log units
    # thr_spike: spike start / second-block bar, kept at the old level:
    # lowering it lets noise clusters count as a second block and kills
    # real spikes (synthetic spike_recovery-04).
    thr_spike = max(0.28, 2.6 * sigma)
    thr_small = max(0.18, 1.8 * sigma)

    # ---- helpers ---------------------------------------------------------
    def onset_mid(idx):
        # midpoint between last pre-onset and first post-onset clean reading
        if idx <= 0:
            return ct[0]
        return 0.5 * (ct[idx - 1] + ct[idx])

    # ---- spike detection (elevated block + recovery to baseline) -------
    sm = med3(cy)
    base_all = median(cy)
    # baseline from the lower 60% of smoothed values (spike is a minority)
    low = sorted(sm)[:max(1, int(0.6 * nc))]
    base = median(low) if low else base_all
    spike = None
    i = 0
    while i < nc:
        if sm[i] > base + thr_spike:
            j = i
            while j < nc and sm[j] > base + thr_small:
                j += 1
            run = j - i  # clean readings in elevated block
            # Stricter spike bar: a 3-point noise cluster in a 30000-point
            # series can clear a 0.28-log smoothed threshold by chance.
            # A real spike is >=4 readings with a clearly elevated median.
            run_med = median(cy[i:j]) if j > i else base
            n_up = sum(1 for x in cy[i:j] if x > base + thr_small)
            if run >= 4 and run_med > base + max(0.35, 3.0 * sigma) and n_up >= 4:
                pre_n, post_n = i, nc - i
                pre_span = ct[i - 1] - ct[0] if i > 0 else 0.0
                post_span = ct[-1] - ct[i] if i < nc else 0.0
                # recovery: >=5 readings after the block at baseline
                rec = cy[j:]
                rec_ok = len(rec) >= 5 and median(rec) < base + thr_small
                # restart transient: block right after a long gap, short & decaying
                gap_before = (ct[i] - ct[i - 1]) if i > 0 else 0.0
                decaying = run <= 3 and cy[i] >= cy[j - 1]
                transient = gap_before > max(7.0, 4.0 * med_gap) and decaying
                if (pre_n >= 6 and pre_span >= 10.0 and post_n >= 7
                        and post_span >= 14.0 and rec_ok and not transient):
                    # only one such block: a second elevated block = recurring levels.
                    # A second block counts only if it is spike-like itself
                    # (same run / median / count bar): a few noisy readings
                    # at the top of the baseline range (dev-7's dense final
                    # cluster) are not a second spike.
                    second = False
                    k = j
                    while k < nc:
                        if sm[k] > base + thr_spike:
                            m = k
                            while m < nc and sm[m] > base + thr_small:
                                m += 1
                            if (m - k >= 4
                                    and median(cy[k:m]) > base + max(0.35, 3.0 * sigma)
                                    and sum(1 for x in cy[k:m] if x > base + thr_small) >= 4):
                                second = True
                                break
                            k = m
                        else:
                            k += 1
                    if not second:
                        spike = (i, j)
                        break
            i = j
        else:
            i += 1
    if spike is not None:
        return "spike_recovery", onset_mid(spike[0])

    # ---- single-changepoint search (step vs rise), prefix sums ----------
    # prefix sums over tc, cy
    pt = [0.0] * (nc + 1)
    py = [0.0] * (nc + 1)
    ptt = [0.0] * (nc + 1)
    pty = [0.0] * (nc + 1)
    pyy = [0.0] * (nc + 1)
    for k in range(nc):
        pt[k + 1] = pt[k] + tc[k]
        py[k + 1] = py[k] + cy[k]
        ptt[k + 1] = ptt[k] + tc[k] * tc[k]
        pty[k + 1] = pty[k] + tc[k] * cy[k]
        pyy[k + 1] = pyy[k] + cy[k] * cy[k]

    def seg(a, b):
        # sums over [a, b)
        return (pt[b] - pt[a], py[b] - py[a], ptt[b] - ptt[a],
                pty[b] - pty[a], pyy[b] - pyy[a], b - a)

    def sse_flat(a, b):
        _, sy, _, _, syy, nn = seg(a, b)
        return flat_sse(sy, syy, nn)

    def sse_lin(a, b):
        st, sy, stt, sty, syy, nn = seg(a, b)
        return lin_sse(st, sy, stt, sty, syy, nn)

    null_sse = sse_flat(0, nc)
    # All candidate splits by BIC (best model per split). A single best
    # split can be a drift split (dev-4: a flat+linear fit at t=32 beats
    # the real step at t=74 by 3.5 BIC, but its shift is only 0.10 log),
    # so validate candidates in BIC order and take the first that is a
    # real, sustained change.
    cands = []  # (bic, idx)
    for idx in range(6, nc - 6):
        pre_n, post_n = idx, nc - idx
        if post_n < 7:
            continue
        if ct[idx - 1] - ct[0] < 10.0:
            continue
        if ct[-1] - ct[idx] < 14.0:
            continue
        if null_sse <= 0:
            continue
        s_step = sse_flat(0, idx) + sse_flat(idx, nc)
        s_rise = sse_flat(0, idx) + sse_lin(idx, nc)
        bic = min(nc * math.log(max(s_step, 1e-12) / nc) + 3 * math.log(nc),
                  nc * math.log(max(s_rise, 1e-12) / nc) + 4 * math.log(nc))
        cands.append((bic, idx))
    cands.sort()
    null_bic = nc * math.log(max(null_sse, 1e-12) / nc) + 2 * math.log(nc) if null_sse > 0 else float("inf")

    # ---- Rule C: clear upward departure only in the last 2-5 readings --
    def rule_c():
        for k in (5, 4, 3, 2):
            if nc - k < 6:
                continue
            tail = cy[nc - k:]
            pre = cy[:nc - k]
            b0 = median(pre)
            if median(tail) - b0 <= thr:
                continue
            if sum(1 for x in tail if x > b0 + thr_small) < k - 1:
                continue
            # first elevated tail reading in full active timestamps
            # map clean index nc-k to active index: glitches removed, so
            # use clean time; previous active time <= clean previous time.
            first_tail_t = ct[nc - k]
            prev_t = ct[nc - k - 1]
            # use full active timestamps for the midpoint if a glitch sits
            # between them: find active readings bracketing first_tail_t
            act_prev = prev_t
            for at in act_t:
                if at < first_tail_t and at > act_prev:
                    act_prev = at
            mid = 0.5 * (act_prev + first_tail_t)
            if act_t[-1] - mid >= 7.0:
                continue
            # restart transient: long gap right before the tail
            if first_tail_t - prev_t > max(7.0, 4.0 * med_gap):
                continue
            # return to an earlier high regime: an earlier block at tail level
            tail_med = median(tail)
            earlier_high = False
            for s in range(0, max(0, nc - k - 2)):
                if abs(median(cy[s:s + 3]) - tail_med) < 0.20 and cy[s] > b0 + thr:
                    earlier_high = True
                    break
            if earlier_high:
                continue
            return True
        return False

    # If there is a confirmed change, it outranks Rule C (spec: classify
    # any earlier confirmed change as such). Decide change first: walk
    # candidates in BIC order, first real sustained change wins.
    change = None
    for bic_cand, idx in cands[:15]:
        if bic_cand >= null_bic - 10.0:
            break
        # Rise-onset refinement: the BIC split for a gradual rise lands
        # mid-rise (a free-intercept line fits the late rise well).
        # Try a *continuous* rise model instead: flat pre-change level,
        # then a line through (onset, pre level) rising to a plateau.
        # A late onset is penalised because the first rising readings
        # already sit far above the line's value at that onset. Only
        # accept it when its BIC beats the candidate's BIC by >20.
        # The refinement always runs: a step candidate can hide a rise
        # (synthetic -01/-05), and a rise candidate can hide a step
        # with a short ramp (dev-6). The transition-duration rule
        # below, not the post slope, separates the two.
        late0 = median(cy[idx:][-min(5, nc - idx):])
        sm0 = med3(cy)
        plat = nc
        for k in range(idx, nc):
            if sm0[k] >= late0 - 0.15:
                plat = k
                break
        best_cont = None
        for cand in range(max(6, idx - 40), idx + 1):
            if ct[cand - 1] - ct[0] < 10.0 or ct[-1] - ct[cand] < 14.0:
                continue
            if plat - cand < 3:
                continue
            _, sy_pre, _, _, _, n_pre = seg(0, cand)
            pre_mean = sy_pre / n_pre
            st, sy, stt, sty, syy, nn = seg(cand, plat)
            ti = tc[cand]
            sxx = stt - 2 * ti * st + nn * ti * ti
            sy2 = sy - nn * pre_mean
            sxy = sty - ti * sy - pre_mean * st + nn * ti * pre_mean
            syy2 = syy - 2 * pre_mean * sy + nn * pre_mean * pre_mean
            if sxx <= 1e-12:
                continue
            b = sxy / sxx
            if b <= 0.005:
                continue
            sse_rise = max(0.0, syy2 - b * b * sxx)
            sse_c = sse_flat(0, cand) + sse_rise + sse_flat(plat, nc)
            bic_c = nc * math.log(max(sse_c, 1e-12) / nc) + 4 * math.log(nc)
            if best_cont is None or bic_c < best_cont[0]:
                best_cont = (bic_c, cand)
        if best_cont is not None and best_cont[0] < bic_cand - 20.0:
            idx = best_cont[1]
        pre_med = median(cy[:idx])
        post = cy[idx:]
        early_med = median(post[:min(4, len(post))])
        late_med = median(post[-min(10, len(post)):])
        total_shift = late_med - pre_med
        if total_shift <= thr:
            continue
        # Transition duration: how long from onset until the smoothed
        # series first reaches the late level. A step can have a finite
        # ramp, but it is short (dev-6: ~2 days); a genuine rise takes
        # weeks. A fast transition is a step even if a line fits it.
        sm_t = med3(cy)
        plat_idx = nc - 1
        for k in range(idx, nc):
            if sm_t[k] >= late_med - 0.15:
                plat_idx = k
                break
        trans_days = ct[plat_idx] - ct[idx]
        # post linear slope (per day)
        st, sy, stt, sty, syy, nn = seg(idx, nc)
        den = nn * stt - st * st
        slope = (nn * sty - st * sy) / den if den > 1e-12 else 0.0
        jump = early_med - pre_med
        gradual = total_shift - jump
        # post must stay elevated: most post readings above baseline+thr/2
        frac_up = sum(1 for x in post if x > pre_med + thr_small) / len(post)
        if frac_up < 0.6:
            continue
        if trans_days < 5.0:
            change = ("step_stable", onset_mid(idx))
        elif slope > 0.005 and gradual > 0.45 * total_shift and jump < 0.65 * total_shift:
            change = ("sustained_rise", onset_mid(idx))
        elif jump >= 0.6 * total_shift and abs(slope) * (ct[-1] - ct[idx]) < 0.45 * total_shift:
            change = ("step_stable", onset_mid(idx))
        elif slope > 0.005 and gradual > 0.3 * total_shift:
            change = ("sustained_rise", onset_mid(idx))
        else:
            change = ("step_stable", onset_mid(idx))
        if change[0] == "sustained_rise":
            # Departure onset: the BIC / continuous split for a slow rise
            # lands early (the fit cannot tell a flat baseline from a
            # rise still inside the noise). The first sustained departure
            # of the median-3-smoothed series above the pre level is the
            # observable start of the rise. Use it only when it is later
            # than the split onset but within 12 days of it: a much later
            # departure belongs to a slow rise whose onset the split
            # already brackets, and an earlier one is noise / a cycle
            # before the change. Fixed 0.15-log bar: a 2-sigma bar is
            # too high for slow rises (it pushes the departure days
            # late), a 0.10 bar fires on pre-onset drift (dev-1).
            sm_d = med3(cy)
            dep = None
            for di in range(2, nc - 2):
                if (sm_d[di] > pre_med + 0.15 and sm_d[di + 1] > pre_med + 0.15
                        and sm_d[di + 2] > pre_med + 0.15):
                    dep = di
                    break
            if dep is not None:
                dep_onset = 0.5 * (ct[dep - 1] + ct[dep])
                if change[1] <= dep_onset <= change[1] + 12.0:
                    change = ("sustained_rise", dep_onset)
        break
    if change is not None:
        return change
    # No confirmed change: Rule C (unconfirmed tail) -> insufficient_data.
    if rule_c():
        return "insufficient_data", None
    # Unconfirmed tail with 6 post readings or 7-14d span is ambiguous by
    # design; treat a tail-only elevation as insufficient as well.
    # (Checked only when the tail is the *only* departure.)
    # If the best split was a real-looking change but its post span/count
    # failed the confirmed thresholds, we already excluded it in the search,
    # so reaching here means no sustained departure was found.
    return "no_change", None


def process(obj):
    try:
        t = [float(x) for x in obj["timestamps"]]
        v = [float(x) for x in obj["values"]]
    except Exception:
        return {"label": "insufficient_data", "onset_time": None}
    if len(t) != len(v) or len(t) < 4:
        return {"label": "insufficient_data", "onset_time": None}
    # keep order as given (spec: strictly increasing); guard anyway
    pairs = sorted(zip(t, v))
    t = [p[0] for p in pairs]
    v = [p[1] for p in pairs]
    label, onset = classify(t, v)
    if onset is not None:
        # onset must lie within the input time range
        onset = min(max(onset, t[0]), t[-1])
    return {"label": label, "onset_time": onset}


def main():
    in_dir = os.environ.get("MAKEFUN_INPUT_DIR", "/input")
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    os.makedirs(out_dir, exist_ok=True)
    if not os.path.isdir(in_dir):
        return
    for name in sorted(os.listdir(in_dir)):
        if not name.endswith(".in"):
            continue
        stem = name[:-3]
        with open(os.path.join(in_dir, name), "r", encoding="utf-8") as f:
            line = f.readline()
        try:
            obj = json.loads(line)
        except Exception:
            obj = {}
        res = process(obj)
        with open(os.path.join(out_dir, stem + ".out"), "w", encoding="utf-8") as f:
            f.write(json.dumps(res, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
