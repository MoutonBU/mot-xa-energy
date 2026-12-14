"""Marketing: the weekly MCP email to estate agents and developers.

Photos, wording and contacts are kept in the user's folder (MCP_XA_Energy/tools/marketing). Emails go out through the accounts of
the Mail tab, a few at a time. The weekly email goes only to contacts marked "Yes" (POPIA: direct marketing by email needs consent)."""
import base64
import csv
import html
import json
import os
import random
import shutil
import sys
import threading
import webbrowser
import datetime as _dt
from email.message import EmailMessage
from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QSize, Qt, Signal
from PySide6.QtGui import QIcon, QImage, QImageReader, QMovie, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QFileDialog, QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QMessageBox, QPlainTextEdit, QPushButton, QSpinBox, QTableWidget, QTableWidgetItem, QTabWidget,
                               QTextBrowser, QVBoxLayout, QWidget)

import contact_finder
import gif_maker
import reply_check
import tool_base

datetime = _dt.datetime

STATUSES = ["Not asked", "Asked", "Yes", "No"]
TYPES = ["Estate agent", "Developer"]
MIN_WAIT, MAX_WAIT = 90, 240                      # seconds between two emails, so the mailbox is not flagged as a spammer
LOGO = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAPAAAADDCAYAAAC8u5yRAAAWfmNhQlgAABZ+anVtYgAAAB5qdW1kYzJwYQARABCAAACqADibcQNjMnBhAAAAFlhqdW1iAAAAR2p1bWRjMm1hABEAEIAAAKoAOJtxA3VybjpjMnBhOjE4NDc5ZmUyLWU2ODktNDM5Mi04NzFmLTNjZmE1MGNhNzIyMwAAAAOTanVtYgAAAClqdW1kYzJhcwARABCAAACqADibcQNjMnBhLmFzc2VydGlvbnMAAAAAuGp1bWIAAABEanVtZGNib3IAEQAQgAAAqgA4m3ETYzJwYS5pbmdyZWRpZW50LnYzAAAAABhjMnNozoY80imeKGBZDFR4a2pv1gAAAGxjYm9yo2lkYzpmb3JtYXRpaW1hZ2UvcG5namluc3RhbmNlSUR4LHhtcDppaWQ6YTA4MzdjZTYtNDdhZi00ZTU1LTgyMmYtODg5MTEzMDVjYmMwbHJlbGF0aW9uc2hpcGhwYXJlbnRPZgAAAeJqdW1iAAAAQWp1bWRjYm9yABEAEIAAAKoAOJtxE2MycGEuYWN0aW9ucy52MgAAAAAYYzJzaMgS5tWX1Ame8ffw3kEMlUgAAAGZY2JvcqJnYWN0aW9uc4KiZmFjdGlvbmtjMnBhLm9wZW5lZGpwYXJhbWV0ZXJzoWtpbmdyZWRpZW50c4GiY3VybHgtc2VsZiNqdW1iZj1jMnBhLmFzc2VydGlvbnMvYzJwYS5pbmdyZWRpZW50LnYzZGhhc2hYIE9EXssjXTVMLVG+ys1X/vEkB4lpaHvZY8elKa98aDyRpGZhY3Rpb254HWNvbS5hbnRocm9waWMuY2xhdWRlLnByb3ZpZGVkanBhcmFtZXRlcnOheB9jb20uYW50aHJvcGljLm9yaWdpbi1jb25maWRlbmNlZ3Vua25vd25rZGVzY3JpcHRpb254ZkNsYXVkZSBwcm92aWRlZCB0aGlzIGZpbGUgYXQgdGhlIHJlcXVlc3Qgb2YgYSB1c2VyIGFuZCBtYXkgaGF2ZSBjcmVhdGVkIG9yIG1vZGlmaWVkIHRoZSBmaWxlIGNvbnRlbnRzLm1zb2Z0d2FyZUFnZW50oWRuYW1lZkNsYXVkZXJhbGxBY3Rpb25zSW5jbHVkZWT1AAAAyGp1bWIAAABAanVtZGNib3IAEQAQgAAAqgA4m3ETYzJwYS5oYXNoLmRhdGEAAAAAGGMyc2h2oAW1GTdn/hAItx4iGGbTAAAAgGNib3KlY2FsZ2ZzaGEyNTZjcGFkTQAAAAAAAAAAAAAAAABkaGFzaFggpSRZGtqmAZEqpCYXbeWcO3yHleGMD8euwyLxpsPm4NZkbmFtZW5qdW1iZiBtYW5pZmVzdGpleGNsdXNpb25zgaJlc3RhcnQYIWZsZW5ndGgZFooAAAI+anVtYgAAACdqdW1kYzJjbAARABCAAACqADibcQNjMnBhLmNsYWltLnYyAAAAAg9jYm9ypWNhbGdmc2hhMjU2aXNpZ25hdHVyZXhNc2VsZiNqdW1iZj0vYzJwYS91cm46YzJwYToxODQ3OWZlMi1lNjg5LTQzOTItODcxZi0zY2ZhNTBjYTcyMjMvYzJwYS5zaWduYXR1cmVqaW5zdGFuY2VJRHgseG1wOmlpZDpjNDc0MjM3NS0xZDlkLTRlZDMtYjZlOS1hYTQ0YjA4YzA3MTZyY3JlYXRlZF9hc3NlcnRpb25zg6JjdXJseC1zZWxmI2p1bWJmPWMycGEuYXNzZXJ0aW9ucy9jMnBhLmluZ3JlZGllbnQudjNkaGFzaFggT0ReyyNdNUwtUb7KzVf+8SQHiWloe9ljx6Upr3xoPJGiY3VybHgqc2VsZiNqdW1iZj1jMnBhLmFzc2VydGlvbnMvYzJwYS5hY3Rpb25zLnYyZGhhc2hYIJLwV3TJ7QrwAFQg6DaNMn3IWcZbbzkaPzoKQb80LHoTomN1cmx4KXNlbGYjanVtYmY9YzJwYS5hc3NlcnRpb25zL2MycGEuaGFzaC5kYXRhZGhhc2hYIEOjZQdCou/lCx/dtfpwQV5yawPa7q2KItZ9834FpLJAdGNsYWltX2dlbmVyYXRvcl9pbmZvo2RuYW1lb0FudGhyb3BpYyBGaWxlc2d2ZXJzaW9uZTEuMC4wa3NwZWNWZXJzaW9uZTIuNC4wAAAQOGp1bWIAAAAoanVtZGMyY3MAEQAQgAAAqgA4m3EDYzJwYS5zaWduYXR1cmUAAAAQCGNib3LShFkCEqIBJhghWQIKMIICBjCCAY2gAwIBAgIUQOWgCu7COdC+uIP6BkIFPWdVEwAwCgYIKoZIzj0EAwMwSTEXMBUGA1UEChMOQW50aHJvcGljLCBQQkMxLjAsBgNVBAMTJUFudGhyb3BpYyBDb250ZW50IENyZWRlbnRpYWxzIFJvb3QgQ0EwHhcNMjYwODA3MTg0MzU2WhcNMjgwODA2MTk0MzU2WjBEMRcwFQYDVQQKEw5BbnRocm9waWMsIFBCQzEpMCcGA1UEAxMgQW50aHJvcGljIENsYXVkZSBDb250ZW50IFNpZ25pbmcwWTATBgcqhkjOPQIBBggqhkjOPQMBBwNCAASYegpry1AYBRTVNL1CpTlbROnY3dey+UrsF9C3phYrATN3ZHf93Mo8RQN0KOUuOn19P4oWNFWe5n2/She9N7eTo1gwVjAOBgNVHQ8BAf8EBAMCB4AwFQYDVR0lBA4wDAYKKwYBBAGD6F4CATAMBgNVHRMBAf8EAjAAMB8GA1UdIwQYMBaAFM5R4gSBTmRbI/jjxM+aPpzB11zCMAoGCCqGSM49BAMDA2cAMGQCMDFzHRSeAXrSy1WOzkbhPZ6Km2wGTmZ/2gK18k8BQGXyqz88Rdrz6CTX9flAnYNVxgIwcF9c3fVhqmJKpi+UhasNUMko69cyX6STPfta3Q8EjyzDjzoyrol46FP6VFHhvUcJoWNwYWRZDZ4AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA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")
SIGN = "\n\nRegards,\n{name}\nMCP Architecture & Interiors\n{phone} | {email}"
STOP_LINE = "\n\nIf you'd rather not hear from us, reply \"no\" and I won't email you again."


