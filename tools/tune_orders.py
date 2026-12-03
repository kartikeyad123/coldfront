"""Set the targets of every work-order problem set from model runs, and write
coldfront/order_numbers.py. For each set it runs three plays: do nothing, the
reference 'passing' play and the reference 'solution'. The pass limit sits just
beyond the passing play and the A level sits between passing and solution, so
an A always exists and doing nothing never passes.
Run from the repo root:  python tools/tune_orders.py"""
import math
import os
import pprint
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from coldfront import contracts as C   # noqa: E402

EFF = dict(first_shift="pue", heatwave="pue", chiller_down="pue", price_spike="cost_cooling", not_a_drop="pue",
           blackwell="pue", triple_loop="pue", gpu500="power_per_1000")
SAME = dict(chiller_down=(0.05, 0.012), blackwell=(0.012, 0.001))     # (pass margin, A margin) when one play does both


def up(x, step):
    return round(math.ceil(x / step - 1e-9) * step, 6)


def metrics(o, steps):
    return C.play(o, steps)


def tune_gpu(i):
    """Smallest coolant flow (0.1 L/min steps) that holds the junction limit with the coolant at the
    compressor-free temperature. Gold = one step above it; pass = the power at 1.0 L/min."""
    o = C.VARIANTS["gpu500"][i]
    b = o.bench
    run = lambda f: C.run_bench(o, dict(method="liquid", T_supply_C=b["T_free"], flow_lpm=f))
    f_min = next(k / 10 for k in range(2, 31) if run(k / 10)["T_junction"] <= b["T_max"])
    gold = round(f_min + 0.1, 1)
    assert gold < 1.0
    return dict(flow=gold, a=up(run(gold)["power_per_1000"], 1), limit=up(run(1.0)["power_per_1000"], 5))


def tune_loops(i, pue):
    """Peak heat as a share of design, the smallest three-loop size (5 % steps) that survives one loss,
    and the capacity budget (the passing play's installed capacity)."""
    o = C.VARIANTS["triple_loop"][i]
    peak = metrics(o, (dict(trains=3, train_pct=100.0),))["Q_peak_pct"]
    size = next(p for p in range(25, 105, 5)
                if metrics(o, (dict(trains=3, train_pct=float(p), loop_fluid="glycol"),))["compute_lost_pct"] <= 1e-9)
    return dict(pue, peak=round(peak), cap_a=3 * size, cap=150 if 3 * size < 150 else 200)


out = {}
for key in C.VARIANTS:
    out[key] = []
    for i in range(3):
        if key == "gpu500":
            out[key].append(tune_gpu(i))
            print(key, i, out[key][-1])
            continue
        if key == "triple_loop":           # two passes: sizes first, then the PUE of the plays built on them
            sizes = tune_loops(i, dict(limit=9.0, a=9.0))
            C.NUMBERS.setdefault("triple_loop", [None] * 3)[i] = sizes
            C.VARIANTS[key][i] = C._triple_loop(i)
        o = C.VARIANTS[key][i]
        m = EFF[key]
        N, P, S = (metrics(o, st) for st in ((), o.passing, o.solution))
        cost = m == "cost_cooling"
        if key in SAME:
            lim, a = S[m] + SAME[key][0], S[m] + SAME[key][1]
        else:
            gap = P[m] - S[m]
            assert gap > 0, (key, i, P[m], S[m])
            lim, a = P[m] + 0.35 * gap, S[m] + 0.35 * gap
        lim = up(lim, 50) if cost else up(lim, 0.001)
        a = up(a, 50) if cost else up(a, 0.001)
        d = dict(limit=lim, a=a)
        if key == "triple_loop":
            d = dict(sizes, **d)
        if key == "heatwave":
            d["permit"] = up(max(P["water_m3"], S["water_m3"]) * 1.04, 10)
            d["tower_all"] = round(N["water_m3"], -1)
            assert d["permit"] < N["water_m3"]
        assert S[m] <= a < lim and (lim < N[m] or key in SAME or key in ("heatwave", "triple_loop")), (key, i, S[m], a, lim, N[m])
        out[key].append(d)
        print(key, i, "nothing", round(N[m], 3), "passing", round(P[m], 3), "solution", round(S[m], 3), d)

with open(os.path.join(ROOT, "coldfront", "order_numbers.py"), "w") as f:
    f.write('"""Targets for each work-order problem set. Written by tools/tune_orders.py; do not edit by hand."""\n')
    f.write("NUMBERS = " + pprint.pformat(out, width=100) + "\n")
