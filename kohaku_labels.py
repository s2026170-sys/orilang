"""こうはくつる1 panel labels: (reference step, Japanese text).

Panel numbers are auto-assigned 1..N; the reference step is shown
in parentheses where one reference step spans several panels.
Rule: an operation panel shows the pre-operation shape with that
operation's arrows/creases; the following panel shows the result.
Reference steps 14 (spread wings) and 15 (finished, 3D) are out of
scope; only the head inside-reverse of step 14 is reproduced flat.
"""
LABELS = [
    (1, "まんなかにむけててんせんでおる"),
    (2, "てんせんでうしろにおる"),
    (3, "はんぶんにおる"),
    (4, "はんぶんにおる"),
    (5, "ふくろをひらいてつぶす"),
    (6, "うらがえす"),
    (7, "おなじようにふくろをつぶす"),
    (8, "おりめをつけてもどす"),
    (8, "おりめをつけてもどす"),
    (9, "はしをもちあげてふくろをつぶす"),
    (10, "うらがえす"),
    (11, "おなじようにふくろをつぶす"),
    (12, "まえにおる"),
    (12, "うらがえす"),
    (12, "うらもおなじ"),
    (12, "うらもおなじ"),
    (13, "てんせんでなかわりおり"),
    (14, "かおはなかわりおり"),
    (14, "かおできた（はね・立体は対象外）"),
]


def panel_label(idx):
    ref, text = LABELS[idx]
    return f"{idx + 1}. {text}（{ref}）"
