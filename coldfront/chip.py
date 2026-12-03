"""
chip.py - Cooling one GPU. A chain of thermal resistances from the silicon to
the coolant, so that

    T_junction = T_coolant_in + Q * (R_jc + R_tim + R_base + R_spread + R_sink)

  R_jc      junction to case, a property of the chip package (given)
  R_tim     thermal interface material: Fourier's law, R = t / (k A)
  R_base    conduction through the base plate: R = t / (k A)
  R_spread  heat spreading from the small chip into a larger base (Lee et al., 1995)
  R_sink    convection to the air or the liquid, referred to its inlet temperature

Air heat sinks: plate fins, forced flow. Nusselt number from the composite
model of Teertstra et al. (1999) for parallel-plate channels, which is already
referred to the inlet air temperature. Fin efficiency tanh(mH)/(mH).
Cold plates: copper microchannels. Laminar Nusselt number and friction
constant from the Shah and London (1978) fits for rectangular ducts, Gnielinski
in turbulent flow, and an effectiveness-NTU balance for the coolant warming up.
Pressure drops use Darcy-Weisbach (hydraulics.py); fan or pump power = V dP / eta.

Assumptions that are not computed: R_jc, the TIM, the vapor chamber's
effective conductivity and the heat-pipe resistance (see the constants).
"""

import math
from dataclasses import dataclass, replace

from .hydraulics import liquid, darcy_weisbach, friction_factor, reynolds, RE_LAMINAR, LIQUID_NAMES

K_METAL = {"aluminium": 205.0, "copper": 398.0}      # W/(m K)
K_VAPOR_CHAMBER = 4000.0     # W/(m K), effective in-plane conductivity (about 10 x copper; assumption)
R_HEAT_PIPES = 0.012         # K/W, six 6 mm heat pipes in parallel from base to fin stack (assumption)
AIR = dict(rho=1.13, cp=1007.0, mu=1.9e-5, k=0.0268, Pr=0.71)          # dry air near 40 C, 1 atm
FAN_EFF, PUMP_EFF = 0.30, 0.50                                           # small fan / small pump, wire to fluid

METHODS = {
    "air_al": "Air: aluminium heat sink",
    "air_cu": "Air: copper heat sink",
    "air_vc": "Air: copper heat sink on a vapor chamber",
    "air_hp": "Air: heat-pipe tower",
    "liquid": "Liquid: direct-to-chip cold plate",
}


@dataclass(frozen=True)
class Chip:
    Q: float = 500.0             # W of heat
    side: float = 0.030          # m, the die is side x side
    R_jc: float = 0.030          # K/W, junction to case
    tim_t: float = 50e-6         # m, thermal interface thickness
    tim_k: float = 6.0           # W/(m K)
    T_max: float = 85.0          # C, highest junction temperature allowed
    space: tuple = (0.090, 0.110, 0.055)   # m: width, length along the flow, height available

    @property
    def area(self):
        return self.side ** 2


def spreading_resistance(k, t, A_source, A_plate, R0):
    """Lee, Song, Au and Moran (1995): extra resistance because heat has to
    spread from a small source into a larger plate of thickness t, cooled on
    the far side by a resistance R0."""
    if A_plate <= A_source:
        return 0.0
    a, b = math.sqrt(A_source / math.pi), math.sqrt(A_plate / math.pi)
    eps, tau = a / b, t / b
    Bi = 1.0 / (math.pi * k * b * R0)
    lam = math.pi + 1.0 / (math.sqrt(math.pi) * eps)
    phi = (math.tanh(lam * tau) + lam / Bi) / (1.0 + lam / Bi * math.tanh(lam * tau))
    psi = eps * tau / math.sqrt(math.pi) + 0.5 * (1 - eps) ** 1.5 * phi
    R_total = psi / (k * a * math.sqrt(math.pi))          # spreading + one-dimensional conduction
    return max(0.0, R_total - t / (k * A_plate))


def air_sink(chip, method, airflow_m3h):
    """Plate-fin heat sink in a ducted air stream."""
    W, L, H_space = chip.space
    tall = method == "air_hp"
    if tall:                                   # heat pipes carry the heat up to a larger fin stack
        W, L, H_fin, base_t = 0.120, 0.100, 0.110, 0.004
    else:
        base_t = 0.005
        H_fin = H_space - base_t
    k_fin = K_METAL["aluminium"] if method in ("air_al", "air_hp") else K_METAL["copper"]
    k_base = K_VAPOR_CHAMBER if method == "air_vc" else K_METAL["copper" if method != "air_al" else "aluminium"]
    t_fin, gap = 0.0005, 0.0015
    n_gap = int((W - t_fin) / (t_fin + gap))
    n_fin = n_gap + 1
    Vdot = airflow_m3h / 3600.0
    V = Vdot / (n_gap * gap * H_fin)
    Re_b = reynolds(AIR["rho"], V, gap, AIR["mu"])
    Re_s = Re_b * gap / L
    Nu = ((Re_s * AIR["Pr"] / 2) ** -3
          + (0.664 * math.sqrt(Re_s) * AIR["Pr"] ** (1 / 3) * math.sqrt(1 + 3.65 / math.sqrt(Re_s))) ** -3) ** (-1 / 3)
    h = Nu * AIR["k"] / gap
    # a fin conducts over its full height from the base; in a tower, only half the pitch between heat pipes
    mH = math.sqrt(2 * h / (k_fin * t_fin)) * (0.012 if tall else H_fin)
    eta_fin = math.tanh(mH) / mH
    A_eff = eta_fin * 2 * n_fin * H_fin * L + n_gap * gap * L
    R_sink = 1.0 / (h * A_eff)
    A_plate = W * L if not tall else chip.area * 4
    R_spread = spreading_resistance(k_base, base_t, chip.area, A_plate, R_sink)
    R_base = base_t / (k_base * A_plate) + (R_HEAT_PIPES if tall else 0.0)
    dw = darcy_weisbach(AIR["rho"], AIR["mu"], V, 2 * gap, L, K=1.5, laminar_fRe=96.0)
    height = (H_fin + base_t + 0.040) if tall else (H_fin + base_t)
    return dict(R_sink=R_sink, R_spread=R_spread, R_base=R_base, h=h, Nu=Nu, Re=dw["Re"], regime=dw["regime"], f=dw["f"],
                V=V, dP=dw["dP"], power=Vdot * dw["dP"] / FAN_EFF, eta_fin=eta_fin, height=height,
                T_out=None, fluid="air", m_cp=AIR["rho"] * Vdot * AIR["cp"])


