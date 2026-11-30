import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import mot_xa_energy as M, detail_generator as gen
from PySide6.QtWidgets import QApplication
app = QApplication.instance() or QApplication([])
w = M.MainWindow(); w.show()
w.main_tabs.setCurrentIndex(w._tab_index("Detail tool")); app.processEvents()
gp = w._det_gen
assert w._det_win is gp.win
assert not gp.fold_req.body.isVisibleTo(gp) and not gp.fold_mine.body.isVisibleTo(gp)
# draw only: no notes on the drawing, notes held back
gp._drawn(gen.clean_spec(gen.SAMPLE_SPEC), "", False); app.processEvents()
assert gp.b_notes.isEnabled(), "Add the notes should be ready"
import json
from pathlib import Path
ed = json.loads(Path(gp.win.edits_path()).read_text(encoding="utf-8"))
assert ed["specs"] == {}, "drawn without notes"
assert not gp.fold_req.body.isVisibleTo(gp), "request folds away after drawing"
gp.add_notes(); app.processEvents()
ed = json.loads(Path(gp.win.edits_path()).read_text(encoding="utf-8"))
assert ed["specs"], "notes added"
assert not gp.b_notes.isEnabled()
gp._drawn(gen.clean_spec(gen.SAMPLE_SPEC), "", True)
ed = json.loads(Path(gp.win.edits_path()).read_text(encoding="utf-8"))
assert ed["specs"]
gp.fold_req.set_open(True); assert gp.fold_req.body.isVisibleTo(gp)
import glob
for _f in glob.glob(os.path.join(os.path.dirname(os.path.abspath(__file__)), "outputs", "generated_Sample_*")):
    os.remove(_f)
print("ok detail gen ui")
