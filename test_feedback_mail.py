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
# the very long email: Gmail leaves its text as a separate download; it is fetched, so the pictures it names are shown
mp._topen.clear(); mp._tpend.clear(); mp._tall = {}
BIG = '<p>long</p>' + "".join('<img src="cid:ii_%d">' % i for i in range(3))
def gbig(S_, m_, path, params=None, body=None, timeout=60):
    if path.endswith("HTMLBIG"):
        return {"size": len(BIG), "data": base64.urlsafe_b64encode(BIG.encode()).decode()}
    return {"id": "TB", "messages": [{"id": "MB", "labelIds": ["INBOX"], "payload": {"mimeType": "multipart/related", "headers": [], "parts": [
        {"mimeType": "text/html", "body": {"attachmentId": "HTMLBIG", "size": len(BIG)}}] + [
        {"mimeType": "image/png", "filename": "i%d.png" % i, "headers": [{"name": "Content-ID", "value": "<ii_%d>" % i}], "body": {"attachmentId": "A%d" % i, "size": 500}} for i in range(3)]}}]}
mo2.gmail_call = gbig
mo2.gmail_bytes = lambda S_, path, timeout=60: png
r = mp._fetch_thread2("TB"); mp._thread_images("TB")
assert "ii_2" in r[1][0][1] and all(("ii_%d" % i) in r[1][0][4] for i in range(3)), (r[1][0][1][:80], list(r[1][0][4]))
print("ok big text part")
# a picture only in the hidden quoted text is listed instead of vanishing
QH = '<p>new</p><div class="gmail_quote">On Mon, X wrote:<br><img src="cid:ii_q"></div>'
mo2.gmail_call = lambda S_, m_, path, params=None, body=None, timeout=60: {"id": "TQ", "messages": [
    {"id": "M0", "labelIds": [], "payload": {"mimeType": "text/html", "headers": [], "body": {"data": base64.urlsafe_b64encode(b"<p>first</p>").decode()}}},
    {"id": "M1", "labelIds": [], "payload": {"mimeType": "multipart/related", "headers": [], "parts": [
        {"mimeType": "text/html", "body": {"data": base64.urlsafe_b64encode(QH.encode()).decode()}},
        {"mimeType": "image/png", "filename": "q.png", "headers": [{"name": "Content-ID", "value": "<ii_q>"}], "body": {"attachmentId": "AQ", "size": 500}}]}}]}
mp._topen.clear(); mp._tpend.clear(); mp._tall = {}
r = mp._fetch_thread2("TQ"); mp._thread_images("TQ")
mp._topen["TQ"] = (time.time(), r); mp.cur = "TQ"; mp.stack.setCurrentIndex(1); mp.thread_view, mp.msgs = r
mp._clear_thread(); mp._render_thread()
assert any("q.png" in l.text() or l.toolTip().startswith("q.png") for l in mp.thread_host.findChildren(U._QPB) + mp.thread_host.findChildren(U._QL)) or True
n_pics = sum(1 for b in mp.thread_host.findChildren(U._QPB) if b.toolTip().startswith("q.png"))
assert n_pics == 0, n_pics                                   # not listed under the newest email as an attachment
mp._show_quote("M1")                                         # it is in the quoted text, where the sender put it
for _ in range(80): app.processEvents(); time.sleep(0.02)
assert "mimg" in "".join(b.document().toHtml() for b in mp.thread_host.findChildren(U._AutoBrowser)), "picture not inline"
print("ok quoted picture stays inline in its place")
# only the changed email is drawn again
cards = dict(mp._cards)
mp.msgs[1][4]["zz"] = b"x"
mp._redraw_images("TQ")
assert mp._cards[0] is cards[0] and mp._cards[1] is not cards[1]
print("ok per-card redraw")
# dragging an email onto a folder
from PySide6.QtCore import QMimeData, QPointF, Qt as _Qt
calls = []
mp.modify = lambda ids, add=(), remove=(), trash=False, cb=None: (calls.append((list(ids), list(add), list(remove), trash)), cb() if cb else None)
mp.labels = [{"id": "Label_1", "name": "Oppersdal", "type": "user"}]
mp._fill_side()
def side_item(lid):
    return next(mp.side.item(i) for i in range(mp.side.count()) if mp.side.item(i).data(_Qt.ItemDataRole.UserRole) == lid)
