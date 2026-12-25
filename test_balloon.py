"""Balloon: precrease + waterbomb collapse + mouth-corner tucks.

Run: python3 test_balloon.py
"""
import pathlib

from compiler import run_source
from crease_check import check_state
from fold_io import state_to_crease_pattern
from validate import validate_source

SQUARE = [(0, 0), (100, 0), (100, 100), (0, 100)]
TRI = [(0, 0), (100, 0), (50, 50)]
PENT_BACK = [(25, 25), (50, 50), (75, 25), (100, 0), (50, 0)]
DIAMOND = [(25, 25), (50, 50), (75, 25), (50, 0)]
PENT_SIDE = [(37.5, 37.5), (50, 50), (75, 25), (62.5, 12.5),
             (50, 0), (37.5, 12.5)]
HEX = [(37.5, 37.5), (50, 50), (62.5, 37.5), (62.5, 12.5),
       (50, 0), (37.5, 12.5)]

OUTLINES = [
    SQUARE,    # 1 crease diagonal arrow
    SQUARE,    # 2 crease other diagonal arrow
    SQUARE,    # 3 crease midline arrow
    SQUARE,    # 4 collapse arrows (precreased sheet)
    TRI,       # 5 waterbomb base, front left corner arrow
    TRI,       # 6 front right corner arrow
    TRI,       # 7 front corners up, turn-over symbol
    TRI,       # 8 turned over, back left corner arrow
    PENT_BACK,  # 9 back left up, back right corner arrow
    DIAMOND,   # 10 diamond, front left side corner arrow
    DIAMOND,   # 11 front right side corner arrow
    DIAMOND,   # 12 tuck left top flap arrow
    DIAMOND,   # 13 tuck right top flap arrow
    DIAMOND,   # 14 front done, turn-over symbol
    DIAMOND,   # 15 turned over, back left side corner arrow
    PENT_SIDE,  # 16 back left side in, right side arrow
    HEX,       # 17 hexagon, tuck left arrow
    HEX,       # 18 tuck right arrow
    HEX,       # 19 flat hexagon done
]


def expect_error(src, needle, why):
    try:
        run_source(src)
    except Exception as e:
        assert needle in str(e), (why, e)
        print(f"rejected: {why} -> {e}")
        return
    raise SystemExit(f"accepted invalid balloon fixture: {why}")


