"""Crane panel labels: (reference step, text) per panel.

Panel numbers are auto-assigned 1..N so no label repeats even where
one reference step spans several panels; the reference step is shown
in parentheses.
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
    (9, "squash pocket (petal)"),
    (10, "turn over"),
    (11, "petal other side: bird base"),
    (12, "front flaps to centre"),
    (12, "turn over"),
    (12, "back flaps to centre"),
    (13, "inside reverse neck/tail"),
]


def panel_label(idx):
    ref, text = LABELS[idx]
    return f"{idx + 1}. {text} (ref {ref})"


