"""Detail research (work in progress): a typed detail request -> the offline AI (Gemma) + the internet + your library -> a detail drawing spec.

No Claude key or credit is used. The program searches the web and your library, hands the best pieces to Gemma, and Gemma only writes the notes and the
figures it can read in those pieces. The drawing itself is built by the program from a template (cavity wall first), so the geometry is always valid.
Nothing here needs Qt, so it can be tested without a window.
"""
import json
import math
import re

import detail_generator as gen

DEFAULT_LEAF = 110
FOOT_W, FOOT_T = 600, 300          # strip footing, mm (single storey unless the request says otherwise)
WALL_H = 1500
NOTE_LIMIT = 230


def is_cavity_wall(request):
    return bool(re.search(r"(?i)\bcavity\b", request or "") and re.search(r"(?i)\bwall\b", request or ""))


def parse_cavity(request):
    """The sizes in the words: overall thickness and insulation thickness (mm). '60 mil' and '60 mm' both mean millimetres."""
    t = (request or "").lower().replace(",", " ")
    ins = 0
    m = re.search(r"(\d{2,3})\s*(?:mm|mil|millimet\w*)?\s*(?:thick\s*)?(?:of\s+)?(?:insulation|insulated|isotherm|kingspan|eps|xps|pir|rockwool)", t)
    if m:
        ins = int(m.group(1))
    elif re.search(r"(?:insulation|insulated)\D{0,20}(\d{2,3})\s*(?:mm|mil)", t):
        ins = int(re.search(r"(?:insulation|insulated)\D{0,20}(\d{2,3})\s*(?:mm|mil)", t).group(1))
    total = 0
    m = re.search(r"(\d{3})\s*(?:mm|mil)?\s*(?:thick\s*)?cavity\s*wall", t) or re.search(r"cavity\s*wall\D{0,12}(\d{3})\s*(?:mm|mil)", t)
    if m:
        total = int(m.group(1))
    leaf = DEFAULT_LEAF
    if re.search(r"(?i)\b(?:190|140)\s*(?:mm\s*)?(?:block|inner)", t):
        leaf = 140 if "140" in t else 190
    return {"total": total, "ins": ins, "leaf_in": leaf}


def cavity_dims(p):
    """Sizes that add up: (outer leaf, cavity, inner leaf, insulation, overall)."""
    lo, li = DEFAULT_LEAF, int(p.get("leaf_in") or DEFAULT_LEAF)
    ins = max(0, int(p.get("ins") or 0))
    total = int(p.get("total") or 0)
    cav = total - lo - li if total else 0
    if cav <= 0:
        cav = max(50, ins)
    if ins > cav:
        cav = ins
    return lo, cav, li, ins, lo + cav + li


def default_notes(lo, cav, li, ins, T):
    air = cav - ins
    wall = "Cavity wall %d mm overall: %d mm face brick outer leaf, %d mm %s, %d mm inner leaf" % (T, lo, cav if not ins else cav, "cavity" if not ins else "cavity with %d mm insulation%s" % (ins, " (full fill)" if air <= 0 else " and a %d mm air gap" % air), li)
    n = {
        "brick": (wall + ". Wall ties every 600 mm horizontally, 450 mm vertically (SANS 10400-K).")[:NOTE_LIMIT],
        "dpm": "DPC lapped and sealed 150 mm min. above finished ground, continuous with the DPM under the slab (SANS 10400-K, SANS 952).",
        "concrete": "Concrete strip footing %d x %d mm to Eng. design, min. 25 MPa, on firm natural ground (SANS 10400-H, SANS 10100-1)." % (FOOT_W, FOOT_T),
        "block": "Concrete blockwork below DPC, cavity filled with concrete to ground level (SANS 10400-K).",
        "ground": "Compacted hardcore in 150 mm layers under the slab, min. 95% Mod. AASHTO (SANS 10400-J).",
        "plaster": "15 mm plaster and paint to inside face.",
    }
    if ins:
        n["insulation"] = "%d mm rigid insulation against the inner leaf, joints tight, held by the wall ties. Check R-value vs SANS 10400-XA for the climatic zone." % ins
    return n


