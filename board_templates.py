"""Project templates for the Projects board: a project, one group per level or stage, to-dos inside each group.
Each template can have options (tick boxes such as Basement or Roof plan) so one template covers many buildings."""

# per-level work that repeats on every floor of a building: (heading used in the to-do, [items])
_LEVEL_WORK = [
    "Floor plan (walls, doors, windows, room names)",
    "Door and window tags and schedule",
    "Electrical layout (plugs, switches, lights, DB board)",
    "Hot and cold water layout",
    "Drainage and sanitary layout",
    "Ceiling and lighting plan",
    "Floor finishes and screed levels",
    "Sections and elevations that cut this level",
    "Fire and escape routes marked",
]
_BASEMENT_EXTRA = ["Waterproofing and tanking details", "Retaining wall and subsoil drain", "Ventilation of the basement (SANS 10400-O)"]
_GROUND_EXTRA = ["Entrance, steps and ramp (SANS 10400-S access)", "Parking and driveway connection", "Stormwater and site drainage connection"]
_ROOF_EXTRA = ["Roof plan (pitch, ridge, valleys, gutters, downpipes)", "Roof truss layout (engineer / truss supplier)", "Roof covering and insulation (SANS 10400-XA)", "Roof drainage and overflow"]

_SITE = ("Site and brief", ["Site visit and measurements", "Title deed, zoning certificate and servitudes", "Client's brief and budget", "Appoint the engineer and other consultants"])
_DESIGN = ("Design stage", ["Sketch plans", "Client approval of the sketch plans", "Coverage, floor area and building lines checked"])
_COUNCIL = ("Council submission", ["Compile the submission pack", "SANS 10400-XA energy report", "SANS 10400-O light and ventilation", "Application form and fees", "Submit to the municipality", "Answer circulation comments", "Plan approval received"])
_ENG = ("Engineer and consultants", ["Structural engineer's drawings", "Electrical certificate of compliance plan", "Plumbing and drainage layout approved", "Fire engineer / fire plan (if needed)"])
_CONSTR = ("Construction information", ["Details and schedules", "Wall, roof and floor sections", "Specification", "Issue the drawings to the contractor"])
_SITEW = ("On site", ["Site meetings", "Inspections by the municipality", "Variation orders", "Practical completion list (snag list)"])
_END = ("Completion", ["As-built drawings", "Occupation certificate", "Compliance certificates (electrical, plumbing, gas, beam filling)", "Final account and handover"])


def _level(title, extra=()):
    return (title, list(_LEVEL_WORK) + list(extra))


def _house(o):
    g = [_SITE, _DESIGN]
    if o.get("basement"):
        g.append(_level("Basement", _BASEMENT_EXTRA))
    g.append(_level("Ground floor", _GROUND_EXTRA))
    if o.get("first"):
        g.append(_level("First floor"))
    if o.get("second"):
        g.append(_level("Second floor"))
    if o.get("roof", True):
        g.append(("Roof plan", list(_ROOF_EXTRA)))
    g.append(("Site plan and external", ["Site plan with building lines", "Boundary walls and gates", "Garden, paving and driveway", "Pool and pool fence (if any)"]))
    g.append(_ENG)
    g.append(_COUNCIL)
    g.append(_CONSTR)
    if o.get("site"):
        g.append(_SITEW)
    if o.get("end"):
        g.append(_END)
    return g


def _building(o):
    n = int(o.get("storeys", 3))
    g = [_SITE, ("Design stage", _DESIGN[1] + ["Zoning: density, height and parking ratios checked", "Unit mix and areas schedule"])]
    if o.get("basement"):
        g.append(_level("Basement / parking", _BASEMENT_EXTRA + ["Ramp gradients and turning circles", "Parking bay count and layout", "Basement fire protection and smoke extraction"]))
    g.append(_level("Ground floor", _GROUND_EXTRA + ["Lobby, mailboxes and refuse room", "Accessible route to every unit (SANS 10400-S)"]))
    names = ["First floor", "Second floor", "Third floor", "Fourth floor"]
    for i in range(1, n):
        g.append(_level(names[i - 1]))
    if o.get("roof", True):
        g.append(("Roof plan", list(_ROOF_EXTRA) + ["Roof access, plant and solar / geyser positions"]))
    shaft = ["Stair design and fire-rated stair enclosure", "Escape distances and fire doors (SANS 10400-T)", "Service risers (water, drain, electrical)", "Refuse chute / refuse area"]
    if o.get("lift"):
        shaft += ["Lift shaft, pit and machine room", "Lift supplier details"]
    g.append(("Stairs, shafts and circulation", shaft))
    g.append(("Fire and safety", ["Fire plan and fire-fighting equipment", "Sprinklers or hose reels (if required)", "Fire rating of walls and floors", "Fire department approval"]))
    g.append(("Services overview", ["Water supply and meters", "Sewer connection", "Main electrical supply and distribution", "Stormwater management", "Telecommunications and fibre"]))
    g.append(("Site plan and external", ["Site plan with building lines", "Landscaping and paving", "Boundary walls", "Signage"]))
    g.append(_ENG)
    g.append(_COUNCIL)
    g.append(_CONSTR)
    if o.get("site"):
        g.append(_SITEW)
    if o.get("end"):
        g.append(_END)
    return g


