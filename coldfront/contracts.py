"""
contracts.py - Game mechanics. Each work order is a shift at a client's site:
fixed weather, workload and prices, some locked equipment, and a fixed,
repeatable timeline of events. The day pauses at each event so the operator can
react. Grades come only from engineering margins (how far each result is from
its limit), never from arbitrary points.
"""

from dataclasses import dataclass, field, replace

from .scenarios import Event
from .plant import PlantSettings
from .day import simulate_plan
from . import chip as chip_model


@dataclass(frozen=True)
class Target:
    metric: str
    limit: float
    label: str
    unit: str
    kind: str = "safety"        # 'safety' (must hold) or 'efficiency'
    a_level: float = None       # efficiency targets: beat this for grade A
    nd: int = 1


@dataclass(frozen=True)
class WorkOrder:
    key: str
    number: str
    title: str
    client: str
    brief: str
    climate: str
    workload: str
    tariff: str = "retail"
    locks: dict = field(default_factory=dict)       # settings the operator cannot change
    limits: dict = field(default_factory=dict)      # settings with a narrower allowed range: key -> (low, high)
    start: dict = field(default_factory=dict)       # how the plant is set when the shift begins
    events: tuple = ()
    targets: tuple = ()
    teaches: str = ""
    hint: str = ""
    lesson: str = ""                                # shown after the shift: the physics behind a good answer
    guide: tuple = ()                               # tutorial steps (work order 01 only)
    lever: str = ""                                 # the control this problem is about
    passing: tuple = ()                             # reference play that just passes (grade B or better)
    solution: tuple = ()                            # reference play that earns an A: changes at each stage
    kind: str = "day"                               # 'day' = run the plant for 24 h; 'bench' = design the cooling of one GPU
    bench: dict = field(default_factory=dict)       # bench missions: the chip, the space and the site limits
    purpose: str = ""                               # one line: what this mission is for
    question: str = ""                              # the mission as one question
    answer: str = ""                                # the answer in one sentence

    @property
    def pauses(self):
        return [e.t for e in self.events if e.pause]


DESIGN_KEYS = ("trains", "train_pct", "loop_fluid")
INLET = Target("T_inlet_max", 27.0, "Peak server inlet", "°C")
COMPUTE = Target("compute_lost_pct", 0.0, "Compute lost", "%", nd=2)

# Tuned numbers for every problem set (written by tools/tune_orders.py from model runs).
# Each mission has three sets: same problem, different numbers.
from .order_numbers import NUMBERS   # noqa: E402
SETS = ("A", "B", "C")


def _eff(metric, label, unit, n, nd):
    return Target(metric, n["limit"], label, unit, "efficiency", n["a"], nd)


def _first_shift(i):
    climate, client = (("la_typical", "AI lab, Los Angeles"), ("la_hot", "AI lab, Los Angeles"),
                       ("chicago_s", "Trading firm, Chicago"))[i]
    n = NUMBERS["first_shift"][i]
    return WorkOrder(
        "first_shift", "01", "First Shift", client,
        f"A normal day. Keep every server inlet at or below 27 °C and bring the day's PUE down to {n['limit']:.3f}.",
        climate, "inference", locks=dict(rack_cooling="air"),
        targets=(INLET, COMPUTE, _eff("pue", "Daily PUE", "", n, 3)),
        teaches="The lift: warmer chilled water means less compressor work.",
        lever="Chilled-water temperature",
        hint="Colder water is not safer, only more expensive. Raise the chilled-water supply and watch the chiller COP.",
        lesson="Raising the chilled-water temperature raises the evaporating temperature. The lift (condensing minus "
               "evaporating temperature) shrinks, and the COP is bounded by T_L / (T_H - T_L), so the compressors "
               "do less work for the same cooling. The limit is the 27 °C server inlet: the racks receive the "
               "water plus 8 K.",
        passing=(dict(T_chws_C=14.0),), solution=(dict(T_chws_C=17.0),),
        guide=("Press <b>Start mission</b>. The day runs with the settings as they are.",
               "Read the result. The servers were safe, but the PUE missed its target.",
               "Open <b>Chilled water</b> and raise the supply temperature to about 17 °C. Run the shift again.",
               "Click a chiller in the drawing to see its cycle: evaporating temperature, lift and COP.") if i == 0 else ())


