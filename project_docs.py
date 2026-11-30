"""Project documents: every file of a job (title deed, SG diagram, survey, council letters, engineers, photos, quotes) in one place.

The documents live in a normal Windows folder, so Explorer, Archicad and email still see them:
  next to the project file, "<project name> - documents", or any folder you choose (an existing job folder works too).
Files dropped in are copied (the original stays where it was). Removing a file moves it to "_removed" in the same folder, with Undo.
"""
import datetime
import os
import re
import shutil
import time

CATS = ["01 Title deed and SG diagram", "02 Survey and site", "03 Drawings", "04 Council", "05 Engineers and consultants",
        "06 Client and letters", "07 Photos", "08 Quotes, orders and invoices", "09 Other"]
MAIN = "(main folder)"
REMOVED = "_removed"
MAX_FILES = 4000

# which folder a file most likely belongs in, by its name (first match wins)
_GUESS = [
    (6, r"\.(jpe?g|png|heic|heif|webp|bmp|gif|tiff?)$"),
    (7, r"invoice|quot(e|ation)|\border\b|statement|receipt|payment|proforma|pro-forma"),
    (3, r"council|municipal|approv|submission|application|\bndp\b|clearance|building control|\bplans? exam|objection|rates"),
    (0, r"deed|title|\bsg\b|sg[ _-]?diagram|diagram|transfer|bond|conveyanc|zoning cert"),
    (1, r"survey|contour|topo|levels|setting.?out|geotech|soil|site.?photo"),
    (4, r"engineer|structural|civil|electrical|\bfire\b|rational|energy|\bxa\b|plumb|drainage|stormwater|wet services|traffic|landscap"),
    (5, r"letter|appointment|brief|minutes|agreement|contract|\.eml$|\.msg$|client"),
    (2, r"\.(dwg|dxf|pln|pla|ifc|skp|rvt)$|plan|elevation|section|drawing|layout|\bsdp\b|detail|\brev\b"),
]


def guess(name):
    """The folder name a new file most likely belongs in."""
    n = name.lower()
    for i, pat in _GUESS:
        if re.search(pat, n):
            return CATS[i]
    return CATS[-1]


def _key(path):
    return os.path.normcase(os.path.abspath(path))


def root_for(win, S):
    """The documents folder of the open project, or "" when no project file is saved yet."""
    f = getattr(win, "current_file", None)
    if not f:
        return ""
    custom = (S.get("docs_dirs") or {}).get(_key(f))
    if custom:
        return custom
    stem = os.path.splitext(os.path.basename(f))[0]
    if stem.lower().endswith(".mcplv"):
        stem = stem[:-6]
    return os.path.join(os.path.dirname(os.path.abspath(f)), stem + " - documents")


def safe_name(name):
    return re.sub(r"[\\/:*?\"<>|]", "_", name).strip() or "document"


def free_path(folder, name):
    """folder/name, or 'name (2).ext' when that already exists."""
    base, ext = os.path.splitext(safe_name(name))
    p, k = os.path.join(folder, base + ext), 1
    while os.path.exists(p):
        k += 1
        p = os.path.join(folder, "%s (%d)%s" % (base, k, ext))
    return p


def dated(name, on):
    """'2026-12-01 name' when the date setting is on (and the name does not start with a date already)."""
    if not on or re.match(r"^\d{4}[-_.]?\d{2}[-_.]?\d{2}", name):
        return name
    return datetime.date.today().isoformat() + " " + name


def folders(root):
    """The standard folders plus any other folder that is already there."""
    out = list(CATS)
    try:
        for d in sorted(os.listdir(root)):
            if d not in out and d != REMOVED and not d.startswith(".") and os.path.isdir(os.path.join(root, d)):
                out.append(d)
    except OSError:
        pass
    return out


def scan(root):
    """[(path, folder, modified time, size)] of every file under root (a few levels deep), newest first."""
    out = []
    if not root or not os.path.isdir(root):
        return out
    base_depth = root.rstrip("\\/").count(os.sep)
    for dp, dns, fns in os.walk(root):
        dns[:] = [d for d in dns if d != REMOVED and not d.startswith(".")]
        if dp.count(os.sep) - base_depth >= 4:
            dns[:] = []
        rel = os.path.relpath(dp, root)
        top = MAIN if rel == "." else rel.split(os.sep)[0]
        for fn in fns:
            if fn.startswith(("~$", ".")) or fn.lower() in ("thumbs.db", "desktop.ini"):
                continue
            p = os.path.join(dp, fn)
            try:
                st = os.stat(p)
            except OSError:
                continue
            out.append((p, top, st.st_mtime, st.st_size))
            if len(out) >= MAX_FILES:
                break
        if len(out) >= MAX_FILES:
            break
    out.sort(key=lambda r: -r[2])
    return out


