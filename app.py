"""
COLDFRONT - run the cooling plant of an AI data center.
Interactive thermodynamics laboratory for AME 310 (Part D, refrigeration cycle).

This file is the interface only: page layout, controls and the game flow.
All thermodynamics lives in the coldfront/ package.      Run:  streamlit run app.py
"""
import os
import re

from dataclasses import replace
import numpy as np
import pandas as pd
import streamlit as st
import sys

# After an upload the server can still hold old copies of this project's modules in
# memory (new app.py, old ui/theme.py). On every run, compare each project file's
# timestamp with the one seen last time; if any changed, drop them all and load fresh.
_ROOT = os.path.dirname(os.path.abspath(__file__))
_stamp = {}
for _d in ("ui", "coldfront"):
    for _f in sorted(os.listdir(os.path.join(_ROOT, _d))):
        if _f.endswith(".py"):
            _stamp[_d + "/" + _f] = os.path.getmtime(os.path.join(_ROOT, _d, _f))
if getattr(sys, "_coldfront_stamp", None) != _stamp:
    for _m in [m for m in sys.modules if m in ("ui", "coldfront") or m.startswith(("ui.", "coldfront."))]:
        del sys.modules[_m]
    if getattr(sys, "_coldfront_stamp", None) is not None:
        st.cache_data.clear()                      # results computed by the old code
    sys._coldfront_stamp = _stamp

from coldfront.plant import PlantSettings, DEVICES, C2K
from coldfront.day import simulate_day
from coldfront.chiller import solve_cycle, REFRIGERANTS, ETA_PEAK
from coldfront.scenarios import CLIMATES, WORKLOADS, TARIFFS
from coldfront.contracts import ORDERS, WORK_ORDERS, SETS, get_order, run_order, evaluate, plans_for
from coldfront import checks
from ui import charts
from ui.theme import CSS, header, flow, step
from ui.plant_view import plant_html
from ui.cycle_view import cycle_html
from ui.kids_view import kids_html
from ui import tour as T
from ui import explain, ask, fx as FX
from ui import plant_view as _pv, kids_view as _kv
from ui.art import ART, alert
from ui.loops_view import loops_html
from ui.draw_charts import draw_html
from ui import bench_view as BV
from ui.console import gauges_html, clock_html
from coldfront.contracts import run_bench, BENCH_START, solution_steps, play
import json as _json
from coldfront.chip import METHODS as CHIP_METHODS
from coldfront.hydraulics import LIQUID_NAMES, freezing_point_C, glycol_penalty

st.set_page_config(page_title="COLDFRONT", page_icon="❄", layout="wide", initial_sidebar_state="collapsed")
st.markdown(CSS, unsafe_allow_html=True)

VIEWS = ["Home", "Missions", "Console", "Chiller lab", "Compare", "Proof", "Build a chiller"]
GWP = {"R134a": "GWP 1430", "R1234ze(E)": "GWP 1", "R717": "GWP 0", "R290": "GWP 3"}
PRESETS = {
    "As built": dict(),
    "Warm water": dict(T_chws_C=16.0, dT_chw=8.0),
    "Storage": dict(tank=True, tank_MWh=40.0, tank_rate_MW=5.0),
    "Dry (no water)": dict(rejection="dry", T_chws_C=16.0, dT_chw=8.0),
    "Liquid-cooled GPU hall": dict(rack_cooling="liquid", T_chws_C=30.0, dT_chw=8.0),
}
PLANT_H = 1130      # first guess only: the drawing resizes its own frame to fit

# Small line drawings for the work-order cards (decoration only)
_L = 'fill="none" stroke="#5E6670" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"'
ART = {
    "first_shift": f'<path {_L} d="M8 78 H132"/><path fill="none" stroke="#D9A441" stroke-width="1.8" stroke-linecap="round" d="M44 78 a26 26 0 0 1 52 0 M70 38 V28 M40 50 l-7 -7 M100 50 l7 -7 M30 78 h-9 M119 78 h-9"/>'
                   f'<path {_L} d="M100 78 V60 h22 v18 M106 66 h10 M106 72 h10"/>',
    "heatwave": f'<circle cx="52" cy="42" r="19" fill="none" stroke="#D97B3F" stroke-width="1.8"/><path fill="none" stroke="#D97B3F" stroke-width="1.8" stroke-linecap="round" d="M52 12 v-7 M52 79 v-7 M22 42 h-7 M89 42 h-7 M31 21 l-5 -5 M73 21 l5 -5 M31 63 l-5 5 M73 63 l5 5"/>'
                f'<path {_L} d="M108 18 a6 6 0 0 1 12 0 V56 a11 11 0 1 1 -12 0 Z M114 64 V34"/>',
    "chiller_down": f'<path fill="none" stroke="#D9A441" stroke-width="1.8" stroke-linecap="round" d="M40 16 a20 20 0 1 0 18 28 a16 16 0 0 1 -18 -28 Z"/>'
                    f'<rect x="78" y="26" width="44" height="52" rx="3" fill="none" stroke="#E06A50" stroke-width="1.6" stroke-dasharray="5 4"/><path fill="none" stroke="#E06A50" stroke-width="1.8" stroke-linecap="round" d="M90 42 l20 20 M110 42 l-20 20"/>',
    "price_spike": f'<path {_L} d="M14 10 V78 H130"/><path fill="none" stroke="#D9A441" stroke-width="2" stroke-linejoin="round" d="M14 62 H40 V54 H76 V18 H104 V56 H130"/>',
    "not_a_drop": f'<path fill="none" stroke="#6FA8DC" stroke-width="1.8" stroke-linejoin="round" d="M70 10 C56 32 46 44 46 56 a24 24 0 0 0 48 0 C94 44 84 32 70 10 Z"/><path fill="none" stroke="#D97B3F" stroke-width="2.2" stroke-linecap="round" d="M34 78 L106 16"/>',
    "triple_loop": f'<path {_L} d="M12 45 H34"/><path fill="none" stroke="#6FA8DC" stroke-width="1.8" stroke-linecap="round" d="M34 45 C48 45 48 18 62 18 H122 M34 45 H122"/>'
                   f'<path fill="none" stroke="#E06A50" stroke-width="1.8" stroke-linecap="round" stroke-dasharray="4 5" d="M34 45 C48 45 48 72 62 72 H122"/>'
                   f'<circle cx="84" cy="18" r="6" {_L}/><circle cx="84" cy="45" r="6" {_L}/><path fill="none" stroke="#E06A50" stroke-width="1.8" d="M79 67 l10 10 M89 67 l-10 10"/>',
    "gpu500": f'<rect x="38" y="30" width="64" height="44" rx="4" {_L}/><rect x="54" y="42" width="32" height="20" rx="2" fill="none" stroke="#D9A441" stroke-width="1.8"/>'
              f'<path {_L} d="M46 30 v-8 M58 30 v-8 M70 30 v-8 M82 30 v-8 M94 30 v-8 M46 74 v8 M58 74 v8 M70 74 v8 M82 74 v8 M94 74 v8"/>'
              f'<path fill="none" stroke="#6FA8DC" stroke-width="1.8" stroke-linecap="round" d="M10 46 H38 M102 58 H130"/>',
    "blackwell": f'<rect x="42" y="8" width="56" height="74" rx="3" {_L}/><path {_L} d="M50 22 h40 M50 36 h40 M50 50 h40 M50 64 h40"/>'
                 f'<path fill="none" stroke="#6FA8DC" stroke-width="1.8" stroke-linecap="round" d="M14 30 H42 M14 58 H42 M98 30 H126 M98 58 H126"/>',
}
BLURB = dict(
    first_shift="A normal day. The servers are safe, but the plant is wasting power. Bring the PUE down.",
    heatwave="A desert heatwave and a city water permit that covers only part of the day. Lose no compute.",
    chiller_down="A chiller trips half an hour before a 4.5 MW training run. Get through the night.",
    price_spike="Evening prices are about to triple. You have an empty storage tank and a cooling bill to hold.",
    not_a_drop="A 43 °C day with a water permit of zero. Dry coolers only. Hold the PUE anyway.",
    blackwell="Cold plates on every GPU and a warm-water loop. Two chillers are about to fail at the hottest hour.",
    triple_loop="Build the plant the way nuclear stations do: independent loops. One of them will fail today.",
    gpu500="One GPU, 500 W, a 2U server. Compare air, vapor chamber, heat pipes and liquid, then design the winner.")
_T = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "tests", "test_physics.py")).read()
N_TESTS = _T.count("def test_") + sum(m.count(",") for m in re.findall(r"parametrize\([^\[]*\[([^\]]*)\]", _T))
LOCK_NAMES = dict(rejection="heat rejection", rack_cooling="rack cooling", tank="tank installed", tank_MWh="tank size",
                  tank_rate_MW="tank rate", T_chws_C="water temperature", dT_chw="water temperature rise", coolant="coolant")
VERDICT = {"A": "Excellent shift. Every target met, with room to spare.", "B": "Solid shift. Every target met.",
           "C": "Safe, but wasteful. The efficiency target was missed.", "D": "A safety limit was crossed. Try another setup."}


def go(view, **kw):
    st.session_state["view"] = view
    st.session_state.update(kw)


def H(text, cls=""):
    st.markdown(f'<div class="cf-h {cls}">{text}</div>', unsafe_allow_html=True)


def card(html, cls="cf-card"):
    st.markdown(f'<div class="{cls}">{html}</div>', unsafe_allow_html=True)


# ---------------------------------------------------------------- cached model calls
def freeze(d):
    return tuple(sorted(d.items()))


@st.cache_data(show_spinner=False, max_entries=96)
def run_day(settings_items, climate, workload, tariff="retail"):
    return simulate_day(PlantSettings(**dict(settings_items)), climate, workload, tariff_key=tariff)


@st.cache_data(show_spinner=False, max_entries=96)
def run_wo(key, var, plans_items, until, breaks=None):
    """breaks: the times at which plans[1:] take over (None = at the mission's events)."""
    return run_order(get_order(key, var), [PlantSettings(**dict(p)) for p in plans_items], until, breaks=breaks)


def console(pf, o, cur, started, loops=False):
    """The operator's desk: every control of the mission laid out at once. Returns the settings as set.
    Hardware (tank, loops) can only be chosen before the shift starts."""
    v = dict(cur)
    L, lim = o.locks, o.limits
    bank = lambda name: st.markdown(f'<div class="cf-bank">{name}</div>', unsafe_allow_html=True)
    fixed = lambda text: st.markdown(f'<div class="cf-mono" style="margin:2px 0 8px 0">🔒 {text}</div>', unsafe_allow_html=True)
    bank("CHILLED WATER")
    lo, hi = lim.get("T_chws_C", (6.0, 20.0 if cur["rack_cooling"] == "air" else 40.0))
    if "T_chws_C" in L:
        fixed(f"Supply temperature fixed at {L['T_chws_C']:g} °C")
    else:
        v["T_chws_C"] = st.slider("Supply temperature [°C]", lo, hi, max(lo, min(float(cur["T_chws_C"]), hi)), 0.5, key=pf + "chws", format="%.1f")
    if "dT_chw" in L:
        fixed(f"Temperature rise fixed at {L['dT_chw']:g} °C")
    else:
        v["dT_chw"] = st.slider("Temperature rise in the hall [°C]", 4.0, 12.0, float(cur["dT_chw"]), 0.5, key=pf + "dt", format="%.1f")
    bank("CHILLERS")
    if "n_chillers" in L:
        fixed(f"{L['n_chillers']} chillers available")
    else:
        v["n_chillers"] = st.slider("Chillers switched in", 1, 4, int(cur["n_chillers"]), key=pf + "n")
    bank("HEAT REJECTION")
    if "rejection" in L:
        fixed("Cooling tower" if L["rejection"] == "tower" else "Dry cooler (no water)")
    else:
        v["rejection"] = st.radio("Reject heat with", ["tower", "dry"], ["tower", "dry"].index(cur["rejection"]), horizontal=True,
                                  format_func=lambda k: "Cooling tower" if k == "tower" else "Dry cooler", key=pf + "rej")
    v["free_cooling"] = st.toggle("Free cooling", bool(cur["free_cooling"]), key=pf + "fc")
    bank("STORAGE TANK")
    if "tank" in L:
        fixed("Tank installed" if L["tank"] else "No tank on this site")
    else:
        v["tank"] = st.toggle("Tank installed", bool(cur["tank"]), key=pf + "tk", disabled=started,
                              help="Hardware: choose before the shift starts.")
    if v["tank"]:
        if not started and "tank_MWh" not in L:
            v["tank_MWh"] = st.slider("Capacity [MWh of cooling]", 5.0, 60.0, float(cur["tank_MWh"]), 5.0, key=pf + "tkc")
        if not started and "tank_rate_MW" not in L:
            v["tank_rate_MW"] = st.slider("Largest charge or discharge [MW]", 1.0, 8.0, float(cur["tank_rate_MW"]), 0.5, key=pf + "tkr")
        v["price_charge"] = st.slider("Charge at or below [$/MWh]", 10.0, 120.0, float(cur["price_charge"]), 5.0, key=pf + "pc")
        v["price_discharge"] = st.slider("Discharge at or above [$/MWh]", 20.0, 300.0, float(cur["price_discharge"]), 5.0, key=pf + "pd")
    if loops:
        bank("COOLING LOOPS · HARDWARE")
        v["trains"] = st.radio("Independent loops", [1, 2, 3], [1, 2, 3].index(int(cur["trains"])), horizontal=True, key=pf + "tr", disabled=started)
        v["train_pct"] = st.slider("Size of each loop [% of design heat]", 25.0, 100.0, float(cur["train_pct"]), 5.0, key=pf + "tp",
                                   format="%.0f", disabled=started)
        st.markdown(f'<div class="cf-mono">Installed {v["trains"] * v["train_pct"]:.0f} % · with one loop out '
                    f'{max(0, v["trains"] - 1) * v["train_pct"]:.0f} %</div>', unsafe_allow_html=True)
        v["loop_fluid"] = st.radio("Liquid in the outdoor loop", ["water", "glycol"], ["water", "glycol"].index(cur["loop_fluid"]),
                                   format_func=lambda k: f"{LIQUID_NAMES[k]} (freezes at {freezing_point_C(k):.0f} °C)", key=pf + "lf", disabled=started)
    v.update(L)
    return v


