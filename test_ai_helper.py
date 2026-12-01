import os, sys, time
src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "test_mail_tab.py")).read().split("w = M.MainWindow()")[0]
exec(src)
w = M.MainWindow(); S = M.SETTINGS
S.update({"google_client_id": "x", "google_refresh": "r", "gmail_modify": True, "gmail_read": True, "mail_address": "me@x.com", "mail_provider": "gmail", "mail_collapsed": []})
M.save_settings = lambda *a, **k: None
mp = w.mail_page; mp._refresh_state()
def wait(cond, t=8):
    t0 = time.time()
    while time.time() - t0 < t:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.02)
    return False
import ai_helper as AH, help_topics as HT, help_chat as HC
# ai_request carries system + history for both providers
sent = {}
class R:
    def __init__(s, d): s.d = d
    def read(s): return json.dumps(s.d).encode()
    def __enter__(s): return s
    def __exit__(s, *a): pass
import json, urllib.request
def fake(req, timeout=0):
    sent["b"] = json.loads(req.data); return R({"content": [{"text": "ok"}], "usage": {}, "choices": [{"message": {"content": "ok"}}]})
urllib.request.urlopen = fake
S["api_key"] = "k"; S["online"] = True
M.ai_request("hi", system="SYS", history=[("user", "a"), ("assistant", "b")])
assert sent["b"]["system"] == "SYS" and len(sent["b"]["messages"]) == 3
S["provider"] = "OpenAI"
M.ai_request("hi", system="SYS", history=[("user", "a")])
assert sent["b"]["messages"][0] == {"role": "system", "content": "SYS"} and len(sent["b"]["messages"]) == 3
S["provider"] = "Claude (Anthropic)"
print("ok request")
# offline help notes
assert HT.find("how do I send an email later")[0][0] == "Mail: send an email later", HT.find("how do I send an email later")
assert HT.find("change colours")[0][0] == "Colours and icons"
assert not HT.find("zzzz qqqq")
# diff
h = AH.diff_html("We recieve it", "We receive it", lambda s: s)
assert "line-through" in h and "receive" in h
# compose button: fix then accept
M.ai_request = lambda p, **k: "Hello world."
c = U.MailCompose(mp, to="a@b.com", subject="x")
c.body.setPlainText("Helo wrld.")
S["ai_mail_ok"] = True
U._QD.exec = lambda self: U._QD.DialogCode.Accepted if self.windowTitle().startswith("Writing") else 0
c.wt._ai_fix("fix")
assert wait(lambda: c.body.toPlainText() == "Hello world."), c.body.toPlainText()
print("ok compose fix")
# not online -> message, nothing sent
S["online"] = False
c.body.setPlainText("x"); c.wt._ai_fix("fix"); assert "Online" in c.status.text()
# offline: translate and de-AI work without Online; the dialog is accepted by the stub
c.body.setPlainText("Thank you for your email. Please find the drawings attached.")
c.wt._ai_fix("af"); assert c.body.toPlainText().startswith("Dankie vir jou e-pos"), c.body.toPlainText()
c.body.setPlainText("I hope this email finds you well! We utilize robust tools.")
c.wt._ai_fix("human"); assert "utilize" not in c.body.toPlainText() and "hope" not in c.body.toPlainText(), c.body.toPlainText()
c.body.setPlainText("x"); c.wt._ai_fix("short"); assert "Online" in c.status.text()
S["online"] = True
# chat panel
assert wait(lambda: hasattr(w, "_help")), "bubble"
p = w._help.panel
def top_exchange():
    blk = p.lay.itemAt(0).widget()
    return [blk.layout().itemAt(i).widget().text() for i in range(blk.layout().count())]
S["help_mode"] = "offline"; S["api_key"] = ""
p.ask("how to schedule later")
q_, a_ = top_exchange(); assert q_ == "how to schedule later" and "Send later" in a_, (q_, a_)
p.ask("when was the spell check added")                       # newest on top
q_, a_ = top_exchange(); assert q_ == "when was the spell check added" and "spell" in a_.lower(), (q_, a_)
assert p.lay.count() == 3
# navigation moves the window
p.ask("where is costing"); assert w.main_tabs.tabText(w.main_tabs.currentIndex()).startswith("Costing"), w.main_tabs.tabText(w.main_tabs.currentIndex())
p.ask("take me to SANS XA"); assert w.main_tabs.tabText(w.main_tabs.currentIndex()) == "Energy (XA)"
p.ask("light and ventilation"); assert w.main_tabs.tabText(w.main_tabs.currentIndex()).startswith("Light")
p.ask("home"); assert w.main_tabs.currentIndex() == w.launcher_idx[0]
p.ask("how do I use costing to add a product")                # a question, not a trip
assert w.main_tabs.currentIndex() == w.launcher_idx[0]
p.ask("translate to Afrikaans: Thank you for your email."); assert "Dankie vir jou e-pos" in top_exchange()[1]
p.ask("zzzz qqqq"); assert "do not have a note" in top_exchange()[1]
n_ = p.lay.count(); p.clear(); assert p.lay.count() == 1 and n_ > 5
# mode: online needs a key; with one it asks Claude and keeps answering offline-able commands
import PySide6.QtWidgets as QW
QW.QInputDialog.getText = staticmethod(lambda *a, **k: ("sk-test", True))
p.toggle_mode(); assert S["help_mode"] == "online" and S["api_key"] == "sk-test" and p.online()
assert "Online" in p.mode_b.text()
M.ai_request = lambda pr, **k: "Hello world."
p.ask("what is the meaning of life in this tool")
assert wait(lambda: p.busy is None); assert top_exchange()[1] == "Hello world.", top_exchange()
p.ask("take me to costing"); assert w.main_tabs.tabText(w.main_tabs.currentIndex()).startswith("Costing")
def boom(*a, **k): raise RuntimeError("no internet")
M.ai_request = boom
p.ask("how do I send an email later"); assert wait(lambda: p.busy is None)
assert "could not reach" in top_exchange()[1] and "Send later" in top_exchange()[1], top_exchange()
p.toggle_mode(); assert S["help_mode"] == "offline" and not p.online()
w.show(); w.resize(900, 600); app.processEvents(); app.processEvents()
assert w._help.btn.x() == 900 - 60
print("ok chat")
