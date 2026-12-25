"""Render + validate the PARTIAL boat diagram.

Usage: python3 render_boat.py [output.svg]
Writes the SVG and a same-name PNG preview.  The traditional
boat needs rectangle paper and a hat-pocket squash, neither of
which exists yet; see examples/boat.ori2.
"""
import pathlib
import sys

from boat_labels import LABELS, panel_label
from diagram_render import render_diagram


def main():
    out = pathlib.Path(sys.argv[1] if len(sys.argv) > 1
                       else "output/boat_hat.svg")
    src = pathlib.Path("examples/boat.ori2").read_text()
    render_diagram(src, [panel_label(i) for i in range(len(LABELS))],
                   None, out, rotate_deg=0)


if __name__ == "__main__":
    main()
