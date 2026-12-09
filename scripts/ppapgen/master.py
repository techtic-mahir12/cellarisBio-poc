"""Part master: the independent reference every PPAP document is rendered from.

Specs, process steps and failure modes are fixed here (catalog + seeded randomness). Defects are
planted afterwards against these fixed limits, never against a statistic of the generated data.
"""

import random
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

D = Decimal


def q(x: Decimal | float | str, places: int) -> Decimal:
    return D(str(x)).quantize(D(1).scaleb(-places), rounding=ROUND_HALF_UP)


@dataclass
class Char:
    cid: str
    name: str
    alt_names: list[str]
    step_no: int
    kind: str  # bilateral | limits | max | min | basic | reference | gdt
    unit: str = "mm"
    nominal: Decimal | None = None
    up: Decimal | None = None  # signed offsets for bilateral
    lo: Decimal | None = None
    lower_limit: Decimal | None = None
    upper_limit: Decimal | None = None
    gdt_text: str | None = None
    special: str | None = None  # "CC", "SC" or None
    places: int = 2

    @property
    def checkable(self) -> bool:
        return self.kind in ("bilateral", "limits", "max", "min")

    @property
    def measured(self) -> bool:
        return self.checkable or self.kind == "gdt"

    def limits(self) -> tuple[Decimal | None, Decimal | None]:
        if self.kind == "bilateral":
            return self.nominal + self.lo, self.nominal + self.up
        if self.checkable:
            return self.lower_limit, self.upper_limit
        return None, None


# name, alt names, unit, kind, step, (nominal lo, hi) or None, tolerance spec
CATALOG = [
    ("Outer diameter", ["OD", "Outside diameter"], "mm", "bilateral", 20, (20, 60), ("sym", "0.05")),
    ("Bore diameter", ["Bore dia.", "Bore Ø"], "mm", "bilateral", 20, (8, 25), ("asym", "0.021", "0.000")),
    ("Overall length", ["Total length", "Length"], "mm", "bilateral", 20, (40, 120), ("sym", "0.15")),
    ("Cross hole diameter", ["Cross hole Ø", "Hole diameter (cross)"], "mm", "limits", 30, (4, 10),
     ("lim", "0.05")),  # fmt: skip
    ("Groove width", ["Slot width", "Groove W"], "mm", "bilateral", 40, (2, 6), ("asym", "0.100", "0.000")),
    ("Wall thickness", ["Wall thk.", "Min wall"], "mm", "min", 20, (2, 4), None),
    ("Surface roughness Ra", ["Surface finish Ra", "Roughness"], "um", "max", 40, (1, 3), None),
    ("Position of cross hole", ["Hole position", "Cross hole position"], "mm", "gdt", 30, None, None),
    ("Shoulder length", ["Shoulder L"], "mm", "reference", 20, (20, 40), None),
    ("Hole spacing", ["Hole pitch"], "mm", "basic", 30, (30, 80), None),
    ("Chamfer length", ["Chamfer", "Edge break"], "mm", "bilateral", 40, (1, 2), ("sym", "0.20")),
    ("Thread length", ["Threaded length"], "mm", "limits", 40, (10, 25), ("lim", "0.50")),
]
SPECIAL_BY_NAME = ["Bore diameter", "Position of cross hole", "Outer diameter", "Cross hole diameter"]

STEPS = [
    (10, "Receiving inspection", "Inspection"),
    (20, "CNC turning", "Operation"),
    (30, "Cross drilling", "Operation"),
    (40, "Milling and deburring", "Operation"),
    (50, "Final inspection", "Inspection"),
    (60, "Packing and shipping", "Storage"),
]
STEP_VARIANTS = {
    10: ["Receiving inspection", "Incoming inspection", "Material receipt"],
    20: ["CNC turning", "Turning", "CNC lathe operation"],
    30: ["Cross drilling", "Drilling", "Radial drilling"],
    40: ["Milling and deburring", "Milling / deburr", "Mill and deburr"],
    50: ["Final inspection", "Final QC", "Final audit"],
    60: ["Packing and shipping", "Packing", "Pack and ship"],
}

MATERIALS = ["AISI 1045", "AISI 4140", "EN AW-6061 T6", "SAE 1018", "ASTM A36", "EN 10083-2 C45", "AISI 316L"]
SUPPLIERS = ["Precision Parts Co.", "Northfield Machining", "Apex Components Ltd", "Meridian Metalworks",
             "Cobalt Precision", "Summit Tooling"]  # fmt: skip
EFFECTS = ["Assembly interference", "Leak at joint", "Reduced fatigue life", "Customer line stoppage",
           "Noise / rattle", "Premature wear"]  # fmt: skip

