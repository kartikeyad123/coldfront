"""
hydraulics.py - Pressure drop in pipes and channels, and the liquids that flow in them.

Darcy-Weisbach:   dP = f (L / D) (rho V^2 / 2)  +  sum(K) (rho V^2 / 2)
  f  Darcy friction factor: 64/Re in laminar flow (Re < 2300), Haaland's
     explicit fit of the Colebrook equation in turbulent flow
  K  minor-loss coefficients of bends, valves, fittings and quick-disconnects
Reynolds number:  Re = rho V D / mu   (inertia over viscous forces)

Liquids: water, and a 30 % propylene-glycol / water mix (the usual antifreeze
in loops that run outdoors). Properties come from CoolProp's incompressible
tables, so nothing here is typed in by hand.
"""

import math
from functools import lru_cache

import CoolProp.CoolProp as CP

C2K = 273.15
RE_LAMINAR = 2300.0
GLYCOL_PCT = 30
LIQUIDS = {"water": "Water", "glycol": f"INCOMP::MPG[{GLYCOL_PCT / 100:.2f}]"}
LIQUID_NAMES = {"water": "Water", "glycol": f"{GLYCOL_PCT} % propylene glycol"}


@lru_cache(maxsize=None)
def liquid(name, T_C):
    """Density, specific heat, viscosity, conductivity and Prandtl number at T_C and 2 bar."""
    f, T, P = LIQUIDS[name], round(T_C, 1) + C2K, 2e5
    rho, cp = CP.PropsSI("D", "T", T, "P", P, f), CP.PropsSI("C", "T", T, "P", P, f)
    mu, k = CP.PropsSI("V", "T", T, "P", P, f), CP.PropsSI("L", "T", T, "P", P, f)
    return dict(rho=rho, cp=cp, mu=mu, k=k, Pr=mu * cp / k)


@lru_cache(maxsize=None)
def freezing_point_C(name):
    """Temperature at which the liquid starts to freeze, C."""
    if name == "water":
        return 0.0
    return CP.PropsSI("T_freeze", "T", 300.0, "P", 2e5, LIQUIDS[name]) - C2K


def reynolds(rho, V, D, mu):
    return rho * V * D / mu


def friction_factor(Re, rel_rough=0.0, laminar_fRe=64.0):
    """Darcy friction factor. laminar_fRe is 64 for a round pipe; other ducts
    pass their own constant (96 between parallel plates)."""
    if Re <= 0:
        return 0.0
    if Re < RE_LAMINAR:
        return laminar_fRe / Re
    return (-1.8 * math.log10((rel_rough / 3.7) ** 1.11 + 6.9 / Re)) ** -2       # Haaland (1983)


def darcy_weisbach(rho, mu, V, D, L, K=0.0, rel_rough=0.0, laminar_fRe=64.0):
    """Pressure drop (Pa) of flow at speed V in a duct of hydraulic diameter D
    and length L, with minor losses K. Returns dict(dP, Re, f, regime)."""
    Re = reynolds(rho, V, D, mu)
    f = friction_factor(Re, rel_rough, laminar_fRe)
    q = 0.5 * rho * V * V
    return dict(dP=(f * L / D + K) * q, dP_friction=f * L / D * q, dP_minor=K * q, Re=Re, f=f,
                regime="laminar" if Re < RE_LAMINAR else "turbulent")


def pipe_drop(name, T_C, m_dot, D, L, K=0.0, rough=4.5e-5):
    """Darcy-Weisbach for a mass flow (kg/s) of a named liquid in a round steel pipe."""
    p = liquid(name, T_C)
    V = m_dot / (p["rho"] * math.pi * D * D / 4)
    return dict(darcy_weisbach(p["rho"], p["mu"], V, D, L, K, rough / D), V=V)


@lru_cache(maxsize=None)
def glycol_penalty(T_C=30.0, D=0.35, L=300.0, K=25.0, V_water=2.0):
    """What changing an outdoor loop from water to the glycol mix costs, for the
    same heat carried at the same temperature rise in the same pipes.
    Returns (mass-flow ratio, pressure-drop ratio, pump-power ratio), each glycol / water.
    The loop is a representative main: 300 m of 350 mm steel pipe at 2 m/s with K = 25."""
    w, g = liquid("water", T_C), liquid("glycol", T_C)
    m_w = w["rho"] * V_water * math.pi * D * D / 4
    m_g = m_w * w["cp"] / g["cp"]                     # same heat, same rise: m cp is fixed
    a, b = pipe_drop("water", T_C, m_w, D, L, K), pipe_drop("glycol", T_C, m_g, D, L, K)
    flow, head = m_g / m_w, b["dP"] / a["dP"]
    return flow, head, flow * head * w["rho"] / g["rho"]      # power = m dP / rho
