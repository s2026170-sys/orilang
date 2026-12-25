"""Kabuto panel labels: (reference step, text) per panel.

Panel numbers are auto-assigned 1..N so no label repeats even where
one reference step spans several panels (left/right pairs); the
reference step is shown in parentheses.  Rule: an operation panel
shows the pre-operation shape with that operation's arrows/creases;
the following panel shows the result.
"""
LABELS = [
    (1, "fold in half, triangle"),
    (2, "left corner to bottom point"),
    (2, "right corner to bottom point"),
    (3, "front left flap up"),
    (3, "front right flap up"),
    (4, "left point out, horn"),
    (4, "right point out, horn"),
    (5, "front layer of bottom point up"),
    (6, "fold up again, front band"),
    (7, "tuck back point into band pocket"),
    (7, "kabuto done (flat)"),
]


def panel_label(idx):
    ref, text = LABELS[idx]
    return f"{idx + 1}. {text} (ref {ref})"
