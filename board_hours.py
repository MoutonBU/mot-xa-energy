"""Hours per project on the Projects board: everyone logs the time they spend on a project (by hand, or with a start/stop
timer), the card shows the total, the project's window lists who spent how long, and Hours on the board's toolbar totals
every project per person for a week, a month or a year (and saves it for Excel).

The hours live in the board's own Supabase database, in the table board_hours (supabase_board_hours.sql makes it; run it once
in Supabase > SQL editor). Until it is there the program says so instead of failing."""
import csv
import datetime as _dt
import os
import time

from PySide6.QtCore import QDate, Qt, QTimer
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QComboBox, QDateEdit, QDialog, QDoubleSpinBox, QFileDialog, QHBoxLayout,
                               QHeaderView, QInputDialog, QLabel, QLineEdit, QMenu, QMessageBox, QPushButton, QTreeWidget,
                               QTreeWidgetItem, QVBoxLayout, QWidget)

TABLE = "board_hours"
SQL_FILE = "supabase_board_hours.sql"
LONG_TIMER_H = 10                    # a timer running longer than this was probably forgotten: ask before logging it


def fmt(minutes):
    """142 -> '2 h 22', 60 -> '1 h', 25 -> '25 min'"""
    m = int(round(minutes or 0))
    h, r = divmod(m, 60)
    if not h:
        return "%d min" % r
    return "%d h" % h if not r else "%d h %02d" % (h, r)


def root_of(rows, pid):
    """the top-level project a to-do belongs to (hours are kept per project)"""
    seen = set()
    while pid in rows and rows[pid].get("parent_id") and pid not in seen:
        seen.add(pid)
        pid = rows[pid]["parent_id"]
    return pid


def is_missing_table(err):
    t = str(err).lower()
    return getattr(err, "code", 0) == 404 or "(404)" in t or (TABLE in t and ("schema cache" in t or "does not exist" in t or "not find" in t))


class HoursStore:
    """All hours of the board, kept up to date in the background (every 30 s while the board is open, and when a card opens)."""

    def __init__(self, page):
        self.page = page
        self.rows = {}
        self.since = None
        self.missing = False
        self.busy = False
        self.listeners = []

    # ---- talking to the database
    def refresh(self, force=False):
        api = self.page.api
        if self.busy or not api.signed_in() or (self.missing and not force):
            return
        self.busy = True
        since = None if force else self.since
        prm = {"select": "*", "order": "updated_at.asc"}
        if since:
            prm["updated_at"] = "gte." + since

        def done(res, err):
            self.busy = False
            if err:
                if is_missing_table(err):
                    if not self.missing:
                        self.missing = True
                        self._notify()
                return
            was_missing, self.missing = self.missing, False
            changed = was_missing
            for r in res or []:
                old = self.rows.get(r["id"])
                if old is None or old.get("updated_at") != r.get("updated_at"):
                    self.rows[r["id"]] = r
                    changed = True
                if r.get("updated_at") and (not self.since or r["updated_at"] > self.since):
                    self.since = r["updated_at"]
            if changed:
                self._notify()
        self.page.run(lambda: api._rest("GET", TABLE, params=prm) or [], done)

    def add(self, pid, minutes, day, note, cb=None):
        api = self.page.api
        body = {"project_id": pid, "email": api.me(), "minutes": int(max(1, round(minutes))), "day": day, "note": (note or "").strip() or None}

        def done(res, err):
            if err:
                if is_missing_table(err):
                    self.missing = True
                    self._notify()
                else:
                    QMessageBox.warning(self.page, "Hours", "The time could not be saved: %s" % err)
            else:
                r = (res or [None])[0]
                if r:
                    self.rows[r["id"]] = r
                    self._notify()
            if cb:
                cb(not err)
        self.page.run(lambda: api._rest("POST", TABLE, body, extra={"Prefer": "return=representation"}), done)

    def delete(self, hid):
        api = self.page.api

        def done(res, err):
            if err:
                QMessageBox.warning(self.page, "Hours", "That time could not be removed: %s" % err)
                return
            r = (res or [None])[0]
            if r:
                self.rows[r["id"]] = r
            elif hid in self.rows:
                self.rows[hid] = dict(self.rows[hid], deleted=True)
            self._notify()
        self.page.run(lambda: api._rest("PATCH", TABLE, {"deleted": True}, {"id": "eq." + hid}, {"Prefer": "return=representation"}), done)

    # ---- totals
    def live(self):
        return [r for r in self.rows.values() if not r.get("deleted")]

    def of(self, pid):
        return sorted((r for r in self.live() if r.get("project_id") == pid), key=lambda r: (str(r.get("day") or ""), str(r.get("created_at") or "")), reverse=True)

    def total(self, pid):
        return sum(int(r.get("minutes") or 0) for r in self.live() if r.get("project_id") == pid)

    def per_person(self, pid):
        out = {}
        for r in self.live():
            if r.get("project_id") == pid:
                em = str(r.get("email") or "").lower()
                out[em] = out.get(em, 0) + int(r.get("minutes") or 0)
        return sorted(out.items(), key=lambda kv: -kv[1])

    def _notify(self):
        for fn in list(self.listeners):
            try:
                fn()
            except Exception:
                pass