def _heatwave(i):
    hw, t0 = ((4.0, 11.0), (6.0, 10.0), (3.0, 12.0))[i]
    n = NUMBERS["heatwave"][i]
    return WorkOrder(
        "heatwave", "02", "Heatwave", "Hyperscaler, Phoenix campus",
        f"A 43 °C day, and a heatwave is coming. The city allows {n['permit']:.0f} m³ of water today; the cooling "
        f"tower alone would use about {n['tower_all']:.0f}. The client's air handlers need chilled water at 12 °C or "
        f"colder. Lose no compute and hold the day's PUE at {n['limit']:.3f} or better.",
        "phoenix", "inference", locks=dict(rack_cooling="air"), limits=dict(T_chws_C=(6.0, 12.0)),
        events=(Event(t0, "heat", hw, 19.0, f"Heatwave: +{hw:.0f} °C until 19:00",
                      f"The afternoon will be {hw:.0f} °C hotter than forecast. A dry cooler works against this air "
                      "temperature. A tower works against the wet-bulb temperature, which is far lower in the desert, "
                      "but it spends water."),),
        targets=(Target("water_m3", n["permit"], "Water used", "m³", nd=0), INLET, COMPUTE,
                 _eff("pue", "Daily PUE", "", n, 3)),
        teaches="Water against energy: spend the water in the hours where it saves the most work.",
        lever="Heat rejection, switched during the day",
        hint="You have water for about half a day of tower. The dry cooler costs least when the air is coolest.",
        lesson="A dry cooler rejects heat to the dry-bulb air; a tower rejects it toward the wet-bulb temperature by "
               "evaporating water. The gap between the two is largest in the hot afternoon, so that is where each "
               "cubic metre of water saves the most compressor work. Run dry at night, then switch to the tower "
               "for the heat. A larger water temperature rise trims the pumping power as well.",
        passing=(dict(rejection="dry"), dict(rejection="tower")),
        solution=(dict(rejection="dry", T_chws_C=12.0, dT_chw=10.0), dict(rejection="tower")))


def _chiller_down(i):
    climate, client, Tsol = (("la_typical", "AI lab, Los Angeles", 17.0), ("denver", "AI lab, Denver", 17.0),
                             ("la_hot", "AI lab, Los Angeles", 19.0))[i]
    n = NUMBERS["chiller_down"][i]
    return WorkOrder(
        "chiller_down", "03", "Chiller Down at 1:30 a.m.", client,
        "A 4.5 MW training run starts at 02:00. Get through the night with no time above 27 °C and no GPU throttling.",
        climate, "training", locks=dict(rack_cooling="air"),
        events=(Event(1.5, "trip", 1, 24.0, "Chiller 4 has tripped",
                      "Three chillers are left: 9 MW of cooling. In 30 minutes the training run takes the hall to "
                      "11.5 MW. Find 2.5 MW of cooling from somewhere else."),),
        targets=(Target("minutes_over_limit", 0.0, "Time above 27 °C", "min", nd=0), COMPUTE,
                 _eff("pue", "Daily PUE", "", n, 3)),
        teaches="Capacity and free cooling: the night air can carry part of the load.",
        lever="Free cooling, by warming the water at the right moment",
        hint="The night is cool. Free cooling starts when the tower water is colder than the return water.",
        lesson=f"With one chiller gone the plant is 2.5 MW short. Raising the chilled-water temperature to about "
               f"{Tsol:.0f} °C makes the return water warmer than the tower water at night, so the free-cooling "
               "exchanger carries the difference. Go too warm and the racks (water plus 8 K) pass 27 °C.",
        passing=({}, dict(T_chws_C=Tsol)), solution=({}, dict(T_chws_C=Tsol)))


