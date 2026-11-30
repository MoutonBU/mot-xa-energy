"""Undo for deletes in Light & ventilation and Energy (XA).

Before rooms, windows, doors or energy elements are removed, the program keeps a copy of those lists. A button
'Undo delete' appears at the bottom of the window for a while, and File > Undo last delete always works, so a wrong click
on 'Remove all' never costs anyone their work. The copies live in memory only (about the last 10 deletes) and are dropped
when another project is opened."""
import copy
import json

MAX_KEPT = 10
SHOW_SECONDS = 90


def snapshot(win):
    """The lists a delete can touch, in the same shape the project file uses (so it restores exactly like Open does)."""
    return {
        "schedule": [vars(o) for o in win.read_schedule().values()],
        "rooms": [vars(r) for r in win.read_rooms()],
        "combined": copy.deepcopy(win.combined),
        "floors": list(win.floors),
        "elements": copy.deepcopy(win.xa_elements),
        "glass": copy.deepcopy(win.xa_glass),
    }


def _sig(snap):
    try:
        return json.dumps(snap, sort_keys=True, default=str)
    except Exception:
        return repr(snap)


def restore(win, snap):
    """Put the lists back. Rooms, windows and doors are rebuilt the same way opening a project does it."""
    for T in (win.sched_table, win.door_table, win.room_table):
        T.setRowCount(0)
    for o in snap["schedule"]:
        win.add_sched_row([o["tag"], o["width_mm"], o["height_mm"], o["glazed_pct"], o["openable_pct"], o.get("kind", "Window"),
                           o.get("style", "Custom"), o.get("sash_w_mm") or "", o.get("sash_h_mm") or "", o.get("sash_qty", 1),
                           o.get("sched_qty", 1), o.get("glazed_area_m2") or ""],
                          win.door_table if o.get("kind") == "Door" else win.sched_table)
    for r in snap["rooms"]:
        win.add_room_row([r["name"], r["area_m2"], r.get("tags", ""), r.get("internal", False), r.get("artificial_light", False),
                          r.get("floor", ""), r.get("unit", ""), r.get("facing", "")])
    win.combined = copy.deepcopy(snap["combined"])
    win.xa_elements = copy.deepcopy(snap["elements"])
    win.xa_glass = copy.deepcopy(snap["glass"])
    win._xa_refresh()


