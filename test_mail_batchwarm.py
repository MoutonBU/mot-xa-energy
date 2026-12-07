import os, time, base64, json
os.environ["QT_QPA_PLATFORM"] = "offscreen"
from PySide6.QtWidgets import QApplication
app = QApplication.instance() or QApplication([])
import shutil as _sh, os as _os
for _d in (_os.path.join(_os.path.expanduser('~'), 'MCP_LightVent', 'mailpics'), _os.path.join(_os.path.expanduser('~'), 'MCP_XA_Energy', 'mailpics')):
    _sh.rmtree(_d, ignore_errors=True)
import ui_extras as U, mot_xa_energy as M, mail_oauth as mo

b64 = lambda t: base64.urlsafe_b64encode(t.encode()).decode().rstrip("=")
def msg(i, frm, subj, labels, html="<p>Hello <b>world</b></p>", att=False):
    parts = [{"mimeType": "text/html", "body": {"data": b64(html)}}]
    if att:
        parts.append({"mimeType": "application/pdf", "filename": "plan.pdf", "body": {"attachmentId": "A1", "size": 2048}})
    return {"id": "m%d" % i, "labelIds": labels, "internalDate": str(int(time.time() * 1000)), "snippet": "snippet %d" % i,
            "payload": {"mimeType": "multipart/mixed", "headers": [{"name": "From", "value": frm}, {"name": "To", "value": "me@x.com"}, {"name": "Subject", "value": subj},
                                                                  {"name": "Message-ID", "value": "<id%d@x>" % i}], "parts": parts}}
THREADS = {"t1": {"id": "t1", "messages": [msg(1, "Dewann Blaauw <d@y.com>", "Erf 670", ["INBOX", "UNREAD"], att=True), msg(2, "me@x.com", "Re: Erf 670", ["INBOX", "SENT"])]},
           "t2": {"id": "t2", "messages": [msg(3, "Google Cloud <g@z.com>", "Pricing update", ["INBOX", "STARRED"])]}}
calls = []
def fake(S, method, path, params=None, body=None, timeout=60):
    calls.append((method, path))
    if path == "labels":
        return {"labels": [{"id": "INBOX", "type": "system"}, {"id": "Label_1", "name": "City Dev", "type": "user"}, {"id": "Label_2", "name": "City Dev/Zandspruit", "type": "user"}]}
    if path == "profile":
        return {"emailAddress": "me@x.com"}
    if path.startswith("labels/"):
        return {"threadsUnread": 364, "threadsTotal": 900}
    if path == "threads":
        return {"threads": [{"id": "t1", "snippet": "Hello world"}, {"id": "t2", "snippet": "Review pricing"}], "nextPageToken": "N2"}
    if path.startswith("threads/") and path.endswith("/modify"):
        return {}
    if path.startswith("threads/"):
        return THREADS[path.split("/")[1]]
    return {}
mo.gmail_call = fake
batches = []
def fake_batch(S, paths, timeout=60):
    batches.append(list(paths))
    return [THREADS[p.split("/")[1].split("?")[0]] if p.startswith("threads/") else None for p in paths]
mo.gmail_batch = fake_batch

w = M.MainWindow()
S = M.SETTINGS
S.update({"google_client_id": "x", "google_refresh": "r", "gmail_modify": True, "gmail_read": True, "mail_address": "me@x.com", "mail_provider": "gmail", "mail_collapsed": []})
mp = w.mail_page
assert mp is not None and w.main_tabs.tabText(w.main_tabs.indexOf(mp)) == "Mail"
mp._refresh_state()

assert mp.ready() and not mp.main.isHidden()
def wait(cond, t=8):
    t0 = time.time()
    while time.time() - t0 < t:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.02)
    return False

mp._loaded = False
mp.ensure_loaded()
assert wait(lambda: mp.list.count() == 2), mp.list.count()
# the whole page is fetched in ONE batched request, well before the slow read-ahead (1.8 s)
assert wait(lambda: any(any("format=full" in p and p.startswith("threads/") for p in b) for b in batches), 1.5), batches
full = [b for b in batches if any("format=full" in p and p.startswith("threads/") for p in b)][0]
assert sorted(p.split("/")[1].split("?")[0] for p in full) == ["t1", "t2"], full
time.sleep(0.3)
calls.clear()
mp.open_thread("t1", "Erf 670")
assert wait(lambda: mp.thread_lay.count() >= 2 and getattr(mp, "msgs", None)) and len(mp.msgs) == 2
assert not [c for c in calls if c[1] == "threads/t1"], "opening t1 asked Gmail again: %s" % calls
import shutil
print("ok batch warm")
