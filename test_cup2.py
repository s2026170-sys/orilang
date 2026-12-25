"""Cup: validate examples/cup2.ori2 against expected outlines.

Outlines are in internal sheet coordinates (renderer rotates
+45 degrees for display).  Run: python3 test_cup2.py
"""
import pathlib

from validate import validate_source

A = 58.57864376269049   # 100 - 41.42135623730951
B = 41.42135623730951   # 100*(sqrt(2)-1)

OUTLINES = [
    # 1 square
    [(0, 0), (100, 0), (100, 100), (0, 100)],
    # 2 triangle, apex (100,100)
    [(0, 100), (100, 0), (100, 100)],
    # 3 right corner folded across: corner cut off
    [(0, 100), (A, B), (100, A), (100, 100)],
    # 4 both corners across: pentagon, top point standing
    [(A, 100), (100, 100), (100, A), (A, B), (B, A)],
    # 5 front point down, back point still standing: same pentagon
    [(A, 100), (100, 100), (100, A), (A, B), (B, A)],
    # 6 turned over (apex kept on top): same pentagon
    [(A, 100), (100, 100), (100, A), (A, B), (B, A)],
    # 7 back point down: quadrilateral, cup flat outline
    [(A, 100), (100, A), (A, B), (B, A)],
]


def main():
    src = pathlib.Path("examples/cup2.ori2").read_text()
    problems = validate_source(src, outlines=OUTLINES)
    if problems:
        print("cup2 INVALID:")
        for p in problems:
            print(" -", p)
        raise SystemExit(1)
    print(f"cup2 OK: {len(OUTLINES)} panels, outlines match, "
          "area conserved")


if __name__ == "__main__":
    main()