def cavity_spec(request, p=None, notes=None, assumptions=None):
    """A clean drawing spec for a cavity wall on a strip footing, built from sizes (always valid geometry)."""
    p = p or parse_cavity(request)
    lo, cav, li, ins, T = cavity_dims(p)
    fw = max(FOOT_W, int(math.ceil((T + 300) / 50.0) * 50))
    fx0, fx1 = T / 2.0 - fw / 2.0, T / 2.0 + fw / 2.0
    fy0, fy1 = -750 - FOOT_T, -750
    xl, xr = fx0 - 400, T + 1030
    H = WALL_H
    sh = [
        {"material": "ground", "pts": [[xl, fy0], [fx0, fy0], [fx0, fy1], [0, fy1], [0, -150], [xl, -150]]},
        {"material": "ground", "pts": [[fx1, fy0], [xr, fy0], [xr, -150], [T, -150], [T, fy1], [fx1, fy1]]},
        {"material": "concrete", "pts": [[fx0, fy0], [fx1, fy0], [fx1, fy1], [fx0, fy1]]},
        {"material": "block", "pts": [[0, fy1], [T, fy1], [T, -150], [0, -150]]},
        {"material": "brick", "pts": [[0, -150], [lo, -150], [lo, H], [0, H]]},
        {"material": "brick", "pts": [[lo + cav, -150], [T, -150], [T, H], [lo + cav, H]]},
        {"material": "dpm", "pts": [[0, -150], [T, -150], [T, -146], [0, -146]]},
        {"material": "concrete", "pts": [[T, -150], [xr, -150], [xr, 20], [T, 20]]},
        {"material": "plaster", "pts": [[T, 20], [T + 15, 20], [T + 15, H], [T, H]]},
    ]
    if ins:
        sh.append({"material": "insulation", "pts": [[lo + cav - ins, -150], [lo + cav, -150], [lo + cav, H], [lo + cav - ins, H]]})
    nn = default_notes(lo, cav, li, ins, T)
    for k, v in (notes or {}).items():
        if k in nn and isinstance(v, str) and 20 <= len(" ".join(v.split())) <= NOTE_LIMIT + 70:
            nn[k] = " ".join(v.split())
    ass = list(assumptions or [])
    if not re.search(r"\d{3}\s*(?:mm|mil)?\s*(?:thick\s*)?cavity", (request or "").lower()):
        ass.insert(0, "Overall thickness %d mm worked out from the leaves and cavity." % T)
    ass.append("Footing %d x %d mm, founding 750 mm, wall to %d mm above FFL: example sizes, Engineer to confirm." % (fw, FOOT_T, H))
    return gen.clean_spec({"title": "Cavity wall %d mm%s" % (T, (" with %d mm insulation" % ins) if ins else ""), "shapes": sh, "notes": nn, "assumptions": ass[:5]})


NOTES_SYSTEM = (
    "You write the callout notes for a South African construction detail (a wall section). Use ONLY the facts given and the research extracts. "
    "Reply with ONE JSON object and nothing else: {\"notes\": {\"brick\": \"...\", \"insulation\": \"...\", \"dpm\": \"...\", \"concrete\": \"...\", \"block\": \"...\", \"ground\": \"...\", \"plaster\": \"...\"}, "
    "\"assumptions\": [\"...\"]}. Each note is 1 to 2 short sentences, at most 200 characters, spec voice, millimetres, and uses the exact sizes given. "
    "Mention a SANS clause or a figure only if it is written in the research extracts; otherwise leave it out. Do not invent engineer's values: write 'to Eng. design'. "
    "assumptions: at most 3 short sentences naming what the research could not confirm (for example the insulation R-value for the climatic zone).")


