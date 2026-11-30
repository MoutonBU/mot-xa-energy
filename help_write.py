"""Writing help that works without the internet.

* humanize(): takes the stock phrases and punctuation habits of AI-written text out of an email (rules, not a model).
* translate(): English <-> Afrikaans for the standard wording of business emails (greetings, thanks, attachments, meetings, quotes, drawings, payments).
  Sentences it does not fully know are left exactly as written and counted, so nothing is guessed; Claude (Online mode) translates the rest."""
import re

# ------------------------------------------------------------------ less like AI
_SWAPS = [
    (r"\bI hope (this|that) (email|message|note) finds you well[.,!]?\s*", ""),
    (r"\bI hope you(?:'re| are) (?:doing )?well[.,!]?\s*", ""),
    (r"\bI trust (this|that) (email|message) finds you well[.,!]?\s*", ""),
    (r"\bI wanted to (?:reach out|touch base|follow up) (?:to|and|regarding|about)\b", "I am writing about"),
    (r"\bI(?:'m| am) reaching out (?:to|regarding|about)\b", "I am writing about"),
    (r"\bI am writing to (?:inform|let) you (?:know )?(?:that )?", "Just to let you know, "),
    (r"\bPlease (?:do not|don't) hesitate to (?:reach out|contact me|get in touch)", "Let me know"),
    (r"\bFeel free to (?:reach out|contact me|get in touch)", "Let me know"),
    (r"\bAt your earliest convenience\b", "when you can"),
    (r"\bRest assured,? ", ""),
    (r"\bIt(?:'s| is) (?:important|worth) (?:to note|noting) that ", ""),
    (r"\bIt should be noted that ", ""),
    (r"\bI would like to take this opportunity to\b", "I want to"),
    (r"\bI am (?:delighted|thrilled|excited|pleased) to\b", "I am glad to"),
    (r"\bCertainly[!,.]\s*", ""),
    (r"\bAbsolutely[!,.]\s*", ""),
    (r"\bOf course[!,.]\s*", ""),
    (r"\bGreat question[!,.]?\s*", ""),
    (r"\bI hope this helps[.!]?\s*", ""),
    (r"\bDon't hesitate\b", "Feel free"),
    (r"\bin order to\b", "to"),
    (r"\bdue to the fact that\b", "because"),
    (r"\bin the event that\b", "if"),
    (r"\bat this point in time\b", "now"),
    (r"\bwith regard(?:s)? to\b", "about"),
    (r"\bprior to\b", "before"),
    (r"\bsubsequent to\b", "after"),
    (r"\bfurthermore,?\s*", "Also, "),
    (r"\bmoreover,?\s*", "Also, "),
    (r"\badditionally,?\s*", "Also, "),
    (r"\bin conclusion,?\s*", ""),
    (r"\bto summarize,?\s*", ""),
    (r"\bkindly\b", "please"),
    (r"\butili[sz]e\b", "use"),
    (r"\bleverag(?:e|ing)\b", "use"),
    (r"\bdelve into\b", "look at"),
    (r"\bdelving into\b", "looking at"),
    (r"\bseamless(?:ly)?\b", "smooth"),
    (r"\brobust\b", "solid"),
    (r"\bcomprehensive\b", "full"),
    (r"\bensure\b", "make sure"),
    (r"\bfacilitate\b", "help with"),
    (r"\bcommence\b", "start"),
    (r"\bassist(?:ance)?\b", "help"),
    (r"\bnumerous\b", "many"),
    (r"\bendeavou?r\b", "try"),
    (r"\bregarding\b", "about"),
    (r"\bplethora of\b", "lot of"),
    (r"\bmyriad of\b", "many"),
    (r"\bgame[- ]changer\b", "big change"),
    (r"\bin today's (?:fast-paced |digital )?world,?\s*", ""),
]


