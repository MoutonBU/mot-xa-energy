"""Plain-language errors. Every warning box in the program passes through here: a technical line such as
"[Errno 13] Permission denied: 'C:\\...\\costing.json'" is replaced by what happened and what to do, in plain words,
and the technical line is kept at the bottom (for a bug report). Unexpected errors, which used to go only to the log,
now also say so quietly in the status bar."""
import re
import time

# (pattern in the technical text, what happened and what to do)
RULES = [
    (r"Errno 13|Permission denied|PermissionError|WinError 5\b|WinError 32|being used by another process",
     "Windows would not let the program use this file. It is usually open in another program (Excel, Archicad, a PDF viewer) "
     "or in a folder you may not change. Close it there, or save under another name or in another folder, and try again."),
    (r"Errno 28|No space left|disk is full|WinError 112",
     "The disk is full. Free some space (empty the Recycle Bin, clear old downloads) and try again."),
    (r"Errno 2\b|No such file or directory|FileNotFoundError|WinError 2\b|WinError 3\b|cannot find the (file|path)",
     "The file or folder is not there any more. It may have been moved, renamed or deleted, or a USB stick or network drive "
     "is not connected. Choose it again."),
    (r"Errno 22|Invalid argument:|WinError 123|syntax is incorrect",
     "Windows does not accept that file name or place. File names may not contain : * ? \" < > | . Choose another name."),
    (r"Expecting value|JSONDecodeError|Unterminated string|Extra data: line|Expecting ',' delimiter|Expecting property name",
     "The file is damaged or was not made by this program (it may have been cut off while it was being saved). "
     "Try File > Revisions, or the automatic copy in the autosave folder inside MCP_XA_Energy."),
    (r"codec can't decode|UnicodeDecodeError|invalid start byte",
     "The program could not read the text in this file; it is probably not the kind of file it expects. Check that you picked "
     "the right file. For a list from Excel, save it as 'CSV UTF-8' first."),
    (r"BadZipFile|File is not a zip file|zipfile",
     "The file is damaged, or it is not really the type its name says (for example not a real .xlsx). Open it in the program "
     "that made it, save it again, and try once more."),
    (r"DXFStructureError|Not a DXF|Invalid DXF|DXF structure|DXFVersionError",
     "The drawing file could not be read. Save it again from Archicad as DXF (AutoCAD 2018 is a safe choice) and try once more."),
    (r"No module named '([^']+)'",
     "A part of the program is missing on this computer ({0}). Install the latest full version (File > Check for updates) and try again."),
    (r"CERTIFICATE_VERIFY_FAILED|SSLError|SSL:",
     "The secure connection could not be checked. Make sure the computer's date and time are right; some antivirus programs "
     "block it too ('HTTPS scanning'). Then try again."),
    (r"HTTP Error 401|\b401 Unauthorized|status(?: code)?:? 401|Error code: 401|Unauthorized|invalid x-api-key|authentication_error|invalid_api_key|AUTHENTICATIONFAILED|bad login",
     "The password or key was not accepted. Check it (for the online helpers: Tools > Online mode; for mail: the account's settings) and try again."),
    (r"HTTP Error 429|Error code: 429|status(?: code)?:? 429|rate.?limit|overloaded_error|Too Many Requests|quotaExceeded|RESOURCE_EXHAUSTED",
     "The online service is busy or its limit for now is reached. Wait a minute and try again."),
    (r"timed out|TimeoutError|ReadTimeout|ConnectTimeout|getaddrinfo failed|Name or service not known|Max retries|Connection refused|ConnectionError|"
     r"urlopen error|Network is unreachable|No route to host|RemoteDisconnected|Connection reset|WinError 10060|WinError 10061",
     "The program could not reach the internet or the server. Check the connection (office Wi-Fi or VPN) and try again in a minute."),
    (r"MemoryError|out of memory|bad allocation",
     "The computer ran out of memory for this. Close other big programs (Archicad, browsers) and try again, or use a smaller file."),
]
_COMPILED = [(re.compile(p, re.I), msg) for p, msg in RULES]


def explain(text):
    """(plain words, technical line) for the first rule that matches, or (None, None)."""
    t = str(text or "")
    for rx, msg in _COMPILED:
        m = rx.search(t)
        if m:
            return msg.format(*(g or "" for g in m.groups())), t
    return None, None


def rewrite(text):
    """The message as the person should see it: their own wording without the technical line, then what happened and what
    to do, then the technical line at the bottom. A message with nothing technical in it is returned unchanged."""
    if not isinstance(text, str) or "What to do:" in text:
        return text
    lines = text.split("\n")
    tech_i = [i for i, l in enumerate(lines) if explain(l)[0]]
    if not tech_i:
        return text
    plain, _t = explain(lines[tech_i[0]])
    tech = [lines[i].strip() for i in tech_i]
    keep = []
    for i, l in enumerate(lines):
        if i in tech_i:
            # "The file could not be read: [Errno 13] ..." on one line: keep the person's part, drop the technical part
            m = re.match(r"^(.*?\S)\s*[:(]\s*(\[|\w+Error|Errno|WinError|No such|Permission|Expecting|HTTP|<urlopen|timed out)", l)
            if m and len(m.group(1)) > 8:
                keep.append(m.group(1).rstrip(" :(") + ".")
        else:
            keep.append(l)
    head = "\n".join(keep).strip() or "That did not work."
    if head.endswith(":"):
        head = head[:-1].rstrip() + "."
    return "%s\n\nWhat to do: %s\n\nTechnical detail (only needed for a bug report): %s" % (head, plain, " / ".join(tech))


def install(QMessageBox):
    """Make every QMessageBox.warning / critical / information box use plain words. Safe to call more than once."""
    for name in ("warning", "critical", "information"):
        orig = getattr(QMessageBox, name)
        if getattr(orig, "_plain", False):
            continue

        def wrapped(*a, _orig=orig, **k):
            a = list(a)
            try:
                if len(a) >= 3 and isinstance(a[2], str):
                    a[2] = rewrite(a[2])
                elif isinstance(k.get("text"), str):
                    k["text"] = rewrite(k["text"])
            except Exception:
                pass
            return _orig(*a, **k)
        wrapped._plain = True
        setattr(QMessageBox, name, staticmethod(wrapped))


_LAST = [0.0]


def on_uncaught(exc_value, app=None):
    """An error nobody caught: say so quietly in the status bar (never a pop-up, so a repeating error cannot flood the screen)."""
    now = time.time()
    if now - _LAST[0] < 15:
        return
    _LAST[0] = now
    try:
        from PySide6.QtWidgets import QApplication, QMainWindow
        app = app or QApplication.instance()
        win = app.activeWindow() if app else None
        if not isinstance(win, QMainWindow):
            win = next((w for w in (app.topLevelWidgets() if app else []) if isinstance(w, QMainWindow) and w.isVisible()), None)
        if win is None:
            return
        plain, _t = explain("%s: %s" % (type(exc_value).__name__, exc_value))
        msg = "Something went wrong with that and it was stopped; your work is safe. "
        msg += (plain + " " if plain else "") + "If it keeps happening: File > Report a bug."
        win.statusBar().showMessage(msg, 20000)
    except Exception:
        pass
