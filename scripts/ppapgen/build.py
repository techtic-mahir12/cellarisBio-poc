# ruff: noqa: E501  (generator tables are wide)
"""Build one PPAP package on disk plus its ground truth."""

import random
import tempfile
from decimal import Decimal
from pathlib import Path

from ppapgen import render, styles
from ppapgen.master import (
    MATERIALS,
    STEP_VARIANTS,
    STEPS,
    SUPPLIERS,
    Package,
    gen_samples,
    make_chars,
    make_pfmea_cp,
    plant_defects,
    q,
)  # fmt: skip
from ppapgen.styles import fmt_pn, fmt_rev, spec_text

ROLE_TYPE = {
    "drawing": "engineering_drawing",
    "pfd": "process_flow_diagram",
    "pfmea": "pfmea",
    "cp": "control_plan",
    "inspection": "dimensional_inspection_report",
    "mtr": "material_test_report",
    "support": "other",
}
ROLE_KEY = {"drawing": "drawing", "pfd": "process_flow_diagram", "pfmea": "pfmea", "cp": "control_plan",
            "inspection": "inspection", "mtr": "material_test_report", "support": "support"}  # fmt: skip
STEP_FMT = {"A": "{n}", "B": "{n:03d}", "C": "{n}", "X": "OP {n}", "Y": "{n}", "Z": "{n}", "P": "{n}", "Q": "{n}"}
CP_STEP_FMT = {"A": "{n}", "B": "{n:03d}", "X": "{n}", "Y": "Step {n}", "P": "{n}", "Q": "{n}"}
INSP_ID_FMT = {"A": "C{n:02d}", "B": "{n}", "C": "C-{n}", "X": "{n}", "XP": "{n}", "Y": "A{n}", "YX": "A{n}",
               "YL": "A{n}", "Z": "#{n}", "P": "D{n:02d}", "Q": "{n}.0"}  # fmt: skip
GENERIC_CP_CHAR = {"CP-G1": "Material certificate", "CP-G2": "Burr condition", "CP-G3": "Final inspection record",
                   "CP-G4": "Packing condition"}  # fmt: skip
EXT = {"pdf": "pdf", "xlsx": "xlsx", "xls": "xls", "docx": "docx"}


def _s(v) -> str:
    return "" if v is None else str(v)


def prev_rev(rev: str) -> str:
    if rev.isdigit():
        return f"{int(rev) - 1:0{len(rev)}d}"
    return chr(ord(rev) - 1)


def bump_pn(pn: str) -> str:
    return pn[:-1] + str((int(pn[-1]) + 1) % 10)


def make_package(spec: dict) -> Package:
    rng = random.Random(spec["seed"])
    chars = make_chars(rng, n_special=rng.choice([2, 3]))
    pfmea, cp = make_pfmea_cp(rng, chars)
    inspection = {}
    for c in chars:
        if not c.measured:
            continue
        samples = gen_samples(rng, c, boundary=spec["boundary"] and c.name == "Outer diameter")
        inspection[c.cid] = {"unit": c.unit, "samples": samples}
    pkg = Package(
        pid=spec["pid"], split="dev" if spec["pid"].startswith("dev") else "test", pn=spec["pn"], rev=spec["rev"],
        material=spec["material"], supplier=rng.choice(SUPPLIERS), project=f"PRJ-{spec['seed']}", chars=chars,
        pfd=list(STEPS), pfmea=pfmea, cp=cp, inspection=inspection,
    )  # fmt: skip
    plant_defects(rng, pkg, spec["defects"])
    return pkg


def _doc_values(pkg: Package, spec: dict, role: str) -> dict:
    """Header values as written in this document (formatting noise, plus planted header defects)."""
    pn_mode, rev_mode = spec["noise"].get(ROLE_KEY[role], ("asis", "plain"))
    pn, rev, mat = pkg.pn, pkg.rev, pkg.material
    if role == "inspection" and "part_number_mismatch" in spec["defects"]:
        pn = bump_pn(pn)
        pkg.defects.append(dict(type="part_number_mismatch", role="inspection", expected=pkg.pn, found=pn))
    if role == "inspection" and "revision_mismatch" in spec["defects"]:
        rev = prev_rev(rev)
        pkg.defects.append(dict(type="revision_mismatch", role="inspection", expected=pkg.rev, found=rev))
    if role == "mtr" and "material_mismatch" in spec["defects"]:
        mat = MATERIALS[(MATERIALS.index(pkg.material) + 2) % len(MATERIALS)]
        pkg.defects.append(dict(type="material_mismatch", role="mtr", expected=pkg.material, found=mat))
    return dict(pn=fmt_pn(pn, pn_mode), rev=fmt_rev(rev, rev_mode), material=mat, pn_raw=pn, rev_raw=rev)


