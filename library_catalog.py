"""Starter library: free, official or openly published South African building documents, fetched onto THIS computer at run time.
Nothing here is bundled with the program. The paid standards (SANS 10400 parts incl. XA and O, SANS 204, the NHBRC Home Building Manual) are
copyright SABS / NHBRC and are not downloaded: add your own copies with 'Add files...'."""
import os
import re

import fastdl
import library as LIB

# (file name, title, url, kind)   kind: "pdf", "page" (web page saved as text) or "lawlib" (law library by-law: its PDF, else the text)
CATALOG = [
    ("NBR-Regulations-2008-Cape-Town-copy.pdf", "National Building Regulations (all parts, 2008 consolidation)",
     "https://resource.capetown.gov.za/documentcentre/Documents/Procedures,%20guidelines%20and%20regulations/NATIONAL%20BUILDING%20REGULATIONS%202008.pdf", "pdf"),
    ("NBR-Amendments-Western-Cape.pdf", "National Building Regulations - amendments (Western Cape copy)",
     "https://d7.westerncape.gov.za/sites/www.westerncape.gov.za/files/documents/2012/9/national_building_regulations.pdf", "pdf"),
    ("NBR-Act-103-of-1977-gazette.pdf", "National Building Regulations and Building Standards Act 103 of 1977 (gazette)",
     "https://www.gov.za/sites/default/files/gcis_document/201504/act-103-1977.pdf", "pdf"),
    ("NBR-Part-XA-notice-R711-2011.pdf", "Regulation XA Energy usage in buildings - Government Notice R711 of 2011",
     "https://www.gov.za/sites/default/files/gcis_document/201409/34586rg9585gon711.pdf", "pdf"),
    ("XA-guidance-how-to-comply.pdf", "Guidance on how to comply with Regulation XA",
     "https://solarthermalworld.org/wp-content/uploads/2015/01/sans_10400_xa_guide_south_africa.pdf", "pdf"),
    ("XA-developers-guide-Nedbank.pdf", "SANS 10400-XA: a developer's guide to compliance in home design",
     "https://personal.nedbank.co.za/content/dam/group/pdf/sustainability/11056-sans-guide-developer-2019.pdf", "pdf"),
    ("SANS-Form-guide-Cape-Town.pdf", "SANS 10400 Form 1 / Form 2 guide (City of Cape Town)",
     "https://resource.capetown.gov.za/documentcentre/Documents/Forms,%20notices,%20tariffs%20and%20lists/BDM%2016%20-%20SANS%20FORM%20GUIDE.pdf", "pdf"),
    ("Cape-Town-criteria-stipulated-provisions.pdf", "Criteria to ensure compliance with the stipulated provisions (City of Cape Town)",
     "https://resource.capetown.gov.za/documentcentre/Documents/Procedures,%20guidelines%20and%20regulations/CRITERIA_TO_ENSURE_COMPLIANCE_WITH_THE_STIPULATED_PROVISIONS.pdf", "pdf"),
    ("Green-Building-Guidelines-8-IEQ-Steve-Tshwete.pdf", "Green building guidelines 8: indoor environment, lighting and ventilation (SANS 10400-O summary)",
     "https://africa.iclei.org/wp-content/uploads/2020/02/Steve_Tshwete_Green_Building_Guidelines_8_IEQ.pdf", "pdf"),
    ("Part-O-Lighting-and-Ventilation-guide.txt", "Part O Lighting and ventilation: plain-language guide (sans10400.org.za)",
     "https://sans10400.org.za/lighting-and-ventilation", "page"),
    ("Part-T-Fire-Protection-guide.txt", "Part T Fire protection: plain-language guide (sans10400.org.za)",
     "https://sans10400.org.za/fire-protection/", "page"),
    ("NHBRC-Technical-Requirements-2014-draft.pdf", "NHBRC Technical Requirements 2014 (draft)",
     "https://sans10400.org.za/wp-content/uploads/2014/08/9_5-a-1.pdf", "pdf"),
    ("NHBRC-Technical-Requirements-explanatory-memo.pdf", "Explanatory memorandum on the NHBRC Technical Requirements revision",
     "https://sans10400.org.za/wp-content/uploads/2014/08/9_5-a-2.pdf", "pdf"),
    ("NHBRC-Home-Building-Manual-overview.pdf", "An overview of the NHBRC Home Building Manual",
     "https://sans10400.co.za/wp-content/uploads/2014/08/9_5-a-3.pdf", "pdf"),
    ("NHBRC-Notice-Home-Building-Manual-2015.pdf", "NHBRC notice: repeal and substitution of the Home Building Manual",
     "https://www.gov.za/sites/default/files/gcis_document/201506/38894bn127.pdf", "pdf"),
    ("NHBRC-Rules-2002-gazette.pdf", "NHBRC Rules under the Housing Consumers Protection Measures Act (gazette 2002)",
     "https://www.gov.za/sites/default/files/gcis_document/201409/23252b0.pdf", "pdf"),
    ("NHBRC-Enrolment-of-homes-checklist-2025.pdf", "NHBRC enrolment of homes checklist (2025)",
     "https://nhbrc.org.za/wp-content/uploads/2025/04/ENROLMENT-OF-HOMES-CHECKLIST_FINAL_250325.pdf", "pdf"),
    ("NHBRC-EF003-enrolment-form.pdf", "NHBRC residential unit enrolment form EF003",
     "https://www.nhbrc.org.za/wp-content/uploads/2025/09/Residential-Unit-Enrolment-Form-_-EF003.pdf", "pdf"),
    ("NHBRC-ABCs-of-IBTs.pdf", "NHBRC: the ABCs of innovative building technologies",
     "https://nhbrc.org.za/wp-content/uploads/2020/10/The-ABCs-of-IBTs-for-the-NHBRC-Website.pdf", "pdf"),
    ("Mossel-Bay-Integrated-Zoning-Scheme-By-Law-2018.pdf", "Mossel Bay Municipality Integrated Zoning Scheme By-Law (Provincial Gazette 7865)",
     "https://archive.opengazettes.org.za/archive/ZA-WC/2018/provincial-gazette-ZA-WC-no-7865-dated-2018-01-19.pdf", "pdf"),
]


