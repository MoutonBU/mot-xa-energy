import os, base64, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
from PySide6.QtWidgets import QApplication
app = QApplication.instance() or QApplication([])
import shutil as _sh, os as _os
for _d in (_os.path.join(_os.path.expanduser('~'), 'MCP_LightVent', 'mailpics'), _os.path.join(_os.path.expanduser('~'), 'MCP_XA_Energy', 'mailpics')):
    _sh.rmtree(_d, ignore_errors=True)
import feedback as F, ui_extras as U
# message
m = F.build_message("feature", "Dark map", "please", "me@x.com", "1.86.430", "Mail", "linux 3")
assert m["To"] == F.TO and m["Subject"] == "[Feature request] Dark map" and m["Reply-To"] == "me@x.com"
# picture without a file name and a differently written cid is found
b64 = lambda b: base64.urlsafe_b64encode(b).decode()
payload = {"mimeType": "multipart/related", "parts": [
    {"mimeType": "text/html", "body": {"data": b64(b'<img src="cid:image001.png@01DC">')}},
    {"mimeType": "image/png", "filename": "", "headers": [{"name": "Content-ID", "value": "<image001.png@01DC>"}], "body": {"data": b64(b"PNGDATA"), "size": 7}}]}
html, plain, atts = U.mail_parts(payload)
assert len(atts) == 1 and atts[0]["cid"] == "image001.png@01dc" or atts[0]["cid"].lower() == "image001.png@01dc", atts
refs = {"image001.png@01dc"}
assert U.mail_cid_keys(atts[0], refs) == ["image001.png@01dc"]
assert U.mail_cid_keys({"cid": "", "name": "photo.jpg"}, {"photo.jpg"}) == ["photo.jpg"]
assert U.mail_cid_keys({"cid": "a%40b", "name": ""}, {"a@b"}) == ["a@b"]
print("ok")
# pictures open inside the program; labels colour the row front
from PySide6.QtGui import QImage
from PySide6.QtCore import QBuffer, QByteArray
import mot_xa_energy as M
w = M.MainWindow(); mp = w.mail_page
im = QImage(300, 200, QImage.Format.Format_RGB32); im.fill(0x3366ff)
ba = QByteArray(); bf = QBuffer(ba); bf.open(QBuffer.OpenModeFlag.WriteOnly); im.save(bf, "JPG"); data = bytes(ba)
import PySide6.QtWidgets as QW
shown = []
QW.QDialog.exec = lambda self: shown.append(self.windowTitle()) or 0
a = {"name": "plan.JPG", "mime": "application/octet-stream", "size": len(data), "id": "A", "cid": "", "data": ""}
assert mp._is_pic(a) and mp._previewable(a)
mp._view_image(a, data)
assert shown == ["plan.JPG"], shown
mp.lcol = {"L1": "#16a766", "L2": U.MAIL_NOCOL}
mp.labels = [{"id": "L1", "name": "Green", "type": "user"}, {"id": "L2", "name": "Plain", "type": "user"}]
assert mp._label_cols(["L1", "L2", "INBOX"]) == ["#16a766"], mp._label_cols(["L1", "L2"])
print("ok pictures+labels")
# embedded picture whose Content-ID the page does not name: still found
import mail_oauth as mo2
png = bytes(ba)
b64u = lambda b: base64.urlsafe_b64encode(b).decode()
def thread(parts, html):
    return {"id": "TT", "messages": [{"id": "M1", "labelIds": ["INBOX"], "payload": {"mimeType": "multipart/related", "headers": [{"name": "Subject", "value": "x"}, {"name": "From", "value": "a@b.com"}],
            "parts": [{"mimeType": "text/html", "body": {"data": b64u(html.encode())}}] + parts}}]}
def run(parts, html):
    mo2.gmail_call = lambda S_, m_, path, params=None, body=None, timeout=60: thread(parts, html)
    mo2.gmail_bytes = lambda S_, path, timeout=60: png
    r = mp._fetch_thread2("TT"); mp._thread_images("TT")
    return r