# ------------------------------------------------------------------ the timer (one at a time, kept over a restart)
def timer_get(page):
    t = page.G.get("board_timer") or {}
    return t if t.get("pid") and t.get("start") else None


def timer_start(page, pid, title):
    cur = timer_get(page)
    if cur and cur["pid"] != pid:
        if QMessageBox.question(page, "Timer", "The timer is running for “%s”. Stop it and log that time first?" % cur.get("title", "another project")) \
                != QMessageBox.StandardButton.Yes:
            return False
        timer_stop(page)
    page.G["board_timer"] = {"pid": pid, "title": title, "start": time.time()}
    page._save()
    _timer_changed(page)
    return True


def timer_stop(page, ask_note=True):
    cur = timer_get(page)
    if not cur:
        return
    minutes = max(1, int(round((time.time() - float(cur["start"])) / 60.0)))
    if minutes > LONG_TIMER_H * 60:          # forgotten overnight: let the person say how long it really was
        h, ok = QInputDialog.getDouble(page, "Timer", "The timer ran for %s. Was it really that long?\nType the hours to log (0 logs nothing):"
                                       % fmt(minutes), round(minutes / 60.0, 2), 0, 24, 2)
        if not ok:
            return
        minutes = int(round(h * 60))
    note = ""
    if ask_note and minutes > 0:
        note, ok = QInputDialog.getText(page, "Timer", "%s on “%s”. What did you do? (optional)" % (fmt(minutes), cur.get("title", "")))
        if not ok:
            note = ""
    page.G.pop("board_timer", None)
    page._save()
    if minutes > 0:
        page.hours.add(cur["pid"], minutes, _dt.date.today().isoformat(), note)
    _timer_changed(page)


def _timer_changed(page):
    try:
        page.update_timer_btn()
    except Exception:
        pass
    page.hours._notify()