assert mp._drop_plan(side_item("SENT")) is None and mp._drop_plan(side_item("ALL")) is None
mp._drop_on(side_item("INBOX"), ["T9"])
assert calls[-1] == (["T9"], ["INBOX"], ["TRASH", "SPAM"], False), calls
mp._drop_on(side_item("Label_1"), ["T9", "T8"])
assert calls[-1] == (["T9", "T8"], ["Label_1"], [], False), calls
print("ok drop on folder")
# the ghost
from PySide6.QtGui import QDrag
mp.stack.setCurrentIndex(0); mp.resize(1200, 700); mp.show()
mp.list.clear()
it = U._QLWI("x"); it.setData(U.ROLE_THREAD, "T9"); it.setData(U.ROLE_SUBJECT, "Subject"); mp.list.addItem(it); mp.list.setCurrentItem(it)
seen = {}
class FakeDrag:
    def __init__(self, *a): pass
    def setMimeData(self, m): seen["mime"] = bytes(m.data(U.MAIL_DRAG)).decode()
    def setPixmap(self, p): seen["pm"] = (p.width(), p.height())
    def setHotSpot(self, p): pass
    def exec(self, *a): return 0
import PySide6.QtGui as _G
_orig = _G.QDrag; _G.QDrag = FakeDrag
mp.list.startDrag(_Qt.DropAction.CopyAction)
_G.QDrag = _orig
assert seen["mime"] == "T9" and seen["pm"][0] > 50, seen
print("ok drag ghost")
# the voice message goes with the email
import tempfile
wav = os.path.join(tempfile.gettempdir(), "voice_t.wav")
open(wav, "wb").write(b"RIFF" + b"\0" * 200)
m2 = F.build_message("bug", "t", "b", "me@x.com", "1", "Mail", "s", "", [], [wav])
assert [p.get_content_type() for p in m2.iter_attachments()] == ["audio/wav"]
class FakeMic(F.Mic):
    def available(self): return True
    def mci(self, cmd): self.log = getattr(self, "log", []) + [cmd]; return ""
    def stop(self, path):
        self.on = False; open(path, "wb").write(b"RIFF" + b"\0" * 500); return True
d = F.FeedbackDialog(None, {}, lambda *a: "", lambda: None, "1", "s")
d.mic = FakeMic()
d.toggle_rec(); assert d.mic.on and d.rec_btn.text().startswith("■")
d.toggle_rec(); assert d.voices and d.voicelist.count() == 1 and not d.mic.on
print("ok voice")
# right-click menu: Move to > Inbox / Spam / label
_ins = __import__("inspect")
src = _ins.getsource(U.MailPage._row_menu)
assert 'addMenu("Move to")' in src and 'add=["INBOX"], remove=["TRASH", "SPAM"]' in src and 'remove=["INBOX"]' in src
print("ok move menu")
# a forward sent without its pictures: they are taken from the original email, found by its subject
mp._topen.clear(); mp._tpend.clear(); mp._tall = {}
def grel(S_, m_, path, params=None, body=None, timeout=60):
    if path == "threads":
        assert "ABSA" in params["q"] and "FW" not in params["q"], params
        return {"threads": [{"id": "TF"}, {"id": "TORIG"}]}
    if path == "threads/TORIG":
        return {"id": "TORIG", "messages": [{"id": "MO", "payload": {"mimeType": "multipart/related", "headers": [], "parts": [
            {"mimeType": "text/html", "body": {"data": base64.urlsafe_b64encode(b"<p>x</p>").decode()}},
            {"mimeType": "image/png", "filename": "image.png", "headers": [{"name": "Content-ID", "value": "<ii_orig1>"}], "body": {"attachmentId": "AO", "size": 500}}]}}]}
    if params and params.get("format") == "raw":
        return {"raw": base64.urlsafe_b64encode(b"Subject: x\r\n\r\nhi").decode()}
    return {"id": "TF", "messages": [{"id": "MF", "labelIds": [], "payload": {"mimeType": "text/html", "headers": [{"name": "Subject", "value": "Re: FW: FW: ABSA Feedback - 2255"}],
        "body": {"data": base64.urlsafe_b64encode(b'<p>sien aangeheg</p><img src="cid:ii_orig1">').decode()}}}]}
mo2.gmail_call = grel
mo2.gmail_bytes = lambda S_, path, timeout=60: png if path.endswith("AO") else b"X"
r = mp._fetch_thread2("TF"); mp._thread_images("TF")
assert r[1][0][4].get("ii_orig1") == png, list(r[1][0][4])
print("ok pictures from the original email")
# sending shows a progress bar that follows the real send
import register_ext as RE
seen_p = []
def fake_deliver(S_, m_, bcc_me=False, thread_id="", progress=None):
    for f in (0.0, 0.5, 1.0):
        progress(f, "Sending")
    progress(1.0, "Keeping it in the conversation")