@st.cache_data(show_spinner=False, max_entries=128)
def guide_eval(key, var, steps_json):
    """Grade and objective rows of a mission for 'changes at each stage' (the walkthrough's live feedback)."""
    o = get_order(key, var)
    return evaluate(o, play(o, _json.loads(steps_json)))


GUIDE_SLIDERS = dict(T_chws_C=("Water supply temperature [°C]", 6.0, 40.0, 1.0), dT_chw=("Water temperature rise [°C]", 4.0, 12.0, 1.0),
                     tank_MWh=("Tank capacity [MWh of cooling]", 5.0, 60.0, 5.0), tank_rate_MW=("Tank rate [MW]", 1.0, 6.0, 0.5),
                     price_charge=("Charge the tank at or below [$/MWh]", 40.0, 150.0, 5.0),
                     price_discharge=("Discharge the tank at or above [$/MWh]", 40.0, 150.0, 5.0),
                     train_pct=("Size of each loop [% of the design heat]", 25.0, 100.0, 5.0),
                     T_supply_C=("Coolant supply temperature [°C]", 20.0, 45.0, 1.0), flow_lpm=("Coolant flow per GPU [L/min]", 0.2, 3.0, 0.1))
GUIDE_RADIOS = dict(rejection=("Heat rejection", ["tower", "dry"], dict(tower="Cooling tower", dry="Dry cooler").get),
                    trains=("Independent loops", [1, 2, 3], str),
                    loop_fluid=("Liquid in the outdoor loop", ["water", "glycol"], lambda k: LIQUID_NAMES[k]),
                    method=("Cooling method", list(CHIP_METHODS), lambda k: CHIP_METHODS[k]))


def guide_widget(k, cur, wkey):
    """The one control a walkthrough step is about. Returns its current value."""
    if k in GUIDE_SLIDERS:
        label, lo, hi, stp = GUIDE_SLIDERS[k]
        return st.slider(label, lo, hi, min(hi, max(lo, float(cur))), stp, key=wkey, format="%.1f" if stp < 1 else "%.0f")
    if k in GUIDE_RADIOS:
        label, opts, fmt = GUIDE_RADIOS[k]
        return st.radio(label, opts, opts.index(cur), format_func=fmt, key=wkey)
    return st.toggle("Chilled-water storage tank", bool(cur), key=wkey)


@st.cache_data(show_spinner=False, max_entries=32)
def cycle_anim(settings_items, climate, workload, tariff, kind):
    return charts.cycle_day_animation(run_day(settings_items, climate, workload, tariff), kind)


@st.cache_data(show_spinner=False)
def proof_data():
    rows, _ = checks.textbook_benchmark()
    eb = []
    for c in CLIMATES:
        m = simulate_day(PlantSettings(), c, "inference").metrics
        eb.append(dict(site=CLIMATES[c].label, energy=m["energy_balance_err_pct"], tower=m["tower_mass_err_pct"],
                       pue=m["pue"], cop=m["cop_mean"]))
    mt = simulate_day(PlantSettings(n_chillers=3, tank=True, tank_soc0=1.0), "la_typical", "training").metrics
    return dict(tb=rows, mv=checks.map_validation(), law=checks.cycle_law_checks(), ex=checks.exergy_audit(),
                audit=checks.step_audit()[0], eb=eb, tank=mt, neg=checks.negative_control(),
                ts=checks.timestep_study(), we=checks.worked_example(), ahri=checks.ahri_rating()["kw_per_ton"])


@st.cache_data(show_spinner="Solving fifteen days for the game…")
def kids_data():
    """Numbers for the beginners' game, all from the model."""
    import CoolProp.CoolProp as CP
    cyc = solve_cycle("R134a", 8.0 + C2K, 35.0 + C2K, 0.80, 5.0, 3.0)
    x4 = float(CP.PropsSI("Q", "P", cyc.P_evap, "H", cyc.h[3], "R134a"))
    Pk = [cyc.P_evap, cyc.P_cond, cyc.P_cond, cyc.P_evap]
    cycle = dict(T=[round(t - C2K) for t in cyc.T], P=[round(p / 1e3) for p in Pk], x4=round(x4, 2))
    table = []
    for T_w in range(6, 21):
        m = simulate_day(PlantSettings(T_chws_C=float(T_w)), "la_hot", "inference").metrics
        table.append(dict(T=T_w, peak=round(m["T_inlet_max"], 1), bill=round(m["cost_cooling"]), pue=round(m["pue"], 3)))
    return cycle, table


@st.cache_data(show_spinner=False)
def P_iplv():
    return checks.iplv()["iplv"]


# ---------------------------------------------------------------- shared pieces
def settings_toolbar(prefix, locks=None, defaults=None, limits=None, vertical=False, loops=False, built=False, tips=True):
    """Four drop-down panels, one per part of the plant. Locked settings (set
    by a work order) are shown but cannot be changed."""
    locks = locks or {}
    limits = limits or {}
    d = PlantSettings().__dict__.copy()
    d.update(defaults or {})
    d.update(locks)
    v = dict(defaults or {})
    c = [st.container() for _ in range(5 if loops else 4)] if vertical else st.columns(5 if loops else 4)
    if loops:
        with c[4].popover("Cooling loops", width="stretch", icon=":material/account_tree:"):
            if built:
                st.caption("Hardware is fixed once the shift has started.")
            v["trains"] = st.radio("Independent loops", [1, 2, 3], [1, 2, 3].index(int(d["trains"])), horizontal=True,
                                   key=prefix + "tr", disabled=built)
            v["train_pct"] = st.slider("Size of each loop [% of the design heat]", 25.0, 100.0, float(d["train_pct"]), 5.0,
                                       key=prefix + "tp", format="%.0f", disabled=built)
            st.markdown(f'<div class="cf-mono">Installed: {v["trains"]} × {v["train_pct"]:.0f} % = {v["trains"] * v["train_pct"]:.0f} % · '
                        f'with one loop out: {max(0, v["trains"] - 1) * v["train_pct"]:.0f} %</div>', unsafe_allow_html=True)
            v["loop_fluid"] = st.radio("Liquid in the outdoor loop", ["water", "glycol"], ["water", "glycol"].index(d["loop_fluid"]),
                                       format_func=lambda k: f"{LIQUID_NAMES[k]} (freezes at {freezing_point_C(k):.0f} °C)",
                                       key=prefix + "lf", disabled=built)
            st.caption(f"Each loop has its own pump, heat exchanger and cooler, so one failure stops only that loop. "
                       f"Glycol does not freeze outdoors, but it is thicker and holds less heat: about "
                       f"{100 * (glycol_penalty()[2] - 1):.0f} % more pump power for the same heat (Darcy-Weisbach).")
    with c[0].popover("Chilled water", width="stretch", icon=":material/water_drop:"):
        v["rack_cooling"] = st.radio("Cooling at the racks", ["air", "liquid"], ["air", "liquid"].index(d["rack_cooling"]),
                                     format_func=lambda k: "Air: coils and fans, limit 27 °C inlet" if k == "air"
                                     else "Liquid: direct-to-chip, limit 40 °C coolant",
                                     key=prefix + "rc", disabled="rack_cooling" in locks)
        lo, hi = limits.get("T_chws_C", (6.0, 20.0 if v["rack_cooling"] == "air" else 40.0))
        if "T_chws_C" in locks:
            st.markdown(f'<div class="cf-mono">Water supply temperature: fixed at {locks["T_chws_C"]:g} °C</div>', unsafe_allow_html=True)
        else:
            v["T_chws_C"] = st.slider("Water supply temperature [°C]", lo, hi, max(lo, min(float(d["T_chws_C"]), hi)), 0.5,
                                      key=prefix + "chws" + v["rack_cooling"], format="%.1f")
            if "T_chws_C" in limits:
                st.caption(f"This client allows {lo:g} to {hi:g} °C.")
        v["dT_chw"] = st.slider("How much the water warms up in the hall [°C]", 4.0, 12.0, float(d["dT_chw"]), 0.5,
                                key=prefix + "dt", format="%.1f", disabled="dT_chw" in locks)
        st.caption("Warmer water is easier for the chillers to make, so they use less electricity. "
                   "The racks receive this water plus " + ("8 K." if v["rack_cooling"] == "air" else "4 K."))
    with c[1].popover("Chillers", width="stretch", icon=":material/ac_unit:"):
        v["n_chillers"] = st.slider("Chillers available", 1, 4, int(d["n_chillers"]), key=prefix + "n",
                                    disabled="n_chillers" in locks)
        v["fluid"] = st.selectbox("Refrigerant", list(REFRIGERANTS), list(REFRIGERANTS).index(d["fluid"]),
                                  format_func=lambda k: f"{REFRIGERANTS[k]} · {GWP[k]}", key=prefix + "fl")
        v["eta_rated"] = st.slider("Compressor peak isentropic efficiency", 0.60, 0.90, float(d["eta_rated"]), 0.01,
                                   key=prefix + "eta")
        st.caption(f"Default {ETA_PEAK:.2f} is calibrated to ASHRAE 90.1 chiller ratings.")
    with c[2].popover("Heat rejection", width="stretch", icon=":material/mode_fan:"):
        v["rejection"] = st.radio("Equipment", ["tower", "dry"], ["tower", "dry"].index(d["rejection"]),
                                  format_func=lambda k: "Cooling tower (uses water)" if k == "tower" else "Dry cooler (no water)",
                                  key=prefix + "rej", disabled="rejection" in locks)
        v["free_cooling"] = st.toggle("Free cooling", bool(d["free_cooling"]), key=prefix + "fc")
        st.caption("Free cooling lets cold tower water pre-cool the return water, with no compressor.")
    with c[3].popover("Storage tank", width="stretch", icon=":material/propane_tank:"):
        v["tank"] = st.toggle("Chilled-water storage tank", bool(d["tank"]), key=prefix + "tk", disabled="tank" in locks)
        off = not v["tank"]
        v["tank_MWh"] = st.slider("Capacity [MWh of cooling]", 5.0, 60.0, float(d["tank_MWh"]), 5.0, key=prefix + "tkc",
                                  disabled=off or "tank_MWh" in locks)
        v["tank_rate_MW"] = st.slider("Largest charge or discharge [MW]", 1.0, 8.0, float(d["tank_rate_MW"]), 0.5,
                                      key=prefix + "tkr", disabled=off or "tank_rate_MW" in locks)
        v["price_charge"] = st.slider("Charge when the price is at or below [$/MWh]", 10.0, 120.0, float(d["price_charge"]), 5.0,
                                      key=prefix + "pc", disabled=off)
        v["price_discharge"] = st.slider("Discharge when the price is at or above [$/MWh]", 20.0, 300.0,
                                         float(d["price_discharge"]), 5.0, key=prefix + "pd", disabled=off)
    v.update(locks)
    base = PlantSettings().__dict__
    base.update(defaults or {})
    base.update(locks)
    def item(text, keys):
        changed = any(v.get(k) != base.get(k) for k in keys)
        return f'<span style="color:{"#6FA8DC" if changed else "#B4BAC2"}">{text}{" (changed)" if changed else ""}</span>'
    parts = [item(f"water {v['T_chws_C']:g} °C, rise {v['dT_chw']:g} °C", ("T_chws_C", "dT_chw")),
             item(f"{v['n_chillers']} chillers, {v['fluid'].replace('(E)', '')}", ("n_chillers", "fluid", "eta_rated")),
             item(("cooling tower" if v["rejection"] == "tower" else "dry cooler") + (", free cooling on" if v["free_cooling"] else ", free cooling off"), ("rejection", "free_cooling")),
             item(f"tank {v['tank_MWh']:g} MWh" if v["tank"] else "no tank", ("tank", "tank_MWh", "tank_rate_MW", "price_charge", "price_discharge")),
             item("liquid-cooled racks" if v["rack_cooling"] == "liquid" else "air-cooled racks", ("rack_cooling",))]
    if loops:
        parts.append(item(f"{v['trains']} loop{'s' if v['trains'] > 1 else ''} × {v['train_pct']:.0f} %, {LIQUID_NAMES[v['loop_fluid']].lower()} outdoors",
                          ("trains", "train_pct", "loop_fluid")))
    st.markdown('<div class="cf-set"><span style="color:#A3ABB5">Set now:</span> ' + (" <br>" if vertical else " · ").join(parts) + '</div>'
                + ('<div class="cf-mono" style="margin:2px 0 8px 0">These buttons are your controls. Open one, change it, '
                   'then click anywhere outside to close it.</div>' if tips else '<div style="height:8px"></div>'), unsafe_allow_html=True)
    return v