# ------------------------------------------------------------------ in the project's window
class HoursPanel(QWidget):
    def __init__(self, page, row):
        super().__init__()
        self.page, self.pid = page, row.get("id")
        self.title = row.get("title") or "this project"
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 6, 0, 0)
        head = QHBoxLayout()
        self.sum = QLabel("")
        self.sum.setTextFormat(Qt.TextFormat.RichText)
        head.addWidget(self.sum, 1)
        self.tbtn = QPushButton("")
        self.tbtn.clicked.connect(self._timer)
        head.addWidget(self.tbtn)
        v.addLayout(head)
        self.who = QLabel("")
        self.who.setWordWrap(True)
        self.who.setStyleSheet("color:#8a9099;")
        v.addWidget(self.who)
        add = QHBoxLayout()
        self.day = QDateEdit(QDate.currentDate())
        self.day.setCalendarPopup(True)
        self.day.setDisplayFormat("yyyy-MM-dd")
        self.hrs = QDoubleSpinBox()
        self.hrs.setRange(0.0, 24.0)
        self.hrs.setSingleStep(0.25)
        self.hrs.setDecimals(2)
        self.hrs.setSuffix(" h")
        self.hrs.setValue(1.0)
        self.note = QLineEdit()
        self.note.setPlaceholderText("What did you do? (optional)")
        self.note.returnPressed.connect(self._add)
        self.add_btn = QPushButton("+ Log time")
        self.add_btn.clicked.connect(self._add)
        add.addWidget(self.day)
        add.addWidget(self.hrs)
        add.addWidget(self.note, 1)
        add.addWidget(self.add_btn)
        v.addLayout(add)
        self.list = QTreeWidget()
        self.list.setHeaderLabels(["Date", "Who", "Time", "What"])
        self.list.setRootIsDecorated(False)
        self.list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.list.header().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._menu)
        self.list.setMinimumHeight(110)
        v.addWidget(self.list, 1)
        self.setup_lab = QLabel("")
        self.setup_lab.setWordWrap(True)
        self.setup_lab.setTextFormat(Qt.TextFormat.RichText)
        v.addWidget(self.setup_lab)
        self.setup_btn = QPushButton("Copy the set-up SQL")
        self.setup_btn.clicked.connect(lambda: copy_sql(self))
        v.addWidget(self.setup_btn)
        self._tick = QTimer(self)
        self._tick.timeout.connect(self._timer_text)
        self._tick.start(15000)
        page.hours.listeners.append(self.fill)
        self.destroyed.connect(lambda *_a, f=self.fill, L=page.hours.listeners: f in L and L.remove(f))
        self.fill()
        page.hours.refresh(force=page.hours.missing)

    def detach(self):
        try:
            self.page.hours.listeners.remove(self.fill)
        except ValueError:
            pass

    def fill(self):
        st = self.page.hours
        miss = st.missing
        for w in (self.add_btn, self.tbtn, self.day, self.hrs, self.note):
            w.setEnabled(not miss)
        self.setup_lab.setVisible(miss)
        self.setup_btn.setVisible(miss)
        if miss:
            self.setup_lab.setText("<b>Hours are not set up on the board yet.</b> In Supabase, open SQL editor, paste the set-up SQL "
                                   "(the button copies it) and press Run, once for the whole office. Then hours work for everyone.")
        tot = st.total(self.pid)
        self.sum.setText("<b>Time spent: %s</b>" % (fmt(tot) if tot else "nothing logged yet"))
        pp = st.per_person(self.pid)
        self.who.setText("   ·   ".join("%s %s" % (self.page.who(em) or em, fmt(m)) for em, m in pp) if len(pp) > 1 else "")
        self.who.setVisible(len(pp) > 1)
        self.list.clear()
        me = self.page.api.me()
        for r in st.of(self.pid):
            it = QTreeWidgetItem([str(r.get("day") or ""), self.page.who(r.get("email")) or str(r.get("email") or ""), fmt(r.get("minutes")), r.get("note") or ""])
            it.setData(0, Qt.ItemDataRole.UserRole, r["id"])
            it.setData(1, Qt.ItemDataRole.UserRole, str(r.get("email") or "").lower() == me)
            self.list.addTopLevelItem(it)
        for c in range(3):
            self.list.resizeColumnToContents(c)
        self._timer_text()

    def _timer_text(self):
        cur = timer_get(self.page)
        if cur and cur["pid"] == self.pid:
            self.tbtn.setText("■  Stop timer (%s)" % fmt((time.time() - float(cur["start"])) / 60.0))
        else:
            self.tbtn.setText("▶  Start timer")

    def _timer(self):
        cur = timer_get(self.page)
        if cur and cur["pid"] == self.pid:
            timer_stop(self.page)
        else:
            timer_start(self.page, self.pid, self.title)
        self._timer_text()

    def _add(self):
        h = self.hrs.value()
        if h <= 0:
            self.hrs.setFocus()
            return
        self.add_btn.setEnabled(False)

        def back(ok):
            self.add_btn.setEnabled(True)
            if ok:
                self.note.clear()
        self.page.hours.add(self.pid, h * 60, self.day.date().toString("yyyy-MM-dd"), self.note.text(), back)

    def _menu(self, pos):
        it = self.list.itemAt(pos)
        if it is None:
            return
        m = QMenu(self)
        if it.data(1, Qt.ItemDataRole.UserRole):
            a = m.addAction("Remove this time")
            a.triggered.connect(lambda *_a, hid=it.data(0, Qt.ItemDataRole.UserRole): self.page.hours.delete(hid))
        else:
            m.addAction("Only the person who logged it can remove it").setEnabled(False)
        m.exec(self.list.viewport().mapToGlobal(pos))


