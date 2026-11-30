# MCP Practice Suite (private)

Release a new version: edit mot_xa_energy.py, put the next version (1.0.1, 1.0.2, 1.1.0 ...) in the RELEASE_NUMBER file, commit and push.
    

GitHub builds MCP_XA_Energy_Setup.exe and attaches it to the Release (Actions tab shows progress).


One-time in the program: Menu > Update settings (GitHub): repo MoutonBU/mot-xa-energy plus a fine-grained token (this repo only, Contents: Read-only).

---

# Handover for a new Claude account

Tell Claude: "Read the Handover section of README.md, then continue where it leaves off."

## What it is
A PySide6 desktop program (MOT Studio / MCP Architecture & Interiors, owner Mouton Burger) for a South African architectural practice.
Main file `mot_xa_energy.py` (very large), plus many modules. Tools: SANS 10400-O Light & Ventilation, SANS 10400-XA Energy, Coverage & FAR,
Costing, Drawing register, Orders, Invoicing, Mail, Projects, SDP Creator (site development plans), Building lines, House placing,
Site services, Detail tool (detail notes + generator in one workspace), a built-in help guide (chat bubble).
Repo: https://github.com/MoutonBU/mot-xa-energy (branch main, private). User's PC: `C:\Users\Mouton\MCP_XA_Energy`; code updates arrive through
the program's code_update and need a restart.

## Working rules the owner expects
- He writes terse, typo-heavy shorthand: interpret intent, do not ask first. Give structured, actionable output.
- Never break the original look and feel. Everything must be beginner-friendly ("let a dummy use it").
- Detail drawings: true scale, concrete green, brickwork red, SANS references in a callout column, DXF that pastes straight into ArchiCAD.
- No hard-coded compliance figures you are not sure of (SANS limits, zoning limits): ask him or take them from the rules already in the code.

## Release process (every change)
1. Edit code, run the relevant `test_*.py` with `QT_QPA_PLATFORM=offscreen python test_x.py`.
2. Add an entry at the top of `RELEASE_NOTES.md` and bump `RELEASE_NUMBER` (currently 1.86.467; next 1.86.468). Keep "Current version" in the notes in step.
3. `git add -A` first (new modules must be staged), then `python release_kind.py`: "code" = small code update, "full" = new installer.
   "full" happens when a non-.py file changes or a new import appears. Tests must not leave files in `outputs/`.
4. Commit, push to main. Commit messages end with the Co-Authored-By / Claude-Session lines your own environment asks for.

## Architecture notes
- Live theming: `ui_theme.py` (24 presets, icon modes) + `_final_qss/_QSS_CACHE/_orig_setSS` in `mot_xa_energy.py`; `MainWindow.apply_look_live()`.
  Colours given as `rgb()` bypass the hex transform; painted colours use `_UT.paint`.
- Guide / chatbot: `help_chat.py` (panel), `help_topics.py` (offline topics), `help_kb.py` (search of release notes), `help_nav.py` (take me to a tool),
  `help_write.py` (offline English/Afrikaans and "less AI" rewriting), `ai_helper.py` (online Claude, default Haiku, key in `SETTINGS["api_key"]`).
- Simple view: `simple_view.py`. Sections (QGroupBox "xaGroup") of tools marked `SIMPLE_VIEW=True` hide their input-only rows behind "More settings (n)",
  with "Use the recommended settings". Right-click help is the `ContextHelp` filter. Form tabs (Costing, Invoicing, Orders, Mail, Projects, Register) stay fully visible.
- Quick starts: `quick_start.py` (Light & Ventilation Quick add, Coverage & FAR Quick start).
- Detail tool: `mot_detail_notes_app.py` (workspace, View canvas), `detail_generator_ui.py` (request panel above it), `detail_generator.py` (Claude draws
  a detail as polygons), `detail_to_dwg.py` (DXF logic, palette), `detail_crop.py` (white-page display copy and Crop). The on-screen "paper" look is a recoloured
  COPY; the exported DXF keeps the house colours.
- PySide gotchas: `QMenu.exec` cannot be monkeypatched (use `simple_view._run_menu`); a hung test usually means an exception loop in a QTimer.

## Known failing tests (also fail on the commit before these changes)
`test_sdp_generate.py` (block-list assertion), `test_home_cards.py` (no animated button icon found).

## Not built yet (ideas the owner has seen)
First-run setup (name, company, logo, signature once); Undo for deletes plus auto-save recovery; Costing/Invoicing/Orders "Defaults" link;
Detail tool Quick start; plain-language errors; example project; text-size slider; SANS 10400-O minimum light/ventilation percentages per room type
(waiting for the owner to confirm the table); attachment shelf; live "check as you type" grammar.

## Secrets
`mail_client.json` (Google OAuth client id and secret) and the Anthropic API key are NOT in this package. Ask the owner, or copy `mail_client.json`
from his machine, before testing Mail sign-in.