# Zoning schemes and land-use by-laws: the metros and main towns. Every other municipality: use find_municipality() (the "Find by-laws" box).
ZONING = [
    ("Zoning-Cape-Town-Municipal-Planning-By-law-consolidated.pdf", "City of Cape Town Municipal Planning By-law, consolidated (includes the Development Management Scheme = zoning scheme)",
     "https://resource.capetown.gov.za/documentcentre/Documents/Bylaws%20and%20policies/Consolidated_MPBL.pdf", "pdf"),
    ("Zoning-Johannesburg-Land-Use-Scheme-2018-amended-2025.pdf", "City of Johannesburg Land Use Scheme 2018 (as amended 2025)",
     "https://joburg.org.za/documents_/Documents/LAND-USE-MANAGEMENT-SCHEME-2018/City-of-Johannesburg-Land-Use-Scheme-REVIEW%202025_Upload-1-July-2026.pdf", "pdf"),
    ("Zoning-eThekwini-Planning-and-Land-Use-Management-By-law.pdf", "eThekwini (Durban) Planning and Land Use Management By-law 2016",
     "https://www.durban.gov.za/uploads/0000/6/2025/08/10/planning-and-land-use-management-by-law.pdf", "pdf"),
    ("Zoning-eThekwini-Central-Sub-Scheme.pdf", "eThekwini Land Use Scheme: Central Sub-Scheme (2025 review)",
     "https://dag.durban.gov.za/uploads/0000/14/2025/10/17/centralsub-scheme-ver-17-reviewed-26-june-2025.pdf", "pdf"),
    ("Zoning-George-Integrated-Zoning-Scheme-2023-amended-2026.pdf", "George Integrated Zoning Scheme By-law 2023 (as amended 2026)",
     "https://www.george.gov.za/wp-content/uploads/2026/07/George-Integrated-Zoning-Scheme-Bylaw-2023-as-amended-2026.pdf", "pdf"),
    ("Zoning-Polokwane-Integrated-Land-Use-Scheme-2022.pdf", "Polokwane Integrated Land Use Scheme 2022",
     "https://www.polokwane.gov.za/wp-content/uploads/2024/05/Polokwane-Integrated-Land-Use-Scheme-2022_Scheme-Regulations.pdf", "pdf"),
    ("Zoning-Oudtshoorn-Land-Use-Planning-By-law-2016.pdf", "Oudtshoorn By-law on Municipal Land Use Planning",
     "https://www.saflii.org/za/gaz/ZAWCPrGaz/2016/114.pdf", "pdf"),
    ("Zoning-Mossel-Bay-Land-Use-Planning-By-law-2015.pdf", "Mossel Bay Standard By-law on Municipal Land Use Planning",
     "https://www.saflii.org/za/gaz/ZAWCPrGaz/2015/128.pdf", "pdf"),
    ("Zoning-Buffalo-City-SPLUM-By-law-2016.pdf", "Buffalo City Spatial Planning and Land Use Management By-law 2016",
     "https://media.lawlibrary.org.za/media/legislation/273182/source_file/217c20663fc15828/2016-spatial-planning-land-use-management.pdf", "pdf"),
    ("Zoning-Mbombela-SPLUM-By-law.pdf", "Mbombela By-law on Spatial Planning and Land Use Management",
     "https://www.mbombela.gov.za/mbombela%20by-law%20on%20spatial%20planning%20and%20land%20use%20management_.pdf", "pdf"),
    ("Zoning-Swartland-Municipal-Land-Use-Planning-By-law-2017.pdf", "Swartland Municipal Land Use Planning By-law 2017",
     "https://media.lawlibrary.org.za/media/legislation/273288/source_file/2ad9a74af5a6527b/municipal-land-use-planning-by-law-2017.pdf", "pdf"),
    ("Zoning-Hessequa-Zoning-Scheme-By-law-2018.txt", "Hessequa Zoning Scheme By-law 2018",
     "https://lawlibrary.org.za/akn/za-wc042/act/by-law/2018/zoning-scheme/eng@2018-11-15", "lawlib"),
    ("Zoning-Drakenstein-Zoning-Scheme-By-law-2018.txt", "Drakenstein Zoning Scheme By-law 2018",
     "https://lawlibrary.org.za/akn/za-wc023/act/by-law/2018/zoning-scheme/eng@2018-09-28", "lawlib"),
    ("Zoning-Cape-Agulhas-Zoning-Scheme-By-law-2022.txt", "Cape Agulhas Zoning Scheme By-law 2022",
     "https://lawlibrary.org.za/akn/za-wc033/act/by-law/2022/zoning-scheme", "lawlib"),
    ("Zoning-Bergrivier-Integrated-Zoning-Scheme-By-law-2016.txt", "Bergrivier Integrated Zoning Scheme By-law 2016",
     "https://lawlibrary.org.za/akn/za-wc013/act/by-law/2016/integrated-zoning-scheme/eng@2016-06-17", "lawlib"),
]
CATALOG += ZONING

