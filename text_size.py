"""Appearance > Text and screen size: a slider for the zoom the program already has (Ctrl + mouse wheel, Ctrl + / -).
Text, buttons and spacing grow together, so nothing gets cut off. The size is remembered, like the wheel zoom."""
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPushButton, QSlider, QVBoxLayout

import app_shell as Z


def nearest_step(f):
    return min(range(len(Z.ZOOM_STEPS)), key=lambda i: abs(Z.ZOOM_STEPS[i] - f))


class TextSizeDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._zskip = True                       # this window keeps its own size while the rest of the program grows
        self.setWindowTitle("Text and screen size")
        self.setMinimumWidth(460)
        v = QVBoxLayout(self)
        t = QLabel("Make the text and buttons bigger or smaller")
        t.setStyleSheet("font-size:16px; font-weight:700;")
        v.addWidget(t)
        sub = QLabel("Everything grows together, so nothing is cut off. The program remembers your choice. "
                     "Shortcut: hold Ctrl and turn the mouse wheel, or press Ctrl + and Ctrl -.")
        sub.setWordWrap(True)
        v.addWidget(sub)
        row = QHBoxLayout()
        small = QLabel("A")
        small.setStyleSheet("font-size:11px; font-weight:700;")
        big = QLabel("A")
        big.setStyleSheet("font-size:22px; font-weight:700;")
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(0, len(Z.ZOOM_STEPS) - 1)
        self.slider.setPageStep(1)
        self.slider.setTickPosition(QSlider.TickPosition.TicksBelow)
        self.slider.setTickInterval(1)
        self.slider.setValue(nearest_step(Z.ZOOM[0]))
        row.addWidget(small)
        row.addWidget(self.slider, 1)
        row.addWidget(big)
        v.addLayout(row)
        self.pct = QLabel("")
        self.pct.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.pct.setStyleSheet("font-size:14px; font-weight:700;")
        v.addWidget(self.pct)
        bar = QHBoxLayout()
        self.reset = QPushButton("Back to normal (100%)")
        self.reset.clicked.connect(lambda *_a: self.slider.setValue(nearest_step(1.0)))
        bar.addWidget(self.reset)
        bar.addStretch(1)
        ok = QPushButton("Done")
        ok.setDefault(True)
        ok.clicked.connect(self.accept)
        bar.addWidget(ok)
        v.addLayout(bar)
        self._t = QTimer(self)                   # wait until the slider rests: resizing the whole program takes a moment
        self._t.setSingleShot(True)
        self._t.timeout.connect(self.apply)
        self.slider.valueChanged.connect(self._moved)
        self._label()

    def value(self):
        return Z.ZOOM_STEPS[self.slider.value()]

    def _label(self):
        f = self.value()
        self.pct.setText("%d%%%s" % (round(f * 100), "  (normal)" if abs(f - 1.0) < 0.001 else ""))
        self.reset.setEnabled(abs(f - 1.0) > 0.001)

    def _moved(self, *_a):
        self._label()
        self._t.start(250)

    def apply(self):
        Z.set_zoom(self.value(), announce=False)      # also saves the choice (the program's zoom keeps it in the settings)


def open_dialog(parent=None):
    d = TextSizeDialog(parent)
    d.exec()
    d.apply()
    return d