def _price_spike(i):
    mult, tank = ((3.0, 40.0), (4.0, 30.0), (2.5, 50.0))[i]
    n = NUMBERS["price_spike"][i]
    return WorkOrder(
        "price_spike", "04", "Price Spike", "Grid-aware startup, Los Angeles",
        f"Power costs $85/MWh at night, $95 by day and $150 from 16:00 to 21:00. The plant has a {tank:.0f} MWh "
        f"chilled-water tank, nearly empty. The chilled-water settings are fixed. Keep the day's cooling bill at "
        f"${n['limit']:,.0f} or less.",
        "la_typical", "inference",
        locks=dict(tank=True, tank_MWh=tank, tank_rate_MW=5.0, tank_soc0=0.05, T_chws_C=10.0, dT_chw=6.0, rack_cooling="air"),
        start=dict(price_charge=60.0),
        events=(Event(12.0, "notice", 0.0, 16.0, f"Grid alert: prices ×{mult:g} from 16:00 to 21:00",
                      f"The grid operator has called a shortage for this evening: {mult:g} times the normal evening "
                      "price. Cold water already in the tank can be spent then."),
                Event(16.0, "price", mult, 21.0, "Price spike", f"Prices are {mult:g} times normal until 21:00.", pause=False)),
        targets=(INLET, COMPUTE, _eff("cost_cooling", "Cooling bill", "$", n, 0)),
        teaches="The storage tank as a transient system: charge when cheap, discharge when dear.",
        lever="Storage tank: when it charges",
        hint="The tank only charges when the price is at or below its charge threshold. When is power cheapest?",
        lesson="The tank is a control volume whose cold-water mass changes with time. It charges whenever the price "
               "is at or below the charge threshold. Set at $85, it fills overnight on the cheapest power and "
               "the chillers idle through the evening peak. Waiting for the noon alert still helps, but that water "
               "is made at $95, so the saving is smaller. Charging stops at 90 % chiller load to stay on the "
               "efficient side of the compressor map.",
        passing=({}, dict(price_charge=95.0)), solution=(dict(price_charge=85.0), {}))


def _not_a_drop(i):
    load, cap = ((1.0, 14.0), (1.5, 13.0), (0.5, 15.0))[i]
    n = NUMBERS["not_a_drop"][i]
    return WorkOrder(
        "not_a_drop", "05", "Not a Drop", "Sovereign AI cloud, Phoenix",
        f"The city has capped your water permit at zero, so the 43 °C day runs on dry coolers. The air handlers "
        f"need chilled water at {cap:.0f} °C or colder. Power costs $85/MWh at night and $95 by day. Keep inlets at "
        f"or below 27 °C, lose no compute, and hold PUE at {n['limit']:.3f} or better.",
        "phoenix", "inference", locks=dict(rejection="dry", tank_soc0=0.05, rack_cooling="air"), limits=dict(T_chws_C=(6.0, cap)),
        events=(Event(14.0, "load", load, 20.0, f"Customer launch: +{load:g} MW until 20:00",
                      f"A customer has launched a model. The hall draws {load:g} MW more through the hottest hours."),),
        targets=(Target("wue_L_per_kWh", 0.0, "Water use", "L/kWh", nd=2), INLET, COMPUTE,
                 _eff("pue", "Daily PUE", "", n, 3)),
        teaches="Make the cold when the lift is small: night air, less flow, stored cooling.",
        lever="Water temperature rise and a night-charged tank",
        hint="Desert nights are about 12 °C cooler than the afternoons. Cold water made at night takes less compressor work.",
        lesson="Without evaporation the heat sink is the outdoor air plus 10 K, so the afternoon lift is large and "
               "the COP is low. Three things add up: the warmest water the air handlers allow, a larger water "
               "temperature rise (less flow, so less pump work), and a tank that charges on cool night air "
               "(charge at $85) and discharges through the day (discharge at $95).",
        passing=(dict(T_chws_C=cap, dT_chw=10.0),),
        solution=(dict(T_chws_C=cap, dT_chw=10.0, tank=True, tank_MWh=60.0, tank_rate_MW=4.0, price_charge=85.0,
                       price_discharge=95.0),))


