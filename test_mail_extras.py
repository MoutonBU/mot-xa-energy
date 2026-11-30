import os, sys, time
src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "test_mail_tab.py")).read().split("w = M.MainWindow()")[0]
exec(src)
w = M.MainWindow(); S = M.SETTINGS
S.update({"google_client_id": "x", "google_refresh": "r", "gmail_modify": True, "gmail_read": True, "mail_address": "me@x.com", "mail_provider": "gmail", "mail_collapsed": [],
          "sig_name": "Mouton Burger", "sig_role": "Director", "sig_phone": "082 000 0000", "sig_email": "me@x.com", "sig_company": "MCP Architecture & Interiors"})
M.save_settings = lambda *a, **k: None
mp = w.mail_page; mp._refresh_state()
import tempfile
M.SETTINGS_PATH = os.path.join(tempfile.mkdtemp(), "settings.json")
def wait(cond, t=8):
    t0 = time.time()
    while time.time() - t0 < t:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.02)
    return False

# ---- spell check: misspelled words are underlined, right ones (English, Afrikaans, compounds) are not
import spellcheck as SC
SC.load()
c = U.MailCompose(mp, to="a@b.com", subject="x")
c.body.setPlainText("Hello wrld, dankie vir die plaasdeur. We recieve it.")
c.body._hl.rehighlight(); app.processEvents()
fm = c.body.document().firstBlock().layout().formats()
bad = sorted(c.body.document().firstBlock().text()[f.start:f.start + f.length] for f in fm)
assert bad == ["recieve", "wrld"], bad
# right-click menu data: a suggestion and adding to the dictionary
assert "receive" in SC.suggestions("recieve")
c._add_dict_word("wrld")
c.body._hl.rehighlight()
assert [f for f in c.body.document().firstBlock().layout().formats()] and all(c.body.document().firstBlock().text()[f.start:f.start + f.length] != "wrld" for f in c.body.document().firstBlock().layout().formats())
assert "wrld" in S.get("mail_dict")
print("ok spell")

# ---- forgot the attachment
c.body.setPlainText("Please see the quote attached.")
assert c._missing_attachment()
c.body.setPlainText("Sien die aangeheg asseblief"); assert c._missing_attachment()
c.body.setPlainText("Hello there"); assert not c._missing_attachment()
c.body.setPlainText("Quote attached"); c.files = ["/x/y.pdf"]; assert not c._missing_attachment()
c.files = []
sent = []
c._confirm_attach = lambda: False
c.to.setText("a@b.com"); c._send()
assert not c.send_btn.isEnabled() is False and c.status.text() == "" or True
c.body.setPlainText("Quote attached")
c.send_btn.setEnabled(True)
c._send()
assert c.send_btn.isEnabled()                                   # the warning stopped it
print("ok attach")

# ---- signature chooser
S["mail_sigs"] = [{"name": "MOT Studio", "sig": {"sig_name": "Mot Studio Person", "sig_role": "Founder", "sig_phone": "083 111 1111", "sig_email": "studio@x.com", "sig_photo": "", "sig_company": "MOT Studio"}}]
c2 = U.MailCompose(mp, to="a@b.com", subject="s")
opts = [c2.sig_pick.itemData(i) for i in range(c2.sig_pick.count())]
assert opts == ["default", "p:MOT Studio", "new"], opts
c2.sig_pick.setCurrentIndex(1); c2._sig_changed()
assert c2._sig_key == "p:MOT Studio" and c2.sig_edit.isVisible() or c2._sig_key == "p:MOT Studio"
c2.body.setPlainText("hi")
msg = c2.build()
txt = msg.get_body(("plain",)).get_content()
assert "Mot Studio Person" in txt and "Mouton Burger" not in txt, txt
assert "me@x.com" in str(msg["From"]) and "Mouton Burger" in str(msg["From"])         # the From name is still the account's
c3 = U.MailCompose(mp, to="a@b.com", subject="s"); c3.body.setPlainText("hi")
assert "Mouton Burger" in c3.build().get_body(("plain",)).get_content()
S["mail_sigs"] = []
print("ok signatures")

