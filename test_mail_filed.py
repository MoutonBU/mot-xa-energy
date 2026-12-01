"""Filed conversations stay filed: the Inbox repair never touches a conversation with one of your own labels or an old one, and old filed ones leave the Inbox."""
import os, sys, time, types
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["MOT_TEST"] = "1"
import ui_extras as U

NOW = time.time()
D = 86400 * 1000


def th(tid, msgs):
    return {"id": tid, "messages": [{"labelIds": lb, "internalDate": str(int(NOW * 1000 - age * D))} for lb, age in msgs]}


THREADS = {
    "recent_unfiled": th("recent_unfiled", [(["SENT"], 2), (["SENT"], 1)]),          # replaced below
    "old_unfiled": th("old_unfiled", [(["INBOX"], 90), (["SENT"], 89)]),
    "filed_sent": th("filed_sent", [(["SENT", "Label_1"], 3), (["Label_1"], 4)]),
    "filed_old_inbox": th("filed_old_inbox", [(["INBOX", "Label_1"], 130), (["SENT", "INBOX", "Label_1"], 120)]),
    "filed_mid": th("filed_mid", [(["INBOX", "Label_1"], 70), (["SENT", "INBOX", "Label_1"], 60)]),
    "filed_new_inbox": th("filed_new_inbox", [(["INBOX", "Label_1"], 60), (["INBOX", "Label_1", "UNREAD"], 1)]),
}
THREADS["recent_unfiled"] = th("recent_unfiled", [(["SENT"], 2), ([], 1)])             # you wrote, they answered, nothing in the Inbox
THREADS["recent_unfiled"]["messages"][1]["labelIds"] = ["CATEGORY_UPDATES"]
mods = {}


def call(S, method, path, params=None, body=None, **k):
    assert method in ("GET", "POST"), "never DELETE or PUT"
    assert "trash" not in path and "delete" not in path.lower(), path
    assert "TRASH" not in str(body) and "SPAM" not in str(body), body
    if path == "threads":
        q = params["q"]
        if "in:sent" in q:
            ids = ["recent_unfiled", "old_unfiled", "filed_sent"]
            assert "-has:userlabels" in q
        else:
            ids = ["filed_old_inbox", "filed_mid", "filed_new_inbox", "old_unread", "old_plain", "old_star"]
        return {"threads": [{"id": i} for i in ids]}
    if path == "messages/batchModify":
        mods["batch"] = body
        return {}
    if path.startswith("threads/") and path.endswith("/modify"):
        mods[path.split("/")[1]] = body
        return {}
    if path.startswith("threads/"):
        return THREADS[path.split("/")[1]]
    return {}


def batch(S, paths, timeout=60):
    return [THREADS[p.split("/")[1].split("?")[0]] for p in paths]


for k in THREADS.values():
    for i, m in enumerate(k["messages"]):  # ids
        m["id"] = k["id"] + str(i)
THREADS["old_unread"] = th("old_unread", [(["INBOX", "Label_1", "UNREAD"], 200)])
THREADS["old_plain"] = th("old_plain", [(["INBOX", "CATEGORY_PERSONAL"], 150), (["SENT", "INBOX"], 149)])
THREADS["old_star"] = th("old_star", [(["INBOX", "STARRED"], 150)])
for _k in ("old_plain", "old_star"):
    for _i, _m in enumerate(THREADS[_k]["messages"]):
        _m["id"] = _k + str(_i)
THREADS["old_unread"]["messages"][0]["id"] = "old_unread0"


def stub():
    o = types.SimpleNamespace()
    o.S = {"gmail_modify": True, "mail_address": "me@x.com"}
    o.G = {}
    o.mo = types.SimpleNamespace(gmail_call=call, gmail_batch=batch)
    o.say = lambda *a, **k: None
    o._diag = lambda *a, **k: None
    o.run = lambda w, d: d(*(lambda r: (r, None))(w()))
    o._lcache = {}
    o.load_labels = lambda **k: None
    o.load_list = lambda **k: None
    o.get_M = lambda: types.SimpleNamespace(save_settings=lambda: None)
    return o


P = U.MailPage
o = stub()
P._repair_inbox(o)
assert set(mods) == {"recent_unfiled"}, mods                  # filed and old conversations are left alone
mods.clear()
o = stub()
P._unfile_old(o)
assert set(mods) == {"batch"} and mods["batch"] == {"ids": ["filed_old_inbox0", "filed_old_inbox1", "old_unread0", "old_plain0", "old_plain1"], "removeLabelIds": ["INBOX"]}, mods
print("ok filed")