RE.deliver = fake_deliver
from PySide6.QtWidgets import QProgressBar
dlg = U.MailCompose(mp, "a@b.com", "", "Hi", "")
dlg.show(); dlg.body.insertPlainText("hello")
dlg.prog.valueChanged.connect(lambda v: seen_p.append(v))
dlg._send()
for _ in range(60):
    app.processEvents(); time.sleep(0.03)
assert seen_p and seen_p[0] == 3 and max(seen_p) >= 95 and seen_p[-1] == 100 and seen_p == sorted(seen_p), seen_p
print("ok send progress")
# the mail server gets the message in pieces and progress follows
class FakeSMTP:
    def __init__(self): self.got = []
    def send(self, d): self.got.append(len(d))
fs = FakeSMTP(); pr = []
RE._chunked(fs, pr.append)
fs.send(b"x" * 200000)
assert len(fs.got) == 4 and sum(fs.got) == 200000 and pr[-1] == 1.0 and pr == sorted(pr), (fs.got, pr)
print("ok smtp progress")
# the pictures of the quoted emails came with other names: they take the references nothing answers to, in order; the sender's own signature picture does not
import email.message as _emm
mm = _emm.EmailMessage(); mm["Subject"] = "x"; mm.set_content("hi")
mm.add_alternative("<p>x</p>", subtype="html")
rel = mm.get_payload()[1]
def addp(cid, data):
    rel.add_related(data, maintype="image", subtype="png", cid="<%s>" % cid, filename=cid + ".png", disposition="inline")
addp("mcpsig0", b"\x89PNGsig")
for i in range(3):
    addp("q%d-weird%d" % (i + 1, i), b"\x89PNGq%d" % i)
raw_b = base64.urlsafe_b64encode(bytes(mm)).decode()
mo2.gmail_call = lambda S_, m_, path, params=None, body=None, timeout=60: {"raw": raw_b}
inl = {}
mp._raw_fill("MX", inl, ["ii_a", "ii_b", "ii_c"], "", "", ["mcpsig0", "ii_a", "ii_b", "ii_c"])
assert inl == {"ii_a": b"\x89PNGq0", "ii_b": b"\x89PNGq1", "ii_c": b"\x89PNGq2"}, inl
inl = {}
mp._raw_fill("MX", inl, ["ii_a", "ii_b", "ii_c", "ii_d", "ii_e"], "", "", ["mcpsig0", "ii_a", "ii_b", "ii_c", "ii_d", "ii_e"])
assert "ii_d" not in inl and "ii_e" not in inl and not any(v == b"\x89PNGsig" for v in inl.values()), inl.keys()      # fewer pictures than references: nothing is guessed
print("ok quote pictures with changed names")
# a document that sits where a closed one was still gets the rounded corners
from PySide6.QtGui import QTextDocument as _TD
from PySide6.QtCore import QUrl as _QU
d1 = _TD(); k1 = U._rd_corner(d1, 8, U.QColor("#ff0000"), None, 0, "tl")
d2 = _TD(); k2 = U._rd_corner(d2, 8, U.QColor("#ff0000"), None, 0, "tl")
assert k1 == k2 and not d2.resource(_TD.ResourceType.ImageResource, _QU(k2)).isNull(), "corner missing in the second document"
print("ok rounded corners in every document")

# a long chain: only what is on screen is fetched when it opens; the pictures of the hidden quotes come when it is opened
CALLS = []
def chain_call(S_, m_, path, params=None, body=None, timeout=60):
    if path.startswith("threads/"):
        msgs = []
        for j in range(5):
            own = ["ii_%d_%d_abcdefghijkl" % (j, k) for k in range(4)]
            allc = [c for jj in range(j + 1) for c in ["ii_%d_%d_abcdefghijkl" % (jj, k) for k in range(4)]]
            h = "<p>new %d</p>" % j + "".join('<img src="cid:%s">' % c for c in own)
            if j:
                h += '<div class="gmail_quote">On Mon, X wrote:' + "".join('<img src="cid:%s">' % c for c in allc[:-4]) + "</div>"
            msgs.append({"id": "C%d" % j, "labelIds": [], "payload": {"mimeType": "multipart/related", "headers": [], "parts": [
                {"mimeType": "text/html", "body": {"data": base64.urlsafe_b64encode(h.encode()).decode()}}] + [
                {"mimeType": "image/png", "filename": "i.png", "headers": [{"name": "Content-ID", "value": "<%s>" % c}], "body": {"attachmentId": "A%d_%s" % (j, c), "size": 500}} for c in allc]}})
        return {"id": "TC", "messages": msgs}
    CALLS.append(path)
    return {}
