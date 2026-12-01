"""Small things that make the program feel calmer:
- short 'for your information' notes appear at the bottom of the window (a toast) instead of a pop-up you must click away;
- the window opens where it was last time, at the same size (or maximised).
Warnings, errors and questions still come as pop-ups, and notes inside a dialog stay pop-ups too.
"""

TOAST_KEY = "info_as_toast"
GEOM_KEY = "win_geom"
MAX_LEN = 150


def _short(text):
    t = (text or "").strip()
    return bool(t) and len(t) <= MAX_LEN and t.count("\n") <= 1 and not t.endswith("?")


def _wrap_information(win, M):
    from PySide6.QtWidgets import QApplication, QMessageBox
    orig = QMessageBox.information
    if getattr(orig, "_toast", False):
        return

    def wrapped(*a, **k):
        try:
            if M.SETTINGS.get(TOAST_KEY, True) and len(a) == 3 and not k and isinstance(a[2], str) and _short(a[2]):
                parent = a[0]
                if (parent is not None and hasattr(parent, "window") and parent.window() is win and win.isVisible()
                        and not win.isMinimized() and QApplication.activeModalWidget() is None):
                    text = a[2].strip()
                    try:
                        import plain_errors
                        if plain_errors.rewrite(text) != text:          # an error in disguise: keep the pop-up with its 'What to do'
                            return orig(*a, **k)
                    except Exception:
                        pass
                    win.toast(text.replace("\n", "  "), ms=max(6000, min(14000, 70 * len(text))))
                    return QMessageBox.StandardButton.Ok
        except Exception:
            pass
        return orig(*a, **k)
    wrapped._toast = True
    QMessageBox.information = staticmethod(wrapped)


def toggle_toasts(win, M, act=None):
    on = not M.SETTINGS.get(TOAST_KEY, True)
    M.SETTINGS[TOAST_KEY] = on
    try:
        M.save_settings()
    except Exception:
        pass
    if act is not None:
        try:
            act.setText(menu_text(M))
        except Exception:
            pass
    try:
        win.toast("Short notes now appear here at the bottom." if on else "Short notes come as pop-ups again.")
    except Exception:
        pass


def menu_text(M):
    return "Short notes at the bottom instead of pop-ups" + ("   ✓" if M.SETTINGS.get(TOAST_KEY, True) else "")


# ---------------------------------------------------------------- window size and place
def restore_geometry(win, S):
    """Put the window back where it was last time. False when nothing was saved (or it could not be used)."""
    g = S.get(GEOM_KEY)
    if not g:
        return False
    try:
        from PySide6.QtCore import QByteArray
        from PySide6.QtWidgets import QApplication
        ok = win.restoreGeometry(QByteArray.fromBase64(g.encode("ascii")))
        if not ok:
            return False
        fr = win.frameGeometry()                                     # a screen that is no longer there (laptop off the dock): back on the main screen
        if not any(s.availableGeometry().intersects(fr) for s in QApplication.screens()):
            av = QApplication.primaryScreen().availableGeometry()
            win.resize(min(win.width(), av.width() - 40), min(win.height(), av.height() - 60))
            win.move(av.left() + 20, av.top() + 20)
        return True
    except Exception:
        return False


def save_geometry(win, M):
    try:
        M.SETTINGS[GEOM_KEY] = bytes(win.saveGeometry().toBase64()).decode("ascii")
        M.save_settings()
    except Exception:
        pass


def _quiet(fn):
    try:
        fn()
    except Exception:
        pass


def _clean_old_updates(M):
    """folders left by an update Windows would not let us remove at the time"""
    try:
        import glob
        import shutil
        d = M.code_update_dir()
        for p in glob.glob(d + ".old-*") + [d + ".new"]:
            shutil.rmtree(p, ignore_errors=True)
    except Exception:
        pass


def install(win, M):
    _wrap_information(win, M)
    _clean_old_updates(M)
    try:
        from PySide6.QtCore import QEvent, QObject
        from PySide6.QtWidgets import QApplication

        class _F(QObject):
            def eventFilter(self, o, e):
                if o is win and e.type() == QEvent.Type.Close:
                    save_geometry(win, M)
                return False
        win._feel_filter = _F(win)
        win.installEventFilter(win._feel_filter)
        app = QApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(lambda: save_geometry(win, M))
        import threading
        from PySide6.QtCore import QTimer
        fz = getattr(M, "fitz", None)
        if fz is not None and hasattr(fz, "_load"):                  # load the PDF library quietly a few seconds after start, so the first PDF opens at once
            QTimer.singleShot(5000, lambda: threading.Thread(target=lambda: _quiet(fz._load), daemon=True).start())
    except Exception:
        pass
