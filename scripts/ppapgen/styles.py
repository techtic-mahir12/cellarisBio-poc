# ruff: noqa: E501  (wide data tables; reflowing them hurts readability)
"""Header wording, layouts and file formats per style.

DEV styles (A, B, C) and TEST styles (X, Y, Z) deliberately use different column wording, layouts and
file formats. The pipeline's config was written before the test styles were generated and is never
tuned on them. `generate_data.py` prints how many test headers happen to be covered verbatim.
"""

from decimal import Decimal

from ppapgen.master import Char

# --- drawing -----------------------------------------------------------------------------------
# cols: (key, header text). meta: label wording for the title-block lines.
DRAWING = {
    "A": dict(
        mode="split", special_mode="symbol", cid_fmt="C{n:02d}", spec_fmt="dev",
        cols=[("cid", "Char ID"), ("name", "Dimension"), ("nominal", "Nominal"), ("up", "Upper Tol"),
              ("lo", "Lower Tol"), ("ll", "Lower Limit"), ("ul", "Upper Limit"), ("unit", "Unit"),
              ("special", "Special Char"), ("note", "Notes")],
        meta=dict(pn="Part Number", rev="Revision", material="Material", supplier="Supplier"),
    ),
    "B": dict(
        mode="spec", special_mode="class", cid_fmt="{n}", spec_fmt="dev",
        cols=[("cid", "Char No."), ("name", "Description"), ("spec", "Specification"), ("unit", "Unit"),
              ("special", "SC/CC")],
        meta=dict(pn="Part No.", rev="Rev.", material="Material Specification", supplier="Supplier"),
    ),
    "C": dict(
        mode="split", special_mode="name_prefix", cid_fmt="C-{n}", spec_fmt="dev",
        cols=[("cid", "Characteristic No."), ("name", "Feature"), ("nominal", "Nom."), ("up", "+Tol"),
              ("lo", "-Tol"), ("ll", "Min"), ("ul", "Max"), ("unit", "UoM"), ("note", "Remarks")],
        meta=dict(pn="Part Number", rev="Revision", material="Material", supplier="Vendor"),
    ),
    "X": dict(
        mode="split", special_mode="yn", cid_fmt="{n}", spec_fmt="dev", unsigned_lo=True,
        cols=[("cid", "Balloon"), ("name", "Characteristic Name"), ("nominal", "Nominal (mm)"),
              ("up", "Plus Tol."), ("lo", "Minus Tol."), ("ll", "LSL"), ("ul", "USL"),
              ("unit", "Units"), ("special", "Critical Flag"), ("note", "Comment")],
        meta=dict(pn="Customer Part No.", rev="Drawing Rev.", material="Material Standard", supplier="Supplier"),
    ),
    "Y": dict(
        mode="spec", special_mode="word", cid_fmt="A{n}", spec_fmt="alt",
        cols=[("cid", "Item #"), ("name", "Feature Description"), ("spec", "Requirement"),
              ("unit", "Measuring Unit"), ("special", "Key Char.")],
        meta=dict(pn="Part Number", rev="Issue", material="Material Standard", supplier="Supplier"),
    ),
    "Z": dict(
        mode="spec", special_mode="diamond", cid_fmt="#{n}", spec_fmt="units",
        cols=[("cid", "Bubble"), ("name", "Description of Feature"), ("spec", "Spec"), ("special", "Special")],
        meta=dict(pn="Part Number", rev="Revision", material="Material Grade", supplier="Supplier"),
    ),
    # round-2 TEST styles: wording chosen without reference to config/header_map.yaml
    "P": dict(
        mode="split", special_mode="class", cid_fmt="D{n:02d}", spec_fmt="dev",
        cols=[("cid", "Dim. Ref"), ("name", "Feature"), ("nominal", "Target"), ("up", "Tol (+)"),
              ("lo", "Tol (-)"), ("ll", "Lower Spec"), ("ul", "Upper Spec"), ("unit", "Measure Unit"),
              ("special", "Safety/Critical"), ("note", "Notes")],
        meta=dict(pn="Drawing No.", rev="Rev Level", material="Raw Material", supplier="Manufacturer"),
    ),
    "Q": dict(
        mode="spec", special_mode="symbol", cid_fmt="{n}.0", spec_fmt="alt",
        cols=[("cid", "Pos."), ("name", "Feature Name"), ("spec", "Dimension and Tolerance"),
              ("unit", "Units"), ("special", "Char. Class")],
        meta=dict(pn="PN", rev="Revision Level", material="Material (per spec)", supplier="Mfr"),
    ),
}