def scorecard(m, s):
    c = st.columns(6)
    c[0].metric("Daily PUE", f"{m['pue']:.3f}")
    c[1].metric("Cooling bill", f"${m['cost_cooling']:,.0f}")
    c[2].metric("Margin to limit", f"{m['margin_T']:.1f} K",
                delta=None if m["minutes_over_limit"] == 0 else f"{m['minutes_over_limit']:.0f} min over limit",
                delta_color="inverse")
    c[3].metric("Compute lost", f"{m['compute_lost_pct']:.2f} %")
    c[4].metric("Make-up water", f"{m['water_m3']:,.0f} m³")
    cop = m["cop_mean"]
    c[5].metric("Chiller COP", "off all day" if cop != cop else f"{cop:.1f}")


def what_happened(day, prev=None, focus="pue"):
    """Plain-language account of the run, built from the numbers."""
    m, x, s = day.metrics, day.series, day.settings
    out = []
    if m["minutes_over_limit"] > 0:
        k = int(np.argmax(x["shortfall"]))
        short_now = float(np.max(x["shortfall"])) / 1e6
        out.append(f"<b>Cooling fell short.</b> At {int(x['hour'][k]):02d}:{int(x['hour'][k] % 1 * 60):02d} the plant was "
                   f"{x['shortfall'][k] / 1e6:.1f} MW short, the hall reached {m['T_inlet_max']:.1f} °C and the GPUs gave up "
                   f"{m['compute_lost_pct']:.1f} % of the day's compute.")
    else:
        out.append(f"<b>The servers stayed safe</b>, with {m['margin_T']:.1f} °C to spare at the worst moment.")
    if m["cop_mean"] == m["cop_mean"]:
        lift = float(np.nanmean(np.where(x["n_on"] > 0, x["T_cond"] - x["T_evap"], np.nan)))
        out.append(f"The chillers lifted heat across a {lift:.0f} °C gap on average and delivered {m['cop_mean']:.1f} units "
                   f"of cooling per unit of electricity (COP), about {100 * m['eff2_mean']:.0f} % of the theoretical best.")
    else:
        out.append("The chillers never ran: the outdoor air carried the whole load through the free-cooling exchanger.")
    if m["free_cooling_hours"] > 0.2 and m["cop_mean"] == m["cop_mean"]:
        out.append(f"Free cooling helped for the equivalent of {m['free_cooling_hours']:.1f} full hours.")
    share = 100 * m["E_comp_MWh"] / max(m["E_cool_MWh"], 1e-9)
    out.append(f"Cooling used {m['E_cool_MWh']:.1f} MWh, {share:.0f} % of it in the compressors; "
               f"the tower took {m['water_m3']:,.0f} m³ of water." if m["water_m3"] > 0.5 else
               f"Cooling used {m['E_cool_MWh']:.1f} MWh, {share:.0f} % of it in the compressors, and no water.")
    if prev is not None:
        cmp = []
        if focus == "cost_cooling" and abs(prev["cost_cooling"] - m["cost_cooling"]) >= 1:
            d = m["cost_cooling"] - prev["cost_cooling"]
            cmp.append(f"the cooling bill {'rose' if d > 0 else 'fell'} by ${abs(d):,.0f} ({'worse' if d > 0 else 'better'}).")
        elif abs(prev["pue"] - m["pue"]) > 5e-4:
            d = m["pue"] - prev["pue"]
            cmp.append(f"the PUE {'rose' if d > 0 else 'fell'} by {abs(d):.3f} ({'worse' if d > 0 else 'better'}).")
            pc, mc = prev["cop_mean"], m["cop_mean"]
            if pc == pc and mc == mc:
                cmp.append(f"The chiller COP went from {pc:.1f} to {mc:.1f}.")
                dfc = m["free_cooling_hours"] - prev["free_cooling_hours"]
                if d < 0 and mc <= pc + 0.05 and dfc > 0.5:
                    cmp.append(f"The COP did not rise because free cooling took over the easy hours "
                               f"({prev['free_cooling_hours']:.1f} to {m['free_cooling_hours']:.1f} h); the chillers now "
                               "run only when the lift is largest.")
        po, mo = prev["minutes_over_limit"], m["minutes_over_limit"]
        if po > 0 or mo > 0:
            ps, ms = prev.get("short_MW", 0.0), float(np.max(x["shortfall"])) / 1e6
            if abs(po - mo) < 15 and abs(ps - ms) < 0.1 and mo > 0:
                cmp.append("The cooling shortfall did not change: that setting adds no capacity when it is needed.")
            else:
                cmp.append(f"Time above the limit went from {po:.0f} to {mo:.0f} min and the worst shortfall from "
                           f"{ps:.1f} to {ms:.1f} MW.")
        if cmp:
            out.insert(0, "<b>Compared with your last run</b>, " + cmp[0][0].lower() + cmp[0][1:] + " " + " ".join(cmp[1:]))
    return " ".join(out)


def ask_box(day, key):
    """Ask the plant: a question in the visitor's own words, answered from this run."""
    with st.container(key="cf_ask"):
        _ask_box(day, key)


def _ask_box(day, key):
    H("Ask the plant")
    qk = key + "askq"

    def put(text):
        st.session_state[qk] = text
    st.text_input("Ask the plant", key=qk, label_visibility="collapsed",
                  placeholder="Ask in your own words: why is the PUE high?   what does the tower do?   what should I change?")
    q = (st.session_state.get(qk) or "").strip()
    if not q:
        st.caption("Or try one of these. This is not an AI: it matches your question to a topic and answers from this run's numbers.")
        cols = st.columns(len(ask.SUGGEST))
        for colm, k in zip(cols, ask.SUGGEST):
            colm.button(ask.TOPICS[k][0], key=f"{key}sg{k}", width="stretch", on_click=put, args=(ask.TOPICS[k][0],))
        return
    r = ask.answer(q, day)
    if r["text"]:
        card(r["text"], "cf-ask")
    else:
        card("I could not match that to anything I know about this plant. Try one of these:", "cf-ask")
    if r["alternatives"] and not (r["text"] and r["sure"]):
        st.caption("Did you mean:" if r["text"] else "Closest topics:")
        cols = st.columns(3)
        for colm, k in zip(cols, r["alternatives"][:3]):
            colm.button(ask.TOPICS[k][0], key=f"{key}alt{k}", width="stretch", on_click=put, args=(ask.TOPICS[k][0],))


MEDAL = {"A": "#D9A441", "B": "#B8C0CC", "C": "#B07A4A", "D": "#4A525E", None: "#2A313B"}
DIFF = dict(first_shift=1, heatwave=2, chiller_down=2, price_spike=2, not_a_drop=3, blackwell=2, triple_loop=3, gpu500=2)
THREAT = dict(first_shift="WASTED POWER", heatwave="HEAT + WATER LIMIT", chiller_down="EQUIPMENT FAILURE", price_spike="PRICE SPIKE",
              not_a_drop="NO WATER", blackwell="DIRECT TO CHIP", triple_loop="SINGLE POINT OF FAILURE", gpu500="500 W ON ONE CHIP")


def medal(g, size=40):
    """A grade drawn as a medal; an empty ring when there is no grade yet."""
    c = MEDAL[g]
    if g is None:
        return f'<svg width="{size}" height="{size}" viewBox="0 0 40 40"><circle cx="20" cy="20" r="15" fill="none" stroke="{c}" stroke-width="2" stroke-dasharray="3 4"/></svg>'
    return (f'<svg width="{size}" height="{size}" viewBox="0 0 40 40"><path d="M12 3 L20 17 L28 3" fill="none" stroke="{c}" stroke-width="3" opacity=".55"/>'
            f'<circle cx="20" cy="23" r="14" fill="#10141A" stroke="{c}" stroke-width="2.5"/><circle cx="20" cy="23" r="10" fill="none" stroke="{c}" stroke-width="1" opacity=".5"/>'
            f'<text x="20" y="28.5" text-anchor="middle" font-family="Source Serif 4,Georgia,serif" font-size="15" font-weight="700" fill="{c}">{g}</text></svg>')


OUTCOME = {"A": ("MISSION COMPLETE", "Gold medal", "#D9A441"), "B": ("MISSION COMPLETE", "Silver medal", "#B8C0CC"),
           "C": ("MISSION INCOMPLETE", "Bronze medal", "#B07A4A"), "D": ("MISSION FAILED", "No medal yet", "#E5574B")}


def outcome_html(grade, rankup=None):
    w, m, c = OUTCOME[grade]
    return (f'<div class="cf-outcome"><div class="m">{medal(grade, 92)}</div><div><div class="w" style="color:{c}">{w}</div>'
            f'<div class="big">{m} · grade {grade}</div>'
            + (f'<div class="cf-rankup">RANK UP · {rankup.upper()}</div>' if rankup else "") + "</div></div>")


def rank_of(grades):
    cleared = sum(1 for g in grades.values() if g in "AB")
    gold = sum(1 for g in grades.values() if g == "A")
    if gold == len(ORDERS):
        return "Chief engineer", cleared, gold
    return ["Trainee", "Operator", "Operator", "Shift lead", "Shift lead", "Plant engineer", "Plant engineer", "Senior engineer",
            "Senior engineer"][min(cleared, 8)], cleared, gold


HEAD = {"A": "You scored an A!", "B": "You scored a B. It works.", "C": "You scored a C. Nearly.", "D": "You scored a D. Don't worry, try again."}


def _val(r, v):
    t = f"{v:,.{r['nd']}f}"
    return ("$" + t) if r["unit"] == "$" else (t + (" " + r["unit"] if r["unit"] else ""))


SAY = dict(T_chws_C=lambda v: f"set the water supply temperature to <b>{v:g} °C</b>", dT_chw=lambda v: f"set the water temperature rise to <b>{v:g} °C</b>",
           rejection=lambda v: "switch heat rejection to the <b>" + ("dry cooler" if v == "dry" else "cooling tower") + "</b>",
           tank=lambda v: "turn the <b>storage tank on</b>", tank_MWh=lambda v: f"tank capacity <b>{v:g} MWh</b>",
           tank_rate_MW=lambda v: f"tank rate <b>{v:g} MW</b>", price_charge=lambda v: f"charge when the price is at or below <b>${v:g}</b>",
           price_discharge=lambda v: f"discharge at or above <b>${v:g}</b>",
           trains=lambda v: f"build <b>{v} independent loops</b>", train_pct=lambda v: f"size each loop for <b>{v:g} %</b> of the design heat",
           loop_fluid=lambda v: "fill the outdoor loop with <b>" + LIQUID_NAMES[v].lower() + "</b>",
           method=lambda v: f"choose <b>{CHIP_METHODS[v]}</b>", flow_lpm=lambda v: f"set the coolant flow to <b>{v:g} L/min</b>",
           T_supply_C=lambda v: f"set the coolant supply to <b>{v:g} °C</b>", coolant=lambda v: f"coolant <b>{LIQUID_NAMES[v].lower()}</b>",
           airflow_m3h=lambda v: f"airflow <b>{v:g} m³/h</b>")


def answer_html(o):
    """The reference answer of a work order, step by step, with the reason."""
    when = (["Your design"] if o.kind == "bench" else ["Before you start"]) + [f"At the {int(t):02d}:{int(t % 1 * 60):02d} pause" for t in o.pauses]
    steps = list(o.solution) + [{}] * (len(when) - len(o.solution))
    li = "".join(f"<li><b>{w}:</b> " + (", ".join(SAY[k](v) for k, v in st_.items()) if st_ else "change nothing") + ".</li>"
                 for w, st_ in zip(when, steps))
    return (f"<b>One answer that earns an A</b><ol style='margin:6px 0 8px 18px'>{li}</ol>"
            f"<b>Why.</b> {o.lesson}")


