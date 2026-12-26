"""The Projects board against a small pretend Supabase on this computer: sign-in, members, live changes between two people, drag between columns."""
import json, os, sys, threading, time, uuid
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlparse, parse_qs
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

DB = {"members": [{"email": "a@x.com", "name": "Ann", "role": "admin", "added_at": "2026-01-01"}, {"email": "b@x.com", "name": "Bob", "role": "member", "added_at": "2026-01-02"}],
      "projects": []}
USERS = {"a@x.com": "pw-a-1", "b@x.com": "pw-b-1"}
CLOCK = [0]


def now():
    CLOCK[0] += 1
    return "2026-11-27T10:00:%02d.%06d+00:00" % (CLOCK[0] // 1000000 % 60, CLOCK[0] % 1000000)


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, obj):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def _who(self):
        a = self.headers.get("Authorization", "")
        return a[7:].split("tok-")[-1] if a.startswith("Bearer tok-") else None

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n)) if n else {}

    def do_POST(self):
        u = urlparse(self.path)
        b = self._body()
        if u.path == "/auth/v1/token":
            q = parse_qs(u.query)
            if q["grant_type"][0] == "password":
                if USERS.get(b["email"]) != b["password"]:
                    return self._send(400, {"error_description": "Invalid login credentials"})
                em = b["email"]
            else:
                em = b["refresh_token"].replace("ref-", "")
            return self._send(200, {"access_token": "tok-" + em, "refresh_token": "ref-" + em, "expires_in": 3600, "user": {"email": em}})
        if u.path == "/auth/v1/signup":
            return self._send(200, {"user": {"email": b["email"]}})
        em = self._who()
        if not em:
            return self._send(401, {"message": "no"})
        if u.path.startswith("/rest/v1/rpc/"):
            fn = u.path.rsplit("/", 1)[1]
            m = [x for x in DB["members"] if x["email"] == em]
            if fn == "board_state":
                return self._send(200, {"state": "member", "role": m[0]["role"], "email": em} if m else {"state": "none"})
            if not m or m[0]["role"] != "admin":
                return self._send(400, {"message": "Only the board admin can do that."})
            if fn == "board_people":
                return self._send(200, [dict(x, state="active") for x in DB["members"]])
            if fn == "board_add":
                old = [x for x in DB["members"] if x["email"] == b["p_email"]]
                if old:
                    old[0]["role"] = b["p_role"]
                    return self._send(200, "updated")
                DB["members"].append({"email": b["p_email"], "name": b["p_name"], "role": b["p_role"], "added_at": now()})
                return self._send(200, "active")
        if u.path == "/rest/v1/board_projects" and isinstance(b, list):
            out = []
            for x in b:
                r = dict(x, id=str(uuid.uuid4()), deleted=False, created_at=now(), updated_at=now(), created_by=em, updated_by=em)
                r.setdefault("status", "todo")
                r.setdefault("priority", "normal")
                DB["projects"].append(r)
                out.append(r)
            return self._send(201, out)
        if u.path == "/rest/v1/board_projects":
            r = dict(b, id=str(uuid.uuid4()), deleted=False, created_at=now(), updated_at=now(), created_by=em, updated_by=em)
            r.setdefault("status", "todo")
            r.setdefault("priority", "normal")
            DB["projects"].append(r)
            return self._send(201, [r])
        if u.path == "/rest/v1/board_members":
            DB["members"].append(dict(b, added_at=now()))
            return self._send(201, None)

    def do_PATCH(self):
        em = self._who()
        q = parse_qs(urlparse(self.path).query)
        pid = q["id"][0][3:]
        for r in DB["projects"]:
            if r["id"] == pid:
                r.update(self._body())
                r["updated_at"], r["updated_by"] = now(), em
                return self._send(200, [r])
        self._send(200, [])

    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        if not self._who():
            return self._send(401, {"message": "no"})
        if u.path.endswith("board_members"):
            return self._send(200, DB["members"])
        rows = DB["projects"] if any(m["email"] == self._who() for m in DB["members"]) else []
        if "updated_at" in q:
            rows = [r for r in rows if r["updated_at"] >= q["updated_at"][0][4:]]
        self._send(200, rows)

    def do_DELETE(self):
        q = parse_qs(urlparse(self.path).query)
        em = q["email"][0][3:]
        gone = [m for m in DB["members"] if m["email"] == em]
        DB["members"] = [m for m in DB["members"] if m["email"] != em]
        self._send(200, gone)