# (1) only an X-Attachment-Id
r = run([{"mimeType": "image/jpeg", "filename": "image.jpg", "headers": [{"name": "X-Attachment-Id", "value": "ii_abc"}], "body": {"attachmentId": "AA", "size": 500}}], '<p>hi</p><img src="cid:ii_abc">')
inl = r[1][0][4]
assert inl.get("ii_abc") == png, inl
# (2) no id at all: the first unnamed reference takes the picture
r = run([{"mimeType": "image/png", "filename": "p.png", "headers": [], "body": {"attachmentId": "AB", "size": 500}}], '<img src="cid:zzz@q">')
assert r[1][0][4].get("zzz@q") == png and r[1][0][3][0].get("_inl")
print("ok embedded")
# feedback screenshot
import feedback as F2
d = F2.FeedbackDialog(w, {}, lambda *a: "", lambda: None, "1", "x")
p1 = d._tmp(); im.save(p1, "PNG"); d._add(p1)
QApplication.clipboard().setImage(im); d.paste_pic()
assert len(d.pics) == 2 and d.piclist.count() == 2
m = F2.build_message("bug", "t", "b", "me@x.com", "1", "Mail", "x", "", d.pics)
assert len([x for x in m.iter_attachments()]) == 2 and m.get_payload()[1].get_content_type() == "image/png"
d.remove_pic(d.piclist.item(0)); assert len(d.pics) == 1
print("ok feedback pictures")
# a read-ahead told "busy" leaves no error; opening the email fetches the picture
mp._topen.clear(); mp._tpend.clear(); mp._tall = {}
PARTS = [{"mimeType": "image/png", "filename": "plan.png", "headers": [{"name": "Content-ID", "value": "<ii_1>"}], "body": {"attachmentId": "AZ", "size": 500}}]
calls_ = []
def gb(S_, path, timeout=60):
    calls_.append(path)
    if len(calls_) == 1:
        raise RuntimeError("busy")
    return png
mo2.gmail_call = lambda S_, m_, path, params=None, body=None, timeout=60: thread(PARTS, '<p>a</p><img src="cid:ii_1"><p>b</p>')
mo2.gmail_bytes = gb
r = mp._fetch_thread2("TQ"); mp._thread_images("TQ")
inl = r[1][0][4]
assert "ii_1" not in inl and not any(k.startswith("err:") for k in inl) and "_done" not in inl and mp._tpend.get("TQ"), inl
mp.cur = "TQ"; mp.stack.setCurrentIndex(1)
mp._later_images("TQ")
import time as _t
for _ in range(100):
    app.processEvents(); _t.sleep(0.05)
    if inl.get("ii_1"): break
assert inl.get("ii_1") == png and len(calls_) == 2, (inl.keys(), calls_)
print("ok busy retry")
# a picture the parts do not give is taken from the raw email
import email.message as _em2
mm = _em2.EmailMessage(); mm["Subject"] = "x"; mm.set_content("hi"); mm.add_alternative('<img src="cid:ghost@x">', subtype="html")
mm.get_payload()[1].add_related(png, maintype="image", subtype="png", cid="<ghost@x>")
rawb = base64.urlsafe_b64encode(bytes(mm)).decode()
def gc(S_, m_, path, params=None, body=None, timeout=60):
    if params and params.get("format") == "raw":
        return {"raw": rawb}
    return thread([], '<p>a</p><img src="cid:ghost@x">')
mp._topen.clear(); mp._tpend.clear(); mp._tall = {}
mo2.gmail_call = gc
r = mp._fetch_thread2("TR"); mp._thread_images("TR")
assert r[1][0][4].get("ghost@x") == png, r[1][0][4].keys()
# the disk cache gives the picture back without asking Gmail
n_ = [0]
def fn(): n_[0] += 1; return b"DATA"
assert mp._pcache("k1", fn) == b"DATA" and mp._pcache("k1", fn) == b"DATA" and n_[0] == 1
print("ok raw fallback + cache")
# label block: bubble and click
from PySide6.QtCore import QRect, QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent
mp.stack.setCurrentIndex(0)
mp.lcol = {"L1": "#8a1c12", "L3": "#4a86e8"}
mp.labels = [{"id": "L1", "name": "Albertsdal x 46", "type": "user"}, {"id": "L3", "name": "Cosmo/Blue", "type": "user"}]
mp.rows = [dict(id="a", sender="Louis Bosch, me", count=1, subject="s", snippet="x", date=0, unread=False, starred=False, attach=False, labels=["L1", "L3"])]
mp._fill_list()
dl = mp.list.itemDelegate()
it = mp.list.item(0)
assert it.data(U.ROLE_LABI) == [("L1", "Albertsdal x 46"), ("L3", "Cosmo/Blue")], it.data(U.ROLE_LABI)
rect = QRect(0, 0, 900, 44)
lb, wb = dl._blocks(rect)
assert lb.width() == 150 and wb.left() > lb.right()
# click the top band: label 1; the bottom band: label 2
opened = []
mp.open_label = lambda lid: opened.append(lid)
from PySide6.QtWidgets import QStyleOptionViewItem
opt = QStyleOptionViewItem(); opt.rect = rect
mp.list.setCurrentRow(0)
def click(pt):
    ev = QMouseEvent(QEvent.Type.MouseButtonRelease, QPointF(pt), QPointF(pt), Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier)
    return dl.editorEvent(ev, mp.list.model(), opt, mp.list.model().index(0, 0))
