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
# live: no restart, the squares, the left bar and the saved look follow at once
import time
w2 = M.MainWindow(); w2.resize(1200, 800); w2.show()
for _ in range(20): app.processEvents()
def tile_pix(win):
    return [b._icl.pixmap().toImage().pixelColor(36, 36).name() + b._ttitle for b in win.main_tabs.findChildren(M.QPushButton) if b.__dict__.get("_icl") is not None]
before = tile_pix(w2)
S["ui_theme"] = {"preset": "ocean", "icon_mode": "accent"}
t0 = time.perf_counter(); w2.apply_look_live(); dt = time.perf_counter() - t0
assert dt < 3.0, dt
mid = tile_pix(w2); assert mid != before
S.pop("ui_theme", None); w2.apply_look_live()
assert tile_pix(w2) == before
assert T.ACTIVE[0] is None
print("live ok", round(dt, 2))
