import os, glob
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import mot_xa_energy as M, detail_generator as gen, detail_crop as DC, detail_to_dwg as core
import mot_detail_notes_app as dn
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QImage, QColor
app = QApplication.instance() or QApplication([])
w = M.MainWindow(); w.show()
w.main_tabs.setCurrentIndex(w._tab_index("Detail tool")); app.processEvents()
gp = w._det_gen
gp._drawn(gen.clean_spec(gen.SAMPLE_SPEC), "", True)
for _ in range(40): app.processEvents()
win = gp.win
# paper display: white page, soil brown in the display copy only
assert dn.PAPER[0] and win.view.backgroundBrush().color().name() == "#ffffff"
doc = core.load_doc(win.work_dxf)
pd = DC.paper_doc(doc)
def cols(d): return {tuple((e.dxf.true_color >> 16 & 255, e.dxf.true_color >> 8 & 255, e.dxf.true_color & 255)) for e in d.modelspace().query("HATCH") if e.dxf.hasattr("true_color") and e.dxf.true_color}
assert (217, 217, 217) in cols(doc) and (153, 102, 51) in cols(pd) and (217, 217, 217) not in cols(pd), (cols(doc), cols(pd))
assert (217, 217, 217) in cols(core.load_doc(win.work_dxf)), "the file itself must keep its colours"
img = win.view.grab().toImage()
c = QColor(img.pixel(5, img.height() // 2))
assert c.red() > 240 and c.green() > 240, c.name()
# crop
ext = win.extents
print("extents", ext)
x0, y0, x1, y1 = win.extents
n_before = len(list(doc.modelspace()))
new, kept = DC.crop_doc(doc, x0, y0, (x0 + x1) / 2, (y0 + y1) / 2)
assert kept > 0
src_name = win.src.name
win.set_tool("crop")
win.on_click(x0, y0, 1); win.on_click((x0 + x1) / 2, (y0 + y1) / 2, 1)
for _ in range(40): app.processEvents()
assert "_crop_" in win.src.name, win.src.name
d2 = core.load_doc(win.work_dxf)
bx = [e for e in d2.modelspace().query("HATCH")]
from ezdxf import bbox
ex = bbox.extents(d2.modelspace())
assert ex.extmax.x <= (x0 + x1) / 2 + 1e-3 and ex.extmax.y <= (y0 + y1) / 2 + 1e-3, (ex.extmax, (x0 + x1) / 2)
for f in set(glob.glob(os.path.join(str(dn.OUT_DIR), "generated_Sample_*")) + glob.glob(os.path.join(str(dn.OUT_DIR), "*_crop_*"))):
    os.remove(f)
win.view.grab().save("/tmp/claude-0/-home-claude/3e984422-d403-5b77-8b1a-953c242365ed/scratchpad/paper.png") if os.environ.get("SHOT") else None
print("ok paper and crop")