def humanize(text):
    """The same email with AI-sounding phrases, long dashes, curly quotes and stacked exclamation marks taken out."""
    t = text
    for pat, rep in _SWAPS:
        t = re.sub(pat, lambda m, rep=rep: rep if not (rep and m.group(0)[:1].isupper() and rep[:1].islower()) else rep[:1].upper() + rep[1:], t, flags=re.I)
    t = t.replace("\u2014", ", ").replace(" \u2013 ", ", ").replace("\u2013", "-").replace(" -- ", ", ")
    t = t.replace("\u2018", "'").replace("\u2019", "'").replace("\u201c", '"').replace("\u201d", '"').replace("\u2026", "...")
    t = re.sub(r"!{2,}", "!", t)
    t = re.sub(r"(?<=[a-z])!(?=\s+[A-Z])", ".", t)                 # a calm full stop between sentences
    t = re.sub(r"[ \t]+,", ",", t)
    t = re.sub(r",\s*,", ",", t)
    t = re.sub(r"[ \t]{2,}", " ", t)
    t = re.sub(r"\n{3,}", "\n\n", t)
    t = re.sub(r"(^|[.!?]\s+|\n)([a-z])", lambda m: m.group(1) + m.group(2).upper(), t)
    t = re.sub(r"^Also,\s+", "", t.strip())
    return t[:1].upper() + t[1:]


