"""Closed sink: preliminary-base closed corner pushed inside.

Run: python3 test_sink_closed.py

Reference form: square base, mark the sink crease joining the
side points (closed corner down to open corner, unfold), push
the closed corner inside without opening the layers.  The sunk
pieces must lie between the equal-area front/back walls in their
original stack order (overlapped, locked), the outline must lose
exactly the cap triangle, and sinks that do not connect, are not
closed points, or would change the outline must be rejected.
"""
import math
import pathlib

from compiler import run_source
from validate import panel_states, union_area, validate_source

SQUARE = [(0, 0), (50, 0), (50, 50), (0, 50)]
OUTLINES = [
    [(0, 0), (100, 0), (100, 100), (0, 100)],   # 1 sheet
    [(0, 0), (100, 0), (0, 100)],               # 2 half triangle
    [(0, 0), (0, 100), (50, 50)],               # 3 quarter triangle
    [(0, 100), (50, 50), (50, 0), (0, 0)],      # 4 first squash
    [(100, 0), (50, 50), (0, 50), (0, 0)],      # 5 turned over
    SQUARE,                                     # 6 square base
    SQUARE,                                     # 7 mark crease panel
    SQUARE,                                     # 8 closed sink panel
    [(0, 50), (50, 0), (0, 0)],                 # 9 sunk: triangle
]

BASE = """paper(100);
fold_p2p((100,100),(0,0),VALLEY);
fold_p2p((100,0),(0,100),VALLEY);
collapse_pocket((50,50),(0,100),(0,0));
turn_over(-90);
collapse_pocket((50,50),(100,0),(0,0));
"""


def expect_error(src, needle, why):
    try:
        run_source(src)
    except Exception as e:
        assert needle in str(e), (why, e)
        print(f"rejected: {why} -> {e}")
        return
    raise SystemExit(f"accepted invalid closed-sink fixture: {why}")