def add_files(root, folder, paths, date_on=False):
    """Copy files into root/folder. Returns (list of new paths, list of error texts)."""
    dest = root if folder == MAIN else os.path.join(root, folder)
    os.makedirs(dest, exist_ok=True)
    done, errs = [], []
    for p in paths:
        try:
            if os.path.isdir(p):
                tgt = free_path(dest, os.path.basename(p.rstrip("\\/")))
                shutil.copytree(p, tgt)
            else:
                tgt = free_path(dest, dated(os.path.basename(p), date_on))
                shutil.copy2(p, tgt)
            done.append(tgt)
        except Exception as e:
            errs.append("%s: %s" % (os.path.basename(p), e))
    return done, errs


def write_bytes(root, folder, name, data, date_on=False):
    dest = root if folder == MAIN else os.path.join(root, folder)
    os.makedirs(dest, exist_ok=True)
    tgt = free_path(dest, dated(name, date_on))
    with open(tgt, "wb") as f:
        f.write(data)
    return tgt


def size_text(n):
    if n >= 1048576:
        return "%.1f MB" % (n / 1048576.0)
    return "%d KB" % max(1, (n + 1023) // 1024)


# ---------------------------------------------------------------- the window
def _ensure_project(win, M):
    """True when the project has a file (asks to save it first otherwise)."""
    if getattr(win, "current_file", None):
        return True
    from PySide6.QtWidgets import QMessageBox
    b = QMessageBox(win)
    b.setWindowTitle("Project documents")
    b.setText("Save the project first.\n\nIts documents are kept in a folder next to the project file, so they stay together.")
    sv = b.addButton("Save project...", QMessageBox.ButtonRole.AcceptRole)
    b.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
    b.exec()
    if b.clickedButton() is sv:
        win.save_project_as()
    return bool(getattr(win, "current_file", None))


def folder_menu(parent, root, name="", title="Save into", other=""):
    """A menu of the project's folders (the likely one first, in bold). Returns the chosen folder name or None."""
    from PySide6.QtGui import QCursor, QFont
    from PySide6.QtWidgets import QMenu
    m = QMenu(parent)
    h = m.addAction(title)
    h.setEnabled(False)
    sug = guess(name) if name else None
    order = folders(root)
    if sug in order:
        order.remove(sug)
        order.insert(0, sug)
    picked = {}
    for f in order:
        a = m.addAction(f + ("   (suggested)" if f == sug else ""))
        if f == sug:
            fn = QFont(a.font())
            fn.setBold(True)
            a.setFont(fn)
        picked[a] = f
    m.addSeparator()
    picked[m.addAction("The main folder")] = MAIN
    if other:
        m.addSeparator()
        picked[m.addAction(other)] = "other"
    a = m.exec(QCursor.pos())
    return picked.get(a)


def _build(win, M):
    from PySide6.QtCore import QFileSystemWatcher, Qt, QTimer, QUrl
    from PySide6.QtGui import QDesktopServices, QKeySequence, QShortcut
    from PySide6.QtWidgets import (QAbstractItemView, QApplication, QCheckBox, QDialog, QFileDialog, QHBoxLayout, QHeaderView, QInputDialog,
                                   QLabel, QLineEdit, QListWidget, QListWidgetItem, QMenu, QMessageBox, QPushButton, QSplitter,
                                   QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)
    S = M.SETTINGS

    def save_S():
        try:
            M.save_settings()
        except Exception:
            pass

    class _Num(QTableWidgetItem):
        def __init__(self, text, val):
            super().__init__(text)
            self.val = val

        def __lt__(self, o):
            return self.val < getattr(o, "val", 0)

    class Dlg(QDialog):
        def __init__(self):
            super().__init__(win)
            self.setWindowTitle("Project documents")
            self.setAcceptDrops(True)
            self.resize(1000, 620)
            self.root = ""
            self.rows = []
            lay = QVBoxLayout(self)
            top = QHBoxLayout()
            self.title = QLabel("")
            self.title.setStyleSheet("font-size:16px;font-weight:700;")
            top.addWidget(self.title)
            self.path = QLabel("")
            self.path.setStyleSheet("color:gray;")
            self.path.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            top.addWidget(self.path, 1)
            b_of = QPushButton("Open in Explorer")
            b_of.setToolTip("Open this project's documents folder in Windows")
            b_of.clicked.connect(self.open_root)
            top.addWidget(b_of)
            b_ch = QPushButton("Use another folder...")
            b_ch.setToolTip("Point this project at a folder you already have, for example the job folder on the server")
            b_ch.clicked.connect(self.change_root)
            top.addWidget(b_ch)
            lay.addLayout(top)

            sp = QSplitter()
            self.cats = QListWidget()
            self.cats.setMinimumWidth(230)
            self.cats.currentRowChanged.connect(lambda *_a: self.fill())
            self.cats.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            self.cats.customContextMenuRequested.connect(self.cat_menu)
            sp.addWidget(self.cats)
            right = QWidget()
            rv = QVBoxLayout(right)
            rv.setContentsMargins(0, 0, 0, 0)
            self.find = QLineEdit()
            self.find.setPlaceholderText("Search by name...   (drag files from Explorer or Outlook onto this window to add them)")
            self.find.setClearButtonEnabled(True)
            self.find.textChanged.connect(lambda *_a: self.fill())
            rv.addWidget(self.find)
            self.tbl = QTableWidget(0, 4)
            self.tbl.setHorizontalHeaderLabels(["Name", "Folder", "Date", "Size"])
            self.tbl.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
            self.tbl.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
            self.tbl.verticalHeader().setVisible(False)
            self.tbl.setSortingEnabled(True)
            hh = self.tbl.horizontalHeader()
            hh.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
            for c in (1, 2, 3):
                hh.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
            self.tbl.doubleClicked.connect(lambda *_a: self.open_sel())
            self.tbl.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            self.tbl.customContextMenuRequested.connect(self.row_menu)
            rv.addWidget(self.tbl, 1)
            try:
                import ui_extras as ux
                ux.EmptyHint(self.tbl, "No documents here yet",
                             "Drag files onto this window (from Explorer, the desktop or an email), or press Add files.<br>"
                             "They are copied into the project's folder; the original stays where it was.", lambda: bool(M.light()))
            except Exception:
                pass
            sp.addWidget(right)
            sp.setStretchFactor(1, 1)
            lay.addWidget(sp, 1)

            bot = QHBoxLayout()
            for txt, fn, tip in (("+  Add files...", self.add_dialog, "Copy files into the folder selected on the left (or choose one)"),
                                 ("Open", self.open_sel, "Open the selected file (double-click does the same)"),
                                 ("Rename...", self.rename_sel, "Give the selected file a clearer name"),
                                 ("Move to  ▾", self.move_sel, "Put the selected files in another folder"),
                                 ("Email...", self.mail_sel, "Start an email with the selected files attached"),
                                 ("Remove", self.remove_sel, "Moves the selected files to the _removed folder (Undo brings them back)")):
                b = QPushButton(txt)
                b.setToolTip(tip)
                b.clicked.connect(fn)
                bot.addWidget(b)
            bot.addStretch(1)
            self.date_chk = QCheckBox("Put today's date in front of new file names")
            self.date_chk.setToolTip("For example '2026-12-01 Council letter.pdf', so the folder sorts by date")
            self.date_chk.setChecked(bool(S.get("docs_date_prefix", False)))
            self.date_chk.toggled.connect(lambda v: (S.__setitem__("docs_date_prefix", bool(v)), save_S()))
            bot.addWidget(self.date_chk)
            cl = QPushButton("Close")
            cl.clicked.connect(self.close)
            bot.addWidget(cl)
            lay.addLayout(bot)

            QShortcut(QKeySequence("F5"), self, activated=self.reload)
            QShortcut(QKeySequence("Delete"), self.tbl, activated=self.remove_sel)
            QShortcut(QKeySequence("Ctrl+F"), self, activated=lambda: (self.find.setFocus(), self.find.selectAll()))
            self.watch = QFileSystemWatcher(self)
            self._t = QTimer(self)
            self._t.setSingleShot(True)
            self._t.setInterval(400)
            self._t.timeout.connect(self.reload)
            self.watch.directoryChanged.connect(lambda *_a: self._t.start())

        # ---- loading
        def load(self):
            self.root = root_for(win, S)
            nm = os.path.splitext(os.path.basename(win.current_file or ""))[0]
            self.title.setText("Documents:  " + nm)
            self.path.setText("   " + self.root)
            self.reload()

        def reload(self):
            cur = self.cur_folder()
            self.rows = scan(self.root)
            try:
                if self.watch.directories():
                    self.watch.removePaths(self.watch.directories())
                ds = [self.root] + [os.path.join(self.root, d) for d in folders(self.root)]
                ds = [d for d in ds if os.path.isdir(d)]
                if ds:
                    self.watch.addPaths(ds)
            except Exception:
                pass
            count = {}
            for r in self.rows:
                count[r[1]] = count.get(r[1], 0) + 1
            self.cats.blockSignals(True)
            self.cats.clear()
            it = QListWidgetItem("All documents  (%d)" % len(self.rows))
            it.setData(Qt.ItemDataRole.UserRole, None)
            self.cats.addItem(it)
            fl = folders(self.root)
            if count.get(MAIN):
                fl = fl + [MAIN]
            sel = 0
            for f in fl:
                n = count.get(f, 0)
                it = QListWidgetItem("%s  (%d)" % (f, n) if n else f)
                it.setData(Qt.ItemDataRole.UserRole, f)
                if not n:
                    it.setForeground(self.palette().placeholderText())
                self.cats.addItem(it)
                if f == cur:
                    sel = self.cats.count() - 1
            self.cats.setCurrentRow(sel)
            self.cats.blockSignals(False)
            self.fill()

        def cur_folder(self):
            it = self.cats.currentItem() if hasattr(self, "cats") else None
            return it.data(Qt.ItemDataRole.UserRole) if it is not None else None

        def fill(self):
            f, q = self.cur_folder(), self.find.text().strip().lower()
            words = q.split()
            self.tbl.setSortingEnabled(False)
            self.tbl.setRowCount(0)
            for p, top, mt, sz in self.rows:
                if f is not None and top != f:
                    continue
                rel = os.path.relpath(p, self.root)
                if words and not all(w in rel.lower() for w in words):
                    continue
                r = self.tbl.rowCount()
                self.tbl.insertRow(r)
                a = QTableWidgetItem(os.path.basename(p))
                a.setData(Qt.ItemDataRole.UserRole, p)
                a.setToolTip(rel)
                self.tbl.setItem(r, 0, a)
                sub = os.path.dirname(rel)
                self.tbl.setItem(r, 1, QTableWidgetItem(sub if sub else MAIN))
                self.tbl.setItem(r, 2, _Num(time.strftime("%Y-%m-%d %H:%M", time.localtime(mt)), mt))
                self.tbl.setItem(r, 3, _Num(size_text(sz), sz))
            self.tbl.setSortingEnabled(True)

        def selected(self):
            out = []
            for r in sorted({i.row() for i in self.tbl.selectedIndexes()}):
                it = self.tbl.item(r, 0)
                if it is not None:
                    out.append(it.data(Qt.ItemDataRole.UserRole))
            return [p for p in out if p and os.path.exists(p)]

        # ---- actions
        def open_root(self):
            os.makedirs(self.root, exist_ok=True)
            QDesktopServices.openUrl(QUrl.fromLocalFile(self.root))

        def change_root(self):
            d = QFileDialog.getExistingDirectory(self, "The folder for this project's documents", self.root if os.path.isdir(self.root) else os.path.dirname(self.root))
            if not d:
                return
            dd = dict(S.get("docs_dirs") or {})
            dd[_key(win.current_file)] = d
            S["docs_dirs"] = dd
            save_S()
            self.load()

        def add(self, paths, folder=None):
            paths = [p for p in paths if p and os.path.exists(p)]
            if not paths:
                return
            if folder is None:
                folder = self.cur_folder()
            if folder is None:
                folder = folder_menu(self, self.root, os.path.basename(paths[0]),
                                     "Put %s in" % ("this file" if len(paths) == 1 else "these %d files" % len(paths)))
                if folder is None:
                    return
            done, errs = add_files(self.root, folder, paths, self.date_chk.isChecked())
            self.reload()
            if errs:
                QMessageBox.warning(self, "Project documents", "Some files could not be copied:\n\n" + "\n".join(errs[:8]))
            if done:
                _toast("Added %d file%s to %s" % (len(done), "" if len(done) == 1 else "s", folder), "Show",
                       lambda d=done: QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(d[0]))))

        def add_dialog(self):
            ps, _ = QFileDialog.getOpenFileNames(self, "Add documents to the project", S.get("docs_last_dir") or os.path.expanduser("~"))
            if ps:
                S["docs_last_dir"] = os.path.dirname(ps[0])
                save_S()
                self.add(ps)

        def open_sel(self):
            for p in self.selected()[:10]:
                QDesktopServices.openUrl(QUrl.fromLocalFile(p))

        def rename_sel(self):
            ps = self.selected()
            if len(ps) != 1:
                return
            p = ps[0]
            base, ext = os.path.splitext(os.path.basename(p))
            t, ok = QInputDialog.getText(self, "Rename", "New name (the %s ending stays):" % (ext or "file"), text=base)
            t = safe_name(t.strip()) if ok else ""
            if not t or t == base:
                return
            tgt = os.path.join(os.path.dirname(p), t + ext)
            if os.path.exists(tgt):
                QMessageBox.warning(self, "Rename", "There is already a file called %s here." % (t + ext))
                return
            try:
                os.rename(p, tgt)
            except Exception as e:
                QMessageBox.warning(self, "Rename", "The file could not be renamed (is it open in another program?)\n\n%s" % e)
            self.reload()

        def move_sel(self, *_a, folder=None):
            ps = self.selected()
            if not ps:
                return
            if folder is None:
                folder = folder_menu(self, self.root, os.path.basename(ps[0]), "Move to")
            if folder is None:
                return
            dest = self.root if folder == MAIN else os.path.join(self.root, folder)
            os.makedirs(dest, exist_ok=True)
            errs = []
            for p in ps:
                if os.path.normcase(os.path.dirname(p)) == os.path.normcase(dest):
                    continue
                try:
                    shutil.move(p, free_path(dest, os.path.basename(p)))
                except Exception as e:
                    errs.append("%s: %s" % (os.path.basename(p), e))
            self.reload()
            if errs:
                QMessageBox.warning(self, "Move", "Some files could not be moved (open in another program?):\n\n" + "\n".join(errs[:8]))

        def remove_sel(self):
            ps = self.selected()
            if not ps:
                return
            bin_ = os.path.join(self.root, REMOVED)
            os.makedirs(bin_, exist_ok=True)
            moved, errs = [], []
            for p in ps:
                try:
                    tgt = free_path(bin_, os.path.basename(p))
                    shutil.move(p, tgt)
                    moved.append((tgt, p))
                except Exception as e:
                    errs.append("%s: %s" % (os.path.basename(p), e))
            self.reload()
            if errs:
                QMessageBox.warning(self, "Remove", "Some files could not be removed (open in another program?):\n\n" + "\n".join(errs[:8]))
            if moved:
                def undo(mv=moved):
                    for tgt, orig in mv:
                        try:
                            os.makedirs(os.path.dirname(orig), exist_ok=True)
                            shutil.move(tgt, orig if not os.path.exists(orig) else free_path(os.path.dirname(orig), os.path.basename(orig)))
                        except Exception:
                            pass
                    self.reload()
                _toast("Removed %d file%s (kept in the _removed folder)" % (len(moved), "" if len(moved) == 1 else "s"), "Undo", undo, 15000)

        def mail_sel(self):
            ps = self.selected()
            if not ps:
                QMessageBox.information(self, "Email", "Select one or more files first.")
                return
            mp = getattr(win, "mail_page", None)
            try:
                if mp is not None and hasattr(mp, "compose_with"):
                    mp.compose_with(ps)
                    return
            except Exception:
                pass
            QApplication.clipboard().setText("\n".join(ps))
            QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(ps[0])))
            _toast("The folder is open: drag the files into your email (their paths are copied too)")

        def row_menu(self, pos):
            ps = self.selected()
            if not ps:
                return
            m = QMenu(self)
            m.addAction("Open", self.open_sel)
            m.addAction("Show in Explorer", lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(ps[0]))))
            m.addAction("Copy the file path", lambda: QApplication.clipboard().setText("\n".join(ps)))
            m.addSeparator()
            m.addAction("Rename...", self.rename_sel).setEnabled(len(ps) == 1)
            mv = m.addMenu("Move to")
            for f in folders(self.root) + [MAIN]:
                mv.addAction(f, lambda f=f: self.move_sel(folder=f))
            m.addAction("Email...", self.mail_sel)
            m.addSeparator()
            m.addAction("Remove", self.remove_sel)
            m.exec(self.tbl.viewport().mapToGlobal(pos))

        def cat_menu(self, pos):
            m = QMenu(self)
            f = self.cur_folder()
            if f and f != MAIN:
                m.addAction("Open this folder in Explorer", lambda: (os.makedirs(os.path.join(self.root, f), exist_ok=True),
                                                                      QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.join(self.root, f)))))
            m.addAction("New folder...", self.new_folder)
            m.addAction("Create all the standard folders", self.make_all)
            m.exec(self.cats.viewport().mapToGlobal(pos))

        def new_folder(self):
            t, ok = QInputDialog.getText(self, "New folder", "Name of the folder:")
            t = safe_name(t.strip()) if ok else ""
            if t:
                os.makedirs(os.path.join(self.root, t), exist_ok=True)
                self.reload()

        def make_all(self):
            for c in CATS:
                os.makedirs(os.path.join(self.root, c), exist_ok=True)
            self.reload()

        # ---- drag and drop (files from Explorer, the desktop, or an email program)
        def dragEnterEvent(self, e):
            if e.mimeData().hasUrls():
                e.acceptProposedAction()

        def dragMoveEvent(self, e):
            if e.mimeData().hasUrls():
                e.acceptProposedAction()

        def dropEvent(self, e):
            ps = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
            if not ps:
                return
            e.acceptProposedAction()
            folder = None
            w = self.childAt(e.position().toPoint())
            if w is not None and (w is self.cats.viewport() or self.cats.isAncestorOf(w)):    # dropped on a folder in the list: straight into that one
                it = self.cats.itemAt(self.cats.viewport().mapFrom(self, e.position().toPoint()))
                if it is not None and it.data(Qt.ItemDataRole.UserRole):
                    folder = it.data(Qt.ItemDataRole.UserRole)
            QTimer.singleShot(0, lambda: self.add(ps, folder))

        def showEvent(self, e):
            super().showEvent(e)
            self.reload()

    def _toast(text, action_text="", action=None, ms=9000):
        try:
            win.toast(text, action_text, action, ms)
        except Exception:
            try:
                win.statusBar().showMessage(text, 8000)
            except Exception:
                pass

    return Dlg()


