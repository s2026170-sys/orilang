"""Cup panel labels: (reference step, text) per panel.

Panel numbers are auto-assigned 1..N; the reference step is shown
in parentheses.  Rule: an operation panel shows the pre-operation
shape with that operation's arrows/creases; the following panel
shows the result.  Opening the cup (3D) is out of scope.
"""
LABELS = [
    (1, "fold in half, triangle"),
    (2, "right corner to left edge"),
    (3, "left corner to right edge"),
    (4, "front top point down"),
    (5, "turn over"),
    (5, "back top point down"),
    (5, "cup done (flat)"),
]


def panel_label(idx):
    ref, text = LABELS[idx]
    return f"{idx + 1}. {text} (ref {ref})"
