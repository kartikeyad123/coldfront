"""Schematic of the cooling loops from the GPU to the outdoors, with the temperature at every step.
Pure SVG built from one instant of a simulated day. Visualization only."""
import numpy as np

BLUE, WARM, RED, GREY, TXT, DIM, GRN = "#6FA8DC", "#D9A441", "#E06A50", "#5E6670", "#E6E8EB", "#8A929C", "#8FB39A"
NAMES = "ABC"


def _t(x, y, s, size=13, fill=TXT, anchor="start", weight=400, mono=False):
    fam = "IBM Plex Mono,monospace" if mono else "Inter,sans-serif"
    return f'<text x="{x}" y="{y}" font-family="{fam}" font-size="{size}" fill="{fill}" text-anchor="{anchor}" font-weight="{weight}">{s}</text>'


def _pipe(d, color, on=True):
    if not on:
        return f'<path d="{d}" fill="none" stroke="{RED}" stroke-width="3" stroke-dasharray="2 7" opacity=".7"/>'
    return (f'<path d="{d}" fill="none" stroke="{color}" stroke-width="3" opacity=".35"/>'
            f'<path d="{d}" fill="none" stroke="{color}" stroke-width="3" class="cf-flowline"/>')


def loops_html(day, hour=None):
    x, plans, breaks = day.series, day.plans, day.breaks
    k = (len(x["hour"]) - (2 if x["hour"][-1] >= 24.0 - 1e-9 else 1)) if hour is None else int(np.argmin(np.abs(x["hour"] - hour)))
    s = plans[sum(1 for b in breaks if x["hour"][k] >= b - 1e-9)]
    n, on = s.trains, int(x["trains_on"][k])
    lost = n - on
    dead = set(([1] if n > 1 else [0])[:lost]) if lost else set()
    liquid = s.rack_cooling == "liquid"
    Tj, Tc = float(x["T_junction"][k]), float(x["T_inlet"][k])
    Ts, Tr, Tsink, Tdb = s.T_chws_C, s.T_chws_C + s.dT_chw, float(x["T_sink"][k]), float(x["T_db"][k])
    Q = float(x["Q_delivered"][k]) / 1e6
    comp = float(x["W_comp"][k]) > 0
    lane, top = 74, 62
    Hh = top + lane * n + 180
    o = [f'<svg viewBox="0 0 1120 {Hh}" width="100%" xmlns="http://www.w3.org/2000/svg" style="max-width:1120px">']
    # ---- loop 1: chip and cold plate
    cy = top + lane * n / 2
    o.append(_t(20, 26, "LOOP 1 · TECHNOLOGY COOLANT", 11.5, DIM, mono=True))
    o.append(f'<rect x="20" y="{cy - 34}" width="118" height="68" rx="6" fill="#151A21" stroke="{RED if Tj > 85 else WARM}" stroke-width="2"/>')
    o.append(_t(79, cy - 10, "GPU" if liquid else "Servers", 14, TXT, "middle", 600))
    o.append(_t(79, cy + 12, (f"junction {Tj:.0f} °C" if liquid else f"inlet air {Tc:.0f} °C"), 12.5, RED if (liquid and Tj > 85) else WARM, "middle", mono=True))
    o.append(_t(79, cy + 52, "cold plate" if liquid else "air coils", 11.5, DIM, "middle"))
    o.append(_pipe(f"M138 {cy - 14} H250", WARM, on > 0) + _pipe(f"M250 {cy + 14} H138", BLUE, on > 0))
    o.append(_t(194, cy - 22, "warm out", 11, DIM, "middle") + _t(194, cy + 32, f"{Tc:.0f} °C in", 11.5, BLUE, "middle", mono=True))
    o.append(f'<rect x="250" y="{cy - 40}" width="92" height="80" rx="6" fill="#151A21" stroke="{GREY}" stroke-width="1.6"/>')
    o.append(_t(296, cy - 6, "CDU", 14, TXT, "middle", 600) + _t(296, cy + 14, "heat exchanger", 10.5, DIM, "middle"))
    # ---- loops 2 and 3: one lane per independent train
    o.append(_t(400, 26, "LOOP 2 · WARM FACILITY WATER", 11.5, DIM, mono=True) + _t(800, 26, "LOOP 3 · HEAT REJECTION", 11.5, DIM, mono=True))
    for i in range(n):
        y = top + lane * i + lane / 2
        ok = i not in dead
        c2, c3 = (WARM, WARM) if ok else (RED, RED)
        o.append(_pipe(f"M342 {cy} C370 {cy} 370 {y} 400 {y} H520", c2, ok))
        o.append(f'<circle cx="446" cy="{y}" r="11" fill="#0E1116" stroke="{c2 if ok else RED}" stroke-width="2"/>'
                 + (f'<path d="M441 {y - 6} L452 {y} L441 {y + 6} Z" fill="{c2}"/>' if ok else
                    f'<path d="M440 {y - 6} l12 12 M452 {y - 6} l-12 12" stroke="{RED}" stroke-width="2.4"/>'))
        o.append(f'<rect x="520" y="{y - 24}" width="150" height="48" rx="6" fill="#151A21" stroke="{GREY if ok else RED}" stroke-width="1.6" stroke-dasharray="{'none' if ok else '5 4'}"/>')
        label = f"Loop {NAMES[i]}" + (f" · {s.train_pct:.0f} %" if n > 1 or s.train_pct != 100 else "")
        o.append(_t(595, y - 4, label, 13.5, TXT, "middle", 600))
        o.append(_t(595, y + 14, (f"carrying {Q / max(on, 1):.1f} MW" if ok else "ISOLATED · valves shut"), 11.5, GRN if ok else RED, "middle", mono=True))
        o.append(_pipe(f"M670 {y} H820", c3, ok))
        o.append(_t(745, y - 9, ("glycol mix" if s.loop_fluid == "glycol" else "water") if ok else "", 10.5, DIM, "middle"))
        o.append(f'<rect x="820" y="{y - 24}" width="150" height="48" rx="6" fill="#151A21" stroke="{GREY if ok else RED}" stroke-width="1.6"/>')
        o.append(_t(895, y + 5, "dry cooler" if s.rejection == "dry" else "cooling tower", 13, TXT if ok else DIM, "middle"))
        if ok:
            o.append(f'<path d="M985 {y + 8} q10 -8 0 -16 q-10 -8 0 -16" fill="none" stroke="{WARM}" stroke-width="2" class="cf-flowline"/>')
    o.append(_t(1004, top + lane * n / 2 + 4, f"air {Tdb:.0f} °C", 12.5, DIM, mono=True))
    # ---- temperature ladder: heat runs downhill unless a step goes up
    y0 = top + lane * n + 34
    steps = ([("GPU junction", Tj)] if liquid else []) + [("coolant to cold plate" if liquid else "server inlet air", Tc),
             ("loop water, supply", Ts), ("water from the " + ("dry cooler" if s.rejection == "dry" else "tower"), Tsink),
             ("outdoor air" if s.rejection == "dry" else "outdoor wet-bulb", Tdb if s.rejection == "dry" else float(x["T_wb"][k]))]
    lo, hi = min(v for _, v in steps) - 4, max(v for _, v in steps) + 4
    o.append(_t(20, y0, "TEMPERATURE AT EACH STEP", 11.5, DIM, mono=True))
    w = 1080 / len(steps)
    for j, (name, v) in enumerate(steps):
        h = 12 + 64 * (v - lo) / (hi - lo)
        xx = 20 + j * w
        uphill = name.startswith("water from") and v > steps[j - 1][1] + 0.05
        o.append(f'<rect x="{xx}" y="{y0 + 112 - h}" width="{w - 14}" height="{h}" rx="4" fill="{RED if uphill else BLUE}" opacity="{.75 if uphill else .5}"/>')
        o.append(_t(xx + 6, y0 + 106 - h, f"{v:.0f} °C", 13, TXT, mono=True) + _t(xx + 2, y0 + 130, name, 11.5, DIM))
    msg = ("Heat has to climb from the loop water to the outdoor water: the chillers are lifting it." if comp else
           "Every step is downhill, so the heat flows out by itself. The compressors are off.")
    o.append(_t(1100, y0, msg, 12.5, WARM if comp else GRN, "end"))
    return "".join(o) + "</svg>"