# --- inspection --------------------------------------------------------------------------------
INSPECTION = {
    "A": dict(layout="wide", fmt="xlsx", meta_layout="stacked", top_blank=0, grid=True,
              cols=["Char ID", "Description", "Spec", "Unit"], sample_hdr="S{n}", tail=["Result"],
              meta=dict(pn="Part Number", rev="Revision", supplier="Supplier")),
    "B": dict(layout="long", fmt="xlsx", meta_layout="stacked", top_blank=0, grid=True,
              cols=["Char ID", "Description", "Sample Ref", "Actual", "Unit"],
              meta=dict(pn="Part Number", rev="Revision", supplier="Supplier")),
    "C": dict(layout="wide", fmt="xlsx", meta_layout="inline", top_blank=0, grid=True,
              cols=["Characteristic No.", "Feature", "Unit"], sample_hdr="Sample {n}", tail=[],
              meta=dict(pn="Part Number", rev="Revision", supplier="Supplier")),
    # test styles
    "X": dict(layout="wide", fmt="xls", meta_layout="stacked", top_blank=3, grid=True,
              cols=["Balloon", "Characteristic Name", "Unit"], sample_hdr="Pc {n}", tail=[],
              meta=dict(pn="Customer Part No.", rev="Drawing Rev.", supplier="Supplier")),
    "XP": dict(layout="wide", fmt="pdf", meta_layout="stacked", top_blank=0, grid=False,
               cols=["Balloon", "Characteristic Name", "Unit"], sample_hdr="Pc {n}", tail=[],
               meta=dict(pn="Customer Part No.", rev="Drawing Rev.", supplier="Supplier")),
    "Y": dict(layout="long", fmt="pdf", meta_layout="stacked", top_blank=0, grid=True,
              cols=["Item #", "Feature Description", "Piece No.", "Measured Value", "Measuring Unit"],
              meta=dict(pn="Part Number", rev="Issue", supplier="Supplier")),
    "YX": dict(layout="long", fmt="xls", meta_layout="stacked", top_blank=2, grid=True,
               cols=["Item #", "Feature Description", "Piece No.", "Measured Value", "Measuring Unit"],
               meta=dict(pn="Part Number", rev="Issue", supplier="Supplier")),
    "YL": dict(layout="long", fmt="xlsx", meta_layout="stacked", top_blank=4, grid=True,
               cols=["Item #", "Feature Description", "Piece No.", "Measured Value", "Measuring Unit"],
               meta=dict(pn="Part Number", rev="Issue", supplier="Supplier")),
    "P": dict(layout="wide", fmt="xlsx", meta_layout="inline", top_blank=1, grid=True,
              cols=["Dim. Ref", "Feature", "Measure Unit"], sample_hdr="Part {n}", tail=["Verdict"],
              meta=dict(pn="Drawing No.", rev="Rev Level", supplier="Manufacturer")),
    "Q": dict(layout="long", fmt="pdf", meta_layout="stacked", top_blank=0, grid=False,
              cols=["Pos.", "Feature Name", "Sample #", "Reading", "Units"],
              meta=dict(pn="PN", rev="Revision Level", supplier="Mfr")),
    "Z": dict(layout="wide", fmt="xlsx", meta_layout="stacked", top_blank=2, grid=True, value_units=True,
              cols=["Bubble", "Description", "UoM"], sample_hdr="Specimen {n}", tail=["Result"],
              meta=dict(pn="Part Number", rev="Revision", supplier="Supplier")),
}