def _msg(subject, headline, body):
    return {"subject": subject, "headline": headline, "body": body}


DEFAULT_MESSAGES = {
    "Permission request": _msg("Okay if I email you, {company}?", "",
        "{greeting}\n\nI'm {first}, from MCP Architecture & Interiors here in the Western Cape. I found your address online.\n\nI'd like to send you the odd email about our work: architecture, interiors and site development plans. Would that be alright?\n\nJust reply \"yes\" or \"no\". If I don't hear from you, I'll leave it there." + SIGN),
    "Introduction: estate agents": _msg("For your buyers: what can they build?", "From erf to finished home.",
        "{greeting}\n\nI'm {first} from MCP Architecture & Interiors in the Western Cape.\n\nAs an estate agent, you've probably had a buyer ask whether they can extend, renovate or build on a property. Send them my way and I'll help them work it out.\n\nJust reply with the address, or pass my details on." + SIGN + STOP_LINE),
    "Introduction: developers": _msg("Plans for your next development", "From erf to finished home.",
        "{greeting}\n\nI'm {first} from MCP Architecture & Interiors in the Western Cape.\n\nIf you've got an erf or a project coming up, we can help from the site development plan through to building plans and interiors.\n\nReply with the erf number or address and a few lines about what you have in mind." + SIGN + STOP_LINE),
    "Weekly 1": _msg("A few homes we've been working on", "From erf to finished home.",
        "{greeting}\n\nHere are a few of our projects. If one of them makes you think of a property or a client, reply and tell me about it." + SIGN + STOP_LINE),
    "Weekly 2": _msg("Thinking of adding on?", "Room to grow.",
        "{greeting}\n\nAlterations and additions often start with one question: what can we do here? Send me the address and I'll help work it out." + SIGN + STOP_LINE),
    "Weekly 3": _msg("Got an erf standing empty?", "Start with a plan.",
        "{greeting}\n\nA site development plan shows what can go where before anyone spends money on building. Reply with the erf number if you'd like to talk." + SIGN + STOP_LINE),
    "Weekly 4": _msg("Inside matters too", "Spaces that work.",
        "{greeting}\n\nWe do interiors as well as buildings. If you have a project that needs both, I'd be glad to hear about it." + SIGN + STOP_LINE),
}


