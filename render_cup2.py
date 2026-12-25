"""Render + validate the cup diagram (flat steps only).

Usage: python3 render_cup2.py [output.svg]
Writes the SVG and a same-name PNG preview.  Refuses to render
if the validator finds a problem.
"""
import pathlib
import sys

from cup2_labels import LABELS, panel_label
from diagram_render import render_diagram
from test_cup2 import OUTLINES


def main():
    out = pathlib.Path(sys.argv[1] if len(sys.argv) > 1
                       else "output/cup2.svg")
    src = pathlib.Path("examples/cup2.ori2").read_text()
    render_diagram(src, [panel_label(i) for i in range(len(LABELS))],
                   OUTLINES, out, rotate_deg=45)


if __name__ == "__main__":
    main()