# --- PFMEA / Control Plan / PFD ----------------------------------------------------------------
PFMEA = {
    "A": dict(fmt="xlsx", ref=True, special=True, meta_layout="stacked", top_blank=0,
              cols=[("step_no", "Step No."), ("step", "Process Step"), ("fm", "Failure Mode"),
                    ("effect", "Potential Effect"), ("sev", "Severity"), ("cause", "Potential Cause"),
                    ("occ", "Occurrence"), ("prev", "Prevention Controls"), ("det_ctrl", "Detection Controls"),
                    ("det", "Detection"), ("ref", "Characteristic Ref"), ("special", "Special Char")],
              meta=dict(pn="Part Number", rev="Revision", supplier="Supplier"), variant=0),
    "B": dict(fmt="xlsx", ref=True, special=False, meta_layout="inline", top_blank=1,
              cols=[("step_no", "Op No."), ("step", "Process Function"), ("fm", "Potential Failure Mode"),
                    ("effect", "Potential Effect(s) of Failure"), ("sev", "S"), ("cause", "Potential Cause(s)"),
                    ("occ", "O"), ("prev", "Current Process Controls Prevention"),
                    ("det_ctrl", "Current Process Controls Detection"), ("det", "D"), ("ref", "Char. Ref.")],
              meta=dict(pn="Part No.", rev="Rev.", supplier="Supplier"), variant=1),
    "C": dict(fmt="xlsx", ref=False, special=True, meta_layout="stacked", top_blank=0,
              cols=[("step_no", "Process Item"), ("step", "Process Step"), ("fm", "Failure Mode (FM)"),
                    ("effect", "Failure Effect (FE)"), ("sev", "Severity (S)"), ("cause", "Failure Cause (FC)"),
                    ("occ", "Occurrence (O)"), ("prev", "Prevention Control (PC)"),
                    ("det_ctrl", "Detection Control (DC)"), ("det", "Detection (D)"),
                    ("special", "Special Characteristics")],
              meta=dict(pn="Part Number", rev="Revision", supplier="Supplier"), variant=2),
    "X": dict(fmt="xls", ref=False, special=True, meta_layout="stacked", top_blank=2,
              cols=[("step_no", "Operation"), ("step", "Process Description"), ("fm", "Potential Failure Mode"),
                    ("effect", "Effect of Failure"), ("sev", "SEV"), ("cause", "Cause"), ("occ", "OCC"),
                    ("prev", "Preventive Control"), ("det_ctrl", "Detective Control"), ("det", "DET"),
                    ("special", "Key Char.")],
              meta=dict(pn="Customer Part No.", rev="Drawing Rev.", supplier="Supplier"), variant=1),
    "Y": dict(fmt="xlsx", ref=True, special=False, meta_layout="stacked", top_blank=1,
              cols=[("step_no", "Step"), ("step", "Operation Name"), ("fm", "Failure Mode"),
                    ("effect", "Consequence"), ("sev", "Sev."), ("cause", "Root Cause"), ("occ", "Occ."),
                    ("prev", "Prevention"), ("det_ctrl", "Detection Method"), ("det", "Det."),
                    ("ref", "Feature Ref")],
              meta=dict(pn="Part Number", rev="Issue", supplier="Supplier"), variant=2),
    "Z": dict(fmt="docx", ref=False, special=False, meta_layout="stacked", top_blank=0,
              cols=[("step_no", "Step No."), ("step", "Process Step"), ("fm", "Failure Mode"),
                    ("effect", "Potential Effect"), ("sev", "Severity"), ("cause", "Potential Cause"),
                    ("occ", "Occurrence"), ("prev", "Prevention Controls"), ("det_ctrl", "Detection Controls"),
                    ("det", "Detection")],
              meta=dict(pn="Part Number", rev="Revision", supplier="Supplier"), variant=0),
    "P": dict(fmt="xlsx", ref=False, special=True, meta_layout="stacked", top_blank=1,
              cols=[("step_no", "Operation No."), ("step", "Operation Description"), ("fm", "Failure Mode"),
                    ("effect", "Failure Effect"), ("sev", "Severity Rating"), ("cause", "Failure Cause"),
                    ("occ", "Occurrence Rating"), ("prev", "Current Prevention"), ("det_ctrl", "Current Detection"),
                    ("det", "Detection Rating"), ("special", "Special Char.")],
              meta=dict(pn="Drawing No.", rev="Rev Level", supplier="Manufacturer"), variant=1),
    "Q": dict(fmt="xls", ref=True, special=False, meta_layout="inline", top_blank=0,
              cols=[("step_no", "Seq"), ("step", "Process Item"), ("fm", "Mode of Failure"),
                    ("effect", "Effects"), ("sev", "S"), ("cause", "Causes"), ("occ", "O"),
                    ("prev", "Prevention Action"), ("det_ctrl", "Detection Action"), ("det", "D"),
                    ("ref", "Feature Ref.")],
              meta=dict(pn="PN", rev="Revision Level", supplier="Mfr"), variant=2),
}

