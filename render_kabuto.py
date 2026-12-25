"""Render + validate the kabuto diagram (reference steps 1-7).

Usage: python3 render_kabuto.py [output.svg]
Writes the SVG and a same-name PNG preview.  Refuses to render
if the validator finds a problem.
"""
import pathlib
import sys

from diagram_render import render_diagram
from kabuto_labels import LABELS, panel_label
from test_kabuto import OUTLINES


def main():
    out = pathlib.Path(sys.argv[1] if len(sys.argv) > 1
                       else "output/kabuto.svg")
    src = pathlib.Path("examples/kabuto.ori2").read_text()
    render_diagram(src, [panel_label(i) for i in range(len(LABELS))],
                   OUTLINES, out, rotate_deg=45)


if __name__ == "__main__":
    main()