srv = HTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
URL = "http://127.0.0.1:%d" % srv.server_port

from PySide6.QtWidgets import QApplication, QWidget
app = QApplication.instance() or QApplication([])
import ui_extras as B


def wait(cond, t=5):
    e = time.time() + t
    while time.time() < e:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.02)
    return False


class Tabs:
    def setCurrentIndex(self, i): pass
    def setCurrentWidget(self, w): pass


class Host(QWidget):
    def __init__(self):
        super().__init__()
        self.main_tabs, self.launcher_idx, self.msgs = Tabs(), [0], []
    def toast(self, text, *a): self.msgs.append(text)


# the suite's own sign-in, one pretend program per person
class Suite:
    def __init__(self, em):
        self.SB_LIVE = {"email": em, "refresh": "ref-" + em, "access": "tok-" + em}
    def sb_conf(self): return URL, "key"
    def sb_access(self, force=False): return self.SB_LIVE["access"]
    def save_settings(self): pass


GA, GB = {}, {}
MA, MB = Suite("a@x.com"), Suite("b@x.com")
old = B.BoardAPI({"board_url": URL})                                    # the old board's sign-in still works (used once, to bring its projects across)
old.sign_in("a@x.com", "pw-a-1")
assert old.me() == "a@x.com" and old.signed_in()
print("ok1")

# two people, two pages: no sign-in on the page itself
ha, hb = Host(), Host()
pa = B.BoardPage(ha, GA, lambda: False, lambda: MA)
pb = B.BoardPage(hb, GB, lambda: False, lambda: MB)
sys.modules[__name__].save_settings = lambda: None
pa.timer.setInterval(100)
pb.timer.setInterval(100)
pa.show(); pb.show()
assert wait(lambda: pa.stack.currentIndex() == 1 and pb.stack.currentIndex() == 1, 6), "both pages open the board"
assert pa.is_admin and not pb.is_admin and pa.team_btn.isVisibleTo(pa) and not pb.team_btn.isVisibleTo(pb)
print("ok2")

# Ann adds a project: it shows on Bob's side, with a pop-up
pa._create({"title": "Lodge plans for Erf 14243", "owner": "b@x.com", "priority": "high", "due": "2026-12-01"})
assert wait(lambda: pb.cols["todo"].count() == 1 and pa.cols["todo"].count() == 1, 6)
assert wait(lambda: any("Ann gave you" in m for m in hb.msgs), 6), hb.msgs
assert not any("added" in m for m in ha.msgs)                              # you are not told about your own change
print("ok3")

# Bob moves it (as a drop in the Done column): Ann sees it move
rid = pb.cols["todo"].item(0).data(B.BROLE)["id"]
pb.cols["done"].dropped.emit(rid, "done")
assert pb.cols["done"].count() == 1 and pb.cols["todo"].count() == 0       # at once on his own screen
assert wait(lambda: pa.cols["done"].count() == 1 and pa.cols["todo"].count() == 0, 6)
assert wait(lambda: any("Bob finished" in m for m in ha.msgs), 6), ha.msgs
print("ok4")

# delete is for everybody
pa._apply(rid, {"deleted": True})
assert wait(lambda: pb.cols["done"].count() == 0, 6)
# the search and "only mine"
pa._create({"title": "Sewer line", "owner": "a@x.com"}); pa._create({"title": "Roof", "owner": "b@x.com"})
assert wait(lambda: pa.cols["todo"].count() == 2, 6)
pa.search.setText("sew"); assert pa.cols["todo"].count() == 1
pa.search.setText(""); pa.mine.setChecked(True); assert pa.cols["todo"].count() == 1
print("ok5")