def _filename(spec: dict, role: str, idx: int, ext: str, pkg: Package) -> str:
    if spec["names"] == "opaque":
        return f"{spec['pid'].replace('-', '')}_{idx:02d}.{ext}"
    stem = {"drawing": f"{pkg.pn}_Drawing_Rev{pkg.rev}", "pfd": "Process_Flow", "pfmea": f"PFMEA_{pkg.pn}",
            "cp": "Control_Plan", "inspection": "Dimensional_Inspection_Report", "mtr": "Material_Test_Cert",
            "support": {"psw": "PSW_Cover", "packaging": "Packaging_Spec", "letter": "Approval_Letter"}[spec["support"]]}[role]  # fmt: skip
    return f"{stem}.{ext}"


def _meta(style_meta: dict, vals: dict, pkg: Package, with_material: bool = False) -> list[tuple[str, str]]:
    meta = [(style_meta["pn"], vals["pn"]), (style_meta["rev"], vals["rev"])]
    if with_material and "material" in style_meta:
        meta.append((style_meta["material"], vals["material"]))
    meta.append((style_meta["supplier"], pkg.supplier))
    return meta


def build_package(spec: dict, out_dir: Path) -> dict:
    """Write all documents of one package into out_dir and return its ground-truth record."""
    pkg = make_package(spec)
    out_dir.mkdir(parents=True, exist_ok=True)
    docs: dict[str, dict] = {}
    files: dict[str, str] = {}
    vals = {role: _doc_values(pkg, spec, role) for role in ROLE_TYPE}
    idx = 0

    def add(role: str, ext: str, scanned: bool = False) -> Path:
        nonlocal idx
        idx += 1
        name = _filename(spec, role, idx, ext, pkg)
        files[role] = name
        v = vals[role]
        docs[name] = dict(role=role, doc_type=ROLE_TYPE[role], status="no_text_extracted" if scanned else "ok",
                          part_number=None if scanned else _norm(v["pn_raw"]),
                          revision=None if scanned else _norm_rev(v["rev_raw"]))  # fmt: skip
        if role in ("drawing", "mtr") and not scanned:
            docs[name]["material"] = _norm(v["material"])
        return out_dir / name

    # --- engineering drawing -----------------------------------------------------------------
    st = styles.DRAWING[spec["draw"]]
    p = add("drawing", "pdf")
    rows = []
    for n, c in enumerate(pkg.chars, start=1):
        r = styles.drawing_row(c, st, n)
        rows.append([r[k] for k, _ in st["cols"]])
    meta = _meta(st["meta"], vals["drawing"], pkg, with_material=True)
    render.write_doc(p, "pdf", "Engineering Drawing", meta + [("Title", "Shaft, machined")], [h for _, h in st["cols"]],
                     rows, break_before_table=True)  # fmt: skip

    # --- process flow ------------------------------------------------------------------------
    st = styles.PFD[spec["pfd"]]
    p = add("pfd", "pdf")
    names = [(n, STEP_VARIANTS[n][st["variant"]], t) for n, _, t in pkg.pfd]
    meta = _meta(st["meta"], vals["pfd"], pkg)
    if st["mode"] == "table":
        fmt_no = "{n:03d}" if spec["pfd"] == "B" else "{n}"
        render.write_doc(p, "pdf", "Process Flow Diagram", meta, st["cols"],
                         [[fmt_no.format(n=n), nm, t] for n, nm, t in names])  # fmt: skip
    else:
        render.write_doc(p, "pdf", "Process Flow Diagram", meta, [], [],
                         lines=[st["line"].format(n=n, name=nm) for n, nm, _ in names])  # fmt: skip

    # --- PFMEA -------------------------------------------------------------------------------
    st = styles.PFMEA[spec["pfmea"]]
    p = add("pfmea", EXT[st["fmt"]])
    rows = []
    for r in sorted(pkg.pfmea, key=lambda r: r["step_no"]):
        cell = dict(step_no=STEP_FMT[spec["pfmea"]].format(n=r["step_no"]), step=STEP_VARIANTS[r["step_no"]][st["variant"]],
                    fm=r["failure_mode"], effect=r["effect"], sev=r["severity"], cause=r["cause"], occ=r["occurrence"],
                    prev=r["prevention"], det_ctrl=r["detection_ctrl"], det=r["detection"], ref=r["cid"] or "",
                    special=r["special"] or "")  # fmt: skip
        rows.append([cell[k] for k, _ in st["cols"]])
    render.write_doc(p, st["fmt"], "Process FMEA", _meta(st["meta"], vals["pfmea"], pkg), [h for _, h in st["cols"]],
                     rows, meta_layout=st["meta_layout"], top_blank=st["top_blank"])  # fmt: skip

    # --- control plan ------------------------------------------------------------------------
    st = styles.CONTROL_PLAN[spec["cp"]]
    p = add("cp", EXT[st["fmt"]])
    rows = []
    cp_truth = []
    chars = {c.cid: c for c in pkg.chars}
    for r in sorted(pkg.cp, key=lambda r: r["step_no"]):
        text = GENERIC_CP_CHAR.get(r["id"]) or (r["characteristic"] if st["variant"] == 0 else r["alt"])
        c = chars.get(r["cid"])
        cell = dict(step_no=CP_STEP_FMT[spec["cp"]].format(n=r["step_no"]), step=STEP_VARIANTS[r["step_no"]][st["variant"]],
                    char=text, spec=spec_text(c, "dev") if c else "Per work instruction", tech=r["technique"],
                    size=r["sample_size"], freq=r["frequency"], method=r["control_method"], reaction=r["reaction"],
                    ref=r["cid"] or "", special=r["special"] or "")  # fmt: skip
        rows.append([cell[k] for k, _ in st["cols"]])
        cp_truth.append(dict(step_no=str(r["step_no"]), characteristic=text, frequency=r["frequency"] or None,
                             technique=r["technique"] or None, pfmea_id=r["pfmea_id"], cid=r["cid"]))  # fmt: skip
    render.write_doc(p, st["fmt"], "Control Plan", _meta(st["meta"], vals["cp"], pkg), [h for _, h in st["cols"]], rows,
                     meta_layout=st["meta_layout"], top_blank=st["top_blank"])  # fmt: skip

    # --- dimensional inspection --------------------------------------------------------------
    insp_truth = _build_inspection(spec, pkg, vals["inspection"], out_dir, add)

    # --- material test report ----------------------------------------------------------------
    _build_mtr(spec, pkg, vals["mtr"], out_dir, add)

    # --- supporting document -----------------------------------------------------------------
    _build_support(spec, pkg, vals["support"], add)

    draw_style = styles.DRAWING[spec["draw"]]
    return {
        "split": pkg.split, "part_number": _norm(pkg.pn), "revision": _norm_rev(pkg.rev), "material": _norm(pkg.material),
        "supplier": pkg.supplier, "styles": {k: spec[k] for k in ("draw", "insp", "pfd", "pfmea", "cp", "mtr")},
        "roles": files, "documents": docs,
        "special_marker_columns": {"drawing": True, "pfmea": styles.PFMEA[spec["pfmea"]]["special"],
                                   "control_plan": styles.CONTROL_PLAN[spec["cp"]]["special"]},
        "drawing": [_drawing_truth(c, n, draw_style) for n, c in enumerate(pkg.chars, start=1)],
        "inspection": insp_truth,
        "pfmea": [dict(step_no=str(r["step_no"]), failure_mode=r["failure_mode"], severity=r["severity"],
                       occurrence=r["occurrence"], detection=r["detection"], id=r["id"], cid=r["cid"],
                       char_ref=r["cid"] if styles.PFMEA[spec["pfmea"]].get("ref") else None) for r in pkg.pfmea],
        "control_plan": cp_truth,
        "process_steps": [dict(step_no=str(n), description=STEP_VARIANTS[n][styles.PFD[spec["pfd"]]["variant"]]) for n, _, _ in pkg.pfd],
        "defects": pkg.defects, "chars_master": {c.cid: dict(name=c.name, kind=c.kind, special=c.special) for c in pkg.chars},
    }  # fmt: skip


