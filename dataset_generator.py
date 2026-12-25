"""Random valid folds -> (state, action, next_state) JSONL.

Generated on the face-graph engine (engine2), so every record is a
physically executable fold: creases join real vertices of the
current shape, the tear check passes, area is conserved.  States
are serialised with connection (orig), appearance (folded), side
and layer order -- the three things SPEC.md §2 requires.  (The old
version generated on the layer-stack engine and could emit folds
that tear a pocket.)
"""
import json, random, sys

from engine2 import FaceState


def state_json(state, step):
    return {
        "step": step,
        "faces": [
            {"orig": [[round(x, 3), round(y, 3)] for x, y in f.orig],
             "at": [[round(x, 3), round(y, 3)] for x, y in f.folded],
             "side": f.side, "z": i}
            for i, f in enumerate(state.faces)
        ],
    }


def random_program(rng, steps):
    state = FaceState.paper(100)
    records = []
    for step in range(steps):
        verts = state.vertices()
        for _ in range(80):
            a, b = rng.choice(verts), rng.choice(verts)
            if a == b:
                continue
            # crease must cut the shape: vertices on both sides,
            # otherwise the whole sheet just teleports
            from orilang import side_of
            signs = [side_of(v, a, b) for v in verts]
            if not (any(x > 1e-6 for x in signs)
                    and any(x < -1e-6 for x in signs)):
                continue
            move = rng.choice([True, False])
            kind = rng.choice(["VALLEY", "MOUNTAIN"])
            try:
                nxt = state.fold_line(a, b, move, kind)
            except ValueError:
                continue
            if len(nxt.faces) == len(state.faces) and step:
                continue  # prefer folds that change the face graph
            records.append({
                "step": step,
                "state": state_json(state, step),
                "action": (f"fold_line({a}, {b}, {1 if move else -1}, {kind})"),
                "next_state": state_json(nxt, step + 1),
                "reverse_task": "given next_state, output the previous "
                                "state and action",
            })
            state = nxt
            break
    return records


if __name__ == "__main__":
    rng = random.Random(42)
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 100
    total = 0
    with open("output/dataset.jsonl", "w") as f:
        for _ in range(n):
            for r in random_program(rng, rng.randint(1, 6)):
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
                total += 1
    print("records:", total)
