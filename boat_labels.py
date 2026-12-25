"""Boat panel labels: (reference step, text) per panel.

Traditional sequence: hat (1-3 in this numbering), open the
hat and squash to a square (6), fold the bottom points up
front and back (7), open and squash to a smaller square (9),
pull the top points apart (10, 3D, out of scope).  The flat
range ends at the smaller square.
"""
LABELS = [
    (1, "fold rectangle in half"),
    (2, "left corner to centre"),
    (2, "right corner to centre"),
    (3, "front strip up"),
    (3, "front strip done"),
    (3, "back strip up"),
    (3, "back strip done"),
    (6, "open hat, squash to square"),
    (7, "fold front bottom point to top"),
    (7, "turn over"),
    (7, "fold back bottom point to top"),
    (9, "open pocket, squash to smaller square"),
    (9, "smaller square done (flat)"),
]


def panel_label(idx):
    ref, text = LABELS[idx]
    return f"{idx + 1}. {text} (ref {ref})"