JUNCTION = Target("T_junction_max", 85.0, "Peak GPU junction", "°C")


def _blackwell(i):
    climate, client = (("phoenix", "Neocloud, Phoenix"), ("la_hot", "Neocloud, Los Angeles"),
                       ("chicago_s", "Neocloud, Chicago"))[i]
    n = NUMBERS["blackwell"][i]
    return WorkOrder(
        "blackwell", "06", "Direct to Chip", client,
        f"The hall now holds liquid-cooled GPU racks (about 130 kW each). Coolant flows through a cold plate on every GPU "
        f"and gives its heat to a warm-water loop. Keep the coolant to the cold plates within 40 °C and every GPU junction "
        f"within 85 °C, lose no compute, use no more than 1 MWh of compressor electricity and reach a PUE of {n['limit']:.3f}.",
        climate, "inference", locks=dict(rack_cooling="liquid", rejection="tower"),
        events=(Event(13.0, "trip", 2, 24.0, "Two chillers have tripped",
                      "A power-quality fault has taken two chillers offline at the hottest hour. Six megawatts "
                      "of chiller capacity are left for an 8 MW hall."),),
        targets=(Target("T_inlet_max", 40.0, "Peak coolant to cold plates", "°C"), JUNCTION, COMPUTE,
                 Target("E_comp_MWh", 1.0, "Compressor electricity", "MWh", "efficiency", 0.1, 2),
                 _eff("pue", "Daily PUE", "", n, 3)),
        teaches="Direct-to-chip cooling with a warm-water loop removes the refrigeration cycle.",
        purpose="Show why liquid on the chip lets the whole plant run warm, with the compressors off.",
        lever="Warm-water loop temperature, far above the air-cooled range",
        hint="A cold plate has so little thermal resistance that 40 °C coolant still keeps the GPU under 85 °C. "
             "How warm can the water loop be?",
        lesson="A cold plate puts liquid a few millimetres from the silicon, so the resistance from junction to coolant is "
               "small: the GPU sits only about 34 K above its coolant. The water loop can therefore be warmer than the "
               "tower water even on the hottest day. Free cooling then carries the whole load, the compressors stop, and "
               "losing two chillers no longer matters. The cold plates receive the loop water plus 4 K, so stay at or below 36 °C.",
        passing=(dict(T_chws_C=30.0),), solution=(dict(T_chws_C=30.0),))


