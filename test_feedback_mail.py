import os, base64, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
from PySide6.QtWidgets import QApplication
app = QApplication.instance() or QApplication([])
import feedback as F, ui_extras as U
# message
m = F.build_message("feature", "Dark map", "please", "me@x.com", "1.86.430", "Mail", "linux 3")
assert m["To"] == F.TO and m["Subject"] == "[Feature request] Dark map" and m["Reply-To"] == "me@x.com"
# picture without a file name and a differently written cid is found
b64 = lambda b: base64.urlsafe_b64encode(b).decode()
payload = {"mimeType": "multipart/related", "parts": [
    {"mimeType": "text/html", "body": {"data": b64(b'<img src="cid:image001.png@01DC">')}},
    {"mimeType": "image/png", "filename": "", "headers": [{"name": "Content-ID", "value": "<image001.png@01DC>"}], "body": {"data": b64(b"PNGDATA"), "size": 7}}]}
html, plain, atts = U.mail_parts(payload)
assert len(atts) == 1 and atts[0]["cid"] == "image001.png@01dc" or atts[0]["cid"].lower() == "image001.png@01dc", atts
refs = {"image001.png@01dc"}
assert U.mail_cid_keys(atts[0], refs) == ["image001.png@01dc"]
assert U.mail_cid_keys({"cid": "", "name": "photo.jpg"}, {"photo.jpg"}) == ["photo.jpg"]
assert U.mail_cid_keys({"cid": "a%40b", "name": ""}, {"a@b"}) == ["a@b"]
print("ok")
