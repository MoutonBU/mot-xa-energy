import os, sys, time
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication, QMenu
from PySide6.QtGui import QContextMenuEvent
from PySide6.QtCore import QPoint
import mot_xa_energy as M, simple_view as SV
app = QApplication([])
M.save_settings = lambda *a, **k: None
w = M.MainWindow(); w.resize(1500, 900); w.show()
def pump(s):
    t = time.time()
    while time.time() - t < s: app.processEvents()
pump(0.8)
M.SETTINGS["simple_view"] = True
w.main_tabs.setCurrentIndex(w._tab_index("SDP Creator")); pump(0.8)
pg = w.main_tabs.currentWidget(); pg.steps.go(2); pump(0.8)
roads = [b for b in pg.findChildren(M.QGroupBox) if b.title() == "Roads"][0]
def vis(widget): return widget.isVisible()
assert not pg.road_w.isVisible() and not pg.left_sp.isVisible() and not pg.road_smooth.isVisible(), "settings are tucked away"
btns = [b for b in roads.findChildren(M.QPushButton) if b.text() in ("Draw a road", "Draw a pathway", "Park along the roads")]
assert len(btns) == 3 and all(b.isVisible() for b in btns), "the actions stay"
assert not [b for b in roads.findChildren(M.QPushButton) if "contour" in b.text().lower() and b.isVisible()]
more = roads._sv.btn; assert more.isVisible() and "More settings" in more.text()
# the values are untouched
pg.road_w.setValue(9); assert pg.road_w.value() == 9
more.click(); pump(0.2)
assert pg.road_w.isVisible() and pg.left_sp.isVisible() and "Fewer" in more.text()
more.click(); pump(0.2); assert not pg.road_w.isVisible() and pg.road_w.value() == 9
# the tool shows a hidden thing by itself: it goes away again
pg.road_w.parentWidget().show(); pump(0.2); assert not pg.road_w.isVisible()
# the switch: everything shows, and back
w.toggle_simple_view(); pump(0.3)
assert M.SETTINGS["simple_view"] is False and pg.road_w.isVisible() and not more.isVisible()
w.toggle_simple_view(); pump(0.3)
assert M.SETTINGS["simple_view"] is True and not pg.road_w.isVisible() and more.isVisible()
# Energy (XA) is a set-and-go tool: its sections are simplified; form tabs (Costing) keep every field
w.main_tabs.setCurrentIndex(w._tab_index("Energy (XA)")); pump(0.6)
xa = w.main_tabs.currentWidget()
assert [g for g in xa.findChildren(M.QGroupBox) if g.__dict__.get("_sv")], "XA is not simplified"
w.main_tabs.setCurrentIndex(w._tab_index("Costing (WIP)")); pump(0.4)
assert not [g for g in w.main_tabs.currentWidget().findChildren(M.QGroupBox) if g.__dict__.get("_sv")], "Costing must keep its fields"
# right-click: what is this? then ask the guide
w.main_tabs.setCurrentIndex(w._tab_index("SDP Creator")); pump(0.5)
b = btns[0]
b.setToolTip("Click along the road you want, double-click to finish.")
asked = []
w._help.panel.ask = lambda q: asked.append(q)
def fake_exec(self, *a, **k):
    acts = {x.text(): x for x in self.actions()}
    assert any("Click along the road" in t for t in acts), list(acts)
    return acts["Ask the guide about this"]
SV._run_menu = fake_exec
f = SV._FILTER[0]
ev = QContextMenuEvent(QContextMenuEvent.Reason.Mouse, QPoint(3, 3), QPoint(3, 3))
assert f.eventFilter(b, ev) is True and asked == ["what does Draw a road do"], asked
print("ok simple view")
# recommended settings: change a hidden value, open More settings, reset
w.main_tabs.setCurrentIndex(w._tab_index("SDP Creator")); pump(0.4)
_g = [g for g in pg.findChildren(M.QGroupBox) if g.__dict__.get("_sv") and g.__dict__["_sv"].snap]
assert _g, "no group with a snapshot"
_G = _g[0].__dict__["_sv"]
_w, _v = _G.snap[0]
try:
    _w.setValue(_v + 3) if hasattr(_w, "setValue") else _w.setChecked(not _v)
except Exception:
    pass
_G.reset(); pump(0.1)
assert (_w.value() if hasattr(_w, "value") else _w.isChecked()) == _v, "reset failed"
print("ok recommended")
