"""Render + validate the balloon diagram (flat steps only).

Usage: python3 render_balloon.py [output.svg]
Writes the SVG and a same-name PNG preview.  Refuses to render
if the validator finds a problem.  Precrease, waterbomb
collapse and pocket tucks are exact primitives; inflating
the balloon (3D) is out of scope.
"""
import pathlib
import sys

from balloon_labels import LABELS, panel_label
from diagram_render import render_diagram
from test_balloon import OUTLINES


def main():
    out = pathlib.Path(sys.argv[1] if len(sys.argv) > 1
                       else "output/balloon.svg")
    src = pathlib.Path("examples/balloon.ori2").read_text()
    render_diagram(src, [panel_label(i) for i in range(len(LABELS))],
                   OUTLINES, out, rotate_deg=0, cols=5)


if __name__ == "__main__":
    main()