def result_popup(o, grade, rows, fx, retry, give_up, rankup=None, day=None):
    st.session_state["pop_graphs"] = False
    st.dialog(OUTCOME[grade][0].title(), width="large")(_result_popup)(o, grade, rows, fx, retry, give_up, rankup, day)


def _result_popup(o, grade, rows, fx, retry, give_up, rankup, day=None):
    """The moment the grade lands: what you got, why, and what to try next."""
    missed = [r for r in rows if not r["met"]]
    names = " ".join(r["target"].lower() for r in missed)
    if day is not None and st.session_state.get("pop_graphs"):          # second page of the pop-up: the day, drawn
        st.markdown(f'<span class="cf-mono">{"WHY IT WORKED" if grade in "AB" else "WHERE IT WENT WRONG"} · WATCH THE DAY DRAW</span>',
                    unsafe_allow_html=True)
        st.caption("The red dashed line is the limit. " + ("Watch how far below it the plant stays." if grade in "AB" else
                   "Watch for the moment a line crosses it, or the red 'not removed' line leaves zero."))
        st.iframe(draw_html(day), height=560)
        c = st.columns(3)
        c[0].button("Back to the result", width="stretch", icon=":material/arrow_back:", on_click=lambda: st.session_state.update(pop_graphs=False))
        if grade in "CD":
            if c[1].button("Walk me through the answer", width="stretch", type="primary", icon=":material/school:", key="popwalk2"):
                give_up()
                st.rerun()
        if c[2].button("Try again", width="stretch", icon=":material/replay:", key="popretry2"):
            retry()
            st.rerun()
        return
    if grade in "AB":
        kind, eyebrow, colr, title = "ok", f"GRADE {grade}", "#8FB39A", HEAD[grade]
    elif "freez" in names:
        kind, eyebrow, colr, title = "water", f"⚠ WARNING · GRADE {grade}", "#E5574B", "The outdoor loop froze"
    elif "height" in names:
        kind, eyebrow, colr, title = "trip", f"⚠ WARNING · GRADE {grade}", "#E5574B", "It does not fit in the server"
    elif any(w in names for w in ("inlet", "above", "compute", "coolant", "junction")):
        kind, eyebrow, colr, title = "hot", f"⚠ WARNING · GRADE {grade}", "#E5574B", ("GPU too hot" if "junction" in names else "Coolant too hot" if "coolant" in names else "Data hall overheated")
    elif "water" in names:
        kind, eyebrow, colr, title = "water", f"⚠ WARNING · GRADE {grade}", "#E5574B", "Water permit broken"
    else:
        kind, eyebrow, colr, title = "cost", f"GRADE {grade}", "#D9A441", "Safe, but wasteful"
    sub = VERDICT[grade] if grade in "AB" else ("Don't worry. Read the hint and try again." if grade == "D" else "The servers were fine. The plant used more than it needed to.")
    st.markdown(outcome_html(grade, rankup), unsafe_allow_html=True)
    card(f'<span class="cf-mono">THE QUESTION</span><br><b>{o.question}</b>'
         + (f'<br><span class="cf-mono" style="display:inline-block;margin-top:8px">THE ANSWER</span><br>{o.answer}' if grade in "AB" else ""), "cf-card")
    if grade in "CD":
        st.markdown(alert(kind, eyebrow.replace(f" · GRADE {grade}", "").replace(f"GRADE {grade}", "REVIEW"), title, sub, colr), unsafe_allow_html=True)
    eff = [r for r in rows if r["kind"] != "safety"]
    if grade in "AB":
        won = "; ".join(f"{r['target']} {_val(r, r['achieved'])} against a limit of {_val(r, r['limit'])}" for r in eff)
        card(f"<b>Why it worked.</b> {o.lesson}<br><span class='cf-mono'>Your numbers: {won}.</span>", "cf-note")
        if grade == "B":
            need = "; ".join(f"{r['target']} at or below {_val(r, r['a_level'])}" for r in eff if r["a_level"] is not None)
            card(f"<b>For an A:</b> {need}. Hint: {o.hint}", "cf-learn")
    else:
        what = "; ".join(f"<b>{r['target']}</b> was {_val(r, r['achieved'])}, and the limit is {_val(r, r['limit'])}" for r in missed)
        card(f"<b>What went wrong.</b> {what}.", "cf-alert" if grade == "D" else "cf-note")
        card(f"<b>Hint.</b> {o.hint}", "cf-learn")
    if fx:
        chips = " ".join(f"<br>· <b>{x['label']}:</b> {x['text']}" for x in fx["items"][:3])
        card(f"<b>What your change did.</b> {fx['head']}{chips}", "cf-card")
    c = st.columns(3)
    if day is not None:
        c[0].button("Next: see the graphs", width="stretch", type="primary", icon=":material/arrow_forward:",
                    on_click=lambda: st.session_state.update(pop_graphs=True))
    elif c[0].button("See the details", width="stretch", type="primary", icon=":material/visibility:"):
        st.rerun()
    if grade in "CD":
        if c[1].button("Walk me through the answer", width="stretch", icon=":material/school:", key="popwalk"):
            give_up()
            st.rerun()
    if c[2].button("Try again", width="stretch", icon=":material/replay:"):
        retry()
        st.rerun()
    st.caption("Close this box to see the full result, the replay of the day and Ask the plant.")


def day_dashboard(day, key, anim=None, start="hot", fx=None, plant=True):
    if plant:
        st.caption("Press Play day or drag the slider. Click any equipment or pipe in the drawing to see inside it. "
                   "Colours show each machine's state.")
        st.iframe(plant_html(day, start=start, fx=fx), height=PLANT_H)
    ask_box(day, key)
    H("The day in numbers")
    if st.toggle("Watch the graphs draw themselves", key=key + "draw",
                 help="The same day, drawn line by line from midnight to midnight. Move the mouse over a graph to read any point."):
        st.iframe(draw_html(day), height=560)
    scorecard(day.metrics, day.settings)
    a, b = st.columns(2)
    a.plotly_chart(charts.temperature_chart(day), width="stretch", key=key + "t")
    b.plotly_chart(charts.sources_chart(day), width="stretch", key=key + "s")
    a, b = st.columns(2)
    a.plotly_chart(charts.power_chart(day), width="stretch", key=key + "p")
    b.plotly_chart(charts.money_chart(day), width="stretch", key=key + "m")
    if anim:
        H("The refrigeration cycle through the day")
        a, b = st.columns(2)
        for colm, kind in ((a, "ph"), (b, "ts")):
            fig = cycle_anim(*anim, kind)
            if fig is None:
                colm.info("The chillers did not run on this day.")
            else:
                colm.plotly_chart(fig, width="stretch", key=key + kind)


# ================================================================ page
st.session_state.setdefault("view", "Home")
st.session_state.setdefault("grades", {})
st.markdown(header("Run the cooling plant of an AI data center"), unsafe_allow_html=True)
CTX = lambda c, w, t: (CLIMATES[c].label, WORKLOADS[w].label, TARIFFS[t].label)
_nav = st.columns([6, 1])
with _nav[0]:
    view = st.segmented_control("View", VIEWS, key="view", label_visibility="collapsed") or "Home"
def _replay_tour():                      # replay the tour of the page the visitor is on, and only that one
    st.session_state["tour_force"] = (st.session_state.get("view") or "Home", st.session_state.get("tour_force", ("", 0))[1] + 1)


_nav[1].button("Take the tour", width="stretch", on_click=_replay_tour, icon=":material/explore:")
st.session_state.setdefault("cf_sound", True)
SND = _nav[1].toggle("Sound", key="cf_sound", help="Short sound cues when something goes right or wrong. Flashes stay on either way.")
_pv.SOUND = _kv.SOUND = bool(SND)
_tf = st.session_state.get("tour_force", ("", 0))
FORCE = _tf[1] if _tf[0] == view else None

# ---------------------------------------------------------------- HOME
if view == "Home":
    L, R = st.columns([1, 1.15], gap="large")
    with L:
        st.markdown('<div class="cf-hero">Run the cooling plant<br>of an AI data center.</div>', unsafe_allow_html=True)
        st.markdown('<div class="cf-lede">Eight megawatts of GPUs turn electricity into heat. Your job is to get that '
                    'heat outdoors for a day, using as little power and water as you can, without letting the servers '
                    'overheat. Every number comes from a real refrigeration-cycle model.</div>', unsafe_allow_html=True)
        card("<b>What this is.</b> A working model of a data-center cooling plant that you can operate, break and fix.<br>"
             "<b>What you will learn.</b> How a chiller moves heat, why a smaller temperature lift saves energy, when outside "
             "air can cool for free, and what water, storage and liquid cooling each buy you.", "cf-learn")
        b = st.columns(2)
        b[0].button("Start first mission", type="primary", width="stretch", on_click=go, args=("Missions",),
                    kwargs=dict(wo_key="first_shift"), icon=":material/play_arrow:")
        b[1].button("New to this? Build a chiller", width="stretch", on_click=go, args=("Build a chiller",), icon=":material/extension:",
                    help="A three-minute game with no engineering needed.")
        b = st.columns(2)
        b[0].button("Open the console", width="stretch", on_click=go, args=("Console",), icon=":material/tune:")
        b[1].button("Compare two plans", width="stretch", on_click=go, args=("Compare",), icon=":material/compare_arrows:")
    with R:
        st.iframe(plant_html(run_day(freeze({}), "la_hot", "inference"), autoplay=True, start="zero", compact=True), height=430)
        st.caption("A hot day in Los Angeles, as built: four chillers, a cooling tower, air-cooled racks. Colours show each machine's state.")
    H("How every page works")
    st.markdown(flow(), unsafe_allow_html=True)
    H("What the model found")
    air = run_day(freeze({}), "phoenix", "inference").metrics
    liq = run_day(freeze(PRESETS["Liquid-cooled GPU hall"]), "phoenix", "inference").metrics
    fact = lambda big, small: (f'<div class="cf-card" style="padding:14px 16px"><div class="cf-num" style="font-size:24px">{big}</div>'
                               f'<div class="cf-fact">{small}</div></div>')
    m = st.columns(3)
    m[0].markdown(fact(f"{air['pue']:.2f} → {liq['pue']:.2f}", "PUE in Phoenix on a 43 °C day, with warm-water liquid cooling"), unsafe_allow_html=True)
    m[1].markdown(fact(f"{air['E_comp_MWh']:.0f} → {liq['E_comp_MWh']:.0f} MWh", "chiller electricity per day: with warm water the chillers switch off"), unsafe_allow_html=True)
    lost = run_day(freeze(dict(n_chillers=3)), "la_typical", "training").metrics["compute_lost_pct"]
    m[2].markdown(fact(f"{lost:.1f} % lost", "of a day's computing when one chiller fails during a night training run"), unsafe_allow_html=True)
    st.markdown('<div class="cf-mono">PUE = total power ÷ computer power. 1.00 would be perfect; lower is better.</div>', unsafe_allow_html=True)
    H("Where to go")
    card("<b>Missions</b> are eight questions with targets and a grade; the shift pauses when something happens so you can react.<br>"
         "<b>Console</b> is free play, and has <b>Ask the plant</b>: type a question in your own words.<br>"
         "<b>Chiller lab</b> is one refrigeration cycle on its own. <b>Compare</b> runs two plans side by side. "
         "<b>Proof</b> shows how the model was checked.<br>"
         "<b>Build a chiller</b> is a three-minute game for anyone, no engineering needed.<br>"
         "Every page has its own guided tour: press <b>Take the tour</b> at the top right.")
    T.tour("home", T.HOME, FORCE)

