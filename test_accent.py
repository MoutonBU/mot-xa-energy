"""Each tool's colour runs through the whole tool: the style sheet's reds become the tool's colour, and go back on the start screen."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication
import mot_xa_energy as M
import ui_extras as ux
app = QApplication.instance() or QApplication([])
base = M._final_qss()
assert "#d8132b" in base
r = M._accent_rules("#8b5cf6")                                   # only the red rules, in purple
assert r and "#d8132b" not in r.lower() and "#8b5cf6" in r.lower() and len(r) < len(base) / 2, len(r)
assert M.accent_qss(base, "#d8132b") == base and M.accent_qss(base, None) == base
import app_shell as sh
sh.ACC[0] = "#8b5cf6"
assert sh._palette(False)["hot"] != sh._palette0(False)["hot"] and sh._palette(True)["accent"] != sh._palette0(True)["accent"]
sh.ACC[0] = None
assert sh._palette(False) == sh._palette0(False)
print("ok")

# the glow under the buttons follows the open tool
import button_fx as bf
from PySide6.QtGui import QColor as _QC
w = M.MainWindow(); w.show()
w.main_tabs.setCurrentIndex(w._tab_index("Costing"))
for _ in range(10): app.processEvents()
_c = _QC(sh.TOOL_COL["costing"])                                 # Costing's own colour, whatever it is set to
assert bf.GLOW == (_c.red(), _c.green(), _c.blue()), bf.GLOW
w.main_tabs.setCurrentIndex(w._tab_index("Start"))
for _ in range(10): app.processEvents()
assert bf.GLOW == (216, 19, 43), bf.GLOW
print("ok glow")