_GOOD = re.compile(r"\.gov\.za|lawlibrary\.org\.za|saflii\.org|opengazettes|gazettes\.africa|openbylaws|laws\.africa|municipal|\.org\.za|\.co\.za", re.I)


def _lawlibrary(name):
    """Zoning schemes / land-use by-laws of a municipality from the free South African law library (lawlibrary.org.za). [(title, url)]"""
    import json
    import urllib.parse
    import urllib.request
    want = re.sub(r"(?i)\b(local|metropolitan|district|city of|municipality|municipal)\b", "", name).strip().lower()
    out, seen = [], set()
    for q in ("%s zoning scheme by-law" % name, "%s land use planning by-law" % name, "%s land use scheme" % name):
        url = "https://lawlibrary.org.za/search/api/documents/?search=" + urllib.parse.quote_plus(q)
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        h = json.loads(urllib.request.urlopen(req, timeout=30).read().decode("utf-8", "replace")).get("results_html", "")
        for card in h.split('data-document-id=')[1:]:
            m = re.search(r'href="(/akn/[^"#]+/act/by-law/[^"#]+)"', card)
            j = re.search(r'<span class="me-3">\s*<span>([^<]+)</span>', card)
            t = re.search(r'<h5 class="card-title">.*?>\s*(.*?)\s*</a>', card, re.S)
            if not (m and j and t) or m.group(1) in seen:
                continue
            jur = re.sub(r"(?i)\b(local|metropolitan|district|city of|municipality|municipal)\b", "", j.group(1)).strip().lower()
            title = re.sub(r"<[^>]+>|\s+", " ", t.group(1)).strip()
            if not want or (want not in jur and jur not in want):
                continue
            if not re.search(r"(?i)zoning|land use|planning|scheme|development management", title):
                continue
            seen.add(m.group(1))
            out.append(("%s: %s" % (j.group(1).strip(), title), "https://lawlibrary.org.za" + m.group(1)))
    return out


def _pdf_link(html):
    m = re.search(r'https://media\.lawlibrary\.org\.za/[^"\'\s<>]+?\.pdf', html or "")
    return m.group(0).replace("&amp;", "&") if m else ""


def _save_lawlibrary(url, title, tag, folder, cancel=None):
    """Save one law-library by-law: its PDF when the page links one, otherwise the page text. Returns the file name or ''."""
    import websearch
    base = re.sub(r"[^A-Za-z0-9]+", "-", url.split("/act/by-law/")[1])[:50]
    try:
        html = websearch._get(url, timeout=30)[0]
    except Exception:
        return ""
    pdf = _pdf_link(html)
    if pdf:
        dest = os.path.join(folder, "Zoning-%s-%s.pdf" % (tag, base))
        try:
            fastdl.download(pdf, dest, connections=4, cancel=cancel)
            with open(dest, "rb") as f:
                if f.read(5).startswith(b"%PDF"):
                    return os.path.basename(dest)
        except Exception:
            pass
        for p in (dest, dest + ".part", dest + ".state"):
            if os.path.exists(p):
                try:
                    os.remove(p)
                except OSError:
                    pass
    t = _get_page(url)
    if not t:
        return ""
    fn = "Zoning-%s-%s.txt" % (tag, base)
    with open(os.path.join(folder, fn), "w", encoding="utf-8") as f:
        f.write(title + "\n(Source: " + url + ")\n\n" + t)
    return fn