# the admin adds and removes people
done = []
pa.run(lambda: pa.api.add_member("d@x.com", "Dee", "member"), lambda r, e: done.append(e))
assert wait(lambda: done, 4) and done[0] is None and any(m["email"] == "d@x.com" for m in DB["members"])
pa.run(lambda: pa.api.remove_member("d@x.com"), lambda r, e: done.append(e))
assert wait(lambda: len(done) == 2, 4) and not any(m["email"] == "d@x.com" for m in DB["members"])
# the panel lists everybody, and somebody who is removed loses the board at once
dlg = B.TeamDialog(pa)
assert wait(lambda: dlg.lst.topLevelItemCount() == 2, 4)
dlg.lst.setCurrentItem(dlg.lst.topLevelItem(0)); assert not dlg.b_rm.isEnabled()          # not yourself
dlg.lst.setCurrentItem(dlg.lst.topLevelItem(1)); assert dlg.b_rm.isEnabled() and not dlg.b_allow.isEnabled()
if os.environ.get("TEAM_SHOT"):
    dlg.show(); app.processEvents(); dlg.grab().save(os.environ["TEAM_SHOT"])
dlg.close()
pa.run(lambda: pa.api.remove_member("b@x.com"), lambda r, e: done.append(e))
assert wait(lambda: pb.stack.currentIndex() == 0 and not pb.rows, 8), "removed: nothing left on the screen"
print("ok6")

# to-dos inside a project, nested
pa.mine.setChecked(False); pa.search.setText("")
pa._create({"title": "Ground floor electrical", "priority": "normal"})
assert wait(lambda: any(r["title"] == "Ground floor electrical" for r in pa.rows.values()), 4)
pj = [r for r in pa.rows.values() if r["title"] == "Ground floor electrical"][0]
dlg = B.ProjectDialog(pa, pj)
dlg.addbox.setText("Plug layout"); dlg._tadd()
assert wait(lambda: dlg.tree.topLevelItemCount() == 1, 4)
top = dlg.tree.topLevelItem(0)
dlg.tree.setCurrentItem(top)
dlg.addbox.setText("Kitchen plugs"); dlg._tadd()
assert wait(lambda: dlg.tree.topLevelItem(0).childCount() == 1, 4)
dlg.tree.topLevelItem(0).child(0).setCheckState(0, B.Qt.CheckState.Checked)   # fetched fresh: a refresh rebuilds the tree and frees old items
assert wait(lambda: B.board_progress(pa.rows, pj["id"]) == (1, 1), 4), B.board_progress(pa.rows, pj["id"])
assert wait(lambda: any(r["title"] == "Kitchen plugs" and r["status"] == "done" for r in DB["projects"]), 6)   # it reached the shared database
assert pa.cols["todo"].count() == 3                                  # the to-dos are not cards on the board
if os.environ.get("DLG_SHOT"):
    dlg.show(); app.processEvents(); dlg.grab().save(os.environ["DLG_SHOT"])
dlg._unhook(); dlg.reject()
print("ok7")

# the to-dos open on the card itself
from PySide6.QtCore import QPoint
col = pa.cols["todo"]
pa.open_ids.clear(); pa.render()
ix = [i for i in range(col.count()) if col.item(i).data(B.BROLE)["id"] == pj["id"]][0]
rect = col.visualItemRect(col.item(ix))
card, y0 = pa.delegate.geometry(rect, pj)
col.mousePressEvent(__import__("PySide6.QtGui", fromlist=["QMouseEvent"]).QMouseEvent(B.QEvent.Type.MouseButtonPress, B.QPointF(card.right() - 20, card.top() + 20), B.Qt.MouseButton.LeftButton, B.Qt.MouseButton.LeftButton, B.Qt.KeyboardModifier.NoModifier))
assert pj["id"] in pa.open_ids and col.visualItemRect(col.item(ix)).height() > pa.delegate.H
h = col._hit(B.QPointF(card.left() + 80, y0 + 5).toPoint() if False else QPoint(int(card.left() + 17), int(col.visualItemRect(col.item(ix)).top() + 3 + pa.delegate.H - 6 + 4 + 5)))
assert h and h[0] == "open", h                                            # the first to-do has sub-to-dos
pa.todo_toggle(h[1]); assert wait(lambda: pa.rows[h[1]]["status"] == "done", 4)
pa._apply(h[1], {"priority": "urgent"}); assert pa.rows[h[1]]["priority"] == "urgent"
print("ok8")
if os.environ.get("CARD_SHOT"):
    pa.open_ids.add(h[1]); pa.render(); pa.resize(1300, 700); app.processEvents(); pa.grab().save(os.environ["CARD_SHOT"])

