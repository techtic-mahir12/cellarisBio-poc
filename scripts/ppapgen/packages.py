# ruff: noqa: E501
"""Package definitions. TEST packages use styles, layouts and file formats that no DEV package uses.

Round 1 TEST packages (styles X/Y/Z) were read and diagnosed after the first evaluation, so they became
DEV packages dev-09..dev-14. The current TEST set is new and was never looked at while tuning.
"""

COMMON = dict(boundary=False, inch=False, scanned_mtr=False, names="descriptive", noise={})

DEV = [
    dict(COMMON, pid="dev-01", pn="ABC-100", rev="B", material="AISI 1045", seed=101, draw="A", insp="A", pfd="A", pfmea="A", cp="A", mtr="std", support="psw",
         defects=[], boundary=True, noise={"inspection": ("space", "rev_dot"), "control_plan": ("lower", "plain")}),
    dict(COMMON, pid="dev-02", pn="XYZ-2040", rev="C", material="EN AW-6061 T6", seed=102, draw="B", insp="B", pfd="B", pfmea="B", cp="B", mtr="alt", support="psw",
         defects=["revision_mismatch", "out_of_tolerance"]),
    dict(COMMON, pid="dev-03", pn="JGA-7710", rev="A", material="AISI 4140", seed=103, draw="C", insp="C", pfd="A", pfmea="C", cp="A", mtr="std", support="psw",
         defects=["part_number_mismatch"]),
    dict(COMMON, pid="dev-04", pn="KLM-330", rev="D", material="SAE 1018", seed=104, draw="A", insp="A", pfd="B", pfmea="A", cp="B", mtr="alt", support="psw",
         defects=["material_mismatch", "missing_characteristic"]),
    dict(COMMON, pid="dev-05", pn="PQR-5120", rev="02", material="ASTM A36", seed=105, draw="B", insp="C", pfd="A", pfmea="B", cp="A", mtr="std", support="psw",
         defects=["fmea_cp_gap", "weak_control"], noise={"material_test_report": ("asis", "rev_dash")}),
    dict(COMMON, pid="dev-06", pn="TRS-908", rev="B", material="AISI 316L", seed=106, draw="C", insp="B", pfd="B", pfmea="C", cp="B", mtr="alt", support="psw",
         defects=["special_char_inconsistent", "pfd_pfmea_gap"]),
    dict(COMMON, pid="dev-07", pn="WVU-1201", rev="C", material="EN 10083-2 C45", seed=107, draw="A", insp="A", pfd="A", pfmea="A", cp="A", mtr="std", support="psw",
         defects=["out_of_tolerance"], scanned_mtr=True),
    dict(COMMON, pid="dev-08", pn="DEF-460", rev="B", material="AISI 1045", seed=108, draw="B", insp="A", pfd="B", pfmea="B", cp="B", mtr="std", support="psw",
         defects=[], inch=True, noise={"pfmea": ("space", "rev_dash")}),
]

DEV_ROUND2 = [  # the first TEST set. Its misses were read, so it is dev data now, not held-out
    dict(COMMON, pid="dev-09", pn="GHI-250", rev="A", material="AISI 1045", seed=201, draw="X", insp="X", pfd="X", pfmea="X", cp="Y", mtr="odd", support="packaging",
         defects=[], boundary=True, names="opaque", noise={"process_flow_diagram": ("space", "plain")}),
    dict(COMMON, pid="dev-10", pn="NOP-8800", rev="B", material="AISI 4140", seed=202, draw="Y", insp="Y", pfd="Y", pfmea="Y", cp="X", mtr="odd2", support="packaging",
         defects=["revision_mismatch", "fmea_cp_gap"], names="opaque"),
    dict(COMMON, pid="dev-11", pn="QRS-615", rev="C", material="EN AW-6061 T6", seed=203, draw="Z", insp="Z", pfd="X", pfmea="Z", cp="Y", mtr="std", support="letter",
         defects=["out_of_tolerance", "missing_characteristic"]),
    dict(COMMON, pid="dev-12", pn="UVW-3090", rev="A", material="SAE 1018", seed=204, draw="X", insp="XP", pfd="Y", pfmea="X", cp="X", mtr="std", support="packaging",
         defects=["part_number_mismatch", "special_char_inconsistent"], scanned_mtr=True, names="opaque"),
    dict(COMMON, pid="dev-13", pn="BCD-742", rev="D", material="ASTM A36", seed=205, draw="Y", insp="YX", pfd="X", pfmea="Y", cp="Y", mtr="odd", support="letter",
         defects=[], inch=True, noise={"control_plan": ("lower", "rev_dash")}),
    dict(COMMON, pid="dev-14", pn="EFG-1180", rev="B", material="AISI 316L", seed=206, draw="Z", insp="YL", pfd="Y", pfmea="Z", cp="X", mtr="odd2", support="packaging",
         defects=["material_mismatch", "pfd_pfmea_gap", "weak_control", "fmea_cp_gap"], names="opaque"),
]

DEV = DEV + DEV_ROUND2
TEST = [  # fresh held-out packages: new wording, layouts, part masters (seeds) and file formats
    dict(COMMON, pid="test-01", pn="HJK-5501", rev="C", material="AISI 4140", seed=301, draw="P", insp="P", pfd="P", pfmea="P", cp="P", mtr="new1", support="letter",
         defects=[], boundary=True),
    dict(COMMON, pid="test-02", pn="LMN-1042", rev="B", material="EN AW-6061 T6", seed=302, draw="Q", insp="Q", pfd="Q", pfmea="Q", cp="Q", mtr="new2", support="packaging",
         defects=["revision_mismatch", "fmea_cp_gap"], names="opaque"),
    dict(COMMON, pid="test-03", pn="RST-770", rev="A", material="SAE 1018", seed=303, draw="P", insp="P", pfd="Q", pfmea="Q", cp="P", mtr="new2", support="letter",
         defects=["out_of_tolerance", "missing_characteristic"]),
    dict(COMMON, pid="test-04", pn="UVX-9001", rev="D", material="ASTM A36", seed=304, draw="Q", insp="Q", pfd="P", pfmea="P", cp="Q", mtr="new1", support="packaging",
         defects=["part_number_mismatch", "special_char_inconsistent"], scanned_mtr=True, names="opaque"),
    dict(COMMON, pid="test-05", pn="CDE-318", rev="B", material="AISI 316L", seed=305, draw="P", insp="Q", pfd="P", pfmea="P", cp="P", mtr="new1", support="letter",
         defects=[], inch=True),
    dict(COMMON, pid="test-06", pn="FGH-6620", rev="A", material="EN 10083-2 C45", seed=306, draw="Q", insp="P", pfd="Q", pfmea="Q", cp="Q", mtr="new2", support="packaging",
         defects=["material_mismatch", "pfd_pfmea_gap", "weak_control", "fmea_cp_gap"], names="opaque"),
]