class Store:
    """Everything the tool remembers. Saved in one json file; the photos are copies in the folder beside it."""

    def __init__(self, folder=None):
        self.dir = Path(folder or os.path.join(tool_base.tools_dir(), "marketing"))
        self.photos_dir = self.dir / "photos"
        self.photos_dir.mkdir(parents=True, exist_ok=True)
        self.path = self.dir / "marketing.json"
        self.lock = threading.Lock()
        d = {}
        if self.path.exists():
            try:
                d = json.loads(self.path.read_text(encoding="utf-8"))
            except Exception:                      # a damaged file is kept aside, never silently overwritten: it holds who said no
                shutil.copy2(self.path, str(self.path) + ".damaged")
        self.contacts = d.get("contacts") or []
        self.log = d.get("log") or []
        self.messages = {k: dict(v, **(d.get("messages") or {}).get(k, {})) for k, v in DEFAULT_MESSAGES.items()}
        self.main_photo = d.get("main_photo", "")
        self.opts = dict({"name": "Mouton Burger", "phone": "+27 71 873 2219  |  +27 83 308 1752", "website": "mcparchitecture.co.za",
                          "daily_limit": 15, "shuffle": True, "account": ""}, **(d.get("opts") or {}))

    def save(self):
        with self.lock:
            tmp = str(self.path) + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"contacts": self.contacts, "log": self.log, "messages": self.messages, "main_photo": self.main_photo, "opts": self.opts}, f, indent=1)
            os.replace(tmp, self.path)

    # ---- photos ----
    def photos(self):
        return sorted(p for p in self.photos_dir.iterdir() if p.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp", ".bmp"))

    def add_photo(self, src):
        src = Path(src)
        dst, n = self.photos_dir / src.name, 1
        while dst.exists():
            n += 1
            dst = self.photos_dir / ("%s_%d%s" % (src.stem, n, src.suffix))
        shutil.copy2(src, dst)
        return dst

    def pick_photos(self, week=None):
        """One wide photo and up to four for the grid. With a week number the set changes every week (the same for everyone that week)."""
        all_ = self.photos()
        if not all_:
            return []
        main = next((p for p in all_ if p.name == self.main_photo), all_[0])
        if week is not None and self.opts.get("shuffle"):
            main = all_[week % len(all_)]
        rest = [p for p in all_ if p != main]
        if week is not None and self.opts.get("shuffle"):
            rest = random.Random(week).sample(rest, len(rest))
        rest = rest[:4]
        if len(rest) % 2:                          # the grid is two wide: no half-empty row
            rest = rest[:-1]
        return [main] + rest

    @property
    def animation(self):
        return self.dir / "animation.gif"

    # ---- contacts ----
    def find(self, email):
        e = email.strip().lower()
        return next((c for c in self.contacts if c["email"].lower() == e), None)

    def add_contact(self, company, email, kind="", contact="", status="Not asked", phone=""):
        email = (email or "").strip()
        if "@" not in email or self.find(email):
            return False
        self.contacts.append({"company": (company or "").strip() or email.split("@")[1], "email": email, "contact": (contact or "").strip(),
                              "type": "Developer" if "develop" in (kind or "").lower() else "Estate agent", "status": status, "phone": (phone or "").strip()})
        return True

    def import_csv(self, path):
        n = 0
        with open(path, newline="", encoding="utf-8-sig", errors="replace") as f:
            for r in csv.DictReader(f):
                r = {str(k or "").strip().lower(): (v or "") for k, v in r.items()}
                n += self.add_contact(r.get("company") or r.get("name"), r.get("email"), r.get("type"), r.get("contact"), phone=r.get("phone"))
        return n

    def import_mailer_folder(self, folder):
        """The MCP_Mailer folder: contacts, who was already mailed, who said yes and who said no."""
        folder = Path(folder)
        n = self.import_csv(folder / "contacts.csv") if (folder / "contacts.csv").exists() else 0
        sent = folder / "sent_log.csv"
        if sent.exists():
            with open(sent, newline="", encoding="utf-8-sig") as f:
                for r in csv.DictReader(f):
                    row = {"email": r["email"].strip().lower(), "kind": r.get("kind", ""), "at": r.get("timestamp", "")}
                    if row not in self.log:
                        self.log.append(row)
                    c = self.find(row["email"])
                    if c and c["status"] == "Not asked" and row["kind"] == "request":
                        c["status"] = "Asked"
        for name, status in (("yes.txt", "Yes"), ("suppress.txt", "No")):       # "No" last: it wins
            p = folder / name
            if p.exists():
                for line in p.read_text(encoding="utf-8-sig").splitlines():
                    c = self.find(line) if "@" in line else None
                    if c:
                        c["status"] = status
        return n

    def mailed(self, email, kind):
        e = email.lower()
        return any(r["email"] == e and r["kind"] == kind for r in self.log)

    # ---- answers and follow-up ----
    def first_mailed(self, email):
        e = email.lower()
        return min((r["at"] for r in self.log if r["email"] == e), default="")

    def apply_replies(self, replies):
        """Take in what was read from the mailbox. Returns how many are new. "No" always counts; "Yes" never undoes a "No"."""
        new = 0
        for r in replies:
            c = self.find(r["contact"])
            sent = self.first_mailed(r["contact"])
            if not c or not sent or r["at"] < sent[:19].replace(" ", "T") or r["at"] <= (c.get("reply") or {}).get("at", ""):
                continue
            c["reply"] = {"at": r["at"], "text": r["text"], "result": r["result"], "done": r["result"] == "No"}
            if r["result"] == "No":
                c["status"] = "No"
            elif r["result"] == "Yes" and c["status"] != "No":
                c["status"] = "Yes"
            new += 1
        if new:
            self.save()
        return new

    def follow_ups(self, when=None, days=2):
        """[(what to do, contact)]: unanswered replies first, then people to phone (mailed at least `days` ago, no answer)."""
        now = when or datetime.now()
        answer, phone = [], []
        for c in self.contacts:
            r = c.get("reply")
            if c["status"] == "No" or c.get("won"):
                continue
            if r and not r.get("done"):
                answer.append(("Answer them", c))
            elif not r and not c.get("called"):
                sent = self.first_mailed(c["email"])
                if sent and (now - datetime.fromisoformat(sent[:19])).days >= days:
                    phone.append(("Phone them", c))
        return answer + phone

    def results(self):
        return {"sent": len(self.log), "reached": len({r["email"] for r in self.log}), "replied": sum(bool(c.get("reply")) for c in self.contacts),
                "yes": sum(c["status"] == "Yes" for c in self.contacts), "no": sum(c["status"] == "No" for c in self.contacts),
                "won": sum(bool(c.get("won")) for c in self.contacts)}

    def due(self, mode, when=None):
        """[contact] still to get this email. mode: request | intro | weekly."""
        y, w, _ = (when or datetime.now()).isocalendar()
        if mode == "request":
            return [c for c in self.contacts if c["status"] == "Not asked" and not self.mailed(c["email"], "request")]
        if mode == "intro":
            return [c for c in self.contacts if c["status"] != "No" and not self.mailed(c["email"], "marketing")]
        return [c for c in self.contacts if c["status"] == "Yes" and not self.mailed(c["email"], "weekly-%d-W%02d" % (y, w))]

    def record(self, c, mode, when=None):
        now = when or datetime.now()
        y, w, _ = now.isocalendar()
        kind = {"request": "request", "intro": "marketing"}.get(mode) or "weekly-%d-W%02d" % (y, w)
        self.log.append({"email": c["email"].lower(), "kind": kind, "at": now.isoformat(timespec="seconds")})
        if mode == "request" and c["status"] == "Not asked":
            c["status"] = "Asked"
        self.save()


def week_number(when=None):
    y, w, _ = (when or datetime.now()).isocalendar()
    return y * 53 + w


def message_key(mode, c, week):
    if mode == "request":
        return "Permission request"
    if mode == "intro":
        return "Introduction: developers" if c.get("type") == "Developer" else "Introduction: estate agents"
    return "Weekly %d" % (week % 4 + 1)


def fill(text, store, c, from_email):
    name = store.opts.get("name", "")
    for k, v in {"greeting": "Hi %s," % c["contact"] if c.get("contact") else "Hi %s team," % c["company"], "company": c["company"],
                 "name": name, "first": (name.split() or [""])[0], "phone": store.opts.get("phone", ""), "email": from_email}.items():
        text = text.replace("{%s}" % k, v)             # not str.format: a stray brace in the typed text must not stop a send
    return text


def jpeg(path, w, h=None):
    """The photo as jpeg bytes, w wide; with h, cut from the middle to exactly w x h."""
    r = QImageReader(str(path))
    r.setAutoTransform(True)
    im = r.read()
    if im.isNull():
        raise RuntimeError("This photo could not be read: %s" % os.path.basename(str(path)))
    smooth = Qt.TransformationMode.SmoothTransformation
    if h is None:
        if im.width() > w:
            im = im.scaledToWidth(w, smooth)
    else:
        im = im.scaled(w, h, Qt.AspectRatioMode.KeepAspectRatioByExpanding, smooth)
        im = im.copy((im.width() - w) // 2, (im.height() - h) // 2, w, h)
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    im.convertToFormat(QImage.Format.Format_RGB888).save(buf, "JPEG", 82)
    return bytes(ba.data())


def page_html(headline, body, logo_src, photo_srcs, website, phone, anim_src=""):
    paras = "".join('<p style="margin:0 0 14px">%s</p>' % html.escape(p).replace("\n", "<br>") for p in body.strip().split("\n\n"))
    img = lambda s, w: '<img src="%s" width="%d" style="display:block;width:100%%;height:auto;border:0" alt="MCP project">' % (s, w)
    gallery = ""
    if photo_srcs:
        gallery = '<tr><td colspan="2">%s</td></tr>' % img(photo_srcs[0], 600)
        for i in range(1, len(photo_srcs), 2):
            gallery += "<tr>%s</tr>" % "".join('<td width="50%%" valign="top" style="padding:4px %dpx 0 %dpx">%s</td>' % (2 if j == i else 0, 0 if j == i else 2, img(s, 298))
                                              for j, s in enumerate(photo_srcs[i:i + 2], i))
        gallery = '<tr><td bgcolor="#ffffff"><table width="100%%" cellpadding="0" cellspacing="0">%s</table></td></tr>' % gallery
    if anim_src:
        gallery = '<tr><td align="center" bgcolor="#ffffff" style="padding:0 0 4px">%s</td></tr>' % img(anim_src, 600) + gallery
    head = services = ""
    if headline:
        head = ('<tr><td align="center" bgcolor="#ffffff" style="padding:20px 24px 0"><div style="font-size:24px;line-height:30px;font-weight:bold;color:#1a1a1a">%s</div>'
                '<div style="font-size:15px;color:#6a6a6a;margin-top:8px">Architecture, interiors and site development plans</div></td></tr>' % html.escape(headline))
        cells = "".join('<td width="33%%" valign="top" align="center" style="padding:0 8px"><div style="border-top:3px solid #dd1a1a;padding-top:12px;font-size:14px;font-weight:bold;color:#1a1a1a">%s</div>'
                        '<div style="font-size:12px;line-height:18px;color:#6a6a6a;margin-top:6px">%s</div></td>' % t
                        for t in (("Design", "Homes and light commercial buildings"), ("Renovate", "Alterations, additions and interiors"), ("Plan", "Site development plans and building plans")))
        services = '<tr><td bgcolor="#f6f6f6" style="padding:20px 22px"><table width="100%%" cellpadding="0" cellspacing="0"><tr>%s</tr></table></td></tr>' % cells
    return ('<table width="100%%" cellpadding="0" cellspacing="0" bgcolor="#eeeeee"><tr><td align="center" style="padding:24px 10px">'
            '<table width="600" cellpadding="0" cellspacing="0" style="width:100%%;max-width:600px;font-family:Arial,Helvetica,sans-serif">'
            '<tr><td align="center" bgcolor="#1a1a1a" style="padding:20px 20px 16px"><img src="%s" width="60" alt="MCP">'
            '<div style="color:#ffffff;font-size:17px;letter-spacing:3px;font-weight:bold;margin-top:12px">MCP ARCHITECTURE &amp; INTERIORS</div>'
            '<div style="color:#b5b5b5;font-size:12px;margin-top:10px">Architecture rooted in heritage, driven by innovation.</div></td></tr>'
            '<tr><td bgcolor="#dd1a1a" height="4" style="font-size:1px;line-height:4px">&nbsp;</td></tr>'
            '%s<tr><td bgcolor="#ffffff" style="padding:20px 34px;color:#242424;font-size:15px;line-height:23px">%s</td></tr>%s%s'
            '<tr><td align="center" bgcolor="#1a1a1a" style="padding:20px;color:#b5b5b5;font-size:12px;line-height:20px">'
            '<a href="https://%s" style="color:#ffffff;text-decoration:none">%s</a><br>%s<br>Western Cape, South Africa</td></tr>'
            '</table></td></tr></table>' % (logo_src, head, paras, gallery, services, html.escape(website), html.escape(website), html.escape(phone)))


def build_message(store, c, mode, from_email, week=None):
    week = week_number() if week is None else week
    m = store.messages[message_key(mode, c, week)]
    subject, body = fill(m["subject"], store, c, from_email), fill(m["body"], store, c, from_email)
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = from_email, c["email"], subject
    msg.set_content(body)
    photos = [] if mode == "request" else store.pick_photos(week if mode == "weekly" else None)
    data = [jpeg(p, 1200) if i == 0 else jpeg(p, 600, 400) for i, p in enumerate(photos)]
    anim = store.animation.read_bytes() if mode != "request" and store.animation.exists() else b""
    msg.add_alternative(page_html(m["headline"], body, "cid:mcplogo", ["cid:mcpphoto%d" % i for i in range(len(data))],
                                  store.opts["website"], store.opts["phone"], "cid:mcpanim" if anim else ""), subtype="html")
    part = msg.get_payload()[1]
    part.add_related(LOGO, "image", "png", cid="<mcplogo>", filename="mcp-logo.png", disposition="inline")
    if anim:
        part.add_related(anim, "image", "gif", cid="<mcpanim>", filename="our-work.gif", disposition="inline")
    for i, b in enumerate(data):
        part.add_related(b, "image", "jpeg", cid="<mcpphoto%d>" % i, filename="project%d.jpg" % (i + 1), disposition="inline")
    return msg


def preview_html(store, c, mode, from_email, week=None):
    """The same email as one self-contained page (pictures inside it), to look at in the browser."""
    msg = build_message(store, c, mode, from_email, week)
    htm = msg.get_body(("html",)).get_content()
    for part in msg.walk():
        cid = str(part.get("Content-ID") or "").strip("<>")
        if cid:
            htm = htm.replace("cid:" + cid, "data:%s;base64,%s" % (part.get_content_type(), base64.b64encode(part.get_content()).decode()))
    return ('<!doctype html><meta charset="utf-8"><title>%s</title><body style="margin:0"><p style="font:14px Arial;padding:12px 20px;margin:0"><b>%s</b><br>To: %s</p>%s'
            % (html.escape(str(msg["Subject"])), html.escape(str(msg["Subject"])), html.escape(c["email"]), htm))


ALL_SA = ("Johannesburg, Sandton, Randburg, Roodepoort, Midrand, Kempton Park, Boksburg, Alberton, Pretoria, Centurion, Vereeniging, Krugersdorp, "
          "Cape Town, Bellville, Durbanville, Somerset West, Stellenbosch, Paarl, Hermanus, Langebaan, George, Knysna, Mossel Bay, Plettenberg Bay, Oudtshoorn, "
          "Durban, Umhlanga, Ballito, Pinetown, Pietermaritzburg, Richards Bay, Margate, Gqeberha, East London, Jeffreys Bay, Makhanda, Mthatha, "
          "Bloemfontein, Welkom, Bethlehem, Kimberley, Upington, Rustenburg, Potchefstroom, Klerksdorp, Mahikeng, Hartbeespoort, "
          "Polokwane, Tzaneen, Bela-Bela, Mbombela, Witbank, Middelburg, Secunda, White River")


class FindDialog(QDialog):
    """Search the web for more firms, tick the ones to keep."""
    found = Signal(object)
    status = Signal(str)
    done_ = Signal(str)

    def __init__(self, page):
        super().__init__(page)
        self.page = page
        self.rows = []
        self._stop = threading.Event()
        self._thread = None
        self.setWindowTitle("Find estate agents and developers")
        self.resize(860, 520)
        v = QVBoxLayout(self)
        row = QHBoxLayout()
        self.kind = QComboBox()
        self.kind.addItems(TYPES + ["Both"])
        self.areas = QLineEdit(page.store.opts.get("areas") or "George, Knysna, Mossel Bay")
        self.areas.setPlaceholderText("Towns, with commas between them")
        self.go = QPushButton("Search")
        self.halt = QPushButton("Stop")
        self.halt.setEnabled(False)
        row.addWidget(QLabel("Find"))
        row.addWidget(self.kind)
        row.addWidget(QLabel("in"))
        row.addWidget(self.areas, 1)
        self.all_sa = QPushButton("All South Africa")
        row.addWidget(self.all_sa)
        row.addWidget(self.go)
        row.addWidget(self.halt)
        v.addLayout(row)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Company", "Email", "Area", "Website"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        v.addWidget(self.table, 1)
        self.note = QLabel("Check the list, untick anything wrong, then add. New contacts start as \"Not asked\".")
        self.note.setWordWrap(True)
        v.addWidget(self.note)
        row = QHBoxLayout()
        row.addStretch(1)
        self.add = QPushButton("Add ticked to contacts")
        row.addWidget(self.add)
        v.addLayout(row)
        for b in (self.go, self.halt, self.add, self.all_sa):
            b.setAutoDefault(False)
        self.go.clicked.connect(lambda _c=False: self.search())
        self.all_sa.clicked.connect(lambda _c=False: (self.areas.setText(ALL_SA), self.kind.setCurrentText("Both"),
                                                      self.note.setText("Press Search. The whole country takes an hour or more; you can press Stop at any time and keep what was found.")))
        self.areas.returnPressed.connect(self.search)
        self.halt.clicked.connect(lambda _c=False: self._stop.set())
        self.add.clicked.connect(lambda _c=False: self.add_ticked())
        self.found.connect(self._add_row)
        self.status.connect(self.note.setText)
        self.done_.connect(self._finished)
        self.finished.connect(lambda _r: self._stop.set())          # closing the window stops the search

    def search(self):
        if (self._thread and self._thread.is_alive()) or not self.areas.text().strip():
            return
        self.page.store.opts["areas"] = self.areas.text().strip()
        self.page.store.save()
        self._stop.clear()
        self.go.setEnabled(False)
        self.halt.setEnabled(True)
        args = (self.areas.text(), self.kind.currentText(), [c["email"] for c in self.page.store.contacts] + [r["email"] for r in self.rows])
        self._thread = threading.Thread(target=self._work, args=args, daemon=True)
        self._thread.start()

    def _work(self, areas, kind, have):
        try:
            n = 0
            for k in (TYPES if kind == "Both" else [kind]):
                rows = contact_finder.find(areas, k, have, self.found.emit, self.status.emit, self._stop)
                have = have + [r["email"] for r in rows]
                n += len(rows)
            self.done_.emit("%d new addresses found. Check them, then add the ticked ones." % n)
        except Exception as e:
            self.done_.emit("The search did not work: %s" % e)

    def _add_row(self, r):
        i = self.table.rowCount()
        self.table.insertRow(i)
        self.rows.append(r)
        for col, key in enumerate(("company", "email", "area", "url")):
            it = QTableWidgetItem(r[key])
            it.setToolTip(r[key])
            if col:
                it.setFlags(it.flags() & ~Qt.ItemFlag.ItemIsEditable)
            else:
                it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                it.setCheckState(Qt.CheckState.Checked)
            self.table.setItem(i, col, it)

    def _finished(self, text):
        self.note.setText(text)
        self.go.setEnabled(True)
        self.halt.setEnabled(False)

    def add_ticked(self):
        n = 0
        for i, r in enumerate(self.rows):
            it = self.table.item(i, 0)
            if it.checkState() == Qt.CheckState.Checked:
                n += self.page.store.add_contact(it.text(), r["email"], r["type"], phone=r.get("phone", ""))
        self.page.store.save()
        self.page._fill_contacts()
        self.note.setText("%d added to your contacts." % n)


class MarketingPage(QWidget):
    progress = Signal(str)
    finished = Signal(str)
    animated = Signal(str)
    replies_read = Signal(object, str)

    def __init__(self, win, folder=None):
        super().__init__()
        self.win = win
        self.store = Store(folder)
        self._stop = threading.Event()
        self._thread = None
        self._loading = False
        v = QVBoxLayout(self)
        top = QHBoxLayout()
        self._button(top, "\u2039  Home", lambda: self.win.main_tabs.setCurrentIndex(self.win.launcher_idx[0]))
        top.addWidget(QLabel("<span style='font-size:18px;font-weight:700;'>Marketing</span><br>The weekly email to estate agents and developers, from your Mail tab accounts."), 1)
        v.addLayout(top)
        self.tabs = QTabWidget()
        v.addWidget(self.tabs, 1)
        for title, make in (("1  Photos", self._photos_tab), ("2  Messages", self._messages_tab), ("3  Contacts", self._contacts_tab), ("4  Send", self._send_tab), ("5  Follow up", self._follow_tab)):
            self.tabs.addTab(make(), title)
        self.tabs.currentChanged.connect(lambda i: self._refresh_send() if i == 3 else self._fill_follow() if i == 4 else None)
        self.progress.connect(self._on_progress)
        self.finished.connect(self._on_finished)
        self.animated.connect(self._on_animated)
        self.replies_read.connect(self._on_replies)

    def _button(self, row, text, fn):
        b = QPushButton(text)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.clicked.connect(lambda _c=False: fn())
        row.addWidget(b)
        return b

    # ---- photos ----
    def _photos_tab(self):
        w = QWidget()
        v = QVBoxLayout(w)
        row = QHBoxLayout()
        self._button(row, "Add photos...", self.add_photos)
        self._button(row, "Make main photo", self.make_main)
        self._button(row, "Remove", self.remove_photos)
        self.shuffle = QCheckBox("Change the photos every week (weekly email)")
        self.shuffle.setChecked(bool(self.store.opts["shuffle"]))
        self.shuffle.toggled.connect(lambda on: (self.store.opts.update(shuffle=on), self.store.save()))
        row.addWidget(self.shuffle)
        row.addStretch(1)
        v.addLayout(row)
        self.photo_list = QListWidget()
        self.photo_list.setViewMode(QListWidget.ViewMode.IconMode)
        self.photo_list.setIconSize(QSize(240, 150))
        self.photo_list.setGridSize(QSize(260, 190))
        self.photo_list.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.photo_list.setMovement(QListWidget.Movement.Static)
        self.photo_list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        v.addWidget(self.photo_list, 1)
        v.addWidget(QLabel("Each email shows one wide photo and up to four smaller ones. Add more than five to get a different mix each week."))
        anim = QHBoxLayout()
        self.anim_view = QLabel()
        self.anim_view.setFixedSize(200, 120)
        self.anim_view.setAlignment(Qt.AlignmentFlag.AlignCenter)
        anim.addWidget(self.anim_view)
        side = QVBoxLayout()
        self.anim_note = QLabel()
        self.anim_note.setWordWrap(True)
        side.addWidget(self.anim_note)
        buttons = QHBoxLayout()
        self.anim_add = self._button(buttons, "Add an animation...", self.add_animation)
        self.anim_del = self._button(buttons, "Remove animation", self.remove_animation)
        buttons.addStretch(1)
        side.addLayout(buttons)
        anim.addLayout(side, 1)
        v.addLayout(anim)
        self._fill_photos()
        self._show_animation()
        return w

    def _show_animation(self):
        old = getattr(self, "_movie", None)
        if old is not None:
            old.stop()
        self.anim_view.clear()
        self._movie = None
        p = self.store.animation
        self.anim_del.setEnabled(p.exists())
        if not p.exists():
            self.anim_view.setText("No animation")
            self.anim_note.setText("Pick a video (MP4, MOV, AVI...) or a GIF. It is made into a small GIF that plays in the email, above the photos.")
            return
        data = QByteArray(p.read_bytes())            # from memory, so the file is never held open (Windows could not replace it)
        self._movie_buf = QBuffer()
        self._movie_buf.setData(data)
        self._movie_buf.open(QIODevice.OpenModeFlag.ReadOnly)
        self._movie = QMovie(self._movie_buf, QByteArray(b"gif"))
        self._movie.jumpToFrame(0)
        self._movie.setScaledSize(self._movie.currentImage().size().scaled(200, 120, Qt.AspectRatioMode.KeepAspectRatio))
        self.anim_view.setMovie(self._movie)
        self._movie.start()
        self.anim_note.setText("This plays in the email (%.1f MB). Some Outlook versions show only the first picture." % (data.size() / 1e6))

    def add_animation(self):
        src, _ = QFileDialog.getOpenFileName(self, "Add an animation", "", "Video or GIF (%s)" % " ".join("*" + e for e in gif_maker.VIDEO_TYPES))
        if not src:
            return
        start = 0.0
        try:
            secs = gif_maker.length(src)
        except Exception:
            secs = 0.0
        if secs > gif_maker.SECONDS + 0.5:
            start, ok = QInputDialog.getInt(self, "Add an animation", "The clip is %d seconds long. The email shows %d seconds.\nStart at second:" % (secs, gif_maker.SECONDS),
                                            0, 0, int(secs - 1))
            if not ok:
                return
        self.anim_add.setEnabled(False)
        self.anim_note.setText("Making the GIF, one moment...")

        def work():
            try:
                gif_maker.make_gif(src, self.store.animation, float(start))
                self.animated.emit("")
            except Exception as e:
                self.animated.emit(str(e))
        threading.Thread(target=work, daemon=True).start()

    def _on_animated(self, error):
        self.anim_add.setEnabled(True)
        self._show_animation()
        if error:
            QMessageBox.warning(self, "Marketing", "The GIF could not be made: " + error)

    def remove_animation(self):
        if self.store.animation.exists():
            os.remove(self.store.animation)
        self._show_animation()

    def _fill_photos(self):
        self.photo_list.clear()
        photos = self.store.photos()
        main = self.store.pick_photos()[0].name if photos else ""
        for p in photos:
            r = QImageReader(str(p))
            r.setAutoTransform(True)
            s = r.size()
            if s.isValid():
                r.setScaledSize(s.scaled(240, 150, Qt.AspectRatioMode.KeepAspectRatio))
            it = QListWidgetItem(QIcon(QPixmap.fromImage(r.read())), ("★ " if p.name == main else "") + p.name[:28])
            it.setData(Qt.ItemDataRole.UserRole, p.name)
            it.setToolTip(p.name)
            self.photo_list.addItem(it)

    def add_photos(self):
        files, _ = QFileDialog.getOpenFileNames(self, "Add photos", "", "Pictures (*.jpg *.jpeg *.png *.webp *.bmp)")
        bad = []
        for f in files:
            if QImageReader(f).canRead():
                self.store.add_photo(f)
            else:
                bad.append(os.path.basename(f))
        self._fill_photos()
        if bad:
            QMessageBox.warning(self, "Marketing", "These could not be read and were left out:\n" + "\n".join(bad))

    def make_main(self):
        it = self.photo_list.currentItem()
        if it:
            self.store.main_photo = it.data(Qt.ItemDataRole.UserRole)
            self.store.save()
            self._fill_photos()

    def remove_photos(self):
        for it in self.photo_list.selectedItems():            # only the program's own copy; the original picture stays where it was
            try:
                os.remove(self.store.photos_dir / it.data(Qt.ItemDataRole.UserRole))
            except OSError:
                pass
        self._fill_photos()

    # ---- messages ----
    def _messages_tab(self):
        w = QWidget()
        v = QVBoxLayout(w)
        row = QHBoxLayout()
        row.addWidget(QLabel("Message"))
        self.pick_msg = QComboBox()
        self.pick_msg.addItems(list(self.store.messages))
        row.addWidget(self.pick_msg, 1)
        self._button(row, "Put the original wording back", self.reset_message)
        v.addLayout(row)
        self.subject, self.headline, self.body = QLineEdit(), QLineEdit(), QPlainTextEdit()
        for lab, box in (("Subject", self.subject), ("Headline (empty: a plain email)", self.headline), ("Text", self.body)):
            v.addWidget(QLabel(lab))
            v.addWidget(box, 1 if box is self.body else 0)
        v.addWidget(QLabel("{greeting} {company} {name} {first} {phone} {email} are filled in for each person."))
        row2 = QHBoxLayout()
        self.opt_boxes = {}
        for key, lab in (("name", "Your name"), ("phone", "Phone numbers"), ("website", "Website")):
            row2.addWidget(QLabel(lab))
            e = QLineEdit(str(self.store.opts[key]))
            e.editingFinished.connect(lambda k=key, box=e: (self.store.opts.update({k: box.text().strip()}), self.store.save()))
            row2.addWidget(e, 1)
        v.addLayout(row2)
        self.pick_msg.currentTextChanged.connect(lambda _t: self._load_message())
        for sig in (self.subject.textEdited, self.headline.textEdited):
            sig.connect(lambda _t: self._keep_message())
        self.body.textChanged.connect(self._keep_message)
        self._load_message()
        return w

    def _load_message(self):
        m = self.store.messages[self.pick_msg.currentText()]
        self._loading = True
        self.subject.setText(m["subject"])
        self.headline.setText(m["headline"])
        self.body.setPlainText(m["body"])
        self._loading = False

    def _keep_message(self):
        if self._loading:
            return
        self.store.messages[self.pick_msg.currentText()] = _msg(self.subject.text(), self.headline.text(), self.body.toPlainText())
        self.store.save()

    def reset_message(self):
        k = self.pick_msg.currentText()
        self.store.messages[k] = dict(DEFAULT_MESSAGES[k])
        self.store.save()
        self._load_message()

    # ---- contacts ----
    def _contacts_tab(self):
        w = QWidget()
        v = QVBoxLayout(w)
        row = QHBoxLayout()
        self._button(row, "Find more...", self.find_more)
        self._button(row, "Add...", self.add_contact)
        self._button(row, "Import a list (.csv)...", self.import_csv)
        self._button(row, "Import from MCP_Mailer folder...", self.import_folder)
        self._button(row, "Remove", self.remove_contacts)
        row.addStretch(1)
        v.addLayout(row)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Company", "Email", "Contact person", "Type", "Said"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.itemChanged.connect(self._cell_changed)
        v.addWidget(self.table, 1)
        self.count = QLabel()
        v.addWidget(self.count)
        self._fill_contacts()
        return w

    def _fill_contacts(self):
        self._loading = True
        t = self.table
        t.setRowCount(len(self.store.contacts))
        for i, c in enumerate(self.store.contacts):
            for col, key in enumerate(("company", "email", "contact")):
                it = QTableWidgetItem(c.get(key, ""))
                if key == "email":
                    it.setFlags(it.flags() & ~Qt.ItemFlag.ItemIsEditable)
                t.setItem(i, col, it)
            for col, key, values in ((3, "type", TYPES), (4, "status", STATUSES)):
                box = QComboBox()
                box.addItems(values)
                box.setCurrentText(c.get(key, values[0]))
                box.currentTextChanged.connect(lambda val, cc=c, k=key: (cc.update({k: val}), self.store.save(), self._count()))
                t.setCellWidget(i, col, box)
        self._loading = False
        self._count()

    def _count(self):
        n = lambda s: sum(c["status"] == s for c in self.store.contacts)
        self.count.setText("%d contacts: %d said yes, %d asked, %d not asked yet, %d said no. Set \"Said\" when a reply comes in."
                           % (len(self.store.contacts), n("Yes"), n("Asked"), n("Not asked"), n("No")))

    def _cell_changed(self, it):
        if self._loading or it.column() not in (0, 2):
            return
        self.store.contacts[it.row()]["company" if it.column() == 0 else "contact"] = it.text().strip()
        self.store.save()

    def find_more(self):
        if getattr(self, "_finder", None) is None:
            self._finder = FindDialog(self)
        self._finder.show()
        self._finder.raise_()

    def add_contact(self):
        email, ok = QInputDialog.getText(self, "Add a contact", "Email address")
        if not ok:
            return
        company, ok = QInputDialog.getText(self, "Add a contact", "Company")
        if ok and not self.store.add_contact(company, email):
            QMessageBox.information(self, "Marketing", "That address is already on the list, or is not an email address.")
        self.store.save()
        self._fill_contacts()

    def import_csv(self):
        f, _ = QFileDialog.getOpenFileName(self, "Import a list", "", "CSV (*.csv)")
        if f:
            n = self.store.import_csv(f)
            self.store.save()
            self._fill_contacts()
            QMessageBox.information(self, "Marketing", "%d contacts added." % n)

    def import_folder(self):
        d = QFileDialog.getExistingDirectory(self, "Choose the MCP_Mailer folder")
        if not d:
            return
        n = self.store.import_mailer_folder(d)
        added = 0
        if not self.store.photos():                        # first time: bring its photos too
            for p in sorted(Path(d, "assets", "hero").glob("*.jpg")):
                self.store.add_photo(p)
                added += 1
        self.store.save()
        self._fill_contacts()
        self._fill_photos()
        QMessageBox.information(self, "Marketing", "%d contacts and %d photos brought in." % (n, added))

    def remove_contacts(self):
        rows = sorted({i.row() for i in self.table.selectionModel().selectedRows()}, reverse=True)
        said_no = [r for r in rows if self.store.contacts[r]["status"] == "No"]
        for r in rows:
            if r not in said_no:
                del self.store.contacts[r]
        self.store.save()
        self._fill_contacts()
        if said_no:
            QMessageBox.information(self, "Marketing", "People who said no stay on the list, so that an import cannot add them again.")

    # ---- follow up ----
    def _follow_tab(self):
        w = QWidget()
        v = QVBoxLayout(w)
        row = QHBoxLayout()
        self.check_btn = self._button(row, "Check for replies", self.check_replies)
        self._button(row, "Done / phoned", lambda: self._mark("done"))
        self._button(row, "They said yes", lambda: self._mark("Yes"))
        self._button(row, "They said no", lambda: self._mark("No"))
        self._button(row, "Got a job!", lambda: self._mark("won"))
        row.addStretch(1)
        v.addLayout(row)
        self.results_line = QLabel()
        v.addWidget(self.results_line)
        self.follow = QTableWidget(0, 5)
        self.follow.setHorizontalHeaderLabels(["Do this", "Company", "Phone", "Email", "What they wrote"])
        self.follow.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.follow.horizontalHeader().setStretchLastSection(True)
        for i, wd in enumerate((110, 200, 140, 230)):
            self.follow.setColumnWidth(i, wd)
        self.follow.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.follow.itemChanged.connect(self._phone_changed)
        v.addWidget(self.follow, 1)
        self.follow_note = QLabel("Click a row, then a button. Phone numbers can be typed in. A plain \"no\" is taken off the list by itself.")
        self.follow_note.setWordWrap(True)
        v.addWidget(self.follow_note)
        self._fill_follow()
        return w

    def _fill_follow(self):
        if not hasattr(self, "follow"):
            return
        self._loading = True
        self._follow_rows = self.store.follow_ups()
        self.follow.setRowCount(len(self._follow_rows))
        for i, (todo, c) in enumerate(self._follow_rows):
            text = (c.get("reply") or {}).get("text", "")
            for col, val in enumerate((todo, c["company"], c.get("phone", ""), c["email"], text)):
                it = QTableWidgetItem(val)
                it.setToolTip(val)
                if col != 2:
                    it.setFlags(it.flags() & ~Qt.ItemFlag.ItemIsEditable)
                self.follow.setItem(i, col, it)
        r = self.store.results()
        self.results_line.setText("<b>%(sent)d</b> emails sent to <b>%(reached)d</b> contacts \u00b7 <b>%(replied)d</b> replied \u00b7 <b>%(yes)d</b> yes \u00b7 <b>%(no)d</b> no \u00b7 jobs won: <b>%(won)d</b>" % r)
        self._loading = False

    def _phone_changed(self, it):
        if not self._loading and it.column() == 2:
            self._follow_rows[it.row()][1]["phone"] = it.text().strip()
            self.store.save()

    def _mark(self, what):
        rows = {i.row() for i in self.follow.selectionModel().selectedIndexes()}
        for i in rows:
            c = self._follow_rows[i][1]
            if what == "won":
                c["won"] = datetime.now().isoformat(timespec="seconds")
            elif what in ("Yes", "No"):
                c["status"] = what
            if c.get("reply"):
                c["reply"]["done"] = True
            else:
                c["called"] = datetime.now().isoformat(timespec="seconds")
        if rows:
            self.store.save()
            self._fill_follow()
            self._fill_contacts()

    def check_replies(self):
        S, frm = self._account_for_replies()
        if not frm:
            QMessageBox.warning(self, "Marketing", "Set up the account on the Mail tab first.")
            return
        self.check_btn.setEnabled(False)
        self.follow_note.setText("Reading replies in %s..." % frm)
        addresses = [c["email"] for c in self.store.contacts]

        def work():
            try:
                self.replies_read.emit(reply_check.fetch(S, addresses), "")
            except Exception as e:
                self.replies_read.emit([], str(e))
        threading.Thread(target=work, daemon=True).start()

    def _account_for_replies(self):
        try:
            self._refresh_send()
            return self._account()
        except Exception:
            return None, ""

    def _on_replies(self, replies, error):
        self.check_btn.setEnabled(True)
        if error:
            self.follow_note.setText("The replies could not be read: " + error)
            return
        n = self.store.apply_replies(replies)
        self.follow_note.setText("%d new %s." % (n, "reply" if n == 1 else "replies"))
        self._fill_follow()
        self._fill_contacts()

    # ---- send ----
    def _send_tab(self):
        w = QWidget()
        v = QVBoxLayout(w)
        row = QHBoxLayout()
        row.addWidget(QLabel("Send from"))
        self.from_box = QComboBox()
        row.addWidget(self.from_box, 1)
        row.addWidget(QLabel("At most per run"))
        self.limit = QSpinBox()
        self.limit.setRange(1, 25)
        self.limit.setValue(int(self.store.opts["daily_limit"]))
        self.limit.valueChanged.connect(lambda n: (self.store.opts.update(daily_limit=n), self.store.save(), self._refresh_send()))
        row.addWidget(self.limit)
        v.addLayout(row)
        row = QHBoxLayout()
        row.addWidget(QLabel("Email"))
        self.mode = QComboBox()
        for lab, m in (("Weekly email (only people who said yes)", "weekly"), ("Permission request (people not asked yet, once)", "request"),
                       ("Introduction with photos (everyone who has not said no, once)", "intro")):
            self.mode.addItem(lab, m)
        self.mode.currentIndexChanged.connect(lambda _i: self._refresh_send())
        row.addWidget(self.mode, 1)
        v.addLayout(row)
        row = QHBoxLayout()
        self._button(row, "Preview in browser", self.preview)
        self._button(row, "Send a test to myself", self.send_test)
        self.go = self._button(row, "Send now", self.send)
        self.stop = self._button(row, "Stop", self._stop.set)
        self.stop.setEnabled(False)
        row.addStretch(1)
        v.addLayout(row)
        self.who = QLabel()
        v.addWidget(self.who)
        self.out = QTextBrowser()
        v.addWidget(self.out, 1)
        self._refresh_send()
        return w

    def _M(self):
        return sys.modules.get(type(self.win).__module__)

    def _accounts(self):
        S = getattr(self._M(), "SETTINGS", None) or {}
        main = str(S.get("mail_address") or S.get("smtp_from") or S.get("smtp_user") or "")
        out = [(main or "Main account", None)]
        out += [(str(a.get("address")), a) for a in S.get("mail_accounts") or [] if a.get("address") and str(a.get("address")).lower() != main.lower()]
        return out

    def _account(self):
        """(settings of the chosen account, its address)"""
        M = self._M()
        acct = self.from_box.currentData()
        S = M.SETTINGS
        if acct:
            import ui_extras
            S = ui_extras.MailAcct(M.SETTINGS, acct)
        return S, str(S.get("mail_address") or S.get("smtp_from") or S.get("smtp_user") or "")

    def _refresh_send(self):
        if not hasattr(self, "who"):
            return
        want = self.store.opts.get("account") or self.from_box.currentText()
        self.from_box.blockSignals(True)
        self.from_box.clear()
        for lab, a in self._accounts():
            self.from_box.addItem(lab, a)
        i = self.from_box.findText(want)
        if i < 0:                                            # first time: the MCP mailbox if there is one
            i = next((k for k in range(self.from_box.count()) if "mcparchitecture" in self.from_box.itemText(k).lower()), 0)
        self.from_box.setCurrentIndex(i)
        self.from_box.blockSignals(False)
        todo = self.store.due(self.mode.currentData())
        self.who.setText("%d waiting; %d go out now, a few minutes apart, between 08:00 and 17:00. Keep the program open until it is done."
                         % (len(todo), min(len(todo), self.limit.value())))

    def _sample(self):
        todo = self.store.due(self.mode.currentData())
        return todo[0] if todo else {"company": "Sample Company", "email": "sample@example.com", "contact": "", "type": "Estate agent"}

    def preview(self):
        try:
            p = self.store.dir / "preview.html"
            p.write_text(preview_html(self.store, self._sample(), self.mode.currentData(), self._account()[1]), encoding="utf-8")
            webbrowser.open(p.as_uri())
        except Exception as e:
            QMessageBox.warning(self, "Marketing", str(e))

    def _ready(self):
        import register_ext
        S, frm = self._account()
        if not frm or not register_ext.mail_ready(S):
            QMessageBox.warning(self, "Marketing", "That account cannot send yet. Check its sign-in or mail server settings on the Mail tab.")
            return None
        self.store.opts["account"] = self.from_box.currentText()
        self.store.save()
        return S, frm

    def send_test(self):
        ready = self._ready()
        if not ready:
            return
        S, frm = ready
        to, ok = QInputDialog.getText(self, "Send a test", "Send the test to", text=frm)
        if not ok or "@" not in to:
            return
        c = dict(self._sample(), email=to.strip())
        self._start(S, frm, [c], self.mode.currentData(), test=True)

    def send(self):
        ready = self._ready()
        if not ready:
            return
        S, frm = ready
        mode = self.mode.currentData()
        todo = self.store.due(mode)[:self.limit.value()]
        if not todo:
            QMessageBox.information(self, "Marketing", "Nobody is waiting for this email.")
            return
        if not 8 <= datetime.now().hour < 17:
            QMessageBox.information(self, "Marketing", "Emails go out between 08:00 and 17:00. Try again then.")
            return
        if mode != "request" and not self.store.photos():
            QMessageBox.information(self, "Marketing", "Add some photos first (step 1).")
            return
        ask = "Send \"%s\" to %d contacts from %s?" % (self.mode.currentText(), len(todo), frm)
        if mode == "intro":
            ask += ("\n\nSome of these people have not agreed to marketing email. POPIA requires consent for it, so they could complain to the "
                    "Information Regulator. The permission request is the safer first step.")
        if QMessageBox.question(self, "Marketing", ask, QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                QMessageBox.StandardButton.No) == QMessageBox.StandardButton.Yes:
            self._start(S, frm, todo, mode)

    def _start(self, S, frm, todo, mode, test=False):
        if self._thread and self._thread.is_alive():
            QMessageBox.information(self, "Marketing", "Emails are still going out. Wait, or press Stop.")
            return
        self._stop.clear()
        self.go.setEnabled(False)
        self.stop.setEnabled(True)
        self._thread = threading.Thread(target=self._work, args=(S, frm, list(todo), mode, test), daemon=True)
        self._thread.start()

    def _work(self, S, frm, todo, mode, test):
        import register_ext
        sent = fails = 0
        if not test:                                           # someone who has since answered "no" must not get another one
            try:
                self.store.apply_replies(reply_check.fetch(S, [c["email"] for c in self.store.contacts]))
            except Exception as e:
                self.progress.emit("Could not check for replies first: %s" % e)
        for i, c in enumerate(todo):
            if i and self._stop.wait(random.randint(MIN_WAIT, MAX_WAIT)):
                break
            if not test and c not in self.store.due(mode):     # said no, or was marked, since Send was pressed
                continue
            try:
                register_ext.deliver(S, build_message(self.store, c, mode, frm), False)
                if not test:
                    self.store.record(c, mode)
                sent, fails = sent + 1, 0
                self.progress.emit("Sent to %s <%s>" % (c["company"], c["email"]))
            except Exception as e:
                fails += 1
                self.progress.emit("NOT sent to %s: %s" % (c["email"], e))
                if fails >= 2:                                 # a wrong password must not be tried over and over
                    self.progress.emit("Stopped after two failures in a row. Check the account on the Mail tab.")
                    break
        self.finished.emit("%s: %d sent." % ("Test" if test else "Finished", sent))

    def _on_progress(self, text):
        self.out.append(html.escape("%s  %s" % (datetime.now().strftime("%H:%M"), text)))

    def _on_finished(self, text):
        self._on_progress(text)
        self.go.setEnabled(True)
        self.stop.setEnabled(False)
        self._fill_contacts()
        self._refresh_send()
