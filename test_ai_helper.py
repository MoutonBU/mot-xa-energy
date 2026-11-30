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
c._ai_fix("fix")
assert wait(lambda: c.body.toPlainText() == "Hello world."), c.body.toPlainText()
print("ok compose fix")
# not online -> message, nothing sent
S["online"] = False
c.body.setPlainText("x"); c._ai_fix("fix"); assert "Online" in c.status.text()
# offline: translate and de-AI work without Online; the dialog is accepted by the stub
c.body.setPlainText("Thank you for your email. Please find the drawings attached.")
c._ai_fix("af"); assert c.body.toPlainText().startswith("Dankie vir jou e-pos"), c.body.toPlainText()
c.body.setPlainText("I hope this email finds you well! We utilize robust tools.")
c._ai_fix("human"); assert "utilize" not in c.body.toPlainText() and "hope" not in c.body.toPlainText(), c.body.toPlainText()
c.body.setPlainText("x"); c._ai_fix("short"); assert "Online" in c.status.text()
S["online"] = True
# chat panel: offline answer, then AI answer
b = w._help if hasattr(w, "_help") else None
assert wait(lambda: hasattr(w, "_help")), "bubble"
p = w._help.panel
p.ask("how to schedule later")
assert p.lay.count() >= 3
p.ask("when was the spell check added")
txt = p.lay.itemAt(p.lay.count() - 1).widget().text()
assert "spell" in txt.lower(), txt
p.ask("where is Costing"); assert "Costing" in p.lay.itemAt(p.lay.count() - 1).widget().text()
S["online"] = False
p.ask("translate to Afrikaans: Thank you for your email."); assert "Dankie vir jou e-pos" in p.lay.itemAt(p.lay.count() - 1).widget().text()
p.ask("zzzz qqqq"); assert "do not have a note" in p.lay.itemAt(p.lay.count() - 1).widget().text()
n_ = p.lay.count(); p.clear(); assert p.lay.count() == 1 and n_ > 3, (p.lay.count(), n_)
S["online"] = True
p.ask("what is the meaning of life in this tool")
assert wait(lambda: p.busy is None)
assert p.lay.itemAt(p.lay.count() - 1).widget().text() == "Hello world.", p.lay.itemAt(p.lay.count() - 1).widget().text()
w.show(); w.resize(900, 600); app.processEvents(); app.processEvents()
assert w._help.btn.x() == 900 - 60
print("ok chat")