# ---------------------------------------------------------------- WORK ORDERS
elif view == "Missions":
    key = st.session_state.get("wo_key")
    if key not in WORK_ORDERS:
        st.markdown("### Missions")
        G = st.session_state["grades"]
        rank, cleared, gold = rank_of(G)
        nxt = next((o.key for o in ORDERS if G.get(o.key) not in ("A", "B")), None)
        card(f'<div><span class="cf-mono">YOUR RANK</span><div class="r">{rank}</div></div>'
             f'<div style="flex:1"><div class="cf-mono" style="margin-bottom:7px">{cleared} OF {len(ORDERS)} MISSIONS CLEARED · {gold} GOLD</div>'
             f'<div class="bar"><i style="width:{100 * cleared / len(ORDERS):.0f}%"></i></div></div>'
             f'<div class="slots">{"".join(medal(G.get(o.key), 38) for o in ORDERS)}</div>', "cf-rank")
        st.caption(f"{len(ORDERS)} missions, each one question about keeping an AI data center cool. Clear a mission to earn its medal. "
                   "All are open; this is the suggested order.")
        for i in range(0, len(ORDERS), 3):
            cols = st.columns(3)
            for colm, o in zip(cols, ORDERS[i:i + 3]):
                with colm:
                    g = G.get(o.key)
                    card(f'<div class="cf-mis cf-wocard">'
                         f'<svg viewBox="0 0 140 90" width="150" style="position:absolute;top:-4px;right:-6px">{ART[o.key]}</svg>'
                         f'<div style="padding-right:140px;min-height:104px"><span class="no">MISSION {o.number}</span>'
                         f'<div class="ti">{o.title}</div><span class="cf-mono">{o.client}</span></div>'
                         f'<div style="margin:8px 0 10px 0"><span class="tag">{THREAT[o.key]}</span>'
                         f'<span class="tag"><span class="pip">{"●" * DIFF[o.key]}</span><span style="letter-spacing:3px;color:#3A4350">{"●" * (3 - DIFF[o.key])}</span></span>'
                         f'{"" if g else "<span class=\"tag new\">NEW</span>"}</div>'
                         f'<div style="color:#E6E8EB;font-weight:600;margin-bottom:4px;padding-right:{50 if g else 0}px">{o.question}</div>'
                         f'<div style="color:#B4BAC2;padding-right:{50 if g else 0}px">{BLURB[o.key]}</div>'
                         f'<div class="med">{medal(g, 46) if g else ""}</div></div>')
                    st.button("Replay" if g else "Play", key="open" + o.key, width="stretch", on_click=go, args=("Missions",),
                              kwargs=dict(wo_key=o.key), type="primary" if o.key == nxt else "secondary",
                              icon=":material/replay:" if g else ":material/play_arrow:")
        T.tour("list", T.LIST, FORCE)
    else:
        var = st.session_state.setdefault("wo_var_" + key, 0)
        o = get_order(key, var)
        sk = "wo_plans_" + key
        plans = st.session_state.setdefault(sk, [])

        last = st.session_state.get("wo_last_" + key)        # the plans of the previous attempt
        tries = st.session_state.setdefault("wo_try_" + key, 0)

        brk = st.session_state.setdefault("wo_brk_" + key, [])      # clock times at which plans[1:] took over
        tnow = float(st.session_state.get("wo_t_" + key, 0.0))      # the shift clock, hours

        def rewind():
            plans.clear()
            brk.clear()
            st.session_state["wo_t_" + key] = 0.0

        def new_numbers():
            st.session_state["wo_var_" + key] = (var + 1) % len(SETS)
            st.session_state.pop("wo_prev_" + key, None)
            st.session_state.pop("wo_last_" + key, None)
            rewind()

        def reset_plant():
            st.session_state.pop("wo_last_" + key, None)
            st.session_state["wo_try_" + key] = tries + 1
            rewind()
        pauses = o.pauses
        if o.kind == "bench":
            finished = bool(plans)
            stage_html = '<div class="cf-stages">' + "".join('<span class="%s">%s</span>' % (c, n) for c, n in
                                                             (("done" if finished else "now", "DESIGN"), ("now" if finished else "", "DEBRIEF"))) + "</div>"
        else:
            finished = bool(plans) and tnow >= 24.0 - 1e-9
            stage_html = clock_html(tnow, pauses, finished)
        top = st.columns([6, 1])
        top[0].markdown(
            f'<div class="cf-hero"><svg viewBox="0 0 140 90" width="96" style="flex:none">{ART[o.key]}</svg>'
            f'<div><div class="no">MISSION {o.number} · {THREAT[o.key]}</div><div class="ti">{o.title}</div>'
            f'<span class="cf-chip">{o.client}</span>'
            + ('<span class="cf-chip">One GPU · 500 W · 2U server</span>' if o.kind == "bench" else
               f'<span class="cf-chip">{CLIMATES[o.climate].label}</span><span class="cf-chip">{WORKLOADS[o.workload].label}</span>')
            + f'<span class="cf-chip">SET {SETS[var]}</span></div>'
            f'{stage_html}</div>',
            unsafe_allow_html=True)
        top[1].button("All missions", width="stretch", on_click=go, args=("Missions",), kwargs=dict(wo_key=None), icon=":material/grid_view:")

        def targets_table(rows=None, so_far=False):
            h = f'<div class="cf-mono" style="margin-bottom:10px">{"OBJECTIVES · STATUS SO FAR" if so_far else "OBJECTIVES"}</div><div class="cf-objs">'
            for i, t in enumerate(o.targets):
                f = f"{{:,.{t.nd}f}}"
                kind = "KEEP IT SAFE" if t.kind == "safety" else "RUN IT LEAN"
                if rows:
                    r = rows[i]
                    gold = r["met"] and t.a_level is not None and r["achieved"] <= t.a_level + 1e-9
                    h += (f'<div class="cf-obj {"ok" if r["met"] else "bad"}"><div class="k">{"✓" if r["met"] else "✗"} {kind}</div><div class="t">{t.label}</div>'
                          f'<div class="v">{f.format(r["achieved"])} {t.unit}</div><div class="s">goal ≤ {f.format(t.limit)} {t.unit} · '
                          f'{f.format(abs(r["margin"]))} {t.unit} {"inside" if r["met"] else "over"}{" · gold level" if gold else ""}</div></div>')
                else:
                    a = f"for gold: ≤ {f.format(t.a_level)} {t.unit}" if t.a_level is not None else "must hold all day"
                    h += (f'<div class="cf-obj"><div class="k">{kind}</div><div class="t">{t.label}</div>'
                          f'<div class="v">≤ {f.format(t.limit)} {t.unit}</div><div class="s">{a}</div></div>')
            return h + "</div>"

        def guide(step):
            if o.guide and step < len(o.guide):
                card(f'<div class="n">GUIDE · STEP {step + 1} OF {len(o.guide)}</div>{o.guide[step]}', "cf-guide")

        LOOPS = o.key == "triple_loop"
        SHOW_LOOPS = o.key in ("triple_loop", "blackwell")

        def question_card():
            card(f'<span class="cf-mono" style="color:#6FA8DC">THE QUESTION</span><div class="ti" style="font-family:\'Source Serif 4\',Georgia,serif;'
                 f'font-size:25px;font-weight:600;line-height:1.25;color:#fff;margin:4px 0 6px 0">{o.question}</div>'
                 f'<span style="color:#B4BAC2">{o.purpose or o.teaches}</span>', "cf-card cf-learn")

        def mission_card(rows=None, so_far=False, objectives=True):
            """One card: the question, the job in a sentence, and what it takes to win."""
            card(f'<div class="eb">YOUR MISSION · FROM {o.client.upper()}</div><div class="q">{o.question}</div><div class="b">{o.brief}</div>'
                 + ('<div class="warn">⚠ EXPECT AN EVENT MID-SHIFT · THE CLOCK WILL STOP FOR YOU</div>' if o.events else "")
                 + ("<hr>" + targets_table(rows, so_far=so_far).replace(">OBJECTIVES<", ">TO WIN<") if objectives else ""), "cf-mcard")

        def extras(hint=True):
            """The reading, folded away: open only what you want."""
            cols = st.columns(4 if LOOPS else 3)
            if hint:
                with cols[0].expander("Hint", icon=":material/lightbulb:"):
                    st.write(o.hint)
            with cols[1].expander("How it is scored", icon=":material/military_tech:"):
                st.markdown(f'<div class="cf-medals" style="margin-top:0;flex-direction:column;align-items:flex-start;gap:8px"><span>{medal("A", 28)} every objective, with room to spare</span>'
                            f'<span>{medal("B", 28)} every objective</span><span>{medal("C", 28)} safe, but not lean</span>'
                            f'<span>{medal("D", 28)} a safety limit crossed</span></div>', unsafe_allow_html=True)
                st.caption("Each attempt earns a grade. Retry as often as you like.")
            with cols[2].expander("What the words mean", icon=":material/menu_book:"):
                st.markdown("**PUE** = total power ÷ computer power; lower is better.  \n**Server inlet** = temperature of the air (or coolant) reaching the servers.  \n"
                            "**Compute lost** = work the GPUs skipped because they got too hot.  \n"
                            "**Junction** = the silicon inside the GPU; it sits above its coolant by heat × thermal resistance.  \n"
                            "**N + 1** = one more loop than the load needs, so any single loop can fail.  \n"
                            "**Thermal resistance R** = kelvin of temperature rise per watt of heat.  \n"
                            "**Darcy-Weisbach** = pressure lost to friction: ΔP = f (L/D) ρV²/2.")
            if LOOPS:
                with cols[3].expander("Borrowed from nuclear plants", icon=":material/account_tree:"):
                    st.markdown(
                        "A nuclear plant must keep cooling whatever breaks, so it is built from **several independent cooling loops**, "
                        "each with its own pumps and heat exchangers, **isolation valves** that close a faulty loop automatically, "
                        "and **more heat-rejection capacity** than it needs. This mission borrows those ideas, not the reactor.\n\n"
                        "| | AI data center | Nuclear plant |\n|---|---|---|\n"
                        "| Heat source | GPUs and servers | Nuclear fission |\n"
                        "| Cooling is for | Keeping chips cool enough to run | Carrying reactor heat to the turbines, then condensing steam |\n"
                        "| Coolant | Low: tens of °C | High: hundreds of °C, high pressure |\n"
                        "| Chillers | Often | No |\n"
                        "| Pumps, exchangers, towers | Yes | Yes |\n"
                        "| If cooling fails | Overheating, downtime | A nuclear safety event |\n"
                        "| Redundancy is | A cost decision | Required |")

        G = st.session_state.get("wo_guide_" + key)
        if G and G["var"] != var:
            G = None
            st.session_state.pop("wo_guide_" + key, None)

        def start_guide():
            st.session_state["wo_guide_" + key] = dict(i=0, var=var, acc=[{} for _ in range(1 if o.kind == "bench" else len(pauses) + 1)])

        if G:                                            # ---- the answer, one step at a time, done by the player
            steps = solution_steps(o)
            i = G["i"]
            stp = steps[i]
            k, target, stg = stp["key"], stp["value"], stp["stage"]
            base = dict(BENCH_START) if o.kind == "bench" else dict(PlantSettings().__dict__)
            base.update(o.start)
            base.update(o.locks)
            for a in G["acc"][:stg + 1]:
                base.update(a)
            when = "YOUR DESIGN" if o.kind == "bench" else ("BEFORE YOU START" if stg == 0 else f"AT THE {int(pauses[stg - 1]):02d}:{int(pauses[stg - 1] % 1 * 60):02d} PAUSE")
            wkey = f"gd{key}{var}{i}"
            dots = "".join(f'<span style="display:inline-block;width:26px;height:6px;border-radius:3px;margin-right:5px;background:'
                           f'{"#8FB39A" if j < i else "#6FA8DC" if j == i else "#2A313B"}"></span>' for j in range(len(steps)))
            st.markdown(f'<div style="margin:2px 0 10px 0">{dots}<span class="cf-mono" style="margin-left:8px">THE ANSWER · STEP {i + 1} OF {len(steps)}</span></div>',
                        unsafe_allow_html=True)
            gl, gr = st.columns([2.3, 1], gap="medium")
            with gr.container(key="cf_ctl"):
                st.markdown(step(str(i + 1), "Your move", "Set this control yourself. Next unlocks when it is right."), unsafe_allow_html=True)
                if k is None:
                    val, ok = None, True
                    st.markdown('<div class="cf-mono">Nothing to set in this step.</div>', unsafe_allow_html=True)
                else:
                    val = guide_widget(k, base[k], wkey)
                    ok = (val == target) if isinstance(target, (str, bool)) else abs(float(val) - float(target)) < 1e-6
                    st.markdown(f'<div class="cf-mono" style="color:{"#8FB39A" if ok else "#D9A441"};margin:4px 0 10px 0">'
                                f'{"✓ SET" if ok else "NOT YET"}</div>', unsafe_allow_html=True)

                def nxt_step():
                    if k is not None:
                        G["acc"][stg][k] = target
                    if i + 1 < len(steps):
                        G["i"] = i + 1
                        return
                    st.session_state.pop("wo_guide_" + key, None)          # last step: run the whole answer
                    st.session_state["wo_gave_up_" + key] = True
                    plans.clear()
                    if o.kind == "bench":
                        plans.append({**BENCH_START, **o.start, **o.solution[0], **o.locks})
                    else:
                        plans.extend(dict(p.__dict__) for p in plans_for(o, o.solution))
                        brk.clear()
                        brk.extend(pauses)
                        st.session_state["wo_t_" + key] = 24.0
                last_one = i + 1 == len(steps)
                st.button(("Run the full answer" if o.kind != "bench" else "See the finished design") if last_one else "Next step", type="primary",
                          width="stretch", disabled=not ok, on_click=nxt_step, icon=":material/arrow_forward:")
                if k is not None and not ok:
                    st.button("Do it for me", width="stretch", icon=":material/auto_fix_high:",
                              on_click=lambda: st.session_state.update({wkey: target}))
                st.button("Leave the walkthrough", width="stretch", icon=":material/close:",
                          on_click=lambda: st.session_state.pop("wo_guide_" + key, None))
            with gl:
                if stg > 0 and (i == 0 or steps[i - 1]["stage"] != stg):
                    ev = [e for e in o.events if e.pause][stg - 1]
                    card(alert("trip" if ev.kind in ("trip", "train") else dict(heat="heat", load="load").get(ev.kind, "price"),
                               f"PAUSED AT {int(ev.t):02d}:{int(ev.t % 1 * 60):02d}", ev.title, ev.text, "#D9A441"), "cf-note cf-event")
                do = "Change nothing" if k is None else SAY[k](target)
                do = do[0].upper() + do[1:]
                card(f'<span class="cf-mono" style="color:#6FA8DC">{when}</span>'
                     f'<div style="font-family:\'Source Serif 4\',Georgia,serif;font-size:27px;font-weight:600;line-height:1.25;color:#fff;margin:6px 0 2px 0">{do}.</div>'
                     + ('<span style="color:#8A929C">Use the control on the right. The objectives below respond as you move it.</span>' if k is not None and not ok else ""),
                     "cf-card cf-learn")
                if ok:
                    card(f'<span class="cf-mono" style="color:#8FB39A">✓ BECAUSE</span><div style="font-size:18.5px;line-height:1.5;color:#E6E8EB;margin-top:4px">{stp["why"]}</div>', "cf-note")
                live = [dict(a) for a in G["acc"]]
                if k is not None:
                    live[stg][k] = val
                g_now, rows_now = guide_eval(key, var, _json.dumps(live, sort_keys=True))
                card(targets_table(rows_now, so_far=True), "cf-card cf-targets")
                st.caption("These are the objectives for the whole mission with every step so far applied, and nothing else changed.")
        elif o.kind == "bench":                          # ---- design bench: one GPU
            b = o.bench
            done = bool(plans)
            jl, jr = st.columns([2.2, 1], gap="medium")
            with jr.container(key="cf_ctl"):
                st.markdown('<div class="cf-panel-h">YOUR DESIGN · SOLVED LIVE</div>', unsafe_allow_html=True)
                d0 = dict(o.start, **(last[0] if last else {}))
                if done:
                    d0 = dict(plans[0])
                pf = f"bn{key}{var}t{tries}"
                v = dict(d0)
                v["method"] = st.radio(":material/mode_fan: Cooling method", list(CHIP_METHODS), list(CHIP_METHODS).index(d0["method"]),
                                       format_func=lambda k: CHIP_METHODS[k], key=pf + "m", disabled=done)
                if v["method"] == "liquid":
                    if "coolant" in o.locks:
                        st.markdown(f'<div class="cf-mono">Coolant: fixed, {LIQUID_NAMES[o.locks["coolant"]].lower()}</div>', unsafe_allow_html=True)
                    else:
                        v["coolant"] = st.radio(":material/water_drop: Coolant", ["water", "glycol"], ["water", "glycol"].index(d0["coolant"]),
                                                format_func=lambda k: LIQUID_NAMES[k], key=pf + "c", horizontal=True, disabled=done)
                    v["T_supply_C"] = st.slider(":material/thermostat: Coolant supply temperature [°C]", 20.0, 45.0, float(d0["T_supply_C"]), 1.0,
                                                key=pf + "t", format="%.0f", disabled=done)
                    v["flow_lpm"] = st.slider(":material/speed: Coolant flow per GPU [L/min]", 0.2, 3.0, float(d0["flow_lpm"]), 0.1,
                                              key=pf + "f", format="%.1f", disabled=done)
                    st.caption(f"The site makes {b['T_free']:.0f} °C coolant with no compressor. Colder than that needs chillers.")
                else:
                    v["airflow_m3h"] = st.slider(":material/air: Airflow through the heat sink [m³/h]", 40.0, 220.0, float(d0["airflow_m3h"]), 10.0,
                                                 key=pf + "a", format="%.0f", disabled=done)
                    st.caption(f"The hall air is {b['T_air']:.0f} °C, made with chilled water. More airflow raises the heat-transfer "
                               "coefficient, but fan power climbs with about the cube of the flow.")
                v.update(o.locks)
                res = run_bench(o, v)
                grade, rows = evaluate(o, res)

                def again_b():
                    st.session_state["wo_last_" + key] = [dict(plans[0])] if plans else None
                    st.session_state["wo_try_" + key] = tries + 1
                    st.session_state["wo_gave_up_" + key] = False
                    plans.clear()

                def give_up_b():
                    again_b()
                    start_guide()
                if not done:
                    st.button("Submit design", type="primary", width="stretch", on_click=lambda: plans.append(dict(v)), icon=":material/check:")
                    st.button("New numbers", width="stretch", on_click=new_numbers, key="nn0", icon=":material/casino:",
                              help="Same problem with different numbers. There are three sets.")
                else:
                    st.button("Try again", type="primary" if grade in "CD" else "secondary", width="stretch", on_click=again_b, icon=":material/replay:")
                    st.button("New numbers", width="stretch", on_click=new_numbers, key="nn1", icon=":material/casino:")
                    nxt = ORDERS[(ORDERS.index(WORK_ORDERS[key]) + 1) % len(ORDERS)]
                    st.button(f"Next mission: {nxt.title}", width="stretch", icon=":material/arrow_forward:", on_click=go, args=("Missions",),
                              kwargs=dict(wo_key=nxt.key))
            with jl:
                if done:
                    best = st.session_state["grades"].get(key)
                    if (best is None or grade < best) and not st.session_state.get("wo_gave_up_" + key):
                        st.session_state["grades"][key] = grade
                    card(outcome_html(grade) + f'<div style="margin-top:10px;color:#B4BAC2">{VERDICT[grade]}</div>'
                         + (f'<div style="margin-top:10px"><span class="cf-mono">THE ANSWER</span><br>{o.answer}</div>' if grade in "AB" else ""), "cf-card cf-gradecard")
                    if st.session_state.get("wo_gave_up_" + key):
                        card("<b>This is the reference answer you just built step by step.</b> Press <b>Try again</b> or <b>New numbers</b> to solve one alone.", "cf-note")
                    card(targets_table(rows), "cf-card cf-targets")
                else:
                    mission_card(rows, so_far=True)
                d = res["design"]
                card('<div class="cf-mono" style="margin-bottom:6px">WHERE THE TEMPERATURE RISES · FROM THE '
                     + ("COOLANT" if d["liquid"] else "AIR") + ' TO THE SILICON</div>' + BV.staircase(d, b["T_max"]), "cf-card")
                st.markdown(BV.tiles(d), unsafe_allow_html=True)
                card('<div class="cf-mono" style="margin-bottom:6px">EVERY METHOD AT THESE SETTINGS</div>'
                     + BV.compare_table(res["compare"], b["T_max"], v["method"]), "cf-card")
                if done and grade in "AB":
                    card(f"<b>Why it worked.</b> {o.lesson}", "cf-note")
                elif done:
                    card(f"<b>Hint.</b> {o.hint}", "cf-learn")
                    st.button("Walk me through the answer, step by step", icon=":material/school:", on_click=give_up_b, key="pggive")
            extras(hint=not done)
            if done:
                attempt = (var, tries)
                if st.session_state.get("wo_pop_" + key) != attempt and not st.session_state.get("wo_gave_up_" + key):
                    st.session_state["wo_pop_" + key] = attempt
                    FX.fire(dict(A="gold", B="win", C="meh", D="fail")[grade], f"{key}-{var}-{tries}-r", SND)
                    result_popup(o, grade, rows, None, again_b, give_up_b)
        elif not finished:                               # ---- control room: set the levers, run the clock
            started = bool(plans)
            if started:
                cur = dict(plans[-1])
            else:
                cur = dict(PlantSettings().__dict__)
                cur.update(o.start)
                if last:
                    cur.update(last[0])
            cur.update(o.locks)
            at_event = started and any(abs(tnow - t) < 1e-9 for t in pauses)
            day = run_wo(key, var, tuple(freeze(p) for p in (plans if started else [cur])), tnow if started else 0.5, tuple(brk))
            rows_now = evaluate(o, day.metrics)[1] if started else None
            if at_event:
                ev = next(e for e in o.events if e.pause and abs(e.t - tnow) < 1e-9)
                bad = ev.kind in ("trip", "train")
                card(alert("trip" if bad else dict(heat="heat", load="load").get(ev.kind, "price"),
                           f"{'⚠ ' if bad else ''}CLOCK STOPPED AT {int(ev.t):02d}:{int(ev.t % 1 * 60):02d}", ev.title, ev.text,
                           "#E5574B" if bad else "#D9A441"), ("cf-alert" if bad else "cf-note") + " cf-event")
                FX.fire("alarm" if bad else "notice", f"{key}-{var}-{tries}-p{tnow}", SND)
            cl, cr = st.columns([2.7, 1], gap="medium")
            with cr.container(key="cf_ctl"):
                st.markdown('<div class="cf-panel-h">OPERATOR CONSOLE</div>', unsafe_allow_html=True)
                run_box = st.container()
                v = console(f"cr{key}{var}t{tries}", o, cur, started, LOOPS)
                st.session_state["wo_v_" + key] = v

                def run_to(hours=None):
                    """Apply the levers from the present moment, then run the clock: by some hours, or to the next event."""
                    t0 = float(st.session_state.get("wo_t_" + key, 0.0))
                    now_v = dict(st.session_state["wo_v_" + key])
                    if not plans:
                        plans.append(now_v)
                    elif now_v != plans[-1]:
                        plans.append(now_v)
                        brk.append(t0)
                    stop = min([t for t in pauses if t > t0 + 1e-9] + [24.0])
                    st.session_state["wo_from_" + key] = t0
                    st.session_state["wo_t_" + key] = stop if hours is None else min(t0 + hours, stop)
                with run_box:
                    nxt_stop = min([t for t in pauses if t > tnow + 1e-9] + [24.0])
                    to = "the end of the day" if nxt_stop >= 24.0 else f"the {int(nxt_stop):02d}:{int(nxt_stop % 1 * 60):02d} event"
                    st.button("Start mission" if not started else "Resume mission", type="primary", width="stretch", on_click=run_to,
                              icon=":material/play_arrow:", help=f"Runs the clock to {to}.")
                    r2 = st.columns(2)
                    r2[0].button("Run 1 h", width="stretch", on_click=run_to, args=(1.0,), icon=":material/skip_next:")
                    r2[1].button("Run 3 h", width="stretch", on_click=run_to, args=(3.0,), icon=":material/fast_forward:")
                    changed = started and v != plans[-1]
                    st.markdown(f'<div class="cf-mono" style="color:{"#D9A441" if changed else "#8A929C"};margin:2px 0 4px 0">'
                                + ("LEVERS MOVED · they take effect when you run the clock" if changed else
                                   "Move a lever, then run the clock. Changes apply from the time shown.") + "</div>", unsafe_allow_html=True)
                r3 = st.columns(2)
                r3[0].button("Restart", width="stretch", on_click=rewind, icon=":material/replay:", disabled=not started)
                r3[1].button("New numbers", width="stretch", on_click=new_numbers, key="nn0", icon=":material/casino:",
                             help="Same problem with different numbers. There are three sets.")
            with cl:
                if started:
                    st.markdown(f'<div class="cf-qstrip"><span class="cf-mono">THE QUESTION</span><br><b>{o.question}</b></div>', unsafe_allow_html=True)
                else:
                    mission_card(objectives=False)
                st.markdown(gauges_html(o.targets, rows_now), unsafe_allow_html=True)
                if SHOW_LOOPS and started:
                    card('<div class="cf-mono" style="margin-bottom:4px">THE COOLING LOOPS RIGHT NOW</div>' + loops_html(day), "cf-card")
                st.iframe(plant_html(day, start="end", focus="hall", play_from=st.session_state.get("wo_from_" + key) if started else None),
                          height=PLANT_H)
            extras()
            T.tour("brief", T.BRIEF, FORCE)
        else:
            day = run_wo(key, var, tuple(freeze(p) for p in plans), 24.0, tuple(brk))
            if True:                                     # ---- debrief
                grade, rows = evaluate(o, day.metrics)
                best = st.session_state["grades"].get(key)
                if (best is None or grade < best) and not st.session_state.get("wo_gave_up_" + key):   # a played answer earns no medal
                    r0 = rank_of(st.session_state["grades"])[0]
                    st.session_state["grades"][key] = grade
                    r1 = rank_of(st.session_state["grades"])[0]
                    if r1 != r0:
                        st.session_state["wo_rankup_" + key] = (var, tries, r1)
                ru = st.session_state.get("wo_rankup_" + key)
                rankup = ru[2] if ru and ru[:2] == (var, tries) else None
                a, b = st.columns([1, 2.1])
                with a:
                    card(outcome_html(grade, rankup) + f'<div style="margin-top:10px;color:#B4BAC2">{VERDICT[grade]}</div>', "cf-card cf-gradecard")
                    card(f'<span class="cf-mono">THE QUESTION</span><br><b>{o.question}</b>'
                         + (f'<br><span class="cf-mono" style="display:inline-block;margin-top:8px">THE ANSWER</span><br>{o.answer}' if grade in "AB" else ""), "cf-card")
                with b:
                    card(targets_table(rows), "cf-card cf-targets")
                if o.guide:
                    guide(1 if grade in "CD" else 3)
                    if grade in "CD":
                        guide(2)
                card("<b>What happened.</b> " + what_happened(day, st.session_state.get("wo_prev_" + key),
                                                                 "cost_cooling" if any(t.metric == "cost_cooling" for t in o.targets) else "pue"), "cf-card cf-what")
                if grade in "AB":
                    card(f"<b>Why it worked.</b> {o.lesson}<br><span class='cf-mono'>The idea: {o.teaches}</span>", "cf-note")
                c = st.columns([1, 1, 1, 3])

                def again():
                    st.session_state["wo_prev_" + key] = dict(day.metrics, short_MW=float(np.max(day.series["shortfall"])) / 1e6)
                    st.session_state["wo_last_" + key] = [dict(p) for p in plans]
                    st.session_state["wo_lastbrk_" + key] = list(brk)
                    st.session_state["wo_try_" + key] = tries + 1
                    st.session_state["wo_gave_up_" + key] = False
                    rewind()
                def give_up():                     # start the step-by-step answer
                    again()
                    start_guide()
                c[0].button("Try again", type="primary" if grade in "CD" else "secondary", width="stretch", on_click=again)
                if grade in "CD":
                    h1, h2 = st.columns(2)
                    with h1.expander("Hint"):
                        st.write(o.hint)
                    h2.button("Walk me through the answer, step by step", icon=":material/school:", on_click=give_up, key="pggive", width="stretch")
                elif st.session_state.get("wo_gave_up_" + key):
                    card("<b>This is the reference answer you just built step by step.</b> Press <b>Try again</b> or <b>New numbers</b> to solve one alone.", "cf-note")
                    lastbrk = st.session_state.get("wo_lastbrk_" + key)
                    ghost = run_wo(key, var, tuple(freeze(p) for p in last), 24.0, tuple(lastbrk)) if last and lastbrk is not None and len(lastbrk) == len(last) - 1 else None
                    H("The answer, drawn" + (" over your last attempt" if ghost is not None else ""))
                    st.iframe(draw_html(day, ghost=ghost), height=560)
                nxt = ORDERS[(ORDERS.index(WORK_ORDERS[key]) + 1) % len(ORDERS)]
                c[1].button("New numbers", width="stretch", on_click=new_numbers, key="nn1",
                            help="Same problem with different numbers. There are three sets.")
                c[2].button(f"Next mission: {nxt.title}", width="stretch", type="primary" if grade in "AB" else "secondary", icon=":material/arrow_forward:", on_click=go, args=("Missions",), kwargs=dict(wo_key=nxt.key))
                fx = None
                lb = st.session_state.get("wo_lastbrk_" + key)
                if last and lb is not None and len(lb) == len(last) - 1:      # what changed since the previous attempt, and what it did
                    same = list(lb) == list(brk)
                    when = ["at the start"] + [f"at {int(t):02d}:{int(t % 1 * 60):02d}" for t in brk]
                    fx = explain.effects(run_wo(key, var, tuple(freeze(p) for p in last), 24.0, tuple(lb)), day, labels="Since your last attempt: ",
                                         stages=[(when[k], last[k], plans[k]) for k in range(len(plans))] if same else [("at the start", last[0], plans[0])])
                if SHOW_LOOPS:
                    worst = float(day.series["hour"][int(np.nanargmax(day.series["T_inlet"]))])
                    card(f'<div class="cf-mono" style="margin-bottom:4px">THE COOLING LOOPS AT THE HOTTEST MOMENT · {int(worst):02d}:{int(worst % 1 * 60):02d}</div>'
                         + loops_html(day, worst), "cf-card")
                day_dashboard(day, "wo" + key, fx=fx)
                attempt = (var, tries)                           # the pop-up opens once for each finished attempt
                if st.session_state.get("wo_pop_" + key) != attempt and not st.session_state.get("wo_gave_up_" + key):
                    st.session_state["wo_pop_" + key] = attempt
                    FX.fire(dict(A="gold", B="win", C="meh", D="fail")[grade], f"{key}-{var}-{tries}-r", SND, rank=bool(rankup))
                    result_popup(o, grade, rows, fx, again, give_up, rankup, day)
                else:
                    T.tour("result", T.RESULT, FORCE)

