"""Quick add for Light & ventilation: say what you are adding in plain words and fill in two or three boxes; the program fills in everything else with sensible values."""
from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QLabel, QLineEdit, QSpinBox, QStackedWidget, QVBoxLayout, QWidget)

ROOMS = ["Bedroom", "Main bedroom", "Living room", "Dining room", "Kitchen", "Bathroom", "Toilet", "Study", "Passage", "Laundry", "Garage", "Store room", "Other..."]
WINDOWS = [("Standard window 900 x 1200", 900, 1200), ("Small window 600 x 600", 600, 600), ("Wide window 1800 x 1200", 1800, 1200), ("Tall window 600 x 1500", 600, 1500), ("Other size...", 900, 1200)]
DOORS = [("Standard door 813 x 2032", 813, 2032), ("Wide door 914 x 2032", 914, 2032), ("Sliding door 1800 x 2100", 1800, 2100), ("Garage door 2400 x 2100", 2400, 2100), ("Other size...", 900, 2100)]


class QuickAdd(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Quick add")
        self.setMinimumWidth(420)
        v = QVBoxLayout(self)
        v.addWidget(QLabel("<b>What do you want to add?</b>"))
        self.kind = QComboBox()
        self.kind.addItems(["A room", "A window", "A door"])
        v.addWidget(self.kind)
        self.st = QStackedWidget()
        v.addWidget(self.st)
        # room
        rw = QWidget(); rf = QFormLayout(rw)
        self.r_type = QComboBox(); self.r_type.addItems(ROOMS)
        self.r_name = QLineEdit(); self.r_name.setPlaceholderText("Only if you want your own name")
        self.r_area = QDoubleSpinBox(); self.r_area.setRange(0, 500); self.r_area.setDecimals(1); self.r_area.setSuffix(" m2"); self.r_area.setValue(12)
        rf.addRow("Room", self.r_type); rf.addRow("Name (optional)", self.r_name); rf.addRow("Floor area", self.r_area)
        self.st.addWidget(rw)
        # window / door share a layout
        self.parts = {}
        for key, presets, tag in (("w", WINDOWS, "W"), ("d", DOORS, "D")):
            w = QWidget(); f = QFormLayout(w)
            pre = QComboBox(); pre.addItems([p[0] for p in presets])
            wd = QSpinBox(); wd.setRange(100, 6000); wd.setSuffix(" mm")
            ht = QSpinBox(); ht.setRange(100, 6000); ht.setSuffix(" mm")
            qty = QSpinBox(); qty.setRange(1, 99); qty.setValue(1)
            nm = QLineEdit(); nm.setPlaceholderText(tag + "1")
            def fill(i, pre=pre, presets=presets, wd=wd, ht=ht):
                wd.setValue(presets[i][1]); ht.setValue(presets[i][2])
            pre.currentIndexChanged.connect(fill); fill(0)
            f.addRow("Type", pre); f.addRow("Width", wd); f.addRow("Height", ht); f.addRow("How many", qty); f.addRow("Tag (optional)", nm)
            self.st.addWidget(w)
            self.parts[key] = (pre, wd, ht, qty, nm)
        self.kind.currentIndexChanged.connect(self.st.setCurrentIndex)
        v.addWidget(QLabel("Everything else (glazing, openable area, rules) is set automatically. You can change it later in the tables."))
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.button(QDialogButtonBox.StandardButton.Ok).setText("Add")
        bb.accepted.connect(self.accept); bb.rejected.connect(self.reject)
        v.addWidget(bb)

    def result_spec(self):
        k = self.kind.currentIndex()
        if k == 0:
            name = self.r_name.text().strip() or (self.r_type.currentText() if not self.r_type.currentText().startswith("Other") else "Room")
            return ("room", name, self.r_area.value())
        pre, wd, ht, qty, nm = self.parts["w" if k == 1 else "d"]
        return ("window" if k == 1 else "door", nm.text().strip(), wd.value(), ht.value(), qty.value())


def quick_add(win):
    dlg = QuickAdd(win)
    if not dlg.exec():
        return None
    spec = dlg.result_spec()
    if spec[0] == "room":
        win.add_room_row([spec[1], "%.1f" % spec[2], "", False])
        win.tabs.setCurrentIndex(2)
    else:
        kind, tag, w, h, n = spec
        table = win.sched_table if kind == "window" else win.door_table
        base = tag or ("W" if kind == "window" else "D")
        start = table.rowCount() + 1
        for i in range(n):
            t = (base if (tag and n == 1) else "%s%d" % (base.rstrip("0123456789") or base, start + i))
            vals = [t, str(w), str(h), "0" if kind == "door" else "85", "100" if kind == "door" else "50", "Door" if kind == "door" else "Window"]
            win.add_sched_row(vals, None if kind == "window" else win.door_table)
        win.tabs.setCurrentIndex(0 if kind == "window" else 1)
    try:
        win._lv_refresh_soon()
    except Exception:
        pass
    return spec