def main():
    src = pathlib.Path("examples/balloon.ori2").read_text()
    assert "UNDER_TOP" not in src, "magic stack depth is back"
    assert sum(l.startswith("tuck_into_pocket") for l in src.splitlines()) == 4
    assert "collapse_waterbomb" in src
    problems = validate_source(src, outlines=OUTLINES)
    if problems:
        print("balloon INVALID:")
        for p in problems:
            print(" -", p)
        raise SystemExit(1)
    print(f"balloon OK: {len(OUTLINES)} panels, outlines match, "
          "precrease + waterbomb collapse + mouth-corner tucks")

    # Tuck arrow: head stops at the mouth-edge midpoint, hidden
    # dashed line runs along the mouth edge to the centre corner.
    vm = run_source(src)
    tuck_arrow = vm.history[11][2][0]
    assert tuck_arrow[2] == "TUCK", tuck_arrow
    assert tuck_arrow[0] == (50.0, 50.0), tuck_arrow
    assert tuck_arrow[1] == (43.75, 31.25), tuck_arrow
    assert tuck_arrow[6] == (50.0, 25.0), tuck_arrow
    print("tuck arrow OK: head at mouth edge, tip hidden at centre")

    # Collapse without precreases must fail: the crease pattern
    # is checked, not trusted.
    expect_error(
        "paper(100, BACK); collapse_waterbomb((50,50),(0,0),(100,0));",
        "precreased", "collapse without precrease")
    expect_error(
        "paper(100, BACK);"
        "precrease((0,0),(100,100),VALLEY);"
        "precrease((100,0),(0,100),VALLEY);"
        "collapse_waterbomb((50,50),(0,0),(100,0));",
        "midline", "collapse without midline precrease")
    expect_error(
        "paper(100, BACK);"
        "precrease((0,0),(100,100),VALLEY);"
        "precrease((100,0),(0,100),VALLEY);"
        "precrease((0,100),(0,0),VALLEY);"
        "collapse_waterbomb((50,50),(0,0),(100,0));",
        "opposite kinds", "diagonals and midline same kind")
    expect_error(
        "paper(100, BACK); precrease((150,150),(0,0),VALLEY);",
        "not on the paper", "precrease from empty space")

    # Fold + undo keeps the crease: the traditional explicit
    # fold/unfold sequence collapses just like precrease() does.
    vm = run_source(
        "paper(100, BACK);"
        "fold_p2p((0,0),(100,100),VALLEY); undo();"
        "fold_p2p((100,0),(0,100),VALLEY); undo();"
        "fold_p2p((0,100),(0,0),MOUNTAIN); undo();"
        "collapse_waterbomb((50,50),(0,0),(100,0));")
    assert len(vm.state.faces) == 6, len(vm.state.faces)
    print("undo keeps creases OK: fold/unfold x3 then collapse")

    # Mouth-corner tuck rejects a wrong pocket and a dst that is
    # not the pocket corner.
    lines = [l for l in src.splitlines()
             if l.strip() and not l.strip().startswith("#")]
    prefix = "\n".join(lines[:12]) + "\n"  # up to side corners in
    expect_error(
        prefix + "tuck_into_pocket((50,50),(50,25),(37.5,37.5),"
        "(50,37.5), front_at((45,45),1), front_at((58,25),4));",
        "no pocket mouth", "tuck into the wrong side pocket")
    expect_error(
        prefix + "tuck_into_pocket((50,50),(50,30),(37.5,40),"
        "(50,40), front_at((45,45),1), front_at((42,25),4));",
        "not a corner of the pocket", "tuck tip stops short of corner")

    # Incomplete tuck bundle (1 layer of the 2-layer flap) is
    # rejected: the attached layer staying behind would put one
    # physical point in two places (bent hinge, gap = segment
    # length).  This was the old balloon program.
    expect_error(src.replace("front_at((45,45),2)",
                             "front_at((45,45),1)"),
                 "incomplete", "1-layer tuck bundle")
    # Waterbomb collapse layer order, all four combinations of
    # starting side x diagonal kind: big triangles are the outer
    # walls, small triangles meet inside, centre assignment is
    # diagonal kind x4 + midline kind x2, and every check is
    # clean (SPEC section 20).
    for start in ("paper(100);", "paper(100, BACK);"):
        for diag, mid in (("VALLEY", "MOUNTAIN"),
                          ("MOUNTAIN", "VALLEY")):
            prog = (start
                    + f"precrease((0,0),(100,100),{diag});"
                    + f"precrease((100,0),(0,100),{diag});"
                    + f"precrease((0,100),(0,0),{mid});"
                    + "collapse_waterbomb((50,50),(0,0),(100,0));")
            state = run_source(prog).state
            result = check_state(state)
            assert all(not v for v in result.values()), \
                (start, diag, result)
            cp = state_to_crease_pattern(state)
            from collections import Counter
            counts = Counter(cp.assignments)
            assert counts["M"] + counts["V"] == 6, counts
            assert abs(counts["M"] - counts["V"]) == 2, counts
            # left-half stack: big, small, small, big (areas
            # 2500, 1250, 1250, 2500 bottom -> top)
            stack = state.stack_at((25, 10))
            areas = [abs(sum(
                state.faces[i].folded[k][0]
                * state.faces[i].folded[(k + 1) % 3][1]
                - state.faces[i].folded[(k + 1) % 3][0]
                * state.faces[i].folded[k][1]
                for k in range(3))) / 2 for i in stack]
            assert areas == [2500.0, 1250.0, 1250.0, 2500.0], \
                (start, diag, areas)
    print("waterbomb collapse: 4 combinations clean, "
          "big-small-small-big stack")
    # All 19 balloon panels clean under every check.
    from validate import panel_states
    states, _ = panel_states(src)
    for i, state in enumerate(states):
        result = check_state(state)
        assert all(not v for v in result.values()), (i + 1, result)
    print("balloon: all 19 panels clean "
          "(Maekawa/Kawasaki/pocket/bent/disagreement)")

    # Side fold with only the top layer passes the plain
    # validator but leaves inside layers sticking out; the
    # expected hexagon outline rejects it.
    wrong = src.replace(",4)", ",1)")
    plain = validate_source(wrong)
    outlined = validate_source(wrong, outlines=OUTLINES)
    print(f"TOP1 side fold: plain validator problems={plain}, "
          f"outline problems={len(outlined)} (expected 0 / >0)")
    if plain or not outlined:
        raise SystemExit("TOP1 side fold check changed")


if __name__ == "__main__":
    main()