def cold_plate(chip, coolant, flow_lpm, T_in_C):
    """Copper microchannel cold plate over the die, plus the hoses that feed it."""
    p = liquid(coolant, T_in_C)
    wc, ww, hc, base_t = 0.0003, 0.0003, 0.003, 0.002        # channel width, wall, height, base
    L = W = chip.side
    n = int(W / (wc + ww))
    Vdot = flow_lpm / 60000.0
    V = Vdot / (n * wc * hc)
    Dh = 2 * wc * hc / (wc + hc)
    a = wc / hc
    Re = reynolds(p["rho"], V, Dh, p["mu"])
    fRe = 96 * (1 - 1.3553 * a + 1.9467 * a ** 2 - 1.7012 * a ** 3 + 0.9564 * a ** 4 - 0.2537 * a ** 5)
    if Re < RE_LAMINAR:
        Nu = 8.235 * (1 - 2.0421 * a + 3.0853 * a ** 2 - 2.4765 * a ** 3 + 1.0578 * a ** 4 - 0.1861 * a ** 5)
    else:
        f = friction_factor(Re)
        Nu = (f / 8) * (Re - 1000) * p["Pr"] / (1 + 12.7 * math.sqrt(f / 8) * (p["Pr"] ** (2 / 3) - 1))    # Gnielinski
    h = Nu * p["k"] / Dh
    mH = math.sqrt(2 * h / (K_METAL["copper"] * ww)) * hc
    eta_fin = math.tanh(mH) / mH
    A_eff = n * (2 * hc * eta_fin + wc) * L
    m_cp = p["rho"] * Vdot * p["cp"]
    ntu = h * A_eff / m_cp
    R_sink = 1.0 / (m_cp * (1 - math.exp(-ntu)))             # referred to the coolant inlet temperature
    plate = darcy_weisbach(p["rho"], p["mu"], V, Dh, L, K=1.5, laminar_fRe=fRe)
    D_hose = 0.008                                           # 3 m of 8 mm hose, two quick-disconnects, bends
    V_hose = Vdot / (math.pi * D_hose ** 2 / 4)
    hose = darcy_weisbach(p["rho"], p["mu"], V_hose, D_hose, 3.0, K=6.0)
    dP = plate["dP"] + hose["dP"]
    return dict(R_sink=R_sink, R_spread=0.0, R_base=base_t / (K_METAL["copper"] * chip.area), h=h, Nu=Nu, Re=Re,
                regime=plate["regime"], f=plate["f"], V=V, dP=dP, dP_plate=plate["dP"], dP_hose=hose["dP"],
                Re_hose=hose["Re"], power=Vdot * dP / PUMP_EFF, eta_fin=eta_fin, height=0.020,
                T_out=T_in_C + chip.Q / m_cp, fluid=LIQUID_NAMES[coolant], m_cp=m_cp)


def design(chip=Chip(), method="liquid", airflow_m3h=100.0, coolant="water", flow_lpm=1.5, T_supply_C=32.0,
           T_air_C=35.0):
    """Solve one cooling design. Returns the resistance chain, the junction
    temperature and what it costs to run."""
    liquid_cooled = method == "liquid"
    r = cold_plate(chip, coolant, flow_lpm, T_supply_C) if liquid_cooled else air_sink(chip, method, airflow_m3h)
    T_in = T_supply_C if liquid_cooled else T_air_C
    R_tim = chip.tim_t / (chip.tim_k * chip.area)
    chain = [("Junction to case", chip.R_jc), ("Thermal interface", R_tim), ("Base plate", r["R_base"]),
             ("Spreading", r["R_spread"]), ("Convection to the " + ("coolant" if liquid_cooled else "air"), r["R_sink"])]
    R_total = sum(x for _, x in chain)
    T_j = T_in + chip.Q * R_total
    return dict(r, method=method, chain=chain, R_total=R_total, T_in=T_in, T_junction=T_j, Q=chip.Q,
                T_out=r["T_out"] if liquid_cooled else T_in + chip.Q / r["m_cp"],
                margin=chip.T_max - T_j, fits=r["height"] <= chip.space[2] + 1e-9,
                height_over_mm=max(0.0, (r["height"] - chip.space[2]) * 1000), liquid=liquid_cooled)


def compare(chip=Chip(), **kw):
    """Every method at the same settings: the comparison table."""
    return {m: design(chip, m, **kw) for m in METHODS}


def rack_rise(coolant="water", flow_lpm=1.5, T_supply_C=34.0, chip=Chip()):
    """K from the coolant entering a cold plate to the GPU junction (used by the plant model)."""
    return design(chip, "liquid", coolant=coolant, flow_lpm=flow_lpm, T_supply_C=T_supply_C)["T_junction"] - T_supply_C
