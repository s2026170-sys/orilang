"""Boat panel labels: (reference step, text) per panel."""
LABELS = [
    (1, "fold rectangle in half"),
    (2, "left corner to centre"),
    (2, "right corner to centre"),
    (3, "front strip up"),
    (3, "front strip done"),
    (3, "back strip up"),
    (3, "back strip done"),
    (3, "hat done (squash not yet)"),
]
def panel_label(idx):
    ref, text = LABELS[idx]
    return f"{idx + 1}. {text} (ref {ref})"