def open_dialog(win, M):
    if not _ensure_project(win, M):
        return
    d = getattr(win, "_docs_dlg", None)
    try:
        if d is None or not d.isVisible():
            if d is None:
                d = _build(win, M)
                win._docs_dlg = d
            d.load()
            d.show()
        else:
            d.load()
        d.raise_()
        d.activateWindow()
    except RuntimeError:                       # the old window was destroyed: make a new one
        win._docs_dlg = None
        open_dialog(win, M)


def pick_folder(win, M, parent, first_name, n=1):
    """For Mail: ask which of the open project's folders to save attachments into.
    Returns (root, folder, date_on); None when no project file is open; "other" for an ordinary Save as; False when the menu was closed."""
    if not getattr(win, "current_file", None):
        return None
    S = M.SETTINGS
    root = root_for(win, S)
    nm = os.path.splitext(os.path.basename(win.current_file))[0]
    folder = folder_menu(parent, root, first_name, "Save %s into the documents of '%s'" % ("it" if n == 1 else "all %d" % n, nm),
                         other="Somewhere else (Save as)...")
    if folder is None:
        return False
    if folder == "other":
        return "other"
    return root, folder, bool(S.get("docs_date_prefix", False))


def install(win, M):
    """File > Project documents... (Ctrl+Shift+D)."""
    from PySide6.QtGui import QAction, QKeySequence
    act = QAction("Project documents...", win)
    act.setShortcut(QKeySequence("Ctrl+Shift+D"))
    act.setToolTip("Every file of this job in one place: title deed, survey, council letters, engineers, photos, quotes")
    act.triggered.connect(lambda *_a: open_dialog(win, M))
    win.addAction(act)
    try:
        for a in win.menuBar().actions():
            if a.text().replace("&", "") == "File":
                m = a.menu()
                anchor = None
                for x in m.actions():
                    if x.text().replace("&", "").lower().startswith("save project as"):
                        anchor = x
                        break
                acts = m.actions()
                if anchor is not None and anchor in acts and acts.index(anchor) + 1 < len(acts):
                    m.insertAction(acts[acts.index(anchor) + 1], act)
                else:
                    m.addAction(act)
                break
    except Exception:
        pass
    win.open_project_docs = lambda: open_dialog(win, M)
    return act