CONTROL_PLAN = {
    "A": dict(fmt="xlsx", ref=True, special=True, meta_layout="stacked", top_blank=0, variant=0,
              cols=[("step_no", "Step No."), ("step", "Process Step"), ("char", "Characteristic"),
                    ("spec", "Specification"), ("tech", "Evaluation/Measurement Technique"),
                    ("size", "Sample Size"), ("freq", "Frequency"), ("method", "Control Method"),
                    ("reaction", "Reaction Plan"), ("ref", "Char Ref"), ("special", "Special Char")],
              meta=dict(pn="Part Number", rev="Revision", supplier="Supplier")),
    "B": dict(fmt="xlsx", ref=False, special=False, meta_layout="inline", top_blank=1, variant=1,
              cols=[("step_no", "Op No."), ("step", "Process Name"), ("char", "Product/Process Characteristic"),
                    ("spec", "Specification/Tolerance"), ("tech", "Measurement Technique"),
                    ("size", "Sample Size"), ("freq", "Sample Frequency"), ("method", "Control Method"),
                    ("reaction", "Reaction Plan")],
              meta=dict(pn="Part No.", rev="Rev.", supplier="Supplier")),
    "X": dict(fmt="pdf", ref=False, special=False, meta_layout="stacked", top_blank=0, variant=2,
              cols=[("step_no", "Op"), ("step", "Operation Description"), ("char", "Characteristic Description"),
                    ("spec", "Tolerance"), ("tech", "Inspection Method"), ("size", "Qty"),
                    ("freq", "Frequency of Check"), ("method", "Control Method"), ("reaction", "Reaction")],
              meta=dict(pn="Customer Part No.", rev="Drawing Rev.", supplier="Supplier")),
    "Y": dict(fmt="xls", ref=False, special=False, meta_layout="stacked", top_blank=2, variant=1,
              cols=[("step_no", "Step"), ("step", "Process"), ("char", "Control Item"),
                    ("spec", "Specification"), ("tech", "Gauge / Method"), ("size", "Sample"),
                    ("freq", "Freq"), ("method", "Control Method"), ("reaction", "Action if NOK")],
              meta=dict(pn="Part Number", rev="Issue", supplier="Supplier")),
    "P": dict(fmt="xlsx", ref=False, special=True, meta_layout="stacked", top_blank=1, variant=2,
              cols=[("step_no", "Process No."), ("step", "Process Name / Description"),
                    ("char", "Characteristic (Product/Process)"), ("spec", "Specification"),
                    ("tech", "Evaluation Technique"), ("size", "Sample Size"), ("freq", "Sample Frequency"),
                    ("method", "Control Method"), ("reaction", "Reaction Plan"), ("special", "Special Char. Class")],
              meta=dict(pn="Drawing No.", rev="Rev Level", supplier="Manufacturer")),
    "Q": dict(fmt="pdf", ref=False, special=False, meta_layout="stacked", top_blank=0, variant=1,
              cols=[("step_no", "Seq"), ("step", "Operation"), ("char", "Feature to Control"),
                    ("spec", "Tolerance"), ("tech", "Measuring Equipment"), ("size", "Samples"),
                    ("freq", "Frequency"), ("method", "Control Method"), ("reaction", "Corrective Action")],
              meta=dict(pn="PN", rev="Revision Level", supplier="Mfr")),
}

PFD = {
    "A": dict(fmt="pdf", mode="table", cols=["Step No.", "Process Description", "Type"],
              meta=dict(pn="Part Number", rev="Revision", supplier="Supplier"), variant=0),
    "B": dict(fmt="pdf", mode="table", cols=["Op No.", "Description", "Symbol"],
              meta=dict(pn="Part No.", rev="Rev.", supplier="Supplier"), variant=1),
    "X": dict(fmt="pdf", mode="lines", line="OP {n}  {name}",
              meta=dict(pn="Customer Part No.", rev="Drawing Rev.", supplier="Supplier"), variant=0),
    "Y": dict(fmt="pdf", mode="lines", line="Step {n}: {name}",
              meta=dict(pn="Part Number", rev="Issue", supplier="Supplier"), variant=2),
    "P": dict(fmt="pdf", mode="table", cols=["Seq", "Operation", "Category"],
              meta=dict(pn="Drawing No.", rev="Rev Level", supplier="Manufacturer"), variant=1),
    "Q": dict(fmt="pdf", mode="lines", line="{n} - {name}",
              meta=dict(pn="PN", rev="Revision Level", supplier="Mfr"), variant=0),
}

MTR = {
    "std": dict(material_label="Material Specification", pn_label="Part Number", rev_label="Revision"),
    "alt": dict(material_label="Material Spec", pn_label="Part No.", rev_label="Rev."),
    "odd": dict(material_label="Grade / Standard", pn_label="Customer Part No.", rev_label="Drawing Rev."),
    "odd2": dict(material_label="Material Standard", pn_label="Part Number", rev_label="Issue"),
    "new1": dict(material_label="Material Designation", pn_label="Drawing No.", rev_label="Rev Level"),
    "new2": dict(material_label="Alloy / Grade", pn_label="PN", rev_label="Revision Level"),
}


