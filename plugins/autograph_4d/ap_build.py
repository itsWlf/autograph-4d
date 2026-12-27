"""Which build of the plugin this is: its edition and its version.

A release comes in two editions, made from the same source by tools/build_release.py, which
writes the three values below anew for each:

- "standard" (Autograph 4D): the panels as panels of their own, in Panels > Autograph 4D.
- "plus" (Autograph 4D+): the same panels, and replace mode: Autograph's own Timeline,
  Inspector, Project panel and Render Manager show them, with a "4D" button in each tab bar
  that switches a panel between the plugin's view and Autograph's own. That is
  ap_takeover.py with qml/takeover, which the standard edition does not hold. The plus
  edition's other extras are left out of the standard one in the same way (the list is
  PLUS_ONLY in tools/build_release.py) and loaded behind ``PLUS`` below: the viewer layout
  (vw_backend.py), the palettes (pal_*.py).

Both are the plugin ``autograph_4d``: one of them is installed at a time, and they share
their settings and presets. The source tree is the plus edition, with "dev" for a version.
"""

EDITION = "plus"            # "standard" or "plus"
VERSION = "dev"             # of the release ("0.5.0"); "dev" in the source tree
COMMIT = ""                 # the commit a release was built from, where the build knew it

PLUS = EDITION == "plus"                # whether this is the plus edition: its extras are loaded behind this
REPLACE_MODE = PLUS                     # whether init.py loads ap_takeover.py


def title():
    """ "Autograph 4D 0.5.0" or "Autograph 4D+ 0.5.0", for the log."""
    return "Autograph 4D%s %s" % ("+" if EDITION == "plus" else "", VERSION)
