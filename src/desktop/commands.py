"""Presentation order and shortcut hints. Window binds each command ID once."""

# Clockwise from the top. Keys in the last column are local to the submenu.
GROUPS = (
    (
        "Model",
        "Box",
        "B",
        (
            ("modelNew", "N"),
            ("modelOpen", "R"),
            ("open", "O"),
            ("baseline", "B"),
            ("image", "P"),
        ),
    ),
    ("Navigate", "Move", "N", (("pan", "P"), ("fit", "F"), ("reset", "R"))),
    (
        "Measure",
        "Ruler",
        "M",
        (("distance", "D"), ("angle", "A"), ("radius", "R"), ("area", "S")),
    ),
    ("Zoom", "ZoomIn", "Z", (("zoomIn", "I"), ("zoomOut", "O"), ("fit", "F"))),
    (
        "Display",
        "Layers",
        "L",
        (("grid", "G"), ("edges", "E"), ("inspector", "I"), ("toolbar", "T")),
    ),
    (
        "Views",
        "Grid2X2",
        "V",
        (("quad", "Q"), ("top", "T"), ("front", "F"), ("right", "R"), ("iso", "I")),
    ),
    (
        "Validate",
        "ClipboardCheck",
        "C",
        (
            ("motion", "M"),
            ("checks", "C"),
            ("gate", "G"),
            ("export", "E"),
            ("note", "V"),
        ),
    ),
    (
        "Selection",
        "MousePointer2",
        "S",
        (("select", "S"), ("find", "F"), ("isolate", "I"), ("all", "A")),
    ),
)

TOOLBAR = (
    ("modelNew", "baseline", "open", "image", "export"),
    ("select", "pan", "reset", "zoomIn", "zoomOut", "fit"),
    ("top", "front", "right", "iso", "quad"),
    ("grid", "edges", "isolate", "all"),
    ("distance", "angle", "finder", "checks", "inspector"),
)

PHASES = (
    ("Properties", "Box", "properties"),
    ("Assembly", "Network", "find"),
    ("Analysis", "ChartColumn", "profile"),
    ("Inspect", "Search", "measure"),
    ("Validate", "ShieldCheck", "checks"),
    ("Report", "Package", "report"),
    ("Modelling", "DraftingCompass", "modelling"),
)
