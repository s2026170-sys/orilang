"""Boat: rectangle paper + hat validates; hat-pocket squash gap pinned.

Run: python3 test_boat.py
"""
import pathlib

from compiler import run_source
from validate import panel_states, union_area, validate_source

# footprint area per panel (rectangle 100x150, area 15000)
FOOTPRINTS = [15000.0, 7500.0, 6250.0, 5000.0, 5625.0, 5625.0, 3125.0, 3125.0]


def main():
    src = pathlib.Path("examples/boat.ori2").read_text()
    problems = validate_source(src)
    assert not problems, problems
    states, _vm = panel_states(src)
    assert len(states) == len(FOOTPRINTS), len(states)
    for i, (s, expected) in enumerate(zip(states, FOOTPRINTS)):
        got = union_area([f.folded for f in s.faces])
        assert abs(got - expected) < 1e-6, (i + 1, got, expected)
        total = sum(abs(sum(f.folded[j][0] * f.folded[(j + 1) % len(f.folded)][1]
                            - f.folded[(j + 1) % len(f.folded)][0] * f.folded[j][1]
                            for j in range(len(f.folded)))) / 2
                    for f in s.faces)
        assert abs(total - 15000.0) < 1e-6, (i + 1, total)
    print("boat hat OK: rectangle paper, 8 panels, area conserved")

    # Remaining gap: collapse_pocket is preliminary-base specific;
    # it cannot squash a hat pocket to a square.
    diamond = """paper(100, BACK);
fold_flap([[(100,100),(0,0)]],(0,100),(100,0),"ALL","TOP",VALLEY);
fold_flap([[(0,100),(0,0)]],(0,50),(50,50),"ALL","TOP",VALLEY);
fold_flap([[(100,0),(0,0)]],(50,0),(50,50),"ALL","TOP",VALLEY);
"""
    for call in ("collapse_pocket((50,50),(0,50),(0,0));",
                 "collapse_pocket((25,25),(0,50),(0,0));"):
        try:
            run_source(diamond + call)
        except Exception as e:
            print(f"gap confirmed: {call} -> {e}")
        else:
            raise SystemExit(f"expected {call} to fail")


if __name__ == "__main__":
    main()
