"""Crane panel labels: (reference step, text) per panel.

Panel numbers are auto-assigned 1..N so no label repeats even where
one reference step spans several panels; the reference step is shown
in parentheses.  Rule: an operation panel shows the pre-operation
shape with that operation's arrows/creases; the following panel
shows the result.  Result panels are labelled "... done".
"""
LABELS = [
    (1, "fold in half"),
    (2, "fold in half"),
    (3, "open pocket, squash"),
    (4, "first squash done"),
    (5, "turn over, squash other"),
    (6, "square base done"),
    (7, "kite precrease, unfold"),
    (8, "lift point, make pocket"),
    (9, "petal squash done"),
    (10, "turn over, petal other side"),
    (11, "bird base, front lower to centre"),
    (12, "front lower done"),
    (12, "turn over"),
    (12, "back lower to centre"),
    (13, "inside reverse neck/tail"),
    (13, "neck & tail done"),
]


def panel_label(idx):
    ref, text = LABELS[idx]
    return f"{idx + 1}. {text} (ref {ref})"