def _triple_loop(i):
    climate, client, work, hour = (("chicago_w", "Research lab, Chicago", "inference", 14.0),
                                   ("denver", "Research lab, Denver", "inference", 15.0),
                                   ("chicago_w", "Research lab, Chicago", "training", 3.0))[i]
    n = NUMBERS.get("triple_loop", [dict(limit=9.0, a=9.0, cap=200, cap_a=200, peak=80)] * 3)[i]
    cold = climate == "chicago_w"
    fluid = "glycol" if cold else "water"
    big = n["cap_a"] >= 150
    return WorkOrder(
        "triple_loop", "07", "Three Loops", client,
        f"Design the cooling the way a nuclear plant does: independent loops that share nothing, so one failure cannot "
        f"stop the cooling. One loop will fail today. Peak heat is {n['peak']:.0f} % of the plant's design capacity. "
        f"Lose no compute, keep every GPU junction within 85 °C, install no more than {n['cap']:.0f} % capacity in total"
        + (", keep the outdoor loop from freezing" if cold else "") + f" and reach a PUE of {n['limit']:.3f}.",
        climate, work, locks=dict(rack_cooling="liquid", rejection="dry"), start=dict(T_chws_C=30.0),
        events=(Event(hour, "train", 1, 24.0, "A cooling loop has lost its pump",
                      "The pump on one loop has seized. Its isolation valves closed automatically and the fault was "
                      "detected in seconds. Any other loops you built are untouched, because they share no pump, "
                      "no heat exchanger and no cooler with it. Hardware cannot be added now."),),
        targets=(COMPUTE, JUNCTION, Target("freeze_K", 0.0, "Freezing risk in the outdoor loop", "K"),
                 Target("installed_pct", n["cap"], "Installed loop capacity", "%", "efficiency", n["cap_a"], 0),
                 _eff("pue", "Daily PUE", "", n, 3)),
        teaches="Redundancy: N + 1 independent loops survive any single failure.",
        purpose="Show how to build a plant that keeps cooling when a part of it fails.",
        lever="Number and size of independent cooling loops",
        hint="With one loop out, the loops that remain must still carry the peak heat: (N − 1) × size ≥ peak. "
             + ("The coldest air today is below 0 °C. " if cold else "It never freezes here, and glycol costs pump power. ")
             + "A wider temperature rise needs less flow.",
        lesson="A single loop is a single point of failure: lose its pump and all cooling stops. Split the plant into "
               f"independent loops and size them so that the loops left after one failure still carry the peak "
               f"({n['peak']:.0f} % of design here). That is N + 1 redundancy. Three smaller loops do it with less "
               "installed capacity than two large ones. "
               + ("Outdoor pipes filled with water would freeze, so the heat-rejection loop needs glycol. Glycol is thicker and "
                  "holds less heat per kilogram, so the same heat needs more flow and more pump power (Darcy-Weisbach). "
                  if cold else "Glycol is only for freezing sites: it is thicker and holds less heat, so it costs pump power. ")
               + "A wider temperature rise wins that power back.",
        passing=(dict(trains=3 if not big else 2, train_pct=50.0 if not big else 100.0, loop_fluid=fluid),),
        solution=(dict(trains=3, train_pct=float(n["cap_a"]) / 3, loop_fluid=fluid, dT_chw=10.0, T_chws_C=36.0),))


BENCH_START = dict(method="air_al", airflow_m3h=100.0, coolant="water", flow_lpm=1.5, T_supply_C=25.0)