# ------------------------------------------------------------------ English <-> Afrikaans
# whole sentences / stock phrases, lower-case, no end punctuation
_PH = [
    ("good morning", "goeie môre"), ("good afternoon", "goeie middag"), ("good evening", "goeie naand"), ("hello", "hallo"), ("hi", "hallo"),
    ("dear sir or madam", "geagte meneer/mevrou"), ("to whom it may concern", "aan wie dit mag aangaan"),
    ("thank you", "dankie"), ("thanks", "dankie"), ("thank you very much", "baie dankie"), ("many thanks", "baie dankie"),
    ("thank you for your email", "dankie vir jou e-pos"), ("thank you for your quick response", "dankie vir jou vinnige antwoord"),
    ("thank you for your help", "dankie vir jou hulp"), ("thank you for your patience", "dankie vir jou geduld"),
    ("thank you for the information", "dankie vir die inligting"), ("thank you for your feedback", "dankie vir jou terugvoer"),
    ("thank you for your order", "dankie vir jou bestelling"), ("thank you for your payment", "dankie vir jou betaling"),
    ("thank you for your time", "dankie vir jou tyd"), ("thank you for letting me know", "dankie dat jy my laat weet het"),
    ("please find attached", "sien asseblief aangeheg"), ("please see attached", "sien asseblief aangeheg"),
    ("please find the drawings attached", "sien asseblief die tekeninge aangeheg"), ("please find the quote attached", "sien asseblief die kwotasie aangeheg"),
    ("please find the invoice attached", "sien asseblief die faktuur aangeheg"), ("please find the plans attached", "sien asseblief die planne aangeheg"),
    ("see attached", "sien aangeheg"), ("attached is the quote", "aangeheg is die kwotasie"), ("attached are the drawings", "aangeheg is die tekeninge"),
    ("i have attached the drawings", "ek het die tekeninge aangeheg"), ("i have attached the quote", "ek het die kwotasie aangeheg"),
    ("i have attached the invoice", "ek het die faktuur aangeheg"), ("i have attached the plans", "ek het die planne aangeheg"),
    ("let me know if you have any questions", "laat weet my as jy enige vrae het"), ("let me know if you need anything else", "laat weet my as jy enigiets anders nodig het"),
    ("let me know", "laat weet my"), ("please let me know", "laat weet my asseblief"), ("please confirm", "bevestig asseblief"),
    ("please confirm receipt", "bevestig asseblief ontvangs"), ("please reply", "antwoord asseblief"), ("please call me", "bel my asseblief"),
    ("please send me the drawings", "stuur my asseblief die tekeninge"), ("please send me the quote", "stuur my asseblief die kwotasie"),
    ("please send me the invoice", "stuur my asseblief die faktuur"), ("please send me the plans", "stuur my asseblief die planne"),
    ("i will get back to you", "ek sal terugkom na jou"), ("i will get back to you shortly", "ek sal binnekort terugkom na jou"),
    ("i will send it tomorrow", "ek sal dit môre stuur"), ("i will send it today", "ek sal dit vandag stuur"), ("i will send it this week", "ek sal dit hierdie week stuur"),
    ("i will call you", "ek sal jou bel"), ("i will phone you", "ek sal jou bel"), ("i will be in touch", "ek sal kontak maak"),
    ("looking forward to hearing from you", "ek sien uit daarna om van jou te hoor"), ("i look forward to your reply", "ek sien uit na jou antwoord"),
    ("looking forward to it", "ek sien daarna uit"), ("i look forward to meeting you", "ek sien daarna uit om jou te ontmoet"),
    ("best regards", "vriendelike groete"), ("kind regards", "vriendelike groete"), ("regards", "groete"), ("warm regards", "hartlike groete"), ("yours sincerely", "die uwe"),
    ("yours faithfully", "die uwe"), ("have a good day", "geniet jou dag"), ("have a great day", "geniet jou dag"), ("have a nice weekend", "geniet die naweek"),
    ("have a great weekend", "geniet die naweek"), ("talk soon", "praat binnekort"),
    ("i hope you are well", "ek hoop dit gaan goed met jou"), ("i hope you are doing well", "ek hoop dit gaan goed met jou"), ("how are you", "hoe gaan dit met jou"),
    ("sorry for the delay", "jammer vir die vertraging"), ("apologies for the delay", "verskoon die vertraging"), ("sorry for the late reply", "jammer vir die laat antwoord"),
    ("i apologise for the inconvenience", "ek vra om verskoning vir die ongerief"), ("sorry for the inconvenience", "jammer vir die ongerief"),
    ("no problem", "geen probleem nie"), ("that is fine", "dit is reg"), ("that works for me", "dit werk vir my"), ("sounds good", "dit klink goed"),
    ("yes please", "ja asseblief"), ("no thank you", "nee dankie"), ("okay", "oukei"), ("ok", "oukei"), ("noted", "genoteer"), ("understood", "verstaan"),
    ("i agree", "ek stem saam"), ("i confirm", "ek bevestig"), ("confirmed", "bevestig"), ("received", "ontvang"), ("i have received it", "ek het dit ontvang"),
    ("i have received your email", "ek het jou e-pos ontvang"), ("we have received your email", "ons het jou e-pos ontvang"),
    ("is this correct", "is dit korrek"), ("is that correct", "is dit korrek"), ("is that okay", "is dit oukei"), ("is that ok", "is dit oukei"),
    ("can we meet", "kan ons ontmoet"), ("can we meet tomorrow", "kan ons môre ontmoet"), ("when are you available", "wanneer is jy beskikbaar"),
    ("are you available", "is jy beskikbaar"), ("i am available", "ek is beskikbaar"), ("i am not available", "ek is nie beskikbaar nie"),
    ("the meeting is confirmed", "die vergadering is bevestig"), ("the meeting is on", "die vergadering is op"),
    ("the quote is valid for 30 days", "die kwotasie is 30 dae geldig"), ("the quote is valid for 60 days", "die kwotasie is 60 dae geldig"),
    ("payment is due within 30 days", "betaling is binne 30 dae verskuldig"), ("payment is due on receipt", "betaling is verskuldig met ontvangs"),
    ("the invoice is attached", "die faktuur is aangeheg"), ("the drawings are attached", "die tekeninge is aangeheg"), ("the quote is attached", "die kwotasie is aangeheg"),
    ("the plans are attached", "die planne is aangeheg"), ("the plans have been submitted", "die planne is ingedien"),
    ("the plans have been approved", "die planne is goedgekeur"), ("the plans were submitted to the council", "die planne is by die munisipaliteit ingedien"),
    ("we are waiting for council approval", "ons wag vir munisipale goedkeuring"), ("we are waiting for your reply", "ons wag vir jou antwoord"),
    ("i am waiting for your reply", "ek wag vir jou antwoord"), ("please check the attached drawings", "kyk asseblief na die aangehegte tekeninge"),
    ("please check and confirm", "kontroleer en bevestig asseblief"), ("please review", "hersien asseblief"), ("please review the drawings", "hersien asseblief die tekeninge"),
    ("i will update the drawings", "ek sal die tekeninge opdateer"), ("i have updated the drawings", "ek het die tekeninge opgedateer"),
    ("the drawings have been updated", "die tekeninge is opgedateer"), ("the revised drawings are attached", "die hersiene tekeninge is aangeheg"),
    ("please see the revised drawings", "sien asseblief die hersiene tekeninge"), ("i will visit the site", "ek sal die terrein besoek"),
    ("i will visit the site tomorrow", "ek sal die terrein môre besoek"), ("what is your budget", "wat is jou begroting"),
    ("what is the status", "wat is die stand van sake"), ("any update", "enige nuus"), ("any updates", "enige nuus"), ("any news", "enige nuus"),
    ("please send your account details", "stuur asseblief jou bankbesonderhede"), ("please send me your details", "stuur my asseblief jou besonderhede"),
    ("what time suits you", "watter tyd pas jou"), ("what day suits you", "watter dag pas jou"), ("see you then", "sien jou dan"), ("see you soon", "sien jou binnekort"),
    ("i am out of the office", "ek is uit die kantoor"), ("i will be back on monday", "ek is Maandag terug"),
]
# single words and short noun phrases that fill the templates below
_W = {
    "drawings": "tekeninge", "drawing": "tekening", "plans": "planne", "plan": "plan", "quote": "kwotasie", "quotation": "kwotasie", "invoice": "faktuur", "order": "bestelling",
    "orders": "bestellings", "payment": "betaling", "meeting": "vergadering", "email": "e-pos", "e-mail": "e-pos", "message": "boodskap", "call": "oproep", "site": "terrein",
    "visit": "besoek", "house": "huis", "project": "projek", "council": "munisipaliteit", "approval": "goedkeuring", "revision": "hersiening", "report": "verslag",
    "schedule": "skedule", "budget": "begroting", "deposit": "deposito", "account": "rekening", "details": "besonderhede", "information": "inligting", "photos": "foto's",
    "photo": "foto", "pictures": "foto's", "document": "dokument", "documents": "dokumente", "file": "lêer", "files": "lêers", "form": "vorm", "forms": "vorms",
    "contract": "kontrak", "certificate": "sertifikaat", "survey": "opmeting", "elevations": "aansigte", "sections": "snitte", "floor plan": "vloerplan", "site plan": "terreinplan",
    "monday": "Maandag", "tuesday": "Dinsdag", "wednesday": "Woensdag", "thursday": "Donderdag", "friday": "Vrydag", "saturday": "Saterdag", "sunday": "Sondag",
    "today": "vandag", "tomorrow": "môre", "yesterday": "gister", "next week": "volgende week", "this week": "hierdie week", "next month": "volgende maand",
    "january": "Januarie", "february": "Februarie", "march": "Maart", "april": "April", "may": "Mei", "june": "Junie", "july": "Julie", "august": "Augustus",
    "september": "September", "october": "Oktober", "november": "November", "december": "Desember",
    "the": "die", "my": "my", "your": "jou", "our": "ons", "this": "hierdie", "that": "daardie", "new": "nuwe", "latest": "nuutste", "final": "finale", "revised": "hersiene",
    "and": "en", "or": "of", "for": "vir", "of": "van", "on": "op", "at": "om", "in": "in", "to": "na", "with": "met",
}
# templates: (english pattern with {x}, afrikaans with {x}); {x} is a noun phrase made only of known words
_TPL = [
    ("thank you for the {x}", "dankie vir die {x}"), ("thank you for your {x}", "dankie vir jou {x}"), ("thanks for the {x}", "dankie vir die {x}"),
    ("please send me the {x}", "stuur my asseblief die {x}"), ("please send the {x}", "stuur asseblief die {x}"), ("please find the {x} attached", "sien asseblief die {x} aangeheg"),
    ("i have attached the {x}", "ek het die {x} aangeheg"), ("attached is the {x}", "aangeheg is die {x}"), ("attached are the {x}", "aangeheg is die {x}"),
    ("i will send the {x}", "ek sal die {x} stuur"), ("i will send you the {x}", "ek sal vir jou die {x} stuur"), ("i will send the {x} tomorrow", "ek sal die {x} môre stuur"),
    ("i will send the {x} today", "ek sal die {x} vandag stuur"), ("i will update the {x}", "ek sal die {x} opdateer"), ("i have updated the {x}", "ek het die {x} opgedateer"),
    ("please confirm the {x}", "bevestig asseblief die {x}"), ("please check the {x}", "kontroleer asseblief die {x}"), ("please review the {x}", "hersien asseblief die {x}"),
    ("the {x} is attached", "die {x} is aangeheg"), ("the {x} are attached", "die {x} is aangeheg"), ("i have received the {x}", "ek het die {x} ontvang"),
    ("did you receive the {x}", "het jy die {x} ontvang"), ("have you received the {x}", "het jy die {x} ontvang"), ("when can i get the {x}", "wanneer kan ek die {x} kry"),
    ("i need the {x}", "ek het die {x} nodig"), ("we need the {x}", "ons het die {x} nodig"), ("can you send me the {x}", "kan jy vir my die {x} stuur"),
    ("could you send me the {x}", "kan jy vir my die {x} stuur"), ("the {x} will be ready on {y}", "die {x} sal op {y} gereed wees"),
    ("the meeting is on {y}", "die vergadering is op {y}"), ("let us meet on {y}", "laat ons op {y} ontmoet"), ("i will see you on {y}", "ek sien jou op {y}"),
    ("i will call you on {y}", "ek sal jou op {y} bel"), ("i will visit the site on {y}", "ek sal die terrein op {y} besoek"),
]
_UNKNOWN = "\x00"