MTR_PROPS = {
    "carbon": [["Carbon (C)", "0.45", "%"], ["Manganese (Mn)", "0.70", "%"], ["Silicon (Si)", "0.25", "%"],
               ["Yield strength", "520", "MPa"], ["Tensile strength", "690", "MPa"], ["Elongation", "18", "%"]],
    "alloy": [["Carbon (C)", "0.40", "%"], ["Chromium (Cr)", "1.00", "%"], ["Molybdenum (Mo)", "0.22", "%"],
              ["Yield strength", "655", "MPa"], ["Tensile strength", "850", "MPa"], ["Elongation", "16", "%"]],
    "aluminium": [["Magnesium (Mg)", "1.00", "%"], ["Silicon (Si)", "0.60", "%"], ["Copper (Cu)", "0.28", "%"],
                  ["Yield strength", "276", "MPa"], ["Tensile strength", "310", "MPa"], ["Elongation", "12", "%"]],
    "stainless": [["Carbon (C)", "0.02", "%"], ["Chromium (Cr)", "17.2", "%"], ["Nickel (Ni)", "10.1", "%"],
                  ["Yield strength", "230", "MPa"], ["Tensile strength", "560", "MPa"], ["Elongation", "45", "%"]],
    "mild": [["Carbon (C)", "0.18", "%"], ["Manganese (Mn)", "0.75", "%"], ["Silicon (Si)", "0.20", "%"],
             ["Yield strength", "250", "MPa"], ["Tensile strength", "410", "MPa"], ["Elongation", "23", "%"]],
}  # fmt: skip


