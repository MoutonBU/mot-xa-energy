"""Starter library: free, official or openly published South African building documents, fetched onto THIS computer at run time.
Nothing here is bundled with the program. The paid standards (SANS 10400 parts incl. XA and O, SANS 204, the NHBRC Home Building Manual) are
copyright SABS / NHBRC and are not downloaded: add your own copies with 'Add files...'."""
import os
import re

import fastdl
import library as LIB

# (file name, title, url, kind)   kind: "pdf" or "page" (web page saved as text)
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


def folder_for(S):
    return S.get("library_dir") or LIB.default_dir()


def missing(folder):
    return [c for c in CATALOG if not os.path.exists(os.path.join(folder, c[0]))]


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
