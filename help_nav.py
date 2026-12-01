"""'Take me to Costing', 'where is SANS XA', 'open the colours': the guide goes there. Works without the internet."""
import re

# alias words -> ("tab", tab-name-prefix, label) or ("act", method name, label)
TARGETS = [
    (("mail", "email", "emails", "e-mail", "inbox", "gmail", "epos"), ("tab", "Mail", "Mail")),
    (("projects", "project board", "board", "tasks", "kanban", "to do", "taakbord"), ("tab", "Projects", "Projects")),
    (("drawing register", "register", "issue drawings", "tekeningregister"), ("tab", "Drawing register", "Drawing register")),
    (("orders", "order", "bestellings"), ("tab", "Orders", "Orders")),
    (("invoicing", "invoice", "invoices", "faktuur", "fakture"), ("tab", "Invoicing", "Invoicing")),
    (("detail tool", "details", "detail", "detail notes", "detailmakker", "construction detail"), ("tab", "Detail tool", "Detail tool")),
    (("costing", "cost", "costs", "budget", "fixtures", "kostes"), ("tab", "Costing", "Costing")),
    (("sans xa", "sans 10400-xa", "10400-xa", "xa", "energy", "energy xa", "energy (xa)", "sans 204", "energie", "rational design"), ("tab", "Energy (XA)", "Energy (XA)")),
    (("light and ventilation", "light & ventilation", "light ventilation", "ventilation", "10400-o", "sans 10400-o", "sans o", "lv", "natural light", "windows and doors"), ("tab", "Light", "Light & Ventilation")),
    (("coverage", "far", "floor area ratio", "coverage and far", "coverage & far", "bulk", "dekking"), ("tab", "Coverage", "Coverage & FAR")),
    (("sans",), ("tab", "SANS", "SANS (Light & Ventilation, Energy XA, Coverage & FAR)")),
    (("area schedule", "areas", "unit mix", "areaskedule"), ("tab", "Area schedule", "Area schedule")),
    (("building lines", "building line", "boulyne", "setbacks", "the stand"), ("tab", "Building lines", "Building lines")),
    (("house placing", "placing", "siting"), ("tab", "House placing", "House placing")),
    (("sdp", "sdp creator", "site development plan", "parking bays"), ("tab", "SDP Creator", "SDP Creator")),
    (("site and areas", "site", "site plan"), ("tab", "Site and areas", "Site and areas")),
    (("guidelines", "guidelines review", "estate guidelines", "council checklist", "riglyne"), ("tab", "Guidelines review", "Guidelines review")),
    (("home", "start", "start screen", "home screen", "main screen", "tuis"), ("tab", "Start", "the start screen")),
    (("colours", "colors", "colour", "color", "theme", "appearance", "icons", "icon colours", "look", "kleure", "make it yours"), ("act", "colours_dialog", "Appearance > Colours")),
    (("simple view", "advanced settings", "more settings", "technical settings", "hide settings", "show all settings", "easy mode", "beginner mode"), ("act", "toggle_simple_view", "Simple view (switched)")),
    (("release notes", "what is new", "what's new", "changes", "version history", "nuut"), ("act", "show_release_notes", "File > Release notes")),
    (("online mode", "api key", "online", "ai key", "settings"), ("act", "online_settings", "Tools > Online mode (API key)")),
    (("update", "updates", "check for updates", "new version", "opdatering"), ("act", "check_for_update", "File > Check for updates now")),
    (("bug", "report a bug", "feedback", "feature request", "foutverslag"), ("act", "send_feedback", "File > Report a bug or request a feature")),
]
_VERB = re.compile(r"^\s*(?:please\s+)?(?:take me to|bring me to|go to|goto|open up|open|show me where|show me|show|navigate to|jump to|switch to|i want to (?:do|use|open|go to)|i want|let me (?:do|use|open)|let's do|where(?:'s| is| are| can i find| do i find)|where do i (?:find|go for|open)|how do i (?:get to|find|open|go to)|find|waar is|neem my na|gaan na|maak oop|wys my|ek wil)\s+(?:the\s+|my\s+|die\s+)?(?:tool\s+|tab\s+|page\s+)?", re.I)


def _norm(s):
    return re.sub(r"\s+", " ", re.sub(r"[?!.,;:]+", " ", s.lower().replace("&", " and ").replace("’", "'"))).strip()


def resolve(q):
    """(target, rest) when the text is a request to go somewhere; None otherwise."""
    raw = q.strip()
    m = _VERB.match(raw)
    body = _norm(raw[m.end():] if m else raw)
    body = re.sub(r"^(?:the |my |a )", "", body)
    body = re.sub(r"\s+(?:tool|tab|page|section|screen)$", "", body).strip()
    if not body or len(body.split()) > 5:
        return None
    if not m and len(body.split()) > 3:
        return None
    best = None
    for aliases, tgt in TARGETS:
        for a in aliases:
            an = _norm(a)
            if body == an or (m and re.search(r"(?<![a-z0-9])%s(?![a-z0-9])" % re.escape(an), body)):
                if best is None or len(an) > best[0]:
                    best = (len(an), tgt)
    return best[1] if best else None


def go(win, tgt):
    """Do it. Returns the sentence to show."""
    kind, key, label = tgt
    try:
        if kind == "tab":
            i = win._tab_index(key) if key != "Start" else win.launcher_idx[0]
            win.main_tabs.setCurrentIndex(i)
            return "Taking you to %s." % label
        getattr(win, key)()
        return "Opening %s." % label
    except Exception as e:
        return "I could not open %s (%s)." % (label, e)


_STOP = {"the", "a", "an", "my", "to", "of", "in", "on", "for", "and", "me", "please", "tool", "tab", "page", "screen", "section", "go", "open", "take", "show", "want", "i", "us"}


def _words(s):
    return [w for w in re.findall(r"[a-z0-9]{2,}", _norm(s)) if w not in _STOP]


def dynamic(win, q):
    """(label, function) of the tab, sub-tab or menu command that best fits the words ('the colours of the register', 'orders sent'), or None.
    It reads the program's own list (the same one Ctrl+K searches), so every tab and command can be reached, also ones added later."""
    raw = q.strip()
    m = _VERB.match(raw)
    if not m:
        return None
    body = _words(raw[m.end():])
    if not body or len(body) > 6:
        return None
    try:
        cmds = win.command_list()
    except Exception:
        return None
    best = None
    for label, fn, _sc in cmds:
        lw = set(_words(label))
        if not lw:
            continue
        hit = [w for w in body if w in lw or any(len(w) > 3 and len(x) > 3 and (w.startswith(x[:5]) or x.startswith(w[:5])) for x in lw)]
        if len(hit) < len(body):
            continue
        score = (len(hit), -len(lw))
        if best is None or score > best[0]:
            best = (score, label.replace("\u203A", ">").replace("  ", " "), fn)
    return (best[1], best[2]) if best else None


def go_dynamic(found):
    label, fn = found
    try:
        fn()
        return "Taking you to %s." % label.replace("Go to >", "").strip()
    except Exception as e:
        return "I could not open %s (%s)." % (label, e)