# groups inside a project, and a cover picture
from PySide6.QtGui import QImage, QColor, QPainter, QLinearGradient
pa._create({"title": "Erf 4901", "owner": "a@x.com"})
assert wait(lambda: any(r["title"] == "Erf 4901" for r in pa.rows.values()), 4)
e4 = [r for r in pa.rows.values() if r["title"] == "Erf 4901"][0]
pa.open_ids.add(e4["id"])
pa._create({"title": "Ground floor electrical", "parent_id": e4["id"], "is_group": True, "status": "todo", "priority": "normal"})
pa._create({"title": "Plumbing", "parent_id": e4["id"], "is_group": True, "status": "todo", "priority": "normal"})
assert wait(lambda: len(B.board_kids(pa.rows, e4["id"])) == 2, 4)
g1 = B.board_kids(pa.rows, e4["id"])[0]
assert g1["id"] in pa.open_ids                                           # a new group opens by itself
pa._create({"title": "Plug layout", "parent_id": g1["id"], "status": "todo", "priority": "high"})
pa._create({"title": "DB board", "parent_id": g1["id"], "status": "done", "priority": "normal"})
assert wait(lambda: len(B.board_kids(pa.rows, g1["id"])) == 2, 4)
assert B.board_progress(pa.rows, e4["id"]) == (1, 2)                     # an empty group does not count
ln = B.board_lines(pa.rows, e4["id"], pa.open_ids)
assert [x["t"] for x in ln] == ["group", "todo", "todo", "add", "group", "add", "add", "addgroup"], [x["t"] for x in ln]
img = QImage(900, 300, QImage.Format.Format_RGB32); pp = QPainter(img); lg = QLinearGradient(0, 0, 900, 300); lg.setColorAt(0, QColor("#3b6fa0")); lg.setColorAt(1, QColor("#e2a93f")); pp.fillRect(0, 0, 900, 300, lg); pp.end()
d2 = B.ProjectDialog(pa, e4); d2._from_image(img); assert d2._cover.startswith("data:image/jpeg") and "cover" in d2.fields()
pa._apply(e4["id"], {"cover": d2._cover})
pa.resize(1300, 700); pa.render(); app.processEvents()
if os.environ.get("GRP_SHOT"):
    pa.grab().save(os.environ["GRP_SHOT"])
print("ok9")

# select several to-dos and make a group from them, then move one to another group
from PySide6.QtWidgets import QInputDialog
pa._create({"title": "Loose A", "parent_id": e4["id"], "status": "todo", "priority": "normal"})
pa._create({"title": "Loose B", "parent_id": e4["id"], "status": "todo", "priority": "normal"})
assert wait(lambda: len([r for r in B.board_kids(pa.rows, e4["id"]) if not r.get("is_group")]) == 2, 4)
la, lb = [r["id"] for r in B.board_kids(pa.rows, e4["id"]) if not r.get("is_group")]
QInputDialog.getText = staticmethod(lambda *a, **k: ("Roof", True))
pa.make_group_from([la, lb])
assert wait(lambda: any(r["title"] == "Roof" and r.get("is_group") for r in pa.rows.values()) and pa.rows[la].get("parent_id") == pa.rows[lb].get("parent_id") != e4["id"], 4)
rg = [r for r in pa.rows.values() if r["title"] == "Roof" and r.get("is_group")][0]
assert pa.rows[la]["parent_id"] == rg["id"] and rg["is_group"] and rg["parent_id"] == e4["id"]
root, gs = pa.groups_for([la])
assert root == e4["id"] and rg["id"] in [g["id"] for g in gs]
pa.move_to([la], g1["id"])
assert wait(lambda: DB["projects"] and any(r["id"] == la and r["parent_id"] == g1["id"] for r in DB["projects"]), 4)
print("ok10")

