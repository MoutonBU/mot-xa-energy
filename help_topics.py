"""Offline help notes for the corner guide: (title, keywords, answer). They are searched first and need no internet."""
TOPICS = [
    # ---- start screen and general
    ("The start screen", "start home tiles squares screen launcher open tool back home jump",
     "The start screen shows one square per tool: Mail, Drawing register, Orders, Projects, Detail tool, Costing, SANS, Site and areas and Guidelines review. Click a square to open that tool; inside a tool the left bar's Home button (or Switch tool) brings you back. Drag the squares into your own order."),
    ("Projects and saving", "project save open new recent revision autosave backup file folder lose",
     "File > New project / Open project / Save project. The program also saves by itself (autosave) and keeps backups in your MCP_XA_Energy folder. File > Revisions lets you save a numbered revision, compare with one, or restore one. Recent projects are listed under File > Recent projects."),
    ("Update the program", "update version new latest download restart code_update upgrade",
     "File > Check for updates now. When an update is found it installs and the program asks you to restart (File > Restart the program does the same). File > Release notes lists what each version changed."),
    ("Restart the program", "restart close reopen hang frozen stuck slow",
     "File > Restart the program saves your work, closes and opens it again at the same place. If it is slow or stuck, restart first; your work is autosaved."),
    ("Report a bug", "bug problem report feedback request feature broken error crash log send",
     "File > Report a bug or request a feature sends it to Mouton with the program log. File > Save a bug report to send me saves it as a file instead. Logs are in the logs folder inside MCP_XA_Energy (diag.log and crash.log)."),
    ("Dark and light mode", "dark light mode theme switch night day",
     "Appearance > Switch to dark mode (or the Light/Dark button at the top-left). Appearance > Dark Studio is the flat crisp look; Liquid glass is the old look."),
    ("Colours and icons", "colour color theme customize appearance accent icon look style preset tint make it yours change icons weight",
     "Appearance > Colours - make it yours. Three tabs: Ready-made looks (24 of them), Your own colours (accent colour and background warmth) and Icons (icon colour mode, line weight, colour per tool, and swapping a button's picture for another). The black, white and red MCP original is locked and one button, Back to MCP original, restores it. If the program ever closes by itself several times with a look on, it goes back to the original automatically."),
    ("Online mode / AI key", "online key api claude openai settings ai internet provider model",
     "Tools > Online mode (API key). Switch it on and paste your own Claude (Anthropic) or OpenAI key. That unlocks the AI helpers: reading schedules from pictures, Find product (AI), Improve with Claude in Mail, and the guide's online answers. Signing in with a Claude account is not possible for other programs, so a key is used."),
    ("Sign out / password", "sign out password lock login ask",
     "File > Sign out (ask for the password next time) locks the program until the password is typed again."),
    ("The guide (this chat)", "guide chat help bubble question ? corner clear",
     "The round button at the bottom-right opens this guide. Ask how something works or where a button is. Clear empties the chat. It answers offline from built-in notes and the release notes; with Online on it can also ask Claude."),
    # ---- mail
    ("Mail: sending and replying", "mail email send reply forward compose new write gmail",
     "Open Mail on the start screen. New email, Reply, Reply to all and Forward open the writing window; your signature is added at the end. Send goes through the Gmail account that is signed in."),
    ("Mail: send an email later", "schedule later send timer future date time tomorrow monday",
     "In the writing window press Send later next to Send and pick tomorrow morning, tomorrow afternoon, Monday morning or an exact day and time. The program must be open then. Settings menu in Mail > Scheduled emails lets you send now, change the time or cancel."),
    ("Mail: spell check", "spell spelling afrikaans english dictionary word underline wrong red wavy suggestion",
     "While writing, a misspelled word gets a red wavy line. English (South African) and Afrikaans are checked together, so a word right in either is left alone; Afrikaans compounds like plaasdeur pass. Right-click a word for suggestions or Add to the dictionary. The Mail settings menu can switch it off."),
    ("Mail: signatures", "signature sign off footer name phone logo banner",
     "In the writing window the list beside Add my signature chooses which signature goes at the end; Edit changes or deletes the chosen one and New signature... makes another. The From name stays the account's."),
    ("Mail: move an email to another account", "drag drop move account tab transfer",
     "Pick an email up from the list and drop it on another account's square at the top. The whole conversation is copied into that account's Inbox and only then moved to the Trash here (kept 30 days). Gmail accounts only."),
    ("Mail: missing pictures in a forward", "forward picture image missing fetch pictures loading signature broken",
     "Pictures of old forwards are taken from the earlier emails of the same conversation automatically. Pictures only in quoted text appear after pressing Show quoted text. If 'Loading pictures...' stays, wait a few seconds: the program retries by itself."),
    ("Mail: Gmail limit message", "gmail limit slow down minute catching up quota rate wait error could not open",
     "Gmail sometimes says slow down. The program waits and asks again by itself (up to three times) before showing anything. If a message says 'Gmail is catching up', it retries every few seconds; no action is needed."),
    ("Mail: project labels", "project label rule folder sort automatic erf word sender subject",
     "Mail settings menu > New project label... Type the project's words (for example Erf 4901, Zwartkoppies) and the label. Any email mentioning one of the words in the subject, the first lines or the sender is labelled by itself, under Projects/ by default."),
    ("Mail: forgot the attachment", "forgot attachment attached aangeheg bylae enclosed warning missing file",
     "If your text says attached, aangeheg, bylae or enclosed but nothing is attached, Send asks first: attach a file, send anyway or cancel."),
    ("Mail: attach files and pictures", "attach file picture paste screenshot image drag pdf dwg",
     "In the writing window use Attach files... or Paste picture (copy a screenshot with Win+Shift+S first; Ctrl+V does the same). Large attachments show a progress bar while sending."),
    ("Mail: writing helpers (translate, fix, less AI)", "grammar improve claude ai proofread fix translate afrikaans english rewrite humanize chatgpt shorter formal friendly writing",
     "In the writing window the Writing button offers: fix spelling and grammar, translate to Afrikaans or English, make it sound less like AI, shorter, more formal, friendlier. You always see the changes (red removed, green added) and accept or cancel. With Online on, Claude does them; without it, the offline helper handles the translation of standard email wording and the 'less like AI' clean-up."),
    ("Mail: smooth scrolling and layout", "scroll wheel smooth touchpad list conversation folder",
     "The mouse wheel glides in the email list, folder list and an open conversation. Ctrl+wheel and touchpads are left as they are."),
    ("Mail: several accounts", "account add gmail imap second tab sign in connect",
     "Add accounts in the Mail tab's settings menu; each account is a square at the top. Gmail uses Google sign-in; other providers use IMAP with their server details."),
    # ---- tools
    ("Drawing register", "drawing register issue drawings sheet index email sent revision issue",
     "Drawing register issues drawings by email with the sheet index and shows what is still to come. Pick the project's drawings, fill in the recipients and send; the sent register is kept in the register_sent folder."),
    ("Orders", "orders client changes house urgent gmail watch flag",
     "Orders lists the client's orders and changes house by house. It watches your Gmail for new orders and flags the urgent ones."),
    ("Projects board", "projects board tasks to do in progress done team shared live kanban",
     "Projects is a shared board: To do, In progress, Done. What one person adds shows on everybody's screen. The red number on the square counts changes by others you have not seen yet."),
    ("Detail tool", "detail tool notes archicad dwg dxf callout construction detail describe voice draw",
     "Detail tool adds construction-detail callout notes to an Archicad detail (DWG), or draws a detail from words you type or speak. Output is a DXF/DWG to paste back into Archicad, with the SANS references in the notes column."),
    ("Costing", "costing cost fixtures materials budget products shop price schedule whole building",
     "Costing has Fixtures (products per room with photos, supplier and price; Add from link, Add manually, Find product (AI)), Building materials and Whole building. The ribbon exports the costing report and the builder's schedule."),
    ("SANS: light and ventilation", "sans 10400-o light ventilation window door room glazing opening natural lv area percent",
     "Light & Ventilation checks windows and doors against rooms for SANS 10400-O: natural light, ventilation and the glazing limit. Import windows and floor plans from PDF or screenshots (File > Import), or type them in. Reports are under File > Reports."),
    ("SANS: energy (XA)", "energy xa sans 10400-xa 204 walls roof floors hot water pipes windows rational design ifc simulation",
     "Energy (XA) covers SANS 10400-XA and 204: walls, roof, floors, hot water pipes and windows, plus the rational design report (File > Reports > Rational design). Import the model with File > Import > IFC."),
    ("Coverage and FAR", "coverage far floor area ratio zoning bulk stand erf site",
     "Coverage & FAR compares site coverage and floor area ratio with the zoning limits for the stand."),
    ("Site and areas", "site areas building lines sewer water electrical erf stand unit mix area schedule far sdp",
     "Site and areas has Building lines on the stand, the sewer, water and electrical lines to the house, House placing, and the area schedule with unit mix and floor area ratio. The SDP Creator makes the site development plan."),
    ("Guidelines review", "guidelines review estate architectural council checklist plans check",
     "Guidelines review checks the plans against the estate's architectural guidelines and the council's or state's checklist and lists what does not comply."),
    ("Import a floor plan or window schedule", "import pdf screenshot floor plan schedule windows csv ifc paste ocr read picture",
     "File > Import: IFC model, Windows (PDF / screenshot), Floor plan (PDF / screenshot), Schedule CSV, Rooms CSV, and Paste screenshot for both. Reading a picture of a schedule uses the AI, so Online mode must be on."),
    ("Reports and PDFs", "report pdf export png csv compliance summary open items submission",
     "File > Reports has the Light & Ventilation, Energy (XA) and Rational design reports (preview, export PDF, each subject as its own PDF, PNG pages for Archicad), the compliance summary sheet, and Open items before submission."),
    ("Is it connected to Archicad?", "archicad link plugin dwg dxf paste export connect",
     "The program works with Archicad through files: DXF/DWG for details, IFC for the model and PNG/PDF pages you place in Archicad. There is also an Archicad link for reading project data."),
    ("Zoom and text size", "zoom size bigger smaller text font scale magnify",
     "The magnifier button at the top-right changes the size of the whole program."),
    ("Where are my files?", "files folder where data location settings logs backups autosave inbox",
     "Everything lives in C:\\Users\\<you>\\MCP_XA_Energy: autosave, backups, logs, inbox, register_sent, tools and code_update (the downloaded program code)."),
    ("Something looks wrong after changing colours", "broken wrong colours unreadable cannot read dark theme reset original",
     "Open Appearance > Colours and press Back to MCP original: the locked original look returns. If the program will not stay open, it goes back to the original by itself after four short starts."),
]


def find(q, n=1, scored_out=False):
    import re
    stop = {"what", "how", "the", "this", "that", "can", "does", "tool", "with", "from", "and", "for", "you", "your", "make", "new", "meaning", "life", "where", "which", "when", "why", "are", "program", "use", "want", "need", "please", "tell", "about"}
    words = {w for w in re.findall(r"[a-zA-Z0-9\-]{3,}", q.lower())} - stop
    scored = []
    for t, kw, a in TOPICS:
        k = set(kw.split()) | set(re.findall(r"[a-z0-9\-]{3,}", t.lower()))
        s = len(words & k) * 1.0 + sum(0.3 for w in words if w not in k and any(len(x) > 3 and (w in x or x in w) for x in k))
        if s >= 1:
            scored.append((s, t, a))
    scored.sort(key=lambda r: -r[0])
    return [(s, t, a) for s, t, a in scored[:n]] if scored_out else [(t, a) for s, t, a in scored[:n]]


def all_text():
    return "\n".join("- %s: %s" % (t, a) for t, kw, a in TOPICS)
