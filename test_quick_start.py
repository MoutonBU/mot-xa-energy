import os, sys
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import mot_xa_energy as M, quick_start as Q
from PySide6.QtWidgets import QApplication
app = QApplication.instance() or QApplication([])
w = M.MainWindow(); w.show()
for k, n in ((0, 0), (1, 0), (2, 0)):
    d = Q.QuickAdd(w); d.kind.setCurrentIndex(k)
    if k == 0: d.r_area.setValue(14.5); d.r_type.setCurrentText("Kitchen")
    else: d.parts["w" if k == 1 else "d"][3].setValue(2)
    Q.QuickAdd.exec = lambda self, d=d: (setattr(Q, "_d", d), 1)[1]
    Q.QuickAdd.__init__  # keep
r0, w0, d0 = w.room_table.rowCount(), w.sched_table.rowCount(), w.door_table.rowCount()
class _D(Q.QuickAdd):
    seq = []
    def exec(self):
        k = _D.seq.pop(0); self.kind.setCurrentIndex(k)
        if k == 0: self.r_type.setCurrentText("Kitchen"); self.r_area.setValue(14.5)
        else: self.parts["w" if k == 1 else "d"][3].setValue(2)
        return 1
Q.QuickAdd = _D
_D.seq = [0, 1, 2]
for _ in range(3): Q.quick_add(w)
assert w.room_table.rowCount() == r0 + 1 and w.room_table.item(r0, 0).text() == "Kitchen" and w.room_table.item(r0, 1).text() == "14.5"
assert w.sched_table.rowCount() == w0 + 2 and w.door_table.rowCount() == d0 + 2
print("ok quick add")
class _C(Q.CoverQuick):
    def exec(self):
        self.stand.setValue(600); self.cov.setValue(50); self.far.setValue(0.6); self.fp.setValue(240); self.st.setValue(2)
        assert "Careful" in self.msg.text() and "FAR" in self.msg.text(), self.msg.text()
        return 1
Q.CoverQuick = _C
Q.cover_quick(w)
assert w.cov_stand.value() == 600 and w.cov_maxcov.value() == 50 and w.cov_blocks.rowCount() == 1 and w.cov_blocks.item(0, 1).text() == "240.0"
print("ok cover quick")
