import os, sys
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import first_run as F
import mot_xa_energy as M
from PySide6.QtWidgets import QApplication
app = QApplication.instance() or QApplication([])

# logic: who is asked, what is written, what projects pick up
assert F.needs_setup({}) and not F.needs_setup({"setup_done": True}) and not F.needs_setup({"sig_name": "Anna"})
S = {}
F.apply_details(S, {"sig_name": "Anna Smit", "sig_role": "Architect", "sig_company": "", "me_reg_no": "PrArch 123"})
assert S["sig_name"] == "Anna Smit" and S["sig_company"] == F.DEFAULT_COMPANY and S["setup_done"] and S["me_reg_no"] == "PrArch 123"
rd = F.personal_rd_defaults(S, M.RD_DEFAULTS)
assert rd["prepared_by"] == "Anna Smit" and rd["reg_no"] == "PrArch 123" and rd["company"] == F.DEFAULT_COMPANY
rd2 = F.personal_rd_defaults(S, dict(M.RD_DEFAULTS, prepared_by="Someone else"))
assert rd2["prepared_by"] == "Someone else"          # a saved project keeps its own values
assert F.personal_rd_defaults({}, M.RD_DEFAULTS) == M.RD_DEFAULTS

# dialog: name is required, Later does not nag again, Save writes the settings
M.SETTINGS.pop("sig_name", None); M.SETTINGS.pop("setup_done", None)
saved = []
M.save_settings = lambda: saved.append(1) or True
d = F.FirstRunDialog(M, None, first=True)
d.save()
assert "name" in d.err.text().lower() and "setup_done" not in M.SETTINGS
d.ed["sig_name"].setText("Anna Smit"); d.ed["me_reg_no"].setText("PrArch 123")
d.save()
assert M.SETTINGS["sig_name"] == "Anna Smit" and M.SETTINGS["setup_done"] and saved
d2 = F.FirstRunDialog(M, None, first=True); M.SETTINGS.pop("setup_done"); M.SETTINGS["sig_name"] = ""
d2.skip(); assert M.SETTINGS.get("setup_done")

# main window: menu entry exists, new project picks the details up
M.SETTINGS.update(sig_name="Anna Smit", me_reg_no="PrArch 123", sig_company=F.DEFAULT_COMPANY)
w = M.MainWindow()
assert callable(getattr(w, "show_my_details", None))
assert w.rd["prepared_by"] == "Anna Smit" and w.rd["reg_no"] == "PrArch 123"
print("ok first run")