def queries(request):
    base = re.sub(r"\s+", " ", (request or "").strip())[:90]
    q = [base + " detail South Africa"]
    if is_cavity_wall(request):
        q += ["cavity wall insulation wall ties DPC weep holes South Africa SANS 10400-K", "SANS 10400-XA walls insulation R-value cavity wall South Africa"]
    else:
        q += [base + " SANS 10400 specification"]
    return q


def research(request, folder=None, progress=None, web=True):
    """-> (text, sources): the library pieces and the best web pages for the request, a bit under 7000 characters in all."""
    say = progress or (lambda t: None)
    parts, srcs = [], []
    if folder:
        try:
            import library as LIB
            if LIB.files(folder):
                say("Searching your library...")
                try:
                    LIB.index(folder)
                except Exception:
                    pass
                txt, s = LIB.context(folder, "cavity wall insulation DPC wall ties " + request if is_cavity_wall(request) else request, n=4, maxc=2800)
                if txt:
                    parts.append("YOUR LIBRARY:\n" + txt)
                    srcs += list(s)
        except Exception:
            pass
    if web:
        try:
            import websearch as WS
            seen = set()
            for q in queries(request)[:3]:
                say("Searching the internet for: %s ..." % q)
                try:
                    pages = WS.gather(q, pages=2, per_page=1800)
                except Exception:
                    pages = []
                for p in pages:
                    if p["url"] in seen or not p.get("text"):
                        continue
                    seen.add(p["url"])
                    parts.append("WEB PAGE: %s (%s)\n%s" % (p["title"], p["url"], p["text"][:1800]))
                    srcs.append(p["url"])
                if len(seen) >= 4:
                    break
        except Exception:
            pass
    return "\n\n".join(parts)[:7000], srcs


def parse_notes(text):
    try:
        d = gen.parse_reply(text)
    except Exception:
        return {}, []
    nt = d.get("notes") if isinstance(d.get("notes"), dict) else {}
    ass = [str(a) for a in d.get("assumptions") or [] if isinstance(a, str)]
    return {str(k).lower(): v for k, v in nt.items()}, ass


def generate(request, folder=None, progress=None, chat=None, web=True):
    """request words -> (clean spec, problems). Gemma (chat) writes the notes from the research; the program draws. Returns the spec with 'Sources' added."""
    say = progress or (lambda t: None)
    if chat is None:
        import local_ai
        chat = local_ai.chat
    if not is_cavity_wall(request):
        raise gen.GenError("This first version (work in progress) draws cavity walls only. Try for example: 280 cavity wall with 60 mm insulation to South African standards.")
    p = parse_cavity(request)
    lo, cav, li, ins, T = cavity_dims(p)
    text, srcs = research(request, folder, say, web)
    notes, ass = {}, []
    if True:
        say("Gemma is reading what was found...")
        facts = ("Request: %s\nDrawn: outer leaf %d mm face brick; cavity %d mm; insulation %d mm; inner leaf %d mm; overall %d mm; strip footing %d x %d mm; DPC 150 mm above ground.\n\nRESEARCH:\n%s"
                 % (request, lo, cav, ins, li, T, FOOT_W, FOOT_T, text or "(nothing was found: write the notes from the facts given only)"))
        for attempt in range(2):
            try:
                notes, ass = parse_notes(chat(NOTES_SYSTEM, facts[:9500], max_tokens=900, temperature=0.1))
            except Exception as ex:
                if "not set up" in str(ex):
                    raise gen.GenError("The offline AI is not set up yet (Models > Offline AI). The drawing needs it to write the notes.")
                notes, ass = {}, []
            if notes:
                break
    spec, problems = cavity_spec(request, p, notes, ass)
    spec["assumptions"] = (spec["assumptions"][:4] + ["Sources: " + ("; ".join(srcs[:4]) if srcs else "none found (library and web gave nothing), notes are the program's defaults")])
    if not notes:
        problems.append("Gemma's notes could not be read: standard notes were used")
    return spec, problems