# drag a to-do onto a group, duplicate, reorder, checklist
from PySide6.QtGui import QMouseEvent
col = pa.cols["todo"]
pa.sel_ids = set()
pa.open_ids.add(e4["id"]); pa.open_ids.add(g1["id"]); pa.render(); app.processEvents()
gids = [r["id"] for r in B.board_kids(pa.rows, e4["id"]) if r.get("is_group")]
g_roof = [r for r in pa.rows.values() if r["title"] == "Roof" and r.get("is_group")][0]
pa.open_ids.add(g_roof["id"]); pa.render()
lines = B.board_lines(pa.rows, e4["id"], pa.open_ids)
ix = [i for i in range(col.count()) if col.item(i).data(B.BROLE)["id"] == e4["id"]][0]
rect = col.visualItemRect(col.item(ix)); r4 = col.item(ix).data(B.BROLE)
card, y0 = pa.delegate.geometry(rect, r4)
def at(i): return QPoint(int(card.left() + 100), int(y0 + i * B.TODO_H + 5))
src_i = [i for i, l in enumerate(lines) if l["t"] == "todo" and l["r"]["title"] == "Plug layout"][0]
dst_i = [i for i, l in enumerate(lines) if l["t"] == "group" and l["r"]["id"] == g_roof["id"]][0]
def ev(t, p, b=B.Qt.MouseButton.LeftButton, bs=B.Qt.MouseButton.LeftButton):
    return QMouseEvent(t, B.QPointF(p), B.QPointF(col.viewport().mapToGlobal(p)), b, bs, B.Qt.KeyboardModifier.NoModifier)
col.mousePressEvent(ev(B.QEvent.Type.MouseButtonPress, at(src_i)))
col.mouseMoveEvent(ev(B.QEvent.Type.MouseMove, at(dst_i), B.Qt.MouseButton.NoButton))
assert col._dragging and pa.drop_hint == (e4["id"], dst_i), (col._dragging, pa.drop_hint)
assert col._ghost is not None and col._ghost.isVisible()
if os.environ.get("DRAG_SHOT"): app.processEvents(); pa.grab().save(os.environ["DRAG_SHOT"])
col.mouseReleaseEvent(ev(B.QEvent.Type.MouseButtonRelease, at(dst_i)))
assert col._ghost is None
pl = [r for r in pa.rows.values() if r["title"] == "Plug layout" and r.get("parent_id") in (g1["id"], g_roof["id"])][0]
assert wait(lambda: pa.rows[pl["id"]]["parent_id"] == g_roof["id"], 3), pa.rows[pl["id"]]
pa.duplicate(g_roof["id"])
assert wait(lambda: any(r["title"] == "Roof (copy)" for r in pa.rows.values()) and sum(1 for r in pa.rows.values() if r.get("parent_id") and (pa.rows.get(r["parent_id"]) or {}).get("title") == "Roof (copy)") >= 2, 5)
chk = pa.checklist(e4["id"]); assert "Erf 4901" in chk and "[ ] Plug layout" in chk, chk
a1, a2 = B.board_kids(pa.rows, g_roof["id"])[:2]
pa.move_pos(a2["id"], -1)
assert wait(lambda: B.board_kids(pa.rows, g_roof["id"])[0]["id"] == a2["id"], 3)
print("ok11")

# project features: linked mails, Today, morning summary, templates
import datetime as _dt
td = _dt.date.today()
pa._create({"title": "Late job", "owner": "a@x.com", "priority": "normal", "due": (td - _dt.timedelta(days=2)).isoformat()})
pa._create({"title": "Today job", "owner": "a@x.com", "priority": "normal", "due": td.isoformat()})
pa._create({"title": "Fire job", "owner": "a@x.com", "priority": "urgent"})
assert wait(lambda: sum(1 for r in pa.rows.values() if r.get("title") in ("Late job", "Today job", "Fire job")) == 3, 6)
w = pa.my_work()
assert [r["title"] for r in w["overdue"]] == ["Late job"] and [r["title"] for r in w["today"]] == ["Today job"] and [r["title"] for r in w["urgent"]] == ["Fire job"], w
pa.update_today_btn(); assert "(2)" in pa.today_btn.text(), pa.today_btn.text()
print("ok12")
pa.G.pop("board_daily", None); pa.timer.stop()
shown = []
pa._popup = lambda notes, kinds, head=None: shown.append((notes, kinds, head))
import time as _tm
pa.due_check()
if _tm.localtime().tm_hour >= 7:
    assert shown and shown[0][2] == "Your day on the board" and "overdue" in shown[0][1], shown
    pa.due_check(); assert len(shown) == 1                                   # only once a day
