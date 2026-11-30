import os, sys
src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "test_mail_tab.py")).read().split("w = M.MainWindow()")[0]
exec(src)
import ui_theme as T
S = M.SETTINGS
w = M.MainWindow()
d = T.ThemeDialog(w, S, None)
d.show(); app.processEvents()
print("dialog ok")
a = "QPushButton{background:#d8132b;color:#fff}QWidget{background:#16171a}"
S.update({"ui_theme": {"preset": "ocean"}}); T.activate(S)
out = T.transform(a, False)
assert "#d8132b" not in out.lower(), out
S.update({"ui_theme": {"preset": "mcp"}}); T.activate(S)
assert T.transform(a, False) == a
print("transform ok")
# icons: swap, weight, mode; the original is untouched
S.pop("ui_theme", None); T.activate(S)
assert M.icon_svg("mail", "#fff") == M.icon_svg("mail", "#fff") and T.ACTIVE[0] is None
base = M.icon_svg("mail", "#ffffff", 1.8)
S["ui_theme"] = {"preset": "mcp", "icons": {"mail": "star"}, "icon_weight": "bold", "icon_mode": "accent"}
T.activate(S)
assert T.ACTIVE[0] is not None and T.ICON_ALIAS == {"mail": "star"}
sv = M.icon_svg("mail", "#ffffff", 1.8)
assert sv != base and 'stroke-width="2.34' in sv, sv[:200]
import app_shell as SH
assert len({SH.TOOL_COL[k] for k in SH.TOOL_COL}) == 1
d = T.ThemeDialog(w, S, None)
assert d.cfg["icons"] == {"mail": "star"} and d.cfg["icon_weight"] == "bold"
d.pick_preset("mcp", clear_tools=True)
assert d.save() and "ui_theme" not in S
d.cfg["icons"] = {"home": "star"}; d.save(); assert S["ui_theme"]["icons"] == {"home": "star"}
for k in T.PRESETS:
    S["ui_theme"] = {"preset": k}; cur = T.activate(S); assert (cur is None) == (k == "mcp"), k
S.pop("ui_theme", None); T.activate(S)
assert M.icon_svg("mail", "#ffffff", 1.8) == base
print("icons ok")