class UndoDeletes:
    def __init__(self, win, QPushButton, QTimer, QMessageBox, QAction):
        self.win, self._QMB = win, QMessageBox
        self.stack = []                       # [{what, restore, sig, after}] newest last: how to bring it back and how to tell if things changed since
        self.btn = QPushButton("↶  Undo delete")
        self.btn.setToolTip("Bring back what you just removed.")
        self.btn.setFlat(True)
        self.btn.setStyleSheet("font-weight:700;")
        self.btn.setVisible(False)
        self.btn.clicked.connect(lambda *_a: self.undo())
        win.statusBar().addPermanentWidget(self.btn)
        self.hide_timer = QTimer(win)
        self.hide_timer.setSingleShot(True)
        self.hide_timer.timeout.connect(lambda: self.btn.setVisible(False))
        self.action = None
        self._QAction = QAction

    # ----- called around a delete
    def begin(self, what):
        """Call BEFORE removing. Returns a token for done()."""
        try:
            return (what, snapshot(self.win))
        except Exception:
            return None

    def done(self, token):
        """Call AFTER removing; the delete is only kept if something really changed."""
        if not token:
            return
        what, before = token
        try:
            after = snapshot(self.win)
        except Exception:
            return
        if _sig(before) == _sig(after):
            return
        self.push(what, lambda: restore(self.win, before), lambda: _sig(snapshot(self.win)), _sig(after))

    def push(self, what, restore_fn, sig_fn, after_sig):
        """Keep one delete: restore_fn brings it back, sig_fn tells what is there now (to warn about later changes)."""
        self.stack.append({"what": what, "restore": restore_fn, "sig": sig_fn, "after": after_sig})
        del self.stack[:-MAX_KEPT]
        self._show(what)

    def _show(self, what):
        self.btn.setText("↶  Undo: removed %s" % what)
        self.btn.setVisible(True)
        self.hide_timer.start(SHOW_SECONDS * 1000)
        if self.action is not None:
            self.action.setEnabled(True)

    def clear(self):
        """Another project was opened or started: the old copies no longer fit."""
        self.stack = []
        self.btn.setVisible(False)
        if self.action is not None:
            self.action.setEnabled(False)

    def can_undo(self):
        return bool(self.stack)

    def undo(self):
        """Bring back the last delete. If rooms, windows, doors or elements were changed since, say so first."""
        if not self.stack:
            return False
        e = self.stack[-1]
        what = e["what"]
        try:
            changed = e["sig"]() != e["after"]
        except Exception:
            changed = False
        if changed:
            ans = self._QMB.question(
                self.win, "Undo delete",
                "You have changed things in the same list since you removed %s.\n\n"
                "Undoing brings %s back but also takes those later changes away. Continue?" % (what, what),
                self._QMB.StandardButton.Yes | self._QMB.StandardButton.No, self._QMB.StandardButton.No)
            if ans != self._QMB.StandardButton.Yes:
                return False
        self.stack.pop()
        try:
            e["restore"]()
        except Exception as ex:
            self._QMB.warning(self.win, "Undo delete", "The removed items could not be brought back:\n%s" % ex)
            return False
        self.win.statusBar().showMessage("Brought back %s." % what, 8000)
        if self.stack:
            self._show(self.stack[-1]["what"])
        else:
            self.btn.setVisible(False)
            if self.action is not None:
                self.action.setEnabled(False)
        return True


def install(win, M):
    """Create the undo helper on the main window and add File > Undo last delete."""
    from PySide6.QtGui import QAction
    from PySide6.QtWidgets import QMessageBox, QPushButton
    from PySide6.QtCore import QTimer
    u = UndoDeletes(win, QPushButton, QTimer, QMessageBox, QAction)
    win._undo = u
    try:
        for a in win.menuBar().actions():
            if a.text() == "File":
                act = QAction("Undo last delete", win)
                act.setEnabled(False)
                act.triggered.connect(lambda *_a: u.undo())
                m = a.menu()
                first = m.actions()[0] if m.actions() else None
                if first is not None:
                    m.insertAction(first, act)
                    m.insertSeparator(first)
                else:
                    m.addAction(act)
                u.action = act
                break
    except Exception:
        pass
    return u


# ---------------------------------------------------------------- the other tools (Costing, materials, Invoicing)
def _main_undo():
    """The main window's undo list, wherever a tool lives."""
    try:
        from PySide6.QtWidgets import QApplication
        for w in QApplication.topLevelWidgets():
            u = getattr(w, "_undo", None)
            if isinstance(u, UndoDeletes):
                return u
    except Exception:
        pass
    return None


def keep(page, attrs):
    """Call BEFORE a delete in a tool: a copy of the lists (attribute names) the delete can change."""
    try:
        return page, tuple(attrs), {n: copy.deepcopy(getattr(page, n)) for n in attrs}
    except Exception:
        return None


def offer(token, what, after=None):
    """Call AFTER the delete: when something really went, 'Undo delete' can bring it back. after(page) redraws and saves."""
    u = _main_undo()
    if not token or u is None:
        return
    page, attrs, before = token
    now = lambda: _sig({n: getattr(page, n) for n in attrs})
    after_sig = now()
    if after_sig == _sig(before):
        return

    def restore_fn():
        for n, v in before.items():
            setattr(page, n, copy.deepcopy(v))
        if after:
            after(page)
    u.push(what, restore_fn, now, after_sig)
