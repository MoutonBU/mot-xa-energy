import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import mot_xa_energy as M, undo_delete as U
from PySide6.QtWidgets import QApplication, QMessageBox
app = QApplication.instance() or QApplication([])
w = M.MainWindow(); w.show()
assert getattr(w, "_undo", None) is not None
file_menu = [a for a in w.menuBar().actions() if a.text() == "File"][0].menu()
assert file_menu.actions()[0].text() == "Undo last delete" and not file_menu.actions()[0].isEnabled()

def fill():
    for T in (w.sched_table, w.door_table, w.room_table): T.setRowCount(0)
    w.add_sched_row(["W1", 900, 1200, 85, 50, "Window"]); w.add_sched_row(["W2", 600, 600, 85, 50, "Window"])
    w.add_sched_row(["D1", 813, 2032, 0, 100, "Door"], w.door_table)
    for n, a in (("Kitchen", 14.5), ("Bedroom 1", 12), ("Bath", 5)): w.add_room_row([n, a, "W1:1", False, False])
fill()
names = lambda T: [T.item(r, 0).text() for r in range(T.rowCount())]

# remove selected rooms, then undo
w.room_table.selectRow(0)
w._remove_selected(w.room_table)
assert names(w.room_table) == ["Bedroom 1", "Bath"], names(w.room_table)
assert w._undo.can_undo() and not w._undo.btn.isHidden() and file_menu.actions()[0].isEnabled()
assert "1 room" in w._undo.btn.text()
assert w._undo.undo()
assert names(w.room_table) == ["Kitchen", "Bedroom 1", "Bath"] and w.room_table.item(0, 1).text() in ("14.5", "14.50")
assert not w._undo.can_undo() and w._undo.btn.isHidden()

# remove all windows (answer Yes), undo brings both back; doors untouched
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes)
w._remove_all(w.sched_table)
assert w.sched_table.rowCount() == 0 and names(w.door_table) == ["D1"]
assert w._undo.undo() and names(w.sched_table) == ["W1", "W2"] and names(w.door_table) == ["D1"]

# nothing selected: no undo entry
w.room_table.clearSelection(); w._remove_selected(w.room_table)
assert not w._undo.can_undo()

# a later change asks before undoing; No keeps things as they are
w.room_table.selectRow(2); w._remove_selected(w.room_table)
w.add_room_row(["Study", 9, "", False, False])
asked = []
QMessageBox.question = staticmethod(lambda *a, **k: asked.append(1) or QMessageBox.StandardButton.No)
assert not w._undo.undo() and asked and "Study" in names(w.room_table) and w._undo.can_undo()
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes)
assert w._undo.undo() and "Bath" in names(w.room_table) and "Study" not in names(w.room_table)

# energy elements
w.xa_elements = [{"name": "Wall A", "type": "wall", "films": True, "layers": []}, {"name": "Wall B", "type": "wall", "films": True, "layers": []}]
tok = w._undo_begin("1 element"); w.xa_elements.pop(0); w._undo_done(tok)
assert [e["name"] for e in w.xa_elements] == ["Wall B"]
assert w._undo.undo() and [e["name"] for e in w.xa_elements] == ["Wall A", "Wall B"]

# opening or starting another project drops the copies
fill(); w.room_table.selectRow(0); w._remove_selected(w.room_table); assert w._undo.can_undo()
w.new_project(ask=False); assert not w._undo.can_undo() and w._undo.btn.isHidden()
print("ok undo delete")
