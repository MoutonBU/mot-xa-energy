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
