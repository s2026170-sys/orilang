"""Balloon panel labels: (reference step, text) per panel.

Reference is the 20-step traditional sequence (precrease/collapse
1-5, corners up 6-8, side corners and tucks front 9-13, turn
over 14, side corners and tucks back 15-19, inflate 20).
Inflating (3D) is out of scope.  Panels 1-2 approximate the
collapse motion and the tuck panels use a magic stack depth;
see examples/balloon.ori2 for the missing primitives.
Panel numbers are auto-assigned 1..N.  An operation panel shows
the pre-operation shape with its arrows; the next panel is the
result (and carries the next operation).
"""
LABELS = [
    (5, "collapse to triangle (approx motion)"),
    (6, "front left corner to top"),
    (6, "front right corner to top"),
    (7, "turn over"),
    (8, "back left corner to top"),
    (8, "back right corner to top"),
    (9, "front left corner to centre"),
    (9, "front right corner to centre"),
    (11, "tuck left top flap (workaround)"),
    (13, "tuck right top flap (workaround)"),
    (14, "turn over"),
    (15, "back left corner to centre"),
    (15, "back right corner to centre"),
    (17, "tuck left top flap (workaround)"),
    (19, "tuck right top flap (workaround)"),
    (19, "balloon done (flat hexagon)"),
]


def panel_label(idx):
    ref, text = LABELS[idx]
    return f"{idx + 1}. {text} (ref {ref})"