def _gpu500(i):
    T_max, T_free, T_air, coolant, client = ((85.0, 40.0, 30.0, None, "Chip maker, Santa Clara"),
                                             (85.0, 38.0, 30.0, "glycol", "Chip maker, Austin"),
                                             (80.0, 36.0, 27.0, None, "Chip maker, Taipei"))[i]
    n = NUMBERS.get("gpu500", [dict(limit=9e9, a=9e9, flow=1.0)] * 3)[i]
    locks = dict(coolant=coolant) if coolant else {}
    return WorkOrder(
        "gpu500", "08", "The 500 W GPU", client,
        f"One GPU makes 500 W of heat on a die 30 mm square. Keep its junction at or below {T_max:.0f} °C inside a 2U server "
        f"(55 mm of height). The site can make {T_free:.0f} °C coolant with no compressor, or {T_air:.0f} °C air with chillers. "
        f"Spend no more than {n['limit']:.0f} W of fan or pump power per 1,000 GPUs."
        + (" This site's coolant loops are filled with a propylene-glycol mix." if coolant else ""),
        "la_typical", "inference", locks=locks, start=dict(BENCH_START, **locks),
        targets=(Target("T_junction", T_max, "GPU junction temperature", "°C"),
                 Target("height_over_mm", 0.0, "Height over the space available", "mm", nd=0),
                 Target("chiller_K", 0.0, "Colder than free cooling can make", "K", "efficiency"),
                 Target("power_per_1000", n["limit"], "Fan or pump power per 1,000 GPUs", "W", "efficiency", n["a"], 0)),
        teaches="Thermal resistance: T_junction = T_coolant + Q × R. Liquid on the chip has the smallest R.",
        purpose="Show, on one chip, why AI data centers are moving from air to liquid.",
        lever="Cooling method, then just enough coolant flow",
        hint="Compare the methods first. Then set the coolant as warm as the site can make without a compressor, "
             "and turn the flow down until the junction is just inside its limit.",
        lesson="Heat leaves the silicon through a chain of resistances, and the junction sits Q × R above the coolant. "
               "Air has a low heat-transfer coefficient, so even a copper sink on a vapor chamber needs a lot of fan power, "
               "and the hall air has to be made with chillers. A cold plate puts liquid millimetres from the die: the "
               "resistance falls so far that 40 °C coolant is cold enough, and the pump power is tiny. More flow than needed "
               "is wasted, because pump power grows with about the cube of the flow (Darcy-Weisbach).",
        kind="bench", bench=dict(T_max=T_max, T_free=T_free, T_air=T_air),
        passing=(dict(method="liquid", T_supply_C=T_free, flow_lpm=1.0),),
        solution=(dict(method="liquid", T_supply_C=T_free, flow_lpm=n["flow"]),))


_BUILD = dict(first_shift=_first_shift, heatwave=_heatwave, chiller_down=_chiller_down, price_spike=_price_spike,
              not_a_drop=_not_a_drop, blackwell=_blackwell, triple_loop=_triple_loop, gpu500=_gpu500)
# Every mission is one question with a one-sentence answer.
QA = dict(
    first_shift=("Does colder water keep servers safer, or does it only cost more?",
                 "It only costs more: the servers are safe up to 27 °C, and warmer water shrinks the lift the compressors work against."),
    heatwave=("With water for only part of the day, when should the plant spend it?",
              "In the hottest hours: a dry cooler is cheap in cool air, and the tower's wet-bulb advantage is biggest in the afternoon."),
    chiller_down=("A chiller fails before a heavy night run. How do three chillers do the work of four?",
                  "Warm the water: each chiller gains capacity and efficiency when the lift is smaller."),
    price_spike=("Evening prices triple. How do you cool the hall then without buying power then?",
                 "Make the cooling early: charge the storage tank in the cheap hours and discharge it in the expensive ones."),
    not_a_drop=("With no water at all on a 43 °C day, how do you keep the plant efficient?",
                "Raise the water temperature and its rise, and move chiller work to the cooler hours with the tank."),
    blackwell=("Why can liquid on the chip cool a GPU with warm water and no compressor?",
               "The resistance from chip to coolant is so small that 40 °C coolant is cold enough, and outdoor air can make that."),
    triple_loop=("How do you build a cooling plant that survives the failure of any one part?",
                 "Split it into independent loops and size them so the loops left after one failure still carry the peak: N + 1."),
    gpu500=("How would you cool a GPU that makes 500 W of heat?",
            "With a cold plate on the die, coolant as warm as the site can make for free, and just enough flow."))
VARIANTS = {k: [replace(f(i), question=QA[k][0], answer=QA[k][1]) for i in range(3)] for k, f in _BUILD.items()}
ORDERS = [v[0] for v in VARIANTS.values()]
WORK_ORDERS = {w.key: w for w in ORDERS}
CONTRACTS = WORK_ORDERS      # older name


def get_order(key, variant=0):
    """Problem set `variant` (0, 1, 2) of a work order."""
    return VARIANTS[key][variant % 3]


