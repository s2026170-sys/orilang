"""Balloon: validate examples/balloon.ori2 against outlines, and
pin down the two missing primitives (collapse, tuck).

Run: python3 test_balloon.py
"""
import pathlib

from compiler import run_source
from validate import validate_source

TRI = [(0, 100), (100, 0), (100, 100)]
DIAMOND = [(50, 50), (100, 50), (100, 100), (50, 100)]
HEX = [(50, 75), (75, 100), (100, 100), (100, 75), (75, 50),
       (50, 50)]

OUTLINES = [
    [(0, 0), (100, 0), (100, 100), (0, 100)],  # 1 square
    TRI,      # 2 waterbomb triangle (flat state)
    TRI,      # 3 front left corner up (back triangle remains)
    TRI,      # 4 front corners up, turn-over symbol
    TRI,      # 5 turned over
    [(50, 50), (100, 0), (100, 100), (50, 100)],
    # 6 back left corner up: left base corner cut off
    DIAMOND,  # 7 diamond, front left side corner arrow
    DIAMOND,  # 8 front right side corner arrow
    DIAMOND,  # 9 tuck left top flap arrow
    DIAMOND,  # 10 tuck right top flap arrow
    DIAMOND,  # 11 front done, turn-over symbol
    DIAMOND,  # 12 turned over, back left side corner arrow
    [(50, 75), (75, 100), (100, 100), (100, 50), (50, 50)],
    # 13 back left side in: left corner cut off
    HEX,      # 14 back right side in: hexagon, tuck arrow
    HEX,      # 15 tuck right arrow
    HEX,      # 16 flat hexagon done
]


def main():
    src = pathlib.Path("examples/balloon.ori2").read_text()
    problems = validate_source(src, outlines=OUTLINES)
    if problems:
        print("balloon INVALID:")
        for p in problems:
            print(" -", p)
        raise SystemExit(1)
    print(f"balloon OK: {len(OUTLINES)} panels, outlines match, "
          "area conserved (tucks use UNDER_TOP4 workaround)")

    # Gap 1: no waterbomb collapse / crease retention.
    for bad in ("collapse_waterbomb();",):  # paper_rect now exists (boat)
        try:
            run_source("paper(100);\n" + bad)
        except Exception as e:
            print(f"gap confirmed: {bad} -> {e}")
        else:
            raise SystemExit(f"expected {bad} to fail")

    # Gap 2: tuck_into_pocket rejects the balloon pocket (tip
    # lands at the centre, on the pocket mouth corner).
    lines = [l for l in src.splitlines()
             if l.strip() and not l.strip().startswith("#")]
    prefix = "\n".join(lines[:8]) + "\n"  # up to side corners in
    tuck = ('tuck_into_pocket((100,100),(75,75),(75,100),'
            '(87.5,87.5),"AT(90,95):TOP1","AT(65,85):TOP1");\n')
    try:
        run_source(prefix + tuck)
    except Exception as e:
        print(f"gap confirmed: tuck_into_pocket -> {e}")
    else:
        raise SystemExit("expected tuck_into_pocket to fail")

    # Gap 3: side fold with TOP1 passes the plain validator but
    # leaves the inside layer sticking out; outlines reject it.
    wrong = src.replace('"AT(55,95):TOP2"', '"AT(55,95):TOP1"')
    wrong = wrong.replace('"AT(95,55):TOP2"', '"AT(95,55):TOP1"')
    plain = validate_source(wrong)
    outlined = validate_source(wrong, outlines=OUTLINES)
    print(f"TOP1 side fold: plain validator problems={plain}, "
          f"outline problems={len(outlined)} (expected 0 / >0)")
    if plain or not outlined:
        raise SystemExit("TOP1 side fold check changed")


if __name__ == "__main__":
    main()