def main():
    src = pathlib.Path("examples/sink_closed.ori2").read_text()
    assert 'sink((50, 50), (0, 0), "CLOSED")' in src
    problems = validate_source(src, outlines=OUTLINES)
    if problems:
        print("sink_closed INVALID:")
        for p in problems:
            print(" -", p)
        raise SystemExit(1)
    states, vm = panel_states(src)
    assert len(states) == len(OUTLINES) == 9
    print("sink_closed OK: 9 panels, outlines match "
          "(square base -> mark crease -> closed sink -> triangle)")

    # footprint: square base 2500, sunk triangle 1250 = cap removed
    fp_before = union_area([f.folded for f in states[7].faces])
    fp_after = union_area([f.folded for f in states[8].faces])
    assert abs(fp_before - 2500) < 1e-6, fp_before
    assert abs(fp_after - 1250) < 1e-6, fp_after
    # tip gone from the outline, sunk tip at the open corner inside
    verts = {(round(x, 6), round(y, 6))
             for f in states[8].faces for x, y in f.folded}
    assert (50.0, 50.0) not in verts, verts
    assert verts == {(0.0, 0.0), (0.0, 50.0), (25.0, 25.0),
                     (50.0, 0.0)}, verts
    print(f"outline OK: footprint {fp_before:.0f} -> {fp_after:.0f} "
          "(exactly the cap), closed corner gone")

    # locked layer order: sunk pieces (orig contains sheet centre)
    # form one contiguous bundle between the walls, in the same
    # order they had before sinking; walls have equal area
    pre = states[7].faces
    pre_sunk = [tuple(sorted((round(x, 6), round(y, 6))
                              for x, y in f.orig))
                for f in pre
                if any(math.dist(p, (50, 50)) < 1e-6 for p in f.orig)]
    final = states[8].faces
    sunk_idx = [i for i, f in enumerate(final)
                if any(math.dist(p, (50, 50)) < 1e-6 for p in f.orig)]
    assert sunk_idx == list(range(sunk_idx[0],
                                  sunk_idx[0] + len(sunk_idx))), sunk_idx
    assert 0 < sunk_idx[0] and sunk_idx[-1] < len(final) - 1, sunk_idx
    final_sunk = [tuple(sorted((round(x, 6), round(y, 6))
                                for x, y in final[i].orig))
                  for i in sunk_idx]
    assert final_sunk == pre_sunk, (final_sunk, pre_sunk)
    from orilang import area
    back_area = sum(area(final[i].folded) for i in range(sunk_idx[0]))
    front_area = sum(area(final[i].folded)
                     for i in range(sunk_idx[-1] + 1, len(final)))
    assert abs(back_area - front_area) < 1e-6, (back_area, front_area)
    print(f"locked layers OK: sunk bundle faces {sunk_idx[0]}.."
          f"{sunk_idx[-1]} of {len(final)}, original order preserved, "
          f"walls {back_area:.0f} = {front_area:.0f}")

    # push arrow: tail at the closed corner, head at the sink
    # crease midpoint, hidden tip at the open corner, crease
    # joining the side points (mountain)
    arrow = vm.history[7][2][0]
    assert arrow[2] == "SINK", arrow
    assert arrow[0] == (50.0, 50.0), arrow
    assert math.dist(arrow[1], (25, 25)) < 1e-6, arrow
    assert arrow[6] == (0.0, 0.0), arrow
    assert {tuple(round(c, 6) for c in arrow[3]),
            tuple(round(c, 6) for c in arrow[4])} == \
        {(0.0, 50.0), (50.0, 0.0)}, arrow
    assert arrow[8] == "MOUNTAIN", arrow
    print("push arrow OK: tip -> crease midpoint, hidden tip inside, "
          "mountain crease side point to side point")

    # sinking without the marking precrease is the same state
    direct = run_source(BASE + 'sink_closed((50,50),(0,0));')
    assert len(direct.state.faces) == len(final)
    assert abs(union_area([f.folded for f in direct.state.faces])
               - 1250) < 1e-6
    print("direct sink_closed (no precrease panel) OK")

    # --- invalid fixtures must be rejected ---
    # crease does not connect: shallower sink, crease ends mid-edge
    # (dst made an existing vertex first by splitting along x=25,
    # so the rejection is the connection check, not the dst check)
    expect_error(
        BASE + "split_line((25,0),(25,50));"
               "sink_closed((50,50),(25,25));",
        "does not connect", "shallow sink, crease ends mid-edge")
    expect_error(BASE + "sink_closed((50,50),(25,25));",
                 "not an existing vertex",
                 "sink dst is not an existing vertex")
    # not a closed point: the open corner (4 sheet corners meet)
    expect_error(BASE + "sink_closed((0,0),(50,50));",
                 "not a closed point", "open corner is not closed")
    # not a closed point: a sheet corner
    expect_error("paper(100); sink_closed((0,0),(100,100));",
                 "not a closed point", "sheet corner is not closed")
    # outline would change: dst outside the paper
    expect_error(BASE + "sink_closed((50,50),(-50,-50));",
                 "not an existing vertex", "dst outside the outline")
    # dst at a side point: crease ends mid-edge, does not lock
    expect_error(BASE + "sink_closed((50,50),(50,0));",
                 "does not connect", "sink to side point")
    # bird-base top point is sheet corners, not a closed point
    crane = [l for l in pathlib.Path("examples/crane.ori2")
             .read_text().splitlines()
             if l.strip() and not l.strip().startswith("#")]
    expect_error("\n".join(crane[:11]) +
                 "\nsink_closed((70.71067811865476,"
                 "70.71067811865476),(0,0));",
                 "not a closed point", "bird base tip is not closed")

    # wrong expected outline (square kept after sinking) rejected
    wrong = list(OUTLINES)
    wrong[8] = SQUARE
    assert validate_source(src, outlines=wrong), \
        "validator accepted square outline after closed sink"
    print("validator rejects wrong post-sink outline")


if __name__ == "__main__":
    main()