def _family(material: str) -> str:
    m = material.upper()
    if "6061" in m:
        return "aluminium"
    if "316" in m:
        return "stainless"
    if "4140" in m:
        return "alloy"
    if "A36" in m or "1018" in m:
        return "mild"
    return "carbon"


def _norm(s: str | None) -> str | None:
    import re

    return re.sub(r"[^A-Z0-9]", "", s.upper()) if s else None


def _norm_rev(s: str) -> str:
    return s.lstrip("0") or "0" if s.isdigit() else s.upper()


def _drawing_truth(c, n: int, st: dict) -> dict:
    expected = c.kind if c.checkable else "not_checkable"
    d = dict(id=c.cid, name=c.name, kind=expected, unit=c.unit, special=bool(c.special), nominal=None,
             upper_tol=None, lower_tol=None, lower_limit=None, upper_limit=None)  # fmt: skip
    if c.kind == "bilateral":
        d.update(nominal=str(c.nominal), upper_tol=str(c.up), lower_tol=str(c.lo))
    elif c.kind == "limits":
        d.update(lower_limit=str(c.lower_limit), upper_limit=str(c.upper_limit))
    elif c.kind == "max":
        d.update(upper_limit=str(c.upper_limit))
    elif c.kind == "min":
        d.update(lower_limit=str(c.lower_limit))
    return d