# ---------------------------------------------------------------- CONSOLE (free play)
elif view == "Console":
    st.markdown("### Console")
    st.caption("Free play. Any site, any workload, any plant. No targets and no rating: just try things and see what happens. "
               "Work down the numbered steps.")
    left, right = st.columns([1, 3.2], gap="medium")
    with left:
        with st.container(key="cf_step1"):
            st.markdown(step(1, "Choose the scenario", "The situation the plant has to cope with."), unsafe_allow_html=True)
            climate = st.selectbox(":material/location_on: Site and weather", list(CLIMATES), format_func=lambda k: CLIMATES[k].label)
            workload = st.selectbox(":material/memory: Workload (heat from the servers)", list(WORKLOADS), format_func=lambda k: WORKLOADS[k].label)
            tariff = st.selectbox(":material/payments: Electricity price", list(TARIFFS), format_func=lambda k: TARIFFS[k].label)
        with st.container(key="cf_step2"):
            st.markdown(step(2, "Set the plant", "Pick a starting point, then open a control and change it."), unsafe_allow_html=True)
            preset = st.selectbox(":material/tune: Start from", list(PRESETS))
            v = settings_toolbar("con" + preset, defaults=PRESETS[preset], vertical=True, loops=True)
            pk = "con" + preset

            def bump(key, value):
                st.session_state[key] = value
            st.markdown('<div class="cf-h" style="margin-top:16px">Quick experiments</div>', unsafe_allow_html=True)
            st.caption("One click changes one thing. The whole plant is solved again and every machine that felt it lights up.")
            hi = 20.0 if v["rack_cooling"] == "air" else 40.0
            st.button("Warm the water by 2 °C", width="stretch", icon=":material/thermostat:", disabled=v["T_chws_C"] >= hi,
                      on_click=bump, args=(pk + "chws" + v["rack_cooling"], min(hi, v["T_chws_C"] + 2.0)))
            st.button("Slow the pumps (rise + 2 °C)", width="stretch", icon=":material/speed:", disabled=v["dT_chw"] >= 12.0,
                      on_click=bump, args=(pk + "dt", min(12.0, v["dT_chw"] + 2.0)))
            st.button("Take one chiller away", width="stretch", icon=":material/power_off:", disabled=v["n_chillers"] <= 1,
                      on_click=bump, args=(pk + "n", max(1, v["n_chillers"] - 1)))
            st.button("Swap tower and dry cooler", width="stretch", icon=":material/swap_horiz:",
                      on_click=bump, args=(pk + "rej", "dry" if v["rejection"] == "tower" else "tower"))
    day = run_day(freeze(v), climate, workload, tariff)
    st.session_state["last_day"] = day
    cur = (freeze(v), climate, workload, tariff)                 # remember the run before the latest change
    if st.session_state.get("con_cur") not in (None, cur):
        st.session_state["con_base"] = st.session_state["con_cur"]
    st.session_state["con_cur"] = cur
    base = st.session_state.get("con_base")
    fx = prev = None
    if base and base != cur:
        bday = run_day(*base)
        prev = bday.metrics
        fx = explain.effects(bday, day, CTX(*base[1:]), CTX(*cur[1:]))
    with right:
        st.markdown(step(3, "Watch the day run", "The model has solved all 24 hours. Press Play day, then click any machine or pipe."), unsafe_allow_html=True)
        card("Change anything on the left and a strip appears above the drawing: it names what you changed, which equipment felt it "
             "and by how much. Those machines glow for a few seconds." if fx is None else
             "The strip above the drawing shows what your last change did. Hover a box to light up that machine.", "cf-mono cf-fxnote")
        st.iframe(plant_html(day, fx=fx), height=PLANT_H)
    st.markdown(step(4, "Explore the results", "In plain words first, then the numbers."), unsafe_allow_html=True)
    card("<b>What happened.</b> " + what_happened(day, prev), "cf-card cf-what")
    for w in ([f"Servers above the limit for {day.metrics['minutes_over_limit']:.0f} minutes."] if day.metrics["minutes_over_limit"] > 0 else []):
        card(w, "cf-alert")
    day_dashboard(day, "con", anim=(freeze(v), climate, workload, tariff), plant=False)
    T.tour("console", T.CONSOLE, FORCE)

