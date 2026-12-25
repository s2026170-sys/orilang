"""Closed-sink panel labels: (reference step, text) per panel.

Reference is the textbook preliminary-base sink: square base,
mark the sink crease (closed corner down to open corner, unfold),
push the closed corner inside without opening the layers.
Panel numbers are auto-assigned 1..N.  An operation panel shows
the pre-operation shape with its arrows; the next panel is the
result (and carries the next operation).
"""
LABELS = [
    (1, "fold in half"),
    (2, "fold in half"),
    (3, "open pocket, squash"),
    (4, "first squash done"),
    (5, "turn over, squash other"),
    (6, "square base done"),
    (7, "mark sink crease, unfold"),
    (8, "closed sink: push corner in"),
    (9, "closed sink done, layers locked"),
]


def panel_label(idx):
    ref, text = LABELS[idx]
    return f"{idx + 1}. {text} (ref {ref})"