def _norm(s):
    return re.sub(r"\s+", " ", re.sub(r"[.!?,;:]+$", "", s.strip().lower().replace("\u2019", "'")))


def _phrase_map(rev):
    return {(b if rev else a): (a if rev else b) for a, b in _PH}


def _words(x, rev):
    """A noun phrase made only of known words, word for word; None when a word is unknown."""
    table = {(v.lower() if rev else k): (k if rev else v) for k, v in _W.items()}
    out = []
    parts = x.split()
    i = 0
    while i < len(parts):
        two = " ".join(parts[i:i + 2])
        if two in table:
            out.append(table[two])
            i += 2
            continue
        w = parts[i]
        if w not in table:
            return None
        out.append(table[w])
        i += 1
    return " ".join(out)


def _tpl_regex(pat):
    return re.compile("^" + re.escape(pat).replace(r"\{x\}", "(?P<x>[a-z' \\-]+?)").replace(r"\{y\}", "(?P<y>[a-z0-9' \\-]+?)").replace(r"\ ", " ") + "$")


def _sentence(s, rev, ph, tp):
    key = _norm(s)
    if not key:
        return s
    if key in ph:
        r = ph[key]
        return r[:1].upper() + r[1:]
    for rx, out in tp:
        m = rx.match(key)
        if m:
            g = m.groupdict()
            x = _words(g["x"], rev) if g.get("x") else ""
            y = _words(g["y"], rev) if g.get("y") else ""
            if x is None or y is None:
                continue
            r = out.format(x=x, y=y)
            return r[:1].upper() + r[1:]
    return None