# ---------------------------------------------------------------- CHILLER LAB
elif view == "Chiller lab":
    st.markdown("### Chiller lab")
    st.caption("One vapor-compression refrigeration cycle, with nothing else around it. Set the two temperatures, the "
               "refrigerant and the compressor efficiency yourself.")
    last = st.session_state.get("last_day")
    left, right = st.columns([1, 2.2])
    left = left.container(key="cf_labctl")
    with left:
        fl = st.selectbox("Refrigerant", list(REFRIGERANTS), format_func=lambda k: f"{REFRIGERANTS[k]} · {GWP[k]}")
        T_e = st.slider("Evaporating temperature [°C]", -10.0, 18.0, 8.0, 0.5)
        T_c = st.slider("Condensing temperature [°C]", 20.0, 60.0, 35.0, 0.5)
        eta = st.slider("Compressor isentropic efficiency", 0.50, 1.00, 0.80, 0.01)
        how = st.radio("Size the chiller by", ["Cooling capacity", "Refrigerant mass flow"], horizontal=True)
        if how == "Cooling capacity":
            Q_kW = st.slider("Cooling capacity [kW]", 100.0, 4000.0, 3000.0, 50.0)
        sh = st.slider("Superheat [K]", 0.0, 10.0, 5.0, 0.5)
        sc = st.slider("Subcooling [K]", 0.0, 10.0, 3.0, 0.5)
    if T_c <= T_e + 5:
        st.error("The condensing temperature must be at least 5 K above the evaporating temperature.")
        st.stop()
    cyc = solve_cycle(fl, T_e + C2K, T_c + C2K, eta, sh, sc)
    with left:
        if how == "Refrigerant mass flow":
            m_ref = st.slider("Refrigerant mass flow [kg/s]", 0.5, 40.0, 10.0, 0.5)
            Q_kW = m_ref * cyc.q_evap / 1e3
        m_ref = Q_kW * 1e3 / cyc.q_evap
    W_kW = m_ref * cyc.w_comp / 1e3
    with right:
        st.iframe(cycle_html(cyc, m_ref, Q_kW, W_kW, eta), height=640)
        g = st.columns(5)
        g[0].metric("COP", f"{cyc.cop:.2f}")
        g[1].metric("Carnot COP", f"{cyc.cop_carnot:.2f}")
        g[2].metric("Share of Carnot", f"{100 * cyc.second_law_eff:.0f} %")
        g[3].metric("Cooling", f"{Q_kW:,.0f} kW")
        g[4].metric("Power in", f"{W_kW:,.0f} kW")
    a, b = st.columns(2)
    a.plotly_chart(charts.ph_diagram(cyc), width="stretch")
    b.plotly_chart(charts.ts_diagram(cyc), width="stretch")
    H("State points")
    names = ["1 compressor inlet", "2 compressor outlet", "3 condenser outlet", "4 evaporator inlet"]
    Pk = [cyc.P_evap, cyc.P_cond, cyc.P_cond, cyc.P_evap]
    st.dataframe(pd.DataFrame({"state": names, "T [°C]": [t - C2K for t in cyc.T], "P [kPa]": [p / 1e3 for p in Pk],
                               "h [kJ/kg]": [h / 1e3 for h in cyc.h], "s [kJ/kg·K]": [s / 1e3 for s in cyc.s]})
                 .style.format(precision=2), hide_index=True, width="stretch")
    sg = checks.entropy_generation(cyc, m_ref, T_e + C2K + 4, T_c + C2K - 4)
    H("Energy and entropy, device by device (each is a steady-flow device)")
    st.dataframe(pd.DataFrame({
        "device": ["evaporator", "compressor", "condenser", "expansion valve"],
        "heat in [kW]": [Q_kW, 0.0, -(Q_kW + W_kW), 0.0],
        "work in [kW]": [0.0, W_kW, 0.0, 0.0],
        "entropy generated [kW/K]": [sg["evaporator"] / 1e3, sg["compressor"] / 1e3, sg["condenser"] / 1e3, sg["valve"] / 1e3],
    }).style.format(precision=3), hide_index=True, width="stretch")
    st.caption("Entropy here assumes water 4 K warmer than the refrigerant in the evaporator and 4 K colder in the condenser.")
    H("Cycle challenges", "cf-chal")
    ch = [("Deliver 3,000 kW of cooling with a COP of 7.0 or more", Q_kW >= 2999 and cyc.cop >= 7.0, f"COP {cyc.cop:.2f}"),
          ("Deliver 3,000 kW with 350 kW of compressor power or less", Q_kW >= 2999 and W_kW <= 350, f"{W_kW:,.0f} kW"),
          ("Reach 70 % of the Carnot COP with a low-GWP refrigerant and a compressor efficiency of 0.85 or less",
           fl != "R134a" and cyc.second_law_eff >= 0.70 and eta <= 0.85, f"{100 * cyc.second_law_eff:.0f} % of Carnot")]
    for text, ok, now in ch:
        card(f'{text}<span class="cf-badge" style="color:{"#8FB39A" if ok else "#8A929C"}">{"met" if ok else "not yet"} · {now}</span>')
    T.tour("lab", T.LAB, FORCE)