def find_municipality(name, folder, progress=None, cancel=None, how_many=4):
    """Find the zoning scheme / land-use by-laws of ANY South African municipality and save them in the library folder. Returns (saved file names, message)."""
    name = re.sub(r"\s+", " ", name).strip()
    if not name:
        return [], "Type the municipality or town name first."
    os.makedirs(folder, exist_ok=True)
    tag = re.sub(r"[^A-Za-z0-9]+", "-", name).strip("-")[:40]
    saved = []
    if progress:
        progress("Searching the South African law library for %s ..." % name, 0, 0)
    try:
        hits = _lawlibrary(name)
    except Exception as e:
        hits = []
        err = str(e)
    for title, url in hits[:how_many]:
        if cancel is not None and cancel.is_set():
            break
        if progress:
            progress("Downloading: " + title[:90], len(saved), how_many)
        fn = _save_lawlibrary(url, title, tag, folder, cancel)
        if fn:
            saved.append(fn)
    if not saved:
        # second source: a web search for a PDF
        import websearch
        try:
            for r in websearch.search("%s municipality zoning scheme by-law South Africa pdf" % name, 10):
                u = r["url"]
                if len(saved) >= 2 or not (u.lower().split("?")[0].endswith(".pdf") and re.search(name.split()[0], u + r.get("title", ""), re.I) and _GOOD.search(u)):
                    continue
                dest = os.path.join(folder, "Zoning-%s-%d.pdf" % (tag, len(saved) + 1))
                try:
                    fastdl.download(u, dest, connections=4, cancel=cancel)
                    with open(dest, "rb") as f:
                        if not f.read(5).startswith(b"%PDF"):
                            raise RuntimeError("not a PDF")
                    saved.append(os.path.basename(dest))
                except Exception:
                    for p in (dest, dest + ".part", dest + ".state"):
                        if os.path.exists(p):
                            os.remove(p)
        except Exception:
            pass
    if not saved:
        return [], ("No zoning scheme or land-use by-law found online for '%s'. Try the full municipality name, or download the PDF from the municipality's website "
                    "(Planning / Town Planning / By-laws page) and add it with 'Add files...'." % name)
    return saved, "%d document(s) for %s added. Check the date at the top of each: it may be a draft or an older version." % (len(saved), name)


def folder_for(S):
    return S.get("library_dir") or LIB.default_dir()


def missing(folder):
    have = os.listdir(folder) if os.path.isdir(folder) else []
    return [c for c in CATALOG if not (os.path.exists(os.path.join(folder, c[0])) or (c[3] == "lawlib" and any(f.startswith("Zoning-Catalog-" + re.sub(r"[^A-Za-z0-9]+", "-", c[2].split("/act/by-law/")[1])[:50]) for f in have)))]


def _get_page(url):
    import websearch
    t = websearch.page_text(url, maxc=200000)
    return t if len(t) > 800 else ""


def fetch(folder, progress=None, cancel=None):
    """Download what is not in the folder yet. progress(text, done, total). Returns (got, failed) lists of titles."""
    os.makedirs(folder, exist_ok=True)
    todo = missing(folder)
    got, failed = [], []
    for i, (fn, title, url, kind) in enumerate(todo):
        if cancel is not None and cancel.is_set():
            break
        if progress:
            progress("Downloading %d of %d: %s" % (i + 1, len(todo), title), i, len(todo))
        dest = os.path.join(folder, fn)
        try:
            if kind == "lawlib":
                fn2 = _save_lawlibrary(url, title, "Catalog", folder, cancel)
                if not fn2:
                    raise RuntimeError("not reachable")
                got.append(title)
                continue
            if kind == "page":
                t = _get_page(url)
                if not t:
                    raise RuntimeError("empty page")
                with open(dest, "w", encoding="utf-8") as f:
                    f.write(title + "\n(Source: " + url + ")\n\n" + t)
            else:
                fastdl.download(url, dest, connections=4, cancel=cancel)
                with open(dest, "rb") as f:
                    if not f.read(5).startswith(b"%PDF"):
                        raise RuntimeError("not a PDF")
            got.append(title)
        except Exception:
            failed.append(title)
            for p in (dest, dest + ".part", dest + ".state"):
                try:
                    if os.path.exists(p) and (p != dest or kind == "pdf"):
                        os.remove(p)
                except OSError:
                    pass
    return got, failed