def _flat(o):
    return [_SITE, _DESIGN,
            ("Existing building (as-built)", ["Measure the existing building", "Draw the existing plans", "Existing walls, services and roof recorded"]),
            ("New work", ["Demolition plan", "New floor plan", "New elevations and sections", "Electrical layout", "Hot and cold water layout", "Drainage layout", "Roof changes"]),
            _ENG, _COUNCIL, _CONSTR] + ([_SITEW] if o.get("site") else []) + ([_END] if o.get("end") else [])


TEMPLATES = [
    {"name": "House (basement to roof)", "about": "New house: a group per level with its own drawings, plus roof, site, engineer and council.",
     "options": [("basement", "Basement", False), ("first", "First floor", True), ("second", "Second floor", False), ("roof", "Roof plan", True),
                 ("site", "On-site stage", True), ("end", "Completion and occupation certificate", True)],
     "build": _house},
    {"name": "Apartment building (2 to 4 storeys)", "about": "Flats or offices: every storey is a group, plus stairs, fire, services and site.",
     "options": [("storeys", "Storeys", 3), ("basement", "Basement parking", False), ("lift", "Lift", False), ("roof", "Roof plan", True),
                 ("site", "On-site stage", True), ("end", "Completion and occupation certificate", True)],
     "build": _building},
    {"name": "Alterations and additions", "about": "Existing building: as-built, demolition, new work, council.",
     "options": [("site", "On-site stage", True), ("end", "Completion and occupation certificate", True)], "build": _flat},
    {"name": "Granny flat / second dwelling", "about": "Small second dwelling on an erf.",
     "options": [("site", "On-site stage", True), ("end", "Completion and occupation certificate", True)],
     "build": lambda o: [_SITE, ("Rezoning / consent", ["Check the zoning allows a second dwelling", "Departure or consent application", "Neighbour consent"]),
                         _DESIGN, _level("Floor", ["Separate meter and services"]), ("Roof plan", list(_ROOF_EXTRA)), _ENG, _COUNCIL, _CONSTR]
     + ([_SITEW] if o.get("site") else []) + ([_END] if o.get("end") else [])},
    {"name": "Townhouse complex", "about": "Several units on one erf: layout, unit types, services, body corporate.",
     "options": [("site", "On-site stage", True), ("end", "Completion and occupation certificate", True)],
     "build": lambda o: [_SITE, ("Layout", ["Block layout and unit count", "Coverage, floor area ratio and parking", "Access road and turning circle", "Visitor parking"]),
                         ("Unit type A", list(_LEVEL_WORK)), ("Unit type B", list(_LEVEL_WORK)),
                         ("Services", ["Water and sewer", "Electrical and street lighting", "Stormwater", "Refuse area"]),
                         ("Site plan and external", ["Site development plan", "Boundary walls and gates", "Landscaping"]), _ENG, _COUNCIL, _CONSTR]
     + ([_SITEW] if o.get("site") else []) + ([_END] if o.get("end") else [])},
    {"name": "Commercial fit-out", "about": "Shop or office interior inside an existing building.",
     "options": [("end", "Completion and handover", True)],
     "build": lambda o: [("Brief and survey", ["Landlord's approval and rules", "Measure the space", "Client's brief and budget"]),
                         ("Layout", ["Space plan options", "Client approval", "Accessibility and escape routes"]),
                         ("Interior drawings", list(_LEVEL_WORK) + ["Joinery details", "Signage", "Furniture layout"]),
                         ("Council / landlord submission", ["Submission pack", "Fire plan update", "Approval"]), ("On site", ["Site meetings", "Snag list"])]
     + ([("Completion", ["As-built drawings", "Compliance certificates", "Handover"])] if o.get("end") else [])},
    {"name": "Building line departure", "about": "", "options": [], "build": lambda o: [
        ("Application", ["Measure the site and the building lines", "Write the motivation", "Neighbour consent forms", "Submit the application"]),
        ("Follow-up", ["Answer the municipality's comments", "Council decision"])]},
    {"name": "Council submission", "about": "", "options": [], "build": lambda o: [
        ("Documents", ["Print the drawings", "SANS 10400-XA energy report", "SANS 10400-O light and ventilation", "Application form and fees"]),
        ("Submission", ["Submit", "Collect the receipt", "Track the circulation", "Answer the circulation comments"])]},
    {"name": "Site development plan", "about": "", "options": [], "build": lambda o: [
        ("Survey and zoning", ["Contours and survey", "Zoning and development parameters", "Building lines and servitudes"]),
        ("Layout", ["Block layout", "Coverage and floor area ratio", "Parking and access"]),
        ("Services", ["Water and sewer", "Electrical", "Stormwater"]),
        ("Submission", ["Compile the council pack", "Submit", "Respond to comments"])]},
]

BY_NAME = {t["name"]: t for t in TEMPLATES}


def groups(name, options=None):
    """[(group, [to-dos])] for a template and its chosen options."""
    t = BY_NAME[name]
    o = {k: d for k, _l, d in t["options"]}
    o.update(options or {})
    return t["build"](o)