# ------------------------------------------------------------------ the whole board, per person
PERIODS = ("This week", "Last week", "This month", "Last month", "This year", "Everything")


def period_range(name, today=None):
    d = today or _dt.date.today()
    if name == "This week":
        a = d - _dt.timedelta(days=d.weekday())
        return a, a + _dt.timedelta(days=6)
    if name == "Last week":
        a = d - _dt.timedelta(days=d.weekday() + 7)
        return a, a + _dt.timedelta(days=6)
    if name == "This month":
        a = d.replace(day=1)
        return a, (a + _dt.timedelta(days=32)).replace(day=1) - _dt.timedelta(days=1)
    if name == "Last month":
        e = d.replace(day=1) - _dt.timedelta(days=1)
        return e.replace(day=1), e
    if name == "This year":
        return d.replace(month=1, day=1), d.replace(month=12, day=31)
    return None, None


def report_rows(page, period, today=None):
    """[(project title, person, minutes)] for the period, biggest first, and the total."""
    a, b = period_range(period, today)
    agg = {}
    for r in page.hours.live():
        try:
            d = _dt.date.fromisoformat(str(r.get("day"))[:10])
        except ValueError:
            continue
        if a and not (a <= d <= b):
            continue
        pr = page.rows.get(r.get("project_id")) or {}
        key = (pr.get("title") or "(a removed project)", page.who(r.get("email")) or str(r.get("email") or ""))
        agg[key] = agg.get(key, 0) + int(r.get("minutes") or 0)
    rows = sorted(((p, w, m) for (p, w), m in agg.items()), key=lambda t: (t[0].lower(), -t[2]))
    return rows, sum(m for _p, _w, m in rows)


class HoursReport(QDialog):
    def __init__(self, page):
        super().__init__(page)
        self.page = page
        self.setWindowTitle("Hours per project")
        self.resize(720, 520)
        v = QVBoxLayout(self)
        top = QHBoxLayout()
        top.addWidget(QLabel("Show"))
        self.per = QComboBox()
        self.per.addItems(PERIODS)
        self.per.setCurrentText("This month")
        self.per.currentTextChanged.connect(lambda _t: self.fill())
        top.addWidget(self.per)
        top.addStretch(1)
        self.tot = QLabel("")
        top.addWidget(self.tot)
        v.addLayout(top)
        self.list = QTreeWidget()
        self.list.setHeaderLabels(["Project", "Who", "Time", "Hours"])
        self.list.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        v.addWidget(self.list, 1)
        self.note = QLabel("")
        self.note.setWordWrap(True)
        v.addWidget(self.note)
        bar = QHBoxLayout()
        sv = QPushButton("Save for Excel (CSV)...")
        sv.clicked.connect(self.save_csv)
        bar.addWidget(sv)
        cp = QPushButton("Copy")
        cp.clicked.connect(self.copy)
        bar.addWidget(cp)
        bar.addStretch(1)
        ok = QPushButton("Close")
        ok.clicked.connect(self.accept)
        bar.addWidget(ok)
        v.addLayout(bar)
        page.hours.listeners.append(self.fill)
        self.finished.connect(lambda *_a: self.fill in page.hours.listeners and page.hours.listeners.remove(self.fill))
        self.fill()
        page.hours.refresh(force=True)

    def fill(self):
        if self.page.hours.missing:
            self.note.setText("Hours are not set up on the board yet: open any project and use 'Copy the set-up SQL'.")
        else:
            self.note.setText("Time is logged in each project's window (Log time, or Start timer).")
        rows, total = report_rows(self.page, self.per.currentText())
        self.list.clear()
        cur = None
        for p, w, m in rows:
            if p != cur:
                cur = p
                pm = sum(m_ for p_, _w, m_ in rows if p_ == p)
                head = QTreeWidgetItem([p, "", fmt(pm), "%.2f" % (pm / 60.0)])
                f = head.font(0)
                f.setBold(True)
                for c in range(4):
                    head.setFont(c, f)
                self.list.addTopLevelItem(head)
            self.list.addTopLevelItem(QTreeWidgetItem(["", w, fmt(m), "%.2f" % (m / 60.0)]))
        self.tot.setText("<b>Total: %s</b>" % fmt(total))

    def _table(self):
        rows, total = report_rows(self.page, self.per.currentText())
        return [["Project", "Who", "Hours"]] + [[p, w, "%.2f" % (m / 60.0)] for p, w, m in rows] + [["Total", "", "%.2f" % (total / 60.0)]]

    def copy(self):
        QApplication.clipboard().setText("\n".join("\t".join(r) for r in self._table()))

    def save_csv(self):
        name = "Hours %s %s.csv" % (self.per.currentText(), _dt.date.today().isoformat())
        p, _ = QFileDialog.getSaveFileName(self, "Save the hours", os.path.join(os.path.expanduser("~"), "Documents", name), "CSV for Excel (*.csv)")
        if not p:
            return
        try:
            with open(p, "w", newline="", encoding="utf-8-sig") as f:
                csv.writer(f).writerows(self._table())
        except OSError as e:
            QMessageBox.warning(self, "Hours", "The file could not be saved: %s" % e)
            return
        QMessageBox.information(self, "Hours", "Saved: %s" % p)


