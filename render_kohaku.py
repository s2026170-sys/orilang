"""Render + validate the kohaku crane diagram (reference 1-14 flat part).

Usage: python3 render_kohaku.py [output.svg]
Writes the SVG and a same-name PNG preview.  Refuses to render
if the validator finds a problem.  Display rotation 0: the program
coordinates already match the reference orientations.
"""
import pathlib
import sys

from kohaku_labels import LABELS, panel_label
from diagram_render import render_diagram
from test_crane_kohaku import OUTLINES


def main():
    out = pathlib.Path(sys.argv[1] if len(sys.argv) > 1
                       else "output/crane_kohaku.svg")
    src = pathlib.Path("examples/crane_kohaku.ori2").read_text()
    render_diagram(src, [panel_label(i) for i in range(len(LABELS))],
                   OUTLINES, out, rotate_deg=0, cols=3, cell=280)


if __name__ == "__main__":
    main()