TECHNIQUES = {
    "bilateral": ["Micrometer", "Caliper", "CMM"],
    "limits": ["Go/no-go pin gauge", "Air gauge"],
    "min": ["Ultrasonic thickness gauge"],
    "max": ["Surface roughness tester"],
    "gdt": ["CMM"],
}
DETECTION = ["Periodic manual inspection", "CMM inspection", "100% gauge check", "Operator visual check"]
PREVENTION = ["Tool offset verified at setup", "Preventive tool change schedule", "Fixture poka-yoke",
              "Work instruction"]  # fmt: skip
FREQ = ["5 pcs / hour", "First piece + every 2 h", "100%", "1 pc / 50 pcs"]


def make_chars(rng: random.Random, n_special: int) -> list[Char]:
    chars: list[Char] = []
    for i, (name, alts, unit, kind, step, rng_nom, tol) in enumerate(CATALOG, start=1):
        c = Char(cid=f"C{i:02d}", name=name, alt_names=alts, step_no=step, kind=kind, unit=unit)
        if kind == "gdt":
            c.gdt_text = "POS ⌀ 0.10 A B"
        elif kind in ("reference", "basic"):
            c.nominal = q(rng.randint(rng_nom[0] * 10, rng_nom[1] * 10) / 10, 2)
        elif kind == "bilateral":
            c.nominal = q(rng.randint(rng_nom[0] * 100, rng_nom[1] * 100) / 100, 2)
            if tol[0] == "sym":
                c.up, c.lo = D(tol[1]), -D(tol[1])
            else:
                c.up, c.lo = D(tol[1]), -D(tol[2])
            c.places = 3 if c.up < D("0.1") else 2
        elif kind == "limits":
            c.nominal = q(rng.randint(rng_nom[0] * 100, rng_nom[1] * 100) / 100, 2)
            c.lower_limit, c.upper_limit = c.nominal - D(tol[1]), c.nominal + D(tol[1])
            c.places = 2
        elif kind == "min":
            c.lower_limit = q(rng.choice([2.5, 3.0, 3.5]), 2)
        elif kind == "max":
            c.upper_limit = q(rng.choice([1.6, 3.2, 0.8]), 2)
        chars.append(c)
    for name in SPECIAL_BY_NAME[:n_special]:
        ch = next(c for c in chars if c.name == name)
        ch.special = "CC" if name in ("Bore diameter", "Position of cross hole") else "SC"
    return chars


def gen_samples(rng: random.Random, c: Char, n: int = 5, boundary: bool = False) -> list[Decimal]:
    """In-spec sample values for one characteristic (optionally one exactly on the upper limit)."""
    lo, hi = c.limits()
    places = 3 if c.kind in ("bilateral", "limits") and (hi - lo) < D("0.3") else 2
    vals: list[Decimal] = []
    for _ in range(n):
        if c.kind in ("bilateral", "limits"):
            v = lo + (hi - lo) * D(str(round(rng.uniform(0.2, 0.8), 4)))
        elif c.kind == "min":
            v = lo + D(str(round(rng.uniform(0.1, 0.6), 3)))
        elif c.kind == "max":
            v = hi * D(str(round(rng.uniform(0.4, 0.9), 3)))
        else:  # gdt position
            v = D(str(round(rng.uniform(0.02, 0.08), 3)))
        vals.append(q(v, places))
    if boundary and c.kind in ("bilateral", "limits", "max"):
        vals[-1] = q(hi, places)
    return vals


@dataclass
class Package:
    pid: str
    split: str
    pn: str
    rev: str
    material: str
    supplier: str
    project: str
    chars: list[Char]
    pfd: list[tuple[int, str, str]]
    pfmea: list[dict]
    cp: list[dict]
    inspection: dict[str, dict]  # cid -> {"unit": str, "samples": [Decimal]}
    defects: list[dict] = field(default_factory=list)
    doc_values: dict[str, dict] = field(default_factory=dict)  # role -> header values as written