# ---------------------------------------------------------------- COMPARE
elif view == "Compare":
    st.markdown("### Compare two plans")
    st.caption("Two plants on the same day. The table shows what changed and by how much.")
    with st.container(key="cf_step1"):
        st.markdown(step(1, "Choose the scenario", "Both plans face exactly the same day."), unsafe_allow_html=True)
        c = st.columns(3)
        climate = c[0].selectbox(":material/location_on: Site and weather", list(CLIMATES), format_func=lambda k: CLIMATES[k].label, key="abc")
        workload = c[1].selectbox(":material/memory: Workload", list(WORKLOADS), format_func=lambda k: WORKLOADS[k].label, key="abw")
        tariff = c[2].selectbox(":material/payments: Electricity price", list(TARIFFS), format_func=lambda k: TARIFFS[k].label, key="abt")
    with st.container(key="cf_planA"):
        st.markdown(step(2, "Set the two plants", "Change one thing in Plan B to see what that one thing does."), unsafe_allow_html=True)
        H("Plan A")
        va = settings_toolbar("A")
        H("Plan B")
        vb = settings_toolbar("B", defaults=PRESETS["Warm water"])
    A, B = run_day(freeze(va), climate, workload, tariff), run_day(freeze(vb), climate, workload, tariff)
    st.markdown(step(3, "See what the difference did", "Cause first, then each machine it touched, then the result."), unsafe_allow_html=True)
    fx = explain.effects(A, B, labels="Plan B differs from Plan A in ")
    if fx:
        st.markdown(explain.fx_html(fx, "cf-fx cf-fxcard"), unsafe_allow_html=True)
    else:
        card("The two plans are identical. Change something in Plan B.", "cf-note cf-fxcard")
    mean_on = lambda d, k, sc=1.0: float(np.nanmean(np.where(d.series["n_on"] > 0, d.series[k], np.nan)) * sc) if (d.series["n_on"] > 0).any() else float("nan")
    rows = [("Daily PUE", "pue", 3, ""), ("Chiller electrical COP", "cop_mean", 2, ""), ("Second-law efficiency of the cycle [%]", "eff2_mean", 1, "x100"),
            ("Cooling electricity [MWh]", "E_cool_MWh", 1, ""), ("Compressor electricity [MWh]", "E_comp_MWh", 1, ""),
            ("Heat rejected outdoors [MWh]", "E_rej_MWh", 1, ""), ("Cooling bill [$]", "cost_cooling", 0, ""),
            ("Peak at the racks [°C]", "T_inlet_max", 1, ""), ("Smallest margin to the limit [K]", "margin_T", 1, ""),
            ("Compute lost [%]", "compute_lost_pct", 2, ""), ("Make-up water [m³]", "water_m3", 0, ""),
            ("Free cooling [h]", "free_cooling_hours", 1, ""), ("Energy balance error [%]", "energy_balance_err_pct", 5, "")]
    tab = []
    for label, k, nd, sc in rows:
        a_, b_ = (A.metrics[k], B.metrics[k]) if not sc else (100 * A.metrics[k], 100 * B.metrics[k])
        tab.append((label, a_, b_, nd))
    for label, k, sc, nd in (("Evaporating pressure, mean [kPa]", "P_evap", 1e-3, 0), ("Condensing pressure, mean [kPa]", "P_cond", 1e-3, 0),
                             ("Evaporating temperature, mean [°C]", "T_evap", 1.0, 1), ("Condensing temperature, mean [°C]", "T_cond", 1.0, 1),
                             ("Refrigerant mass flow, mean [kg/s]", "m_ref", 1.0, 1), ("Chilled-water flow, mean [kg/s]", "m_chw", 1.0, 0)):
        tab.append((label, mean_on(A, k, sc), mean_on(B, k, sc), nd))
    fm = lambda v, nd: "off" if v != v else f"{v:,.{nd}f}"
    h = "<table class='cf-t'><tr><th>Quantity</th><th>Plan A</th><th>Plan B</th><th>B − A</th></tr>"
    for label, a_, b_, nd in tab:
        d = "" if (a_ != a_ or b_ != b_) else f"{b_ - a_:+,.{nd}f}"
        h += f"<tr><td>{label}</td><td class='n'>{fm(a_, nd)}</td><td class='n'>{fm(b_, nd)}</td><td class='n'>{d}</td></tr>"
    st.markdown(step(4, "Explore the numbers", "Every quantity for both plans, and B minus A."), unsafe_allow_html=True)
    card(h + "</table>", "cf-card cf-cmp")
    a, b = st.columns(2)
    a.plotly_chart(charts.ab_chart(A, B, "T_inlet", "At the racks [°C]"), width="stretch")
    b.plotly_chart(charts.ab_chart(A, B, "cop", "Chiller electrical COP"), width="stretch")
    a, b = st.columns(2)
    a.plotly_chart(charts.ab_chart(A, B, "P_cool", "Cooling electricity [MW]", 1e-6), width="stretch")
    b.plotly_chart(charts.ab_chart(A, B, "pue", "PUE"), width="stretch")
    T.tour("compare", T.COMPARE, FORCE)

# ---------------------------------------------------------------- PROOF
elif view == "Build a chiller":
    st.iframe(kids_html(*kids_data()), height=900)
    st.caption("The temperatures, pressures and bills in this game come from the same model as the rest of the site: one R-134a cycle "
               "and fifteen simulated days in Los Angeles, one for each water temperature.")
    T.tour("kids", T.KIDS, FORCE)

# ---------------------------------------------------------------- PROOF
else:
    st.markdown("### Proof")
    card("<b>Why the numbers can be trusted.</b> Every check on this page is recomputed by the model as you open it, and the same "
         f"checks run as {N_TESTS} automated tests. Nothing here is typed in by hand.", "cf-learn cf-proofintro")
    P = proof_data()
    H("1 · The cycle against a textbook", "cf-p1")
    st.write("Çengel and Boles, Example 11-1: ideal R-134a cycle, 0.14 to 0.8 MPa, 0.05 kg/s.")
    names = {"Q_L_kW": "Cooling, Q_L [kW]", "W_kW": "Compressor work, W [kW]", "Q_H_kW": "Heat rejected, Q_H [kW]", "COP": "COP"}
    st.dataframe(pd.DataFrame(P["tb"]).assign(quantity=lambda d: d["quantity"].map(names)).rename(columns={"error_pct": "difference [%]"}).style.format(precision=3),
                 hide_index=True, width="stretch")
    with st.expander("One cycle by hand, the way it is done from property tables"):
        w = P["we"]
        st.markdown(f"""R-134a, {w['T_evap_C']:.0f} °C evaporating, {w['T_cond_C']:.0f} °C condensing, η = {w['eta']:.2f}.
- State 1: h₁ = {w['h1']:.2f} kJ/kg, s₁ = {w['s1']:.4f} kJ/(kg·K)
- Isentropic outlet: h₂ₛ = {w['h2s']:.2f} kJ/kg; actual h₂ = h₁ + (h₂ₛ − h₁)/η = {w['h2']:.2f} kJ/kg
- State 3 and valve: h₃ = h₄ = {w['h3']:.2f} kJ/kg
- q_L = {w['q_evap']:.2f}, w = {w['w_comp']:.2f}, q_H = {w['q_cond']:.2f} kJ/kg
- COP = {w['cop']:.2f}; Carnot COP = {w['cop_carnot']:.2f}""")
    H("2 · The chiller against the industry standards")
    st.write("The compressor map was calibrated on seven rating points. These checks use data it was not fitted to. "
             "kW/ton is electricity per ton of cooling; lower is better.")
    mv = pd.DataFrame(P["mv"]["rows"])[["check", "source", "ref", "model", "ok"]]
    mv.columns = ["check", "reference", "reference value", "model", "passes"]
    st.dataframe(mv.style.format(precision=3), hide_index=True, width="stretch")
    card("<b>One check does not pass, and it is left visible.</b> The model gains more from warmer chilled water than "
         "the 1 to 2 % per °F rule of thumb. Savings from raising the water temperature should be read as an upper bound.", "cf-note")
    H("3 · First and second laws")
    law, ex = P["law"], P["ex"]
    c = st.columns(4)
    c[0].metric("Operating points tested", law["cases"])
    c[1].metric("Worst first-law error", f"{law['worst_first_law_err']:.0e}")
    c[2].metric("Second-law violations", len(law["violations"]))
    c[3].metric("Lost-work closure", f"{ex['closure']:.0e}")
    st.write("Where the compressor work goes at a typical operating point (W = W_reversible + T₀ ΣS_gen):")
    lw = {"reversible minimum": ex["W_rev"], **ex["lost_work"]}
    st.dataframe(pd.DataFrame({"": list(lw), "kW per MW of cooling": [v / 1e3 for v in lw.values()],
                               "share of work [%]": [100 * v / ex["W"] for v in lw.values()]}).style.format(precision=1),
                 hide_index=True, width="stretch")
    H("4 · Conservation in the plant, recomputed from flows and temperatures")
    au = pd.DataFrame(P["audit"])[["balance", "kind", "lhs", "rhs", "unit", "rel_err"]]
    au.columns = ["balance", "kind", "left side", "right side", "unit", "relative error"]
    st.dataframe(au.style.format({"left side": "{:,.4g}", "right side": "{:,.4g}", "relative error": "{:.1e}"}), hide_index=True, width="stretch")
    H("5 · Whole-day energy and mass balances")
    eb = pd.DataFrame(P["eb"]); eb.columns = ["day", "energy balance error [%]", "tower water balance error [%]", "PUE", "chiller COP"]
    st.dataframe(eb.style.format({"energy balance error [%]": "{:.1e}", "tower water balance error [%]": "{:.1e}", "PUE": "{:.3f}", "chiller COP": "{:.1f}"}, na_rep="off"),
                 hide_index=True, width="stretch")
    c = st.columns(3)
    c[0].metric("Storage tank mass balance error", f"{P['tank']['tank_mass_err_pct']:.1e} %")
    c[1].metric("Energy balance, correct ledger", f"{P['neg']['correct_err_pct']:.1e} %")
    c[2].metric("Same balance with pump heat left out", f"{P['neg']['without_pump_heat_err_pct']:.1f} %", "the check can fail", delta_color="off")
    H("6 · Time step")
    ts = pd.DataFrame(P["ts"])[["dt", "T_inlet_max", "compute_lost_MWh", "err"]]
    ts.columns = ["time step [s]", "peak inlet [°C]", "compute lost [MWh]", "error vs finest step [MWh]"]
    st.dataframe(ts.style.format({"peak inlet [°C]": "{:.3f}", "compute lost [MWh]": "{:.4f}", "error vs finest step [MWh]": "{:.1e}"}), hide_index=True, width="stretch")
    st.caption("The app uses 30 s. Forward Euler; at 120 s the step is too coarse for the 5-minute control loop.")
    H("7 · How each device is modeled")
    st.dataframe(pd.DataFrame([dict(device=k, treatment="steady-state steady-flow" if v[0] == "SSSF" else "transient control volume",
                                    balance=v[1]) for k, v in DEVICES.items()]), hide_index=True, width="stretch")
    T.tour("proof", T.PROOF, FORCE)