def plans_for(order: WorkOrder, steps):
    """Turn a list of 'what the operator changes at each stage' into full plans."""
    cur = dict(PlantSettings().__dict__)
    cur.update(order.start)
    out = []
    for k in range(len(order.pauses) + 1):
        cur = dict(cur, **(steps[k] if k < len(steps) else {}))
        cur.update(order.locks)
        out.append(PlantSettings(**cur))
    return out


def run_order(order: WorkOrder, plans, until=24.0, dt=30.0, breaks=None):
    """Run a work order. plans[0] is used from midnight; plans[k] takes over at
    the k-th event, or at breaks[k-1] when the operator changed the plant at times
    of their own (the control room). Locked settings are enforced on every plan."""
    plans = [replace(p, **order.locks, tank_cyclic=False) for p in plans]
    built = {k: getattr(plans[0], k) for k in DESIGN_KEYS}      # hardware cannot be changed once the shift has begun
    plans = [replace(p, **built) for p in plans]
    for k, (lo, hi) in order.limits.items():        # allowed range of a setting in this work order
        plans = [replace(p, **{k: min(hi, max(lo, getattr(p, k)))}) for p in plans]
    breaks = list(order.pauses[:len(plans) - 1]) if breaks is None else list(breaks)[:len(plans) - 1]
    return simulate_plan(plans, breaks, order.climate, order.workload, dt, order.tariff, order.events, until)


def evaluate(order: WorkOrder, metrics: dict):
    """Returns (grade, rows). margin > 0 means inside the limit.
      A  every target met and every efficiency target beats its A level
      B  every target met
      C  the safety targets hold but an efficiency target is missed
      D  a safety target is missed"""
    rows, safe, eff, top = [], True, True, True
    for t in order.targets:
        v = metrics[t.metric]
        met = v <= t.limit + 1e-9
        if t.kind == "safety":
            safe &= met
        else:
            eff &= met
            top &= (t.a_level is None) or v <= t.a_level + 1e-9
        rows.append(dict(target=t.label, unit=t.unit, limit=t.limit, achieved=v, margin=t.limit - v, met=met,
                         kind=t.kind, a_level=t.a_level, nd=t.nd))
    grade = "D" if not safe else "C" if not eff else "A" if top else "B"
    return grade, rows


def run_bench(order: WorkOrder, settings: dict):
    """Bench mission: solve the cooling of one GPU for the chosen design. Returns the metrics the
    targets use, plus the full design and the same settings applied to every method."""
    b = order.bench
    v = dict(BENCH_START, **order.start)
    v.update(settings or {})
    v.update(order.locks)
    c = chip_model.Chip(T_max=b["T_max"])
    kw = dict(airflow_m3h=v["airflow_m3h"], coolant=v["coolant"], flow_lpm=v["flow_lpm"], T_supply_C=v["T_supply_C"],
              T_air_C=b["T_air"])
    d = chip_model.design(c, v["method"], **kw)
    made_at = v["T_supply_C"] if d["liquid"] else b["T_air"] - PlantSettings().air_approach    # water the plant must make
    return dict(T_junction=d["T_junction"], height_over_mm=d["height_over_mm"], power_per_1000=d["power"] * 1000,
                chiller_K=max(0.0, b["T_free"] - made_at), design=d, settings=v, compare=chip_model.compare(c, **kw))


def play(order: WorkOrder, steps):
    """Metrics of a mission for a list of 'what the player changes at each stage'."""
    if order.kind == "bench":
        return run_bench(order, steps[0] if steps else {})
    return run_order(order, plans_for(order, steps)).metrics