assert click(QPoint(lb.center().x(), lb.top() + 3)) and click(QPoint(lb.center().x(), lb.bottom() - 3))
assert opened == ["L1", "L3"], opened
assert not click(QPoint(wb.center().x(), wb.center().y())) or opened == ["L1", "L3"]
print("ok label click")
from PySide6.QtGui import QHelpEvent
from PySide6.QtWidgets import QToolTip
for pt, want in ((QPoint(lb.center().x(), 20), "Albertsdal x 46"), (QPoint(wb.center().x(), 20), "Louis Bosch, me")):
    QToolTip.hideText()
    he = QHelpEvent(QEvent.Type.ToolTip, pt, pt)
    assert dl.helpEvent(he, mp.list, opt, mp.list.model().index(0, 0))
    assert want in QToolTip.text(), QToolTip.text()
print("ok bubbles")
# compose box: find, resize and delete a pasted picture
body = U.MailBody(); body.resize(700, 400); body.show(); body.setPlainText("Hello\n")
big = QImage(800, 400, QImage.Format.Format_RGB32); big.fill(0xcc3333)
body.moveCursor(body.textCursor().MoveOperation.End)
assert body.add_picture(big)
for _ in range(3): app.processEvents()
im_fmt_w = lambda: body.document().begin().next().begin().fragment().charFormat().toImageFormat().width() if body.document().begin().next().begin().fragment().charFormat().isImageFormat() else None
# locate the picture's point
from PySide6.QtGui import QTextCursor
tc = QTextCursor(body.document()); tc.setPosition(body.toPlainText().index("￼") if "￼" in body.toPlainText() else 6)
r = body.cursorRect(tc)
t = body._image_cursor(QPoint(r.left() + 20, r.top() + 10))
assert t is not None
assert abs(t.charFormat().toImageFormat().width() - 640) < 1
body._resize_to(t, 200)
assert abs(t.charFormat().toImageFormat().width() - 200) < 1 and abs(t.charFormat().toImageFormat().height() - 100) < 1
t = body._image_cursor(QPoint(r.left() + 20, r.top() + 10))
t.removeSelectedText()
assert "￼" not in body.toPlainText() and 'src="pasted1.png"' not in body.toHtml()
print("ok compose picture")
# the real log's case: a picture with its own id is not given to a reference nothing answers to
mp._topen.clear(); mp._tpend.clear(); mp._tall = {}
PARTS = [{"mimeType": "image/jpeg", "filename": "signature0.jpg", "headers": [{"name": "Content-ID", "value": "<mcpsig0>"}], "body": {"attachmentId": "S0", "size": 500}},
         {"mimeType": "image/png", "filename": "mcppaste-pasted1.png", "headers": [{"name": "Content-ID", "value": "<mcppaste-pasted1>"}], "body": {"attachmentId": "P1", "size": 500}}]
mo2.gmail_call = lambda S_, m_, path, params=None, body=None, timeout=60: thread(PARTS, '<img src="cid:mcppaste-pasted1"><div class="gmail_quote"><img src="cid:ii_gone"></div>') if not (params and params.get("format") == "raw") else {"raw": base64.urlsafe_b64encode(b"Subject: x\r\n\r\nhi").decode()}
mo2.gmail_bytes = lambda S_, path, timeout=60: png if path.endswith("P1") else b"SIG"
r = mp._fetch_thread2("TS"); mp._thread_images("TS")
inl = r[1][0][4]
assert inl.get("mcppaste-pasted1") == png and "ii_gone" not in inl and inl.get("_done"), inl.keys()
# the screen is drawn again when pictures arrived after it was drawn (the race)
mp._topen["TS"] = (time.time(), r); mp.cur = "TS"; mp.stack.setCurrentIndex(1)
mp.thread_view, mp.msgs = r; mp._clear_thread(); mp._render_thread()
mp._rstate = ("TS", -5, True)
drawn = []
orig_redraw = mp._redraw_images
mp._redraw_images = lambda tid: drawn.append(tid)
mp._later_images("TS")
assert drawn == ["TS"], drawn
mp._redraw_images = orig_redraw
print("ok race + sig")
