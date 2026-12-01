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

# ---- ongoing conversations stay in the Inbox until Done
THREADS["c_new"] = th("c_new", [(["INBOX", "SENT"], 0.5), (["SENT"], 0.2)])
THREADS["c_new"]["messages"][0]["labelIds"] = ["Label_1"]                       # the client wrote, now only a label (a reply filed it away); then you replied
THREADS["c_only_me"] = th("c_only_me", [(["SENT"], 0.2)])
THREADS["c_done"] = th("c_done", [(["Label_1", "SENT"], 0.3), (["Label_1"], 0.9)])
for _k in ("c_new", "c_only_me", "c_done"):
    for _i, _m in enumerate(THREADS[_k]["messages"]):
        _m["id"] = _k + str(_i)
_old_call = call


def call2(S, method, path, params=None, body=None, **k):
    if path == "threads" and "newer_than:3d" in params["q"]:
        return {"threads": [{"id": "c_new"}, {"id": "c_only_me"}, {"id": "c_done"}]}
    return _old_call(S, method, path, params, body, **k)


mods.clear()
o = stub()
o.mo = types.SimpleNamespace(gmail_call=call2)
o.G["mail_done"] = {"c_done": int(NOW * 1000)}
P._recent_sweep(o)
assert set(mods) == {"c_new"} and "INBOX" in mods["c_new"]["addLabelIds"], mods    # a conversation: back in the Inbox; only you wrote: not; filed with Done and nothing newer: stays filed
print("ok ongoing")

# ---- the Done tick
o = stub()
o.labels = [{"id": "Label_1", "name": "Blue Hills extension 120", "type": "user"}]
o.rows = [{"id": "t1", "labels": ["INBOX", "Label_1"]}, {"id": "t2", "labels": ["INBOX"]}]
o.label = "INBOX"
got = {}
o.modify = lambda tids, add=(), remove=(), **k: got.update(tids=list(tids), remove=list(remove))
o._drop_removed = lambda ids: None
o.pick_label = lambda ids, have, move, at=None: got.update(asked=list(ids), move=move)
P.done_threads(o, ["t1", "t2"])
assert got["tids"] == ["t1"] and got["remove"] == ["INBOX"] and got["asked"] == ["t2"] and got["move"], got
print("ok done")
