"""Every drop-down menu of the program stays on the screen: a menu that would run past the right (or bottom) edge is moved back in,
and a menu line that is wider than 60% of the screen is shortened with '...' (the full text shows when you hover over it)."""
from PySide6.QtCore import QEvent, QObject, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QMenu


class MenuFit(QObject):
    def eventFilter(self, obj, ev):
        try:
            if ev.type() == QEvent.Type.Show and isinstance(obj, QMenu) and obj.isWindow():
                self._fit(obj)
                QTimer.singleShot(0, lambda m=obj: self._place(m))
        except Exception:
            pass
        return False

    def _screen(self, menu):
        g = QGuiApplication
        return g.screenAt(menu.frameGeometry().center()) or g.screenAt(menu.pos()) or g.primaryScreen()

    def _fit(self, menu):
        scr = self._screen(menu)
        if scr is None:
            return
        maxw = int(scr.availableGeometry().width() * 0.6)
        fm = menu.fontMetrics()
        cut = False
        for a in menu.actions():
            if a.isSeparator() or a.menu() is not None:
                continue
            full = a.property("_full") or a.text()
            if fm.horizontalAdvance(full) > maxw - 90:
                if not a.property("_full"):
                    a.setProperty("_full", full)
                a.setText(fm.elidedText(full, Qt_ElideRight, maxw - 90))
                a.setToolTip(full)
                cut = True
        if cut:
            menu.setToolTipsVisible(True)
            menu.adjustSize()

    def _place(self, menu):
        if not menu.isVisible():
            return
        scr = self._screen(menu)
        if scr is None:
            return
        av = scr.availableGeometry()
        g = menu.frameGeometry()
        x, y = g.x(), g.y()
        if g.right() > av.right():
            x = av.right() - g.width() + 1
        if g.bottom() > av.bottom():
            y = max(av.top(), av.bottom() - g.height() + 1)
        x, y = max(av.left(), x), max(av.top(), y)
        if (x, y) != (g.x(), g.y()):
            menu.move(x, y)


from PySide6.QtCore import Qt as _Qt
Qt_ElideRight = _Qt.TextElideMode.ElideRight
_keep = []


def install(app):
    f = MenuFit(app)
    app.installEventFilter(f)
    _keep.append(f)
    return f