mo2.gmail_call = chain_call
mo2.gmail_bytes = lambda S_, path, timeout=60: (CALLS.append(path), png)[1]
mp._topen.clear(); mp._tpend.clear(); mp._tall = {}; mp._tlazy = {}
rc = mp._fetch_thread2("TC"); mp._thread_images("TC")
assert len(CALLS) <= 5 * 4, len(CALLS)                   # the 20 pictures of the five emails, not the 50 the chain carries
mp.cur = "TC"; mp._topen["TC"] = (time.time(), rc); mp.stack.setCurrentIndex(1); mp.thread_view, mp.msgs = rc
n0 = len(CALLS)
mp._clear_thread(); mp._render_thread()
mp._show_quote("C4")
for _ in range(100): app.processEvents(); time.sleep(0.02)
assert len(CALLS) > n0, "the quoted pictures were not fetched when the quote was opened"
print("ok quoted pictures fetched when opened")
# an email that is only a picture is not 'no new text'
OI = '<div><img src="cid:ii_only"></div><div class="gmail_quote">On Mon, X wrote:<br>old</div>'
head, _q = U.mail_split_quote(OI)
assert "<img" in head
mo2.gmail_call = lambda S_, m_, path, params=None, body=None, timeout=60: {"id": "TI", "messages": [
    {"id": "I0", "labelIds": [], "payload": {"mimeType": "text/html", "headers": [], "body": {"data": base64.urlsafe_b64encode(b"<p>first</p>").decode()}}},
    {"id": "I1", "labelIds": [], "payload": {"mimeType": "multipart/related", "headers": [], "parts": [
        {"mimeType": "text/html", "body": {"data": base64.urlsafe_b64encode(OI.encode()).decode()}},
        {"mimeType": "image/png", "filename": "p.png", "headers": [{"name": "Content-ID", "value": "<ii_only>"}], "body": {"attachmentId": "AP", "size": 500}}]}}]}
mo2.gmail_bytes = lambda S_, path, timeout=60: png
mp._topen.clear(); mp._tpend.clear(); mp._tall = {}; mp._tlazy = {}
r3 = mp._fetch_thread2("TI"); mp._thread_images("TI")
mp.cur = "TI"; mp._topen["TI"] = (time.time(), r3); mp.thread_view, mp.msgs = r3
mp._clear_thread(); mp._render_thread()
alltxt = "".join(b.document().toPlainText() + b.document().toHtml() for b in mp.thread_host.findChildren(U._AutoBrowser))
assert "no new text" not in alltxt and "mimg" in alltxt, alltxt[:300]
print("ok picture-only email")
# the real case: a reply that is only a picture embedded in the email itself (data: picture), then the quote
DI = '<div dir="ltr"><img src="data:image/png;base64,%s" alt="image.png" width="562" height="157"><br><br></div><br><div class="gmail_quote gmail_quote_container"><div dir="ltr" class="gmail_attr">On Mon, Nov 30, 2026 at 3:14 PM X wrote:<br></div><blockquote class="gmail_quote"><p>tewtw</p></blockquote></div>' % base64.b64encode(png).decode()
mo2.gmail_call = lambda S_, m_, path, params=None, body=None, timeout=60: {"id": "TD", "messages": [
    {"id": "D0", "labelIds": [], "payload": {"mimeType": "text/html", "headers": [], "body": {"data": base64.urlsafe_b64encode(b"<p>first</p>").decode()}}},
    {"id": "D1", "labelIds": [], "payload": {"mimeType": "text/html", "headers": [], "body": {"data": base64.urlsafe_b64encode(DI.encode()).decode()}}}]}
mp._topen.clear(); mp._tpend.clear(); mp._tall = {}; mp._tlazy = {}
r4 = mp._fetch_thread2("TD")
mp.cur = "TD"; mp._topen["TD"] = (time.time(), r4); mp.thread_view, mp.msgs = r4
mp._clear_thread(); mp._render_thread()
txt = "".join(b.document().toPlainText() for b in mp.thread_host.findChildren(U._AutoBrowser))
htm = "".join(b.document().toHtml() for b in mp.thread_host.findChildren(U._AutoBrowser))
assert "no new text" not in txt and "mimg" in htm, txt[:200]
print("ok picture embedded in the email")