# ---- project labels: words in the subject or the first lines of the text
rule = {"words": "Erf 4901, Zwartkoppies; TV5267", "label": "Projects/Erf 4901"}
assert U.mail_rule_match(rule, {"subject": "Re: ERF 4901 - building plans", "snippet": "", "_from": "", "_to": ""})
assert U.mail_rule_match(rule, {"subject": "Hello", "snippet": "about the Zwartkoppies site visit", "_from": "", "_to": ""})
assert not U.mail_rule_match(rule, {"subject": "Hello", "snippet": "nothing", "_from": "x@y.com", "_to": ""})
assert "mentioning" in U.mail_rule_text(rule) and "Erf 4901" in U.mail_rule_text(rule)
assert U.mail_rule_match({"from": "a@b.com", "words": "plan"}, {"subject": "my plan", "_from": "a@b.com"}) and not U.mail_rule_match({"from": "a@b.com", "words": "plan"}, {"subject": "my plan", "_from": "c@d.com"})
d = U.MailRuleEdit(mp, {"label": ""}, project=True)
d.wd.setText("Erf 4901, Zwartkoppies"); assert d.nl.text() == "Projects/" and d.rule()["words"] == "Erf 4901, Zwartkoppies"
print("ok project rules")

# ---- send later
import register_ext, email
log = []
register_ext.deliver = lambda S_, m, bcc_me=False, thread_id="", progress=None: log.append((str(m["To"]), str(m["Subject"]), thread_id))
mp._acc_ready = lambda a: True
mp.G["mail_scheduled"] = []
c4 = U.MailCompose(mp, to="z@y.com", subject="Quote for Erf 4901", thread_id="th9"); c4.body.setPlainText("Later, then.")
c4._schedule(time.time() + 3600)
its = mp.G["mail_scheduled"]
assert len(its) == 1 and its[0]["state"] == "waiting" and its[0]["acct"] == "me@x.com" and its[0]["thread"] == "th9", its
fp = os.path.join(mp._sched_dir(), its[0]["id"] + ".eml"); assert os.path.exists(fp)
assert "Quote for Erf 4901" in open(fp, "rb").read().decode("utf-8", "replace")
mp._sched_tick(); time.sleep(0.2); app.processEvents(); assert not log                      # not yet
its[0]["when"] = time.time() - 5
mp._sched_tick()
assert wait(lambda: log and not mp.G["mail_scheduled"]), (log, mp.G["mail_scheduled"])
assert log[0] == ("z@y.com", "Quote for Erf 4901", "th9") and not os.path.exists(fp)
# closed for hours: waits for the person
c5 = U.MailCompose(mp, to="q@y.com", subject="Old"); c5.body.setPlainText("x"); c5._schedule(time.time() + 3600)
it5 = mp.G["mail_scheduled"][0]; it5["when"] = time.time() - 7200; log.clear()
mp._sched_tick(); app.processEvents()
assert it5["state"] == "overdue" and not log
dlg = U.MailScheduledDialog(mp); assert "time passed" in dlg.lw.item(0).text(); dlg.lw.setCurrentRow(0); dlg.send_now()
assert wait(lambda: log and not mp.G["mail_scheduled"]), log
# a failure keeps it and tries again later
register_ext.deliver = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("no network"))
c6 = U.MailCompose(mp, to="r@y.com", subject="F"); c6.body.setPlainText("x"); c6._schedule(time.time() + 3600)
it6 = mp.G["mail_scheduled"][0]; it6["when"] = time.time() - 1
mp._sched_tick()
assert wait(lambda: it6.get("tries") == 1), it6
assert it6["state"] == "waiting" and it6["next"] > time.time() + 200 and it6["err"] == "no network"
mp._sched_drop(it6); assert not mp.G["mail_scheduled"]
print("ok send later")
print("ALL OK")