_GREET_EN = {"hi": "Hallo", "hello": "Hallo", "dear": "Beste", "good morning": "Goeie m\u00f4re", "good afternoon": "Goeie middag", "good evening": "Goeie naand"}
_GREET_AF = {"hallo": "Hello", "beste": "Dear", "geagte": "Dear", "liewe": "Dear", "goeie m\u00f4re": "Good morning", "goeie middag": "Good afternoon", "goeie naand": "Good evening"}


def _greeting(s, rev):
    """'Hi Pieter,' / 'Good morning Pieter,' with the name kept as it is."""
    m = re.match(r"^(hi|hello|dear|hallo|beste|geagte|liewe|good morning|good afternoon|good evening|goeie m\u00f4re|goeie middag|goeie naand)\s+([A-Z][\w\-']+(?:\s+[A-Z][\w\-']+)?)\s*([,!:]?)$", s, re.I)
    if not m:
        return None
    table = _GREET_AF if rev else _GREET_EN
    g = table.get(m.group(1).lower())
    return "%s %s%s" % (g, m.group(2), m.group(3)) if g else None


def translate(text, to="af"):
    """(translated text, number of sentences that were not known and stay as written, number of sentences)."""
    rev = to == "en"
    ph = _phrase_map(rev)
    tp = [(_tpl_regex(b if rev else a), (a if rev else b)) for a, b in _TPL]
    out, left, total = [], 0, 0
    for line in text.split("\n"):
        if not line.strip():
            out.append(line)
            continue
        pieces = re.split(r"(?<=[.!?])\s+|\s*,\s+(?=(?:and|en|but|maar)\s)", line.strip())
        res = []
        for pc in pieces:
            if not pc.strip():
                continue
            total += 1
            punct = re.search(r"[.!?]+$", pc.strip())
            g = _greeting(pc.strip(), rev)
            if g:
                res.append(g)
                continue
            r = _sentence(re.sub(r"[.!?]+$", "", pc.strip()), rev, ph, tp)
            if r is None:
                left += 1
                res.append(pc.strip())
            else:
                res.append(r + (punct.group(0) if punct else ""))
        out.append(" ".join(res))
    return "\n".join(out), left, total
