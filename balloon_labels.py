"""Balloon panel labels: (reference step, text) per panel.

Reference is the traditional sequence (precrease/collapse 1-5,
corners up 6-8, side corners and tucks front 9-13, turn over
14, side corners and tucks back 15-19, inflate 20).
Inflating (3D) is out of scope; the last panel is the flat
hexagon.  Panel numbers are auto-assigned 1..N.  An operation
panel shows the pre-operation shape with its arrows; the next
panel is the result (and carries the next operation).
"""
LABELS = [
    (1, "crease diagonal, unfold"),
    (2, "crease other diagonal, unfold"),
    (3, "crease midline, unfold"),
    (5, "collapse to waterbomb base"),
    (6, "front left corner to top"),
    (6, "front right corner to top"),
    (7, "turn over"),
    (8, "back left corner to top"),
    (8, "back right corner to top"),
    (9, "front left corner to centre"),
    (9, "front right corner to centre"),
    (11, "tuck left top flap into pocket"),
    (13, "tuck right top flap into pocket"),
    (14, "turn over"),
    (15, "back left corner to centre"),
    (15, "back right corner to centre"),
    (17, "tuck left top flap into pocket"),
    (19, "tuck right top flap into pocket"),
    (19, "balloon done (flat hexagon)"),
]


def panel_label(idx):
    ref, text = LABELS[idx]
    return f"{idx + 1}. {text} (ref {ref})"
