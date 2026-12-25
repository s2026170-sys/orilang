"""Wani 2 panel labels: (reference step, text) per panel.

Panel numbers are auto-assigned 1..N; the reference step is
shown in parentheses.  Rule: an operation panel shows the
pre-operation shape with that operation's arrows/creases;
the following panel shows the result.  Panels here are the
result states of steps 1-23 (17-18 combined) (panel 1 is the sheet), so the
arrows for a step appear on the previous panel.
"""
LABELS = [
    (1, "sheet, white side up"),
    (1, "precrease diagonals and midlines"),
    (2, "fold left strip to centre"),
    (3, "precrease top to centre, unfold"),
    (4, "open upper pocket and squash"),
    (5, "open lower pocket and squash"),
    (6, "precrease left square, unfold"),
    (7, "open pocket and squash to point"),
    (8, "precrease top/bottom vertices to axis"),
    (9, "open lower pocket, squash to triangle"),
    (10, "fold big triangle down on axis"),
    (11, "fold white triangle bottom vertex up"),
    (12, "precrease small flap tip, unfold"),
    (13, "open small pocket and squash"),
    (14, "repeat 9-13 on upper side"),
    (15, "fold white diamond right vertex left"),
    (16, "precrease shallow diagonal, unfold"),
    (18, "open pocket, squash, fold behind (net 17-18)"),
    (19, "repeat 16-18 on upper side (net)"),
    (20, "turn over, head left tail right"),
    (21, "fold head tip right to centre"),
    (22, "fold kite flap tip back left"),
    (23, "turn over, head left tail right"),
]


def panel_label(idx):
    ref, text = LABELS[idx]
    return f"{idx + 1}. {text} (ref {ref})"