t_ = B.ProjectToast(shown[0][0], shown[0][1], lambda: None, False, head="Your day on the board"); t_.show(); app.processEvents(); t_.close()
print("ok13")
proj = next(r for r in pa.rows.values() if r.get("title") == "Today job")
assert pa.link_mail(proj["id"], {"tid": "t1", "subject": "Re: plans", "from": "Bob <b@x.com>", "acct": "me@x.com"})
assert not pa.link_mail(proj["id"], {"tid": "t1", "subject": "again"})            # no double link
assert wait(lambda: any(r["id"] == proj["id"] and len(B.board_mails(r)) == 1 for r in DB["projects"]), 6), "the link is saved on the shared board"
dlg = B.ProjectDialog(pa, pa.rows[proj["id"]], "todo")
assert dlg.mail_list.count() == 1 and dlg._mails[0]["tid"] == "t1"
dlg._mails = []; dlg._mails_changed = True
assert dlg.fields()["mails"] is None
print("ok14")
n0 = len(pa.rows)
pa.from_template("Building line departure")
assert wait(lambda: len(pa.rows) >= n0 + 1 + 2 + 6, 8), len(pa.rows) - n0
root = next(r for r in pa.rows.values() if r.get("title") == "Today job")
tp = [r for r in pa.rows.values() if not r.get("parent_id") and r.get("owner") == "a@x.com" and r.get("title") not in ("Late job", "Today job", "Fire job", "Lodge plans for Erf 14243")]
print("ok15", len(pa.rows) - n0)
import board_templates as _bt
n1 = len(pa.rows)
pa.from_template("Apartment building (2 to 4 storeys)", {"storeys": 4, "basement": True, "lift": True}, "Tower test")
_g = _bt.groups("Apartment building (2 to 4 storeys)", {"storeys": 4, "basement": True, "lift": True})
_want = 1 + len(_g) + sum(len(x[1]) for x in _g)
assert wait(lambda: len(pa.rows) >= n1 + _want, 10), (len(pa.rows) - n1, _want)
assert any(r.get("title") == "Hot and cold water layout" for r in pa.rows.values())
assert any(r.get("title") == "Third floor" and r.get("is_group") for r in pa.rows.values())
print("ok16", _want)

# a picture of it
if os.environ.get("BOARD_SHOT"):
    pa.mine.setChecked(False)
    pa._create({"title": "Submit building plans to council", "client": "Erf 14243", "owner": "b@x.com", "priority": "urgent", "due": "2026-11-01"})
    pa._create({"title": "Sewer line layout", "client": "Block A", "owner": "a@x.com", "priority": "normal", "status": "doing"})
    wait(lambda: pa.cols["doing"].count() == 1, 4)
    pa.resize(1300, 700); app.processEvents(); pa.grab().save(os.environ["BOARD_SHOT"])

# the corner pop-up for the board
class _H(QWidget): pass
pa._popup(["Ann marked “Roof” urgent", "Ann gave you “Plug layout”"], ["urgent", "assigned"])
assert pa._ptoast.isVisible() and pa._ptoast.width() > 300
print("ok12")
if os.environ.get("TOAST_SHOT"):
    import time
    for nm, ns, ks in (("u", ["Ann marked “Roof” urgent"], ["urgent"]), ("n", ["Ann added “Sewer line”", "Bob finished “Plug layout”"], ["new", "done"])):
        t = B.ProjectToast(ns, ks, lambda: None, False); t.show()
        t0 = time.time()
        while time.time() - t0 < (2.4 if nm == "u" else 3.0): app.processEvents()
        t.grab().save(os.environ["TOAST_SHOT"] + nm + ".png"); t.close()

if os.environ.get("FEAT_SHOT"):
    pa.mine.setChecked(False); pa.resize(1400, 760); pa.show(); app.processEvents()
    pa.update_today_btn(); app.processEvents(); pa.grab().save(os.environ["FEAT_SHOT"] + "board.png")
    pa.link_mail(proj["id"], {"tid": "t1", "subject": "Re: plans for Erf 4901", "from": "Bob", "acct": ""})
    wait(lambda: False, 0.6)
    d = B.ProjectDialog(pa, pa.rows[proj["id"]], "todo"); d.show(); app.processEvents(); d.grab().save(os.environ["FEAT_SHOT"] + "dlg.png"); d.close()
