import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import plain_errors as P

# technical lines become plain words, the person's own wording stays, the technical line goes to the bottom
r = P.rewrite("The project could not be saved:\n[Errno 13] Permission denied: 'C:\\\\Jobs\\\\a.json'")
assert r.startswith("The project could not be saved.") and "What to do:" in r and "open in another program" in r, r
assert r.rstrip().endswith("Permission denied: 'C:\\\\Jobs\\\\a.json'"), r
r = P.rewrite("The file could not be read ([Errno 2] No such file or directory: 'a.csv').")
assert r.startswith("The file could not be read.") and "not there any more" in r, r
assert "Check for updates" in P.rewrite("No module named 'openpyxl'") and "(openpyxl)" in P.rewrite("No module named 'openpyxl'")
assert "internet" in P.rewrite("<urlopen error [Errno 11001] getaddrinfo failed>")
assert "damaged" in P.rewrite("Could not open file: Expecting value: line 1 column 1 (char 0)")
# ordinary messages are left alone, also ones that only look like numbers
for t in ("Saved: C:\\a.xlsx", "Erf 401 has no stand number.", "Import a quantity surveyor's bill first.", "429 m2 of roof"):
    assert P.rewrite(t) == t, t
assert P.rewrite(P.rewrite("x: [Errno 28] No space left on device")) == P.rewrite("x: [Errno 28] No space left on device")   # once only

# every warning box goes through it
from PySide6.QtWidgets import QApplication, QMessageBox, QMainWindow
app = QApplication.instance() or QApplication([])
shown = []
QMessageBox.warning = staticmethod(lambda *a, **k: shown.append(a[2]) or QMessageBox.StandardButton.Ok)
P.install(QMessageBox); P.install(QMessageBox)
QMessageBox.warning(None, "Costing", "The file could not be written:\n[Errno 13] Permission denied: 'b.xlsx'")
assert len(shown) == 1 and "What to do:" in shown[0] and shown[0].count("What to do:") == 1, shown

# an error nobody caught says so in the status bar, not in a pop-up, and not over and over
w = QMainWindow(); w.show(); app.setActiveWindow(w); app.processEvents()
P._LAST[0] = 0
P.on_uncaught(PermissionError(13, "Permission denied"), app)
assert "your work is safe" in w.statusBar().currentMessage() and "Report a bug" in w.statusBar().currentMessage()
w.statusBar().clearMessage(); P.on_uncaught(ValueError("x"), app)
assert w.statusBar().currentMessage() == ""          # quiet for a while after the first
print("ok plain errors")
