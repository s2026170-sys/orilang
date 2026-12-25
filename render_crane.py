"""Render + validate the crane diagram (reference 1-13).

Usage: python3 render_crane.py [output.svg]
Writes the SVG and a same-name PNG preview.  Refuses to render
if the validator finds a problem.
"""
import pathlib
import sys

from crane_labels import LABELS, panel_label
from diagram_render import render_diagram
from test_crane_squarebase import OUTLINES


def main():
    out = pathlib.Path(sys.argv[1] if len(sys.argv) > 1
                       else "output/crane_squarebase.svg")
    src = pathlib.Path("examples/crane.ori2").read_text()
    render_diagram(src, [panel_label(i) for i in range(len(LABELS))],
                   OUTLINES, out, rotate_deg=45)


if __name__ == "__main__":
    main()
