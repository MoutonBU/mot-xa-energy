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
