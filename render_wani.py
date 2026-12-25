"""Render + validate the wani 2 diagram (reference steps 1-23 (17-18 combined)).

Usage: python3 render_wani.py [output.svg]
Writes the SVG and a same-name PNG preview.  Refuses to render
if the validator finds a problem.  Display rotation +45deg
gives the reference diamond; FRONT is green, BACK white.
"""
import pathlib
import sys

from diagram_render import render_diagram
from wani_labels import LABELS, panel_label

_SHEET = [(0, 0), (100, 0), (100, 100), (0, 100)]
_STRIP = [(25, 0), (100, 0), (100, 100), (25, 100)]
_SQUASH4 = [(0, 50), (25, 75), (100, 75), (100, 0), (25, 0),
            (25, 50)]
_RECT = [(25, 0), (100, 0), (100, 75), (25, 75)]
_T = (14.64466094067263, 85.35533905932738)
_QUP = (39.64466094067262, 75)
_QLOW = (25, 60.35533905932738)
_POINT = [_T, _QUP, (100, 75), (100, 0), (25, 0), _QLOW]
_TRI9 = [_T, _QUP, (100, 75), (100, 0), (75, 0), (25, 50),
         _QLOW]
_DOWN10 = [_T, _QUP, (100, 75), (100, 0), (75, 0), (50, 25),
           (25, 25), (25, 50), _QLOW]
_BODY14 = [_T, _QUP, (50, 75), (100, 25), (100, 0), (75, 0),
           (25, 50), _QLOW]
_FOLD15 = [_T, _QUP, (50, 75), (100, 25), (100, 12.5),
           (87.5, 0), (75, 0), (25, 50), _QLOW]
_SQUASH17 = [_T, _QUP, (50, 75), (100, 25), (100, 12.5),
            (91.66666666666667, 4.166666666666667),
            (87.5, 6.25), (50, 25), (25, 50), _QLOW]
_BODY19 = [_T, _QUP, (50, 75), (75, 50), (93.75, 12.5),
          (95.83333333333333, 8.333333333333334),
          (91.66666666666667, 4.166666666666667),
          (87.5, 6.25), (50, 25), (25, 50), _QLOW]
_HEAD21 = [(25, 75), (50, 75), (75, 50), (93.75, 12.5),
           (95.83333333333333, 8.333333333333334),
           (91.66666666666667, 4.166666666666667),
           (87.5, 6.25), (50, 25), (25, 50)]
OUTLINES = [_SHEET, _SHEET, _STRIP, _STRIP, _SQUASH4,
            _RECT, _RECT, _POINT, _POINT, _TRI9, _DOWN10,
            _TRI9, _TRI9, _TRI9, _BODY14, _FOLD15, _FOLD15,
            _SQUASH17, _BODY19, _BODY19, _HEAD21,
            _HEAD21, _HEAD21]


def main():
    out = pathlib.Path(sys.argv[1] if len(sys.argv) > 1
                       else "output/wani.svg")
    src = pathlib.Path("examples/wani.ori2").read_text()
    render_diagram(src, [panel_label(i) for i in range(len(LABELS))],
                   OUTLINES, out, rotate_deg=45)


if __name__ == "__main__":
    main()
