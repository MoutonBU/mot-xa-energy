"""Offline help notes for the corner guide: (title, keywords, answer). Used first; Claude only when the user has switched Online on and no note matches."""
TOPICS = [
    ("Sending an email later", "schedule later send timer future date", "In a new email click Send later next to Send, pick a day and time. The program must be open then. See them under the Mail tab settings menu > Scheduled emails."),
    ("Spell check", "spell spelling afrikaans english dictionary word underline", "Misspelled words get a red wavy line, English and Afrikaans together. Right-click a word for suggestions or Add to dictionary. Mail settings menu can turn it off."),
    ("Signatures", "signature sign off footer", "In a new email use the signature list beside Add my signature. Edit changes or deletes the chosen one."),
    ("Moving an email to another account", "drag drop move account tab", "Drag an email from the list onto another account's tab at the top of Mail and let go."),
    ("Forwarded pictures", "forward picture image missing", "Forwards pull in the pictures of the original and earlier emails by themselves. If one is still missing, open the original email once and try again."),
    ("Changing colours", "colour color theme customize appearance accent icon look", "Open the Appearance menu > Colours. Pick accent and icon colours or a preset. Black, white and red stay as the base look; Reset puts everything back."),
    ("Project labels", "project label rule folder sort", "Mail settings menu > Project label. Make a rule (a word in the sender or subject) and matching emails get that project's label."),
    ("Attachments warning", "forgot attachment attached", "If your email says attached but nothing is attached, the program asks before sending."),
    ("Grammar helper", "grammar improve claude ai proofread fix", "In a new email press Improve with Claude. You review the changes and accept or cancel. It needs Online switched on with your own key in Settings."),
    ("Release notes", "update new version what changed restart", "File > Release notes shows what changed. After an update the program asks you to restart."),
    ("Online / AI key", "online key api claude openai settings", "Settings > Online: switch it on and paste your own API key. Signing in with a Claude account is not possible for other programs, so a key is used."),
]


def find(q, n=1):
    stop = {"what", "how", "the", "this", "that", "can", "does", "tool", "with", "from", "and", "for", "you", "your", "make", "new", "meaning", "life"}
    words = {w for w in __import__("re").findall(r"[a-zA-Z]{3,}", q.lower())} - stop
    scored = []
    for t, kw, a in TOPICS:
        k = set(kw.split()) | set(t.lower().split())
        s = len(words & k) + sum(1 for w in words if any(w in x or x in w for x in k if len(x) > 3)) * 0.3
        if s >= 1:
            scored.append((s, t, a))
    scored.sort(reverse=True)
    return [(t, a) for s, t, a in scored[:n]]


def all_text():
    return "\n".join("- %s: %s" % (t, a) for t, kw, a in TOPICS)
