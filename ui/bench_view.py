"""Views for the one-GPU cooling bench: the temperature staircase from coolant to junction,
the flow numbers, and the table that compares every method. Visualization only."""
from coldfront.chip import METHODS

BLUE, WARM, RED, GREY, TXT, DIM, GRN = "#6FA8DC", "#D9A441", "#E06A50", "#5E6670", "#E6E8EB", "#8A929C", "#8FB39A"


def _t(x, y, s, size=12.5, fill=TXT, anchor="start", weight=400, mono=True):
    fam = "IBM Plex Mono,monospace" if mono else "Inter,sans-serif"
    return f'<text x="{x}" y="{y}" font-family="{fam}" font-size="{size}" fill="{fill}" text-anchor="{anchor}" font-weight="{weight}">{s}</text>'


def staircase(d, T_max):
    """Each step is one thermal resistance: its height is the temperature it adds (Q x R)."""
    W, H, L, B = 1000, 330, 70, 60
    chain = [c for c in d["chain"][::-1] if c[1] > 1e-9]                      # from the coolant up to the junction
    lo = min(d["T_in"], 20) - 5
    hi = max(d["T_junction"], T_max) + 12
    Y = lambda T: 20 + (H - 20 - B) * (1 - (T - lo) / (hi - lo))
    w = (W - L - 40) / (len(chain) + 1)
    hot = d["T_junction"] > T_max + 1e-9
    o = [f'<svg viewBox="0 0 {W} {H}" width="100%" xmlns="http://www.w3.org/2000/svg">']
    for T in range(int(lo // 20 * 20 + 20), int(hi), 20):
        o.append(f'<line x1="{L}" x2="{W - 20}" y1="{Y(T)}" y2="{Y(T)}" stroke="#20262E"/>' + _t(L - 8, Y(T) + 4, f"{T}", 11, DIM, "end"))
    o.append(f'<line x1="{L}" x2="{W - 20}" y1="{Y(T_max)}" y2="{Y(T_max)}" stroke="{RED}" stroke-dasharray="6 5"/>'
             + _t(L + 6, Y(T_max) - 6, f"junction limit {T_max:.0f} °C", 12, RED))
    T = d["T_in"]
    name_in = ("coolant in" if d["liquid"] else "air in")
    o.append(f'<rect x="{L}" y="{Y(T)}" width="{w - 10}" height="{Y(lo) - Y(T)}" fill="{BLUE}" opacity=".45" rx="3"/>'
             + _t(L + 6, Y(T) - 7, f"{T:.0f} °C", 13.5) + _t(L + 2, H - B + 20, name_in, 12, DIM, mono=False))
    for j, (name, R) in enumerate(chain):
        x = L + (j + 1) * w
        dT = d["Q"] * R
        top = T + dT
        col = RED if (hot and j == len(chain) - 1) else WARM
        o.append(f'<rect x="{x}" y="{Y(top)}" width="{w - 10}" height="{Y(lo) - Y(top)}" fill="{BLUE}" opacity=".16" rx="3"/>'
                 f'<rect x="{x}" y="{Y(top)}" width="{w - 10}" height="{max(1.5, Y(T) - Y(top))}" fill="{col}" opacity=".85" rx="3"/>')
        o.append(_t(x + 6, Y(top) - 7, f"{top:.0f} °C", 13.5, RED if (hot and j == len(chain) - 1) else TXT))
        o.append(_t(x + 2, H - B + 20, name, 12, DIM, mono=False) + _t(x + 2, H - B + 37, f"+{dT:.1f} K", 11.5, WARM) + _t(x + 2, H - B + 52, f"R = {R:.4f} K/W", 10.5, DIM))
        T = top
    o.append(_t(W - 22, 16, "T junction = T in + Q × (sum of R)", 12, DIM, "end"))
    return "".join(o) + "</svg>"


def tiles(d):
    """What the flow is doing, and what it costs."""
    cell = lambda k, v, s="": (f'<div class="cf-obj" style="flex:1 1 150px"><div class="k">{k}</div><div class="v" style="font-size:20px">{v}</div>'
                               f'<div class="s">{s}</div></div>')
    return ('<div class="cf-objs">'
            + cell("REYNOLDS NUMBER", f"{d['Re']:,.0f}", d["regime"] + " flow in the " + ("channels" if d["liquid"] else "fin gaps"))
            + cell("HEAT-TRANSFER COEFFICIENT", f"{d['h']:,.0f} W/m²K", "convection at the " + ("channel walls" if d["liquid"] else "fins"))
            + cell("PRESSURE DROP", f"{d['dP'] / 1000:.2f} kPa" if d["liquid"] else f"{d['dP']:.0f} Pa", f"Darcy-Weisbach, f = {d['f']:.3f}")
            + cell("PUMP POWER" if d["liquid"] else "FAN POWER", f"{d['power']:.2f} W", "flow × pressure drop ÷ efficiency")
            + cell("COOLANT OUT" if d["liquid"] else "AIR OUT", f"{d['T_out']:.1f} °C", "energy balance: Q = ṁ cp ΔT") + "</div>")


def compare_table(cmp, T_max, selected):
    rows = ""
    for m, d in cmp.items():
        ok = d["T_junction"] <= T_max + 1e-9 and d["fits"]
        why = "works" if ok else ("too hot" if d["fits"] else "does not fit in 2U")
        rows += (f'<tr class="{"sel" if m == selected else ""}"><td>{METHODS[m]}</td><td class="n" style="color:{GRN if d["T_junction"] <= T_max else RED}">{d["T_junction"]:.0f} °C</td>'
                 f'<td class="n">{d["R_total"]:.3f}</td><td class="n">{d["power"] * 1000:,.0f} W</td>'
                 f'<td style="color:{GRN if ok else RED}">{why}</td></tr>')
    return ('<table class="cf-table"><tr><th>METHOD</th><th>JUNCTION</th><th>TOTAL R [K/W]</th><th>POWER PER 1,000 GPUS</th><th></th></tr>'
            + rows + "</table>")