def make_pfmea_cp(rng: random.Random, chars: list[Char]) -> tuple[list[dict], list[dict]]:
    pfmea: list[dict] = []
    cp: list[dict] = []
    for c in chars:
        if not c.measured:
            continue
        sev = 9 if c.special == "CC" else 8 if c.special == "SC" else rng.choice([5, 6, 6, 7])
        tech = rng.choice(TECHNIQUES[c.kind])
        fm = rng.choice([f"Incorrect {c.name.lower()}", f"{c.name} out of specification"])
        pfmea.append(dict(
            id=f"P-{c.cid}", step_no=c.step_no, failure_mode=fm, effect=rng.choice(EFFECTS), severity=sev,
            cause="Tool wear / setup error", occurrence=rng.randint(2, 5), prevention=rng.choice(PREVENTION),
            detection_ctrl=rng.choice(DETECTION), detection=rng.randint(3, 6), cid=c.cid, special=c.special,
        ))  # fmt: skip
        cp.append(dict(
            id=f"CP-{c.cid}", step_no=c.step_no, characteristic=c.name, alt=rng.choice(c.alt_names),
            technique=tech, sample_size=rng.choice(["5", "3", "1"]), frequency=rng.choice(FREQ),
            control_method="SPC chart" if c.kind == "bilateral" else "Check sheet",
            reaction="Stop, contain, notify QA", cid=c.cid, special=c.special, pfmea_id=f"P-{c.cid}",
        ))  # fmt: skip
    generic = [
        (10, "Wrong material grade received", 8, "Certificate and hardness check", "Certificate review"),
        (40, "Burrs remaining on edges", 4, "Visual inspection", "Operator visual check"),
        (50, "Nonconforming part not detected", 9, "Final inspection plan", "100% final inspection"),
        (60, "Part damaged during packing", 5, "Packing instruction", "Visual check at packing"),
    ]
    for i, (step, fm, sev, ctrl, det) in enumerate(generic, start=1):
        pfmea.append(dict(
            id=f"P-G{i}", step_no=step, failure_mode=fm, effect=rng.choice(EFFECTS), severity=sev,
            cause="Process variation", occurrence=rng.randint(2, 4), prevention=ctrl, detection_ctrl=det,
            detection=rng.randint(3, 5), cid=None, special=None,
        ))  # fmt: skip
        cp.append(dict(
            id=f"CP-G{i}", step_no=step, characteristic=fm.split(" ", 1)[0] + " check", alt=ctrl,
            technique=det, sample_size="1", frequency="Each lot", control_method="Check sheet",
            reaction="Quarantine lot, notify QA", cid=None, special=None, pfmea_id=f"P-G{i}",
        ))  # fmt: skip
    return pfmea, cp


def plant_defects(rng: random.Random, pkg: Package, kinds: list[str]) -> None:
    """Apply defects to the package models and record each one as ground truth."""
    for kind in kinds:
        if kind == "out_of_tolerance":
            c = rng.choice([c for c in pkg.chars if c.checkable and c.kind in ("bilateral", "limits")])
            lo, hi = c.limits()
            delta = D("0.03")
            above = rng.random() < 0.6
            val = hi + delta if above else lo - delta
            samples = pkg.inspection[c.cid]["samples"]
            idx = rng.randrange(len(samples))
            samples[idx] = val
            pkg.defects.append(dict(
                type=kind, cid=c.cid, sample_index=idx + 1, value=str(val), lower=str(lo), upper=str(hi),
                deviation=str(delta), direction="above" if above else "below",
            ))  # fmt: skip
        elif kind == "missing_characteristic":
            c = rng.choice([c for c in pkg.chars if c.checkable and c.special is None and c.kind != "max"])
            del pkg.inspection[c.cid]
            pkg.defects.append(dict(type=kind, cid=c.cid, name=c.name))
        elif kind == "fmea_cp_gap":
            by_id = {p["id"]: p for p in pkg.pfmea}
            candidates = [r for r in pkg.cp if r["cid"] and r["pfmea_id"] in by_id]
            row = max(candidates, key=lambda r: by_id[r["pfmea_id"]]["severity"])
            pkg.cp.remove(row)
            fm = by_id[row["pfmea_id"]]
            pkg.defects.append(dict(type=kind, pfmea_id=fm["id"], failure_mode=fm["failure_mode"],
                                    severity=fm["severity"], step_no=fm["step_no"]))  # fmt: skip
        elif kind == "weak_control":
            live = {p["id"] for p in pkg.pfmea}
            row = next(r for r in pkg.cp if r["cid"] and r["special"] is None and r["pfmea_id"] in live)
            row["technique"] = ""
            row["frequency"] = ""
            pkg.defects.append(dict(type=kind, cp_id=row["id"], characteristic=row["characteristic"],
                                    pfmea_id=row["pfmea_id"]))  # fmt: skip
        elif kind == "pfd_pfmea_gap":
            step = 40
            gone = [p for p in pkg.pfmea if p["step_no"] == step]
            pkg.pfmea = [p for p in pkg.pfmea if p["step_no"] != step]
            pkg.defects.append(dict(type=kind, step_no=step, removed=[p["failure_mode"] for p in gone]))
        elif kind == "special_char_inconsistent":
            c = next(c for c in pkg.chars if c.special)
            for p in pkg.pfmea:
                if p["cid"] == c.cid:
                    p["special"] = None
            for r in pkg.cp:
                if r["cid"] == c.cid:
                    r["special"] = None
            pkg.defects.append(dict(type=kind, cid=c.cid, drawing=c.special, others="pfmea, control_plan",
                                    note="only checkable where the document has a marker column"))
        # part_number_mismatch / revision_mismatch / material_mismatch change header values in build.py
