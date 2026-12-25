"""Render + validate the closed-sink diagram.

Usage: python3 render_sink_closed.py [output.svg]
Writes the SVG and a same-name PNG preview.  Refuses to render
if the validator finds a problem.  Preliminary base with the
closed corner sunk inside, layers locked; display rotation +45
degrees so the closed corner is at the top, one fixed scale.
"""
import pathlib
import sys

from diagram_render import render_diagram
from sink_closed_labels import LABELS, panel_label
from test_sink_closed import OUTLINES


def main():
    out = pathlib.Path(sys.argv[1] if len(sys.argv) > 1
                       else "output/sink_closed.svg")
    src = pathlib.Path("examples/sink_closed.ori2").read_text()
    render_diagram(src, [panel_label(i) for i in range(len(LABELS))],
                   OUTLINES, out, rotate_deg=45, cols=3)


if __name__ == "__main__":
    main()
