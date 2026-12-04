"""Control-room instruments: needle gauges for the mission objectives and the shift clock.
Pure SVG/HTML built from numbers the model has already produced. Visualization only."""
import math

GRN, RED, AMB, DIM, TXT, BLUE = "#8FB39A", "#E06A50", "#D9A441", "#8A929C", "#E6E8EB", "#6FA8DC"


def _dial(label, kind, value, limit, unit, nd, gold=None):
    """One objective as a needle gauge. value None = the shift has not started."""
    f = f"{{:,.{nd}f}}"
    if unit == "°C":
        lo, hi = limit - 22.0, limit + 8.0
    else:
        lo, hi = 0.0, (limit * 1.45 if limit > 0 else 1.0)
        if unit == "" and limit < 3:                       # PUE: only the part above 1 moves the needle
            lo, hi = 1.0, 1.0 + (limit - 1.0) * 1.8
    pos = lambda v: min(1.0, max(0.0, (v - lo) / (hi - lo)))
    cx, cy, r = 80, 78, 58
    pt = lambda fr, rr=r: (cx - rr * math.cos(math.pi * fr), cy - rr * math.sin(math.pi * fr))
    arc = lambda a, b, col, w=9: (f'<path d="M{pt(a)[0]:.1f} {pt(a)[1]:.1f} A{r} {r} 0 0 1 {pt(b)[0]:.1f} {pt(b)[1]:.1f}" '
                                  f'fill="none" stroke="{col}" stroke-width="{w}" stroke-linecap="butt"/>')
    fl = pos(limit)
    met = value is None or value <= limit + 1e-9
    col = DIM if value is None else (GRN if met else RED)
    o = [f'<div class="cf-dial {"" if value is None else ("ok" if met else "bad")}"><div class="k">{kind}</div>'
         f'<svg viewBox="0 0 160 92" width="100%">', arc(0, fl, "#2C4636"), arc(fl, 1, "#5A2A24")]
    if gold is not None:
        g = pos(gold)
        o.append(f'<line x1="{pt(g, r - 9)[0]:.1f}" y1="{pt(g, r - 9)[1]:.1f}" x2="{pt(g, r + 7)[0]:.1f}" y2="{pt(g, r + 7)[1]:.1f}" stroke="{AMB}" stroke-width="2"/>')
    o.append(f'<line x1="{pt(fl, r - 9)[0]:.1f}" y1="{pt(fl, r - 9)[1]:.1f}" x2="{pt(fl, r + 7)[0]:.1f}" y2="{pt(fl, r + 7)[1]:.1f}" stroke="{TXT}" stroke-width="2"/>')
    if value is not None:
        n = pt(pos(value), r - 14)
        o.append(f'<line x1="{cx}" y1="{cy}" x2="{n[0]:.1f}" y2="{n[1]:.1f}" stroke="{col}" stroke-width="3" stroke-linecap="round" class="cf-needle"/>')
    o.append(f'<circle cx="{cx}" cy="{cy}" r="5" fill="{col}"/></svg>'
             f'<div class="v" style="color:{TXT if value is None else col}">{"--" if value is None else f.format(value)} <small>{unit}</small></div>'
             f'<div class="t">{label}</div><div class="s">limit {f.format(limit)} {unit}'
             + (f' · gold {f.format(gold)}' if gold is not None else "") + "</div></div>")
    return "".join(o)


def _lamp(label, kind, value, limit, unit, nd):
    """An objective whose limit is zero: a status lamp."""
    f = f"{{:,.{nd}f}}"
    met = value is None or value <= limit + 1e-9
    col = DIM if value is None else (GRN if met else RED)
    return (f'<div class="cf-dial {"" if value is None else ("ok" if met else "bad")}"><div class="k">{kind}</div>'
            f'<svg viewBox="0 0 160 92" width="100%"><circle cx="80" cy="50" r="26" fill="{col}" opacity=".18"/>'
            f'<circle cx="80" cy="50" r="17" fill="{col}" class="{"" if met else "cf-blink"}"/></svg>'
            f'<div class="v" style="color:{TXT if value is None else col}">{"--" if value is None else f.format(value)} <small>{unit}</small></div>'
            f'<div class="t">{label}</div><div class="s">must stay at {f.format(limit)} {unit}</div></div>')


def gauges_html(targets, rows=None):
    """The mission's objectives as a row of instruments. rows = evaluate()'s rows for the shift so far."""
    out = []
    for i, t in enumerate(targets):
        v = rows[i]["achieved"] if rows else None
        kind = "KEEP IT SAFE" if t.kind == "safety" else "RUN IT LEAN"
        out.append(_lamp(t.label, kind, v, t.limit, t.unit, t.nd) if t.limit <= 0 else
                   _dial(t.label, kind, v, t.limit, t.unit, t.nd, t.a_level))
    return '<div class="cf-gauges">' + "".join(out) + "</div>"


def clock_html(t, pauses, done=False):
    """The shift clock: midnight to midnight, events marked, time so far filled in."""
    W, L, R = 330, 8, 8
    X = lambda h: L + (W - L - R) * h / 24.0
    hh = f"{int(t):02d}:{int(round(t % 1 * 60)) % 60:02d}"
    o = [f'<div class="cf-clock"><div class="now">{"24:00" if done else hh}</div><svg viewBox="0 0 {W} 34" width="{W}">'
         f'<rect x="{L}" y="12" width="{W - L - R}" height="6" rx="3" fill="#1B2129"/>'
         f'<rect x="{L}" y="12" width="{X(t) - L:.1f}" height="6" rx="3" fill="{GRN if done else BLUE}"/>']
    for h in (0, 6, 12, 18, 24):
        o.append(f'<text x="{X(h):.1f}" y="31" font-size="9.5" fill="{DIM}" text-anchor="{"start" if h == 0 else "end" if h == 24 else "middle"}" '
                 f'font-family="IBM Plex Mono,monospace">{h:02d}</text>')
    for p in pauses:
        o.append(f'<path d="M{X(p) - 5:.1f} 2 h10 l-5 9 z" fill="{AMB if p > t - 1e-9 else DIM}"/>')
    o.append(f'<circle cx="{X(t):.1f}" cy="15" r="6" fill="{TXT}" stroke="#0E1116" stroke-width="2"/></svg></div>')
    return "".join(o)
