"""Fenestration as in SANS 10400-XA editions 2 and 3: what counts as nett floor area, frames included, table 4 above 20 %."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication
app = QApplication([])
import mot_xa_energy as M
# nett floor area (3.14): passages, stairs and stores count, garages and outdoor spaces do not
assert all(not M.xa_area_excluded(n) for n in ("Bedroom 1", "Passage", "Stairs", "Store room", "Linen", "Garage flat"))
assert all(M.xa_area_excluded(n) for n in ("Garage", "Double garage", "Stoep", "Carport", "Covered patio"))
w = M.MainWindow()
R, O = M.Room, M.Opening
state = {}
w.xa_rooms = lambda: state["rooms"]
w.xa_schedule = lambda: state["sched"]


def run(rooms, sched, glass=None):
    state.update(rooms=rooms, sched={o.tag: o for o in sched})
    w.xa_glass = {t: dict(g) for t, g in (glass or {}).items()}
    w._run_xa_inner()
    return w.xa_fen_results


win = lambda tag, wd, ht, qty=1: O(tag, wd, ht, 85.0, 50.0)
# 60 m2 lounge + 20 m2 passage + 40 m2 garage; 15 m2 of window = 18.75 % of 80 m2 (25 % of the lounge alone, 12.5 % with the garage)
rooms = [R("Lounge", 60.0, "W1:5", facing="T"), R("Passage", 20.0), R("Garage", 40.0, "W2:1", facing="T")]
f = run(rooms, [win("W1", 2000, 1500), win("W2", 1000, 1000)])[0]
assert abs(f["nfa"] - 80.0) < 1e-6 and abs(f["fen"] - 15.0) < 1e-6 and abs(f["pct"] - 18.75) < 1e-6, f
assert f["within"] and f["ok"]
# above 20 %: 18 m2 of 80 = 22.5 % -> table 4 row 25 %: U 5.20, SHGC 0.49 unshaded, 0.66 shaded
rooms[0].tags = "W1:6"
S = [win("W1", 2000, 1500), win("W2", 1000, 1000)]
f = run(rooms, S)[0]
assert not f["ok"] and f["verdict"] == "CHOOSE THE FRAMES", f                       # glass U alone may not be used (5.3.1)
dbl = {"type": "Double glazed reflective / solar control (U 2.8, S 0.35)", "U": 2.8, "S": 0.35, "E": 1.0, "frame": "Aluminium - no thermal break (U 5.9)", "UF": 5.9}
f = run(rooms, S, {"W1": dbl})[0]
assert f["ok"] and f["verdict"] == "MEETS TABLE 4", f
clr = dict(dbl, type="Double glazed clear, air (U 3.0, S 0.70)", U=3.0, S=0.70)
f = run(rooms, S, {"W1": clr})[0]
assert not f["ok"] and f["verdict"] == "FAILS TABLE 4", f                            # SHGC 0.70 is over 0.49
# the SANS 204:2011 figures no longer decide, unless the 15 % limit of the 2011 edition is set
assert M.fen_verdict(20, False, False, True, False) == (True, "MEETS TABLE 4") and M.fen_verdict(20, False, True, False, False)[0] is False
assert M.fen_verdict(15, False, True, False, True)[0] is True
txt = " ".join(w._screening_statement())
assert "Does not comply yet" in txt and "information only" in txt, txt
w._summary_rows(); w._fill_fix_box()
print("ok fenestration")
# light and ventilation page: frames count in the 20 %, so a wider frame changes nothing
a = M.check_room(R("Lounge", 20.0, "W1:1"), {"W1": win("W1", 2000, 1500)}, 10.0)
b = M.check_room(R("Lounge", 20.0, "W1:1"), {"W1": M.Opening("W1", 2000, 1500, 85.0, 50.0, frame_mm=100.0)}, 10.0)
assert a["glaze_pct"] == b["glaze_pct"] == 15.0 and b["glazed"] < a["glazed"]
w.update_glazing_status()
print("ok light page")
# ---- wall weight decides heavy or light
import re
for nm, pr in M.XA_PRESETS.items():
    if pr[0] in (M.W_HEAVY, M.W_LIGHT):
        el = {"name": nm, "type": pr[0], "layers": [M.make_layer(l) for l in pr[2]]}
        m, src = M.wall_mass(el)
        assert m is not None and M.xa_wall_type(el) == pr[0], (nm, m)
        print("   %4.0f kg/m2  %s" % (m, nm))
aac = {"name": "AAC", "type": M.W_HEAVY, "layers": [M.make_layer({"mat": "AAC block (aerated concrete ~600 kg/m3)", "t": 200})]}
c = M.xa_check_element(aac, "1")
assert c["type"] == M.W_LIGHT and c["req"] == 2.2 and not c["ok"]                     # called heavy, but it is not
assert M.xa_check_element(dict(aac, mass_kg=300), "1")["req"] == 0.60
assert M.xa_wall_type({"type": M.W_HEAVY, "layers": [M.make_layer({"mat": "Custom (type conductivity)", "t": 200})]}) == M.W_HEAVY   # not known: as chosen
print("ok wall weight")
# ---- room names, also in Afrikaans, and types set by hand
K = M.room_kind
for n_, k_ in {"Gang": "passage", "Ingangsportaal": "passage", "Motorhuis": "garage", "Dubbelmotorhuis": "garage", "Voorstoep": "outside", "Stoorkamer": "store",
               "Gastetoilet": "wc", "Badkamer": "bath", "Hoofslaapkamer": "room", "Kombuis": "room", "Bedroom 1": "room", "Passage": "passage", "Bathroom 2": "bath", "WC": "wc"}.items():
    assert K(n_) == k_, (n_, K(n_))
assert M.is_bedroom("Slaapkamer 2") and M.is_bedroom("Main Bed") and not M.is_bedroom("Bathroom") and not M.is_bedroom("Badkamer")
assert K("Braai room") == "outside"
M.ROOM_TYPES["braai room"] = "room"
assert K("Braai  Room") == "room" and not M.xa_area_excluded("Braai room") and w.project_data()["room_types"] == {"braai room": "room"}
w._apply_project_data({"rooms": [], "schedule": [], "rules": None})
assert not M.ROOM_TYPES and w._calc_rules == 0
print("ok room types")
# ---- an overhang counts only when it also goes past both sides
sh = dict(clr, S=0.55, type="Custom", frame="Aluminium - no thermal break (U 5.9)", P=2000.0, P_src="manual")
w.xa_rooms = lambda: state["rooms"]
w.xa_schedule = lambda: state["sched"]
f = run(rooms, S, {"W1": sh})[0]
assert not f["ok"] and any("both sides" in n for n in w.xa_orient["notes"]), (f, w.xa_orient["notes"])
f = run(rooms, S, {"W1": dict(sh, side="yes", side_src="manual")})[0]
assert f["ok"], f                                                                    # SHGC 0.55 is under 0.66 when shaded
print("ok shading sides")