def _build_inspection(spec: dict, pkg: Package, v: dict, out_dir: Path, add) -> dict:
    st = styles.INSPECTION[spec["insp"]]
    p = add("inspection", EXT[st["fmt"]])
    id_fmt = INSP_ID_FMT[spec["insp"]]
    chars = {c.cid: c for c in pkg.chars}
    truth: dict[str, dict] = {}
    rows: list[list] = []
    n_samples = 5
    header = list(st["cols"])
    if st["layout"] == "wide":
        header += [st["sample_hdr"].format(n=i) for i in range(1, n_samples + 1)] + list(st["tail"])
    for cid, data in pkg.inspection.items():
        c = chars[cid]
        unit, values = data["unit"], list(data["samples"])
        if spec["inch"] and unit == "mm":
            unit, values = "in", [q(x / Decimal("25.4"), 5) for x in values]
        n = int(cid[1:])
        ident = id_fmt.format(n=n)
        refs = [st["sample_hdr"].format(n=i) if st["layout"] == "wide" else str(i) for i in range(1, n_samples + 1)]
        if spec["insp"] in ("A", "B", "C"):
            refs = [f"S{i}" if spec["insp"] != "C" else f"Sample {i}" for i in range(1, n_samples + 1)]
        truth[cid] = dict(unit=unit, samples=dict(zip(refs, (str(x) for x in values), strict=True)))
        shown = [f"{x} {unit}" if st.get("value_units") else x for x in values]
        if st["layout"] == "wide":
            row = [ident, c.name]
            if "Spec" in st["cols"]:
                row.append(spec_text(c, "dev"))
            row.append(unit)
            row += shown
            if st["tail"]:
                row.append("OK")
            rows.append(row)
        else:
            for i, x in enumerate(values, start=1):
                sref = f"S{i}" if "Sample Ref" in st["cols"] else str(i)
                rows.append([ident, c.name, sref, x, unit])
    meta = [(st["meta"]["pn"], v["pn"]), (st["meta"]["rev"], v["rev"]), (st["meta"]["supplier"], pkg.supplier),
            ("Inspection date", "2026-03-14"), ("Gauge ID", "CMM-07")]  # fmt: skip
    render.write_doc(p, st["fmt"], "Dimensional Inspection Report", meta, header, rows,
                     meta_layout=st["meta_layout"], top_blank=st["top_blank"], grid=st["grid"])  # fmt: skip
    return truth


def _build_mtr(spec: dict, pkg: Package, v: dict, out_dir: Path, add) -> None:
    st = styles.MTR[spec["mtr"]]
    scanned = spec["scanned_mtr"]
    p = add("mtr", "pdf", scanned=scanned)
    meta = [(st["pn_label"], v["pn"]), (st["rev_label"], v["rev"]), (st["material_label"], v["material"]),
            ("Heat Number", f"H{(spec['seed'] * 7919) % 90000 + 10000}"), ("Supplier", pkg.supplier)]  # fmt: skip
    rows = MTR_PROPS[_family(v["material"])]
    if not scanned:
        render.write_doc(p, "pdf", "Material Test Report", meta, ["Property", "Value", "Unit"], rows)
        return
    with tempfile.TemporaryDirectory() as tmp:
        tmp_pdf = Path(tmp) / "mtr.pdf"
        render.write_doc(tmp_pdf, "pdf", "Material Test Report", meta, ["Property", "Value", "Unit"], rows)
        render.scanned_copy(tmp_pdf, p)


def _build_support(spec: dict, pkg: Package, v: dict, add) -> None:
    p = add("support", "docx")
    kind = spec["support"]
    if kind == "psw":
        title = "Part Submission Warrant (PSW)"
        meta = [("Part Number", v["pn"]), ("Revision", v["rev"]), ("Supplier", pkg.supplier),
                ("Reason for submission", "Initial submission"), ("Submission level", "3")]  # fmt: skip
        rows = [["Dimensional results", "Attached"], ["Material test results", "Attached"],
                ["Control plan", "Attached"], ["Process flow diagram", "Attached"]]  # fmt: skip
        header = ["Requirement", "Status"]
    elif kind == "packaging":
        title = "Packaging and Labelling Specification"
        meta = [("Part Number", v["pn"]), ("Revision", v["rev"]), ("Supplier", pkg.supplier)]
        rows = [["Container", "Returnable tote, 24 pcs"], ["Label", "Barcode per AIAG B-10"],
                ["Protection", "VCI paper between layers"]]  # fmt: skip
        header = ["Item", "Requirement"]
    else:
        title = "Customer Approval Letter"
        meta = [("Part Number", v["pn"]), ("Revision", v["rev"]), ("Supplier", pkg.supplier),
                ("Date", "2026-03-20")]  # fmt: skip
        rows = [["Decision", "Interim approval pending PPAP review"], ["Contact", "Supplier quality engineer"]]
        header = ["Topic", "Detail"]
    render.write_doc(p, "docx", title, meta, header, rows)