def copy_sql(parent):
    here = os.path.dirname(os.path.abspath(__file__))
    for base in (here, getattr(__import__("sys"), "_MEIPASS", "") or here, os.environ.get("MOT_CODE_DIR", "")):
        p = os.path.join(base, SQL_FILE)
        if base and os.path.exists(p):
            QApplication.clipboard().setText(open(p, encoding="utf-8").read())
            QMessageBox.information(parent, "Hours", "The set-up SQL is copied. In Supabase open SQL editor, paste it (Ctrl+V) and press Run.")
            return
    QApplication.clipboard().setText(SQL)
    QMessageBox.information(parent, "Hours", "The set-up SQL is copied. In Supabase open SQL editor, paste it (Ctrl+V) and press Run.")


SQL = """-- Hours per project for the Projects board. Run once in Supabase > SQL editor.
create table if not exists public.board_hours (
  id uuid primary key default gen_random_uuid(),
  project_id text not null,
  email text not null,
  day date not null default current_date,
  minutes integer not null check (minutes > 0 and minutes <= 1440),
  note text,
  deleted boolean not null default false,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create index if not exists board_hours_project on public.board_hours (project_id);
create index if not exists board_hours_updated on public.board_hours (updated_at);
alter table public.board_hours enable row level security;

-- everyone on the board sees all hours (so a project can be totalled); each person adds and changes only their own
drop policy if exists "board members read hours" on public.board_hours;
create policy "board members read hours" on public.board_hours for select to authenticated
  using (exists (select 1 from public.board_members m where lower(m.email) = lower(auth.jwt() ->> 'email')));
drop policy if exists "log own hours" on public.board_hours;
create policy "log own hours" on public.board_hours for insert to authenticated
  with check (lower(email) = lower(auth.jwt() ->> 'email')
              and exists (select 1 from public.board_members m where lower(m.email) = lower(auth.jwt() ->> 'email')));
drop policy if exists "change own hours" on public.board_hours;
create policy "change own hours" on public.board_hours for update to authenticated
  using (lower(email) = lower(auth.jwt() ->> 'email')) with check (lower(email) = lower(auth.jwt() ->> 'email'));

-- keep updated_at current, so every computer picks up a change
create or replace function public.board_hours_touch() returns trigger language plpgsql as $$
begin new.updated_at = now(); return new; end $$;
drop trigger if exists board_hours_touch on public.board_hours;
create trigger board_hours_touch before update on public.board_hours for each row execute function public.board_hours_touch();
"""