# --- value formatting --------------------------------------------------------------------------


def fmt_pn(pn: str, mode: str) -> str:
    return {"asis": pn, "space": pn.replace("-", " "), "lower": pn.lower()}[mode]


def fmt_rev(rev: str, mode: str) -> str:
    return {"plain": rev, "rev_dot": f"Rev. {rev}", "rev_dash": f"REV-{rev}"}[mode]


def _n(v: Decimal, places: int | None = None) -> str:
    return str(v) if places is None else f"{v:.{places}f}"


def spec_text(c: Char, fmt: str) -> str:
    """One-cell drawing requirement in the style's wording."""
    nom, up, lo = c.nominal, c.up, c.lo
    ll, ul = c.lower_limit, c.upper_limit
    if c.kind == "gdt":
        return "POS \u2300 0.10 A B" if fmt != "alt" else "\u2316 \u2300 0.10 A B"
    if c.kind == "reference":
        return f"({nom} {_unit_word(c)})" if fmt == "units" else f"({nom})"
    if c.kind == "basic":
        return f"{nom} {_unit_word(c)} BASIC" if fmt == "units" else f"{nom} BASIC"
    sym = c.kind == "bilateral" and up == -lo
    unit = _unit_word(c)
    if fmt == "dev":
        if c.kind == "bilateral":
            return f"{nom} \u00b1{up}" if sym else f"{nom} +{up}/-{abs(lo)}"
        return {"limits": f"{ll} / {ul}", "max": f"{ul} max", "min": f"{ll} min"}[c.kind]
    if fmt == "alt":
        if c.kind == "bilateral":
            return f"{nom} +{up}/-{abs(lo)}"
        return {"limits": f"{ll} \u2013 {ul}", "max": f"max {ul}", "min": f"min {ll}"}[c.kind]
    dia = "\u00d8" if "diameter" in c.name.lower() else ""
    if c.kind == "bilateral":
        return f"{dia}{nom} \u00b1{up} {unit}" if sym else f"{dia}{nom} +{up}/-{abs(lo)} {unit}"
    if c.kind == "limits":
        return f"{ll} \u2013 {ul} {unit}"
    if c.kind == "max":
        return f"Ra \u2264 {ul} {unit}" if "Ra" in c.name else f"\u2264 {ul} {unit}"
    return f"Min {ll} {unit}"


def _unit_word(c: Char) -> str:
    return "\u00b5m" if c.unit == "um" else "mm"


def special_cell(c: Char, mode: str) -> str:
    s = c.special
    if mode == "symbol":
        return "◆" if s else ""
    if mode == "class":
        return s or "-"
    if mode == "yn":
        return "Y" if s else "N"
    if mode == "word":
        return {"CC": "Critical", "SC": "Significant"}.get(s, "—")
    if mode == "diamond":
        return "♦" if s else ""
    return ""


def drawing_row(c: Char, style: dict, n: int) -> dict[str, str]:
    """All cells for one drawing characteristic, keyed by column key."""
    f = style["spec_fmt"]
    row = {"cid": style["cid_fmt"].format(n=n), "name": c.name, "unit": c.unit,
           "special": special_cell(c, style["special_mode"]), "note": "", "nominal": "", "up": "", "lo": "",
           "ll": "", "ul": "", "spec": spec_text(c, f)}  # fmt: skip
    if style["special_mode"] == "name_prefix" and c.special:
        row["name"] = "◆ " + c.name
    if style["mode"] == "split":
        if c.kind == "bilateral":
            row["nominal"] = str(c.nominal)
            row["up"] = f"+{c.up}"
            row["lo"] = str(abs(c.lo)) if style.get("unsigned_lo") else f"-{abs(c.lo)}"
            if style.get("unsigned_lo"):
                row["up"] = str(c.up)
        elif c.kind == "limits":
            row["ll"], row["ul"] = str(c.lower_limit), str(c.upper_limit)
        elif c.kind == "max":
            row["ul"] = str(c.upper_limit)
        elif c.kind == "min":
            row["ll"] = str(c.lower_limit)
        elif c.kind in ("reference", "basic"):
            row["nominal"] = str(c.nominal)
            row["note"] = "REF" if c.kind == "reference" else "BASIC"
        elif c.kind == "gdt":
            row["note"] = spec_text(c, "dev")
    return row
