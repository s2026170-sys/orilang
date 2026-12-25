"""Boat: hat, open-pocket squash to square, bottom points up,
open-pocket squash to smaller square (flat range end).

Run: python3 test_boat.py
"""
import pathlib

from compiler import run_source
from validate import panel_states, union_area, validate_source

# footprint area per panel (rectangle 100x150, area 15000)
FOOTPRINTS = [15000.0, 7500.0, 6250.0, 5000.0, 5625.0, 5625.0,
              3125.0, 3125.0, 2500.0, 2500.0, 2500.0, 1250.0, 1250.0]

SQUARE = [(50, 75), (85.3553390593, 39.6446609407),
          (50, 4.2893218813), (14.6446609407, 39.6446609407)]
TRIANGLE = [(50, 75), (85.3553390593, 39.6446609407),
            (14.6446609407, 39.6446609407)]
SMALL_SQUARE = [(50, 75), (75, 50), (50, 25), (25, 50)]

OUTLINES = [None] * 8 + [SQUARE, SQUARE, SQUARE, TRIANGLE,
                         SMALL_SQUARE]


def expect_error(src, needle, why):
    try:
        run_source(src)
    except Exception as e:
        assert needle in str(e), (why, e)
        print(f"rejected: {why} -> {e}")
        return
    raise SystemExit(f"accepted invalid boat fixture: {why}")


def main():
    src = pathlib.Path("examples/boat.ori2").read_text()
    assert "UNDER_TOP" not in src
    assert sum(l.startswith("open_pocket_squash") for l in src.splitlines()) == 2
    problems = validate_source(src, outlines=OUTLINES)
    assert not problems, problems
    states, vm = panel_states(src)
    assert len(states) == len(FOOTPRINTS), len(states)
    for i, (s, expected) in enumerate(zip(states, FOOTPRINTS)):
        got = union_area([f.folded for f in s.faces])
        assert abs(got - expected) < 1e-6, (i + 1, got, expected)
        total = sum(abs(sum(f.folded[j][0] * f.folded[(j + 1) % len(f.folded)][1]
                            - f.folded[(j + 1) % len(f.folded)][0] * f.folded[j][1]
                            for j in range(len(f.folded)))) / 2
                    for f in s.faces)
        assert abs(total - 15000.0) < 1e-6, (i + 1, total)
    print("boat OK: hat -> square -> triangle -> smaller square, "
          "13 panels, area conserved")

    # Squash arrows: both base corners travel to the square's
    # bottom point (head lands on the next panel's paper).
    arrows = vm.history[7][2]
    assert len(arrows) == 2, arrows
    for arrow in arrows:
        assert abs(arrow[1][0] - 50) < 1e-6
        assert abs(arrow[1][1] - 4.2893218813) < 1e-6, arrow
    print("squash arrows OK: base corners meet at bottom point")

    lines = [l for l in src.splitlines()
             if l.strip() and not l.strip().startswith("#")]
    hat = "\n".join(lines[:7]) + "\n"
    # Wrong pocket geometry: apex not at right-isosceles apex.
    expect_error(
        hat + "open_pocket_squash((50,70),(0,25),(100,25),"
        "orig_rect(0,75,100,150));",
        "right-isosceles", "squash with wrong apex")
    # Front wall must be the whole pocket wall (half the sheet).
    expect_error(
        hat + "open_pocket_squash((50,75),(0,25),(100,25),"
        "orig_rect(0,100,100,150));",
        "half the sheet area", "squash with partial front wall")
    # Apex must be a real vertex of the model.
    expect_error(
        hat + "open_pocket_squash((50,75),(0,25),(90,25),"
        "orig_rect(0,75,100,150));",
        "right-isosceles", "squash with non-vertex corner")

    # Wrong wall identity: the far sheet half (the old program)
    # and the back wall are half-area but not the front wall --
    # global stack-half selectors are abolished outright --
    # exact hinge coincidence + front seed reject them.  Before
    # these checks 44/44 half-area subsets were accepted.  The
    # right-side bundle is the mirror squash and stays valid.
    for wall, needle in (
            ("orig_rect(0,75,100,150)", "not a pocket wall"),
            ('"TOP_HALF"', "abolished"),
            ('"BOTTOM_HALF"', "abolished"),
            ):
        expect_error(
            hat + "open_pocket_squash((50,75),(0,25),(100,25),"
            + wall + ");", needle, f"squash with wall {wall}")
    run_source(hat + "open_pocket_squash((50,75),(0,25),(100,25),"
               "front_at((75,40),4));")
    print("wrong-wall fixtures rejected; mirror wall accepted")

    # collapse_pocket remains preliminary-base specific; it
    # cannot squash a hat pocket (that is open_pocket_squash).
    diamond = """paper(100, BACK);
fold_flap([[(100,100),(0,0)]],(0,100),(100,0),"ALL","TOP",VALLEY);
fold_flap([[(0,100),(0,0)]],(0,50),(50,50),"ALL","TOP",VALLEY);
fold_flap([[(100,0),(0,0)]],(50,0),(50,50),"ALL","TOP",VALLEY);
"""
    for call in ("collapse_pocket((50,50),(0,50),(0,0));",
                 "collapse_pocket((25,25),(0,50),(0,0));"):
        expect_error(diamond + call, "collapse_pocket",
                     f"preliminary-base squash on hat geometry {call}")


if __name__ == "__main__":
    main()