# ------------------------------------------------------------------ the answer, one step at a time
# Why each step of a reference answer is taken. Keys: (mission, setting), (mission, setting, value)
# for a setting used twice, or (mission, None, stage) for a stage where nothing is changed.
WHY = {
    ("first_shift", "T_chws_C"): "The servers get the water plus 8 K, so 17 °C water still keeps them under 27 °C. Warmer water means a "
                                 "smaller lift, and the compressors do less work.",
    ("heatwave", "rejection", "dry"): "The night air is cool, so a dry cooler costs little now. It saves the water permit for later.",
    ("heatwave", "T_chws_C"): "This is the warmest water the client's air handlers allow. Warmer water, smaller lift.",
    ("heatwave", "dT_chw"): "A wider rise carries the same heat with less flow, so the pumps use less power.",
    ("heatwave", "rejection", "tower"): "The heatwave is here. Spend the saved water now: the tower cools toward the wet-bulb "
                                        "temperature, far below the air temperature.",
    ("chiller_down", None, 0): "Nothing is wrong yet. The plant runs as built until the chiller trips.",
    ("chiller_down", "T_chws_C"): "Warmer water gives each remaining chiller more capacity and a better COP. Three now do the work of four.",
    ("price_spike", "price_charge"): "Charging whenever power costs this or less fills the tank in the cheap night hours.",
    ("price_spike", None, 1): "The tank is full. It discharges by itself through the expensive evening.",
    ("not_a_drop", "T_chws_C"): "The warmest water the servers allow. Dry coolers run hot condensers, so every kelvin of lift counts.",
    ("not_a_drop", "dT_chw"): "A wider rise carries the same heat with less flow, so the pumps use less power.",
    ("not_a_drop", "tank"): "With no water, the only place left to move work is in time. A tank lets the chillers work at night.",
    ("not_a_drop", "tank_MWh"): "Big enough to carry the afternoon peak.",
    ("not_a_drop", "tank_rate_MW"): "Fast enough to take a large share of the load off the chillers when it matters.",
    ("not_a_drop", "price_charge"): "Charge in the cheap hours, which are also the cool hours: the chillers are at their best then.",
    ("not_a_drop", "price_discharge"): "Discharge when power is dear and the air is hottest, so the chillers can ease off.",
    ("blackwell", "T_chws_C"): "Cold plates accept coolant up to 40 °C. At this temperature the tower alone can cool the loop, so the compressors stop.",
    ("triple_loop", "trains"): "One loop is a single point of failure. With three, losing one still leaves two.",
    ("triple_loop", "train_pct"): "Two loops of this size together carry just more than the peak heat. That is N + 1 with the least hardware.",
    ("triple_loop", "loop_fluid", "glycol"): "The coldest air today is below 0 °C. Water in the outdoor pipes would freeze.",
    ("triple_loop", "loop_fluid", "water"): "It never freezes here, and glycol would cost extra pump power.",
    ("triple_loop", "dT_chw"): "A wider rise needs less flow. That wins back pump power.",
    ("triple_loop", "T_chws_C"): "Warm loop water keeps heat flowing downhill to the outdoors, with no compressor.",
    ("triple_loop", None, 1): "Nothing to do. The two loops that are left carry the whole load: the design did the work.",
    ("gpu500", "method"): "Air cannot do it cheaply: its heat-transfer coefficient is low. Liquid on the die has far less thermal resistance.",
    ("gpu500", "T_supply_C"): "The warmest coolant the site makes with no compressor. Any colder and the chillers must run.",
    ("gpu500", "flow_lpm"): "Just enough flow to hold the junction limit. More is wasted: pump power grows with about the cube of the flow.",
}


def solution_steps(order: WorkOrder):
    """The reference answer as single steps: dict(stage, key, value, why). A stage with nothing to
    change gives one step with key None."""
    n = 1 if order.kind == "bench" else len(order.pauses) + 1
    sol = list(order.solution) + [{}] * (n - len(order.solution))
    out = []
    for i, change in enumerate(sol[:n]):
        if not change:
            out.append(dict(stage=i, key=None, value=None, why=WHY.get((order.key, None, i), "Nothing needs to change here.")))
        for k, v in change.items():
            why = WHY.get((order.key, k, v)) or WHY.get((order.key, k)) or order.teaches
            out.append(dict(stage=i, key=k, value=v, why=why))
    return out
