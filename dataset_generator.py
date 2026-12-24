"""Random valid folds -> (state, action, next_state) and reverse tasks, JSONL."""
import json, random, sys
from orilang import OrigamiState

def random_program(rng, steps):
    state = OrigamiState.paper(100)
    records = []
    for step in range(steps):
        for _ in range(50):
            a = (rng.uniform(0,100), rng.uniform(0,100))
            b = (rng.uniform(0,100), rng.uniform(0,100))
            if a == b: continue
            move, kind = rng.choice([True, False]), rng.choice(["VALLEY","MOUNTAIN"])
            try:
                nxt = state.fold_line(a, b, move, kind)
            except ValueError:
                continue
            action = (f"FOLD_LINE ({a[0]:.1f},{a[1]:.1f})-({b[0]:.1f},{b[1]:.1f}) "
                      f"MOVE={'+' if move else '-'} TYPE={kind}")
            records.append({"step": step, "state": state.to_orilang(step),
                            "action": action, "next_state": nxt.to_orilang(step+1),
                            "reverse_task": "given next_state, output the previous state and action"})
            state = nxt
            break
    return records

if __name__ == "__main__":
    rng = random.Random(42)
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 100
    with open("output/dataset.jsonl", "w") as f:
        total = 0
        for _ in range(n):
            for r in random_program(rng, rng.randint(1, 6)):
                f.write(json.dumps(r, ensure_ascii=False) + "\n"); total += 1
    print("records:", total)
