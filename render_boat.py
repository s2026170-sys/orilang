"""Render + validate the boat diagram (flat steps only).

Usage: python3 render_boat.py [output.svg]
Writes the SVG and a same-name PNG preview.  Refuses to render
if the validator finds a problem.  The flat range ends at the
smaller square; pulling the top points apart to open the
hull is 3D shaping and out of scope.
"""
import pathlib
import sys

from boat_labels import LABELS, panel_label
from diagram_render import render_diagram
from test_boat import OUTLINES


def main():
    out = pathlib.Path(sys.argv[1] if len(sys.argv) > 1
                       else "output/boat.svg")
    src = pathlib.Path("examples/boat.ori2").read_text()
    render_diagram(src, [panel_label(i) for i in range(len(LABELS))],
                   OUTLINES, out, rotate_deg=0, cols=4)


if __name__ == "__main__":
    main()
