"""AI -> OriLang -> engine bridge.

The AI only writes code. This module is the conversion/verification layer:
it extracts OriLang from an AI reply (fenced block or raw), runs it step by
step, checks invariants after every step, renders an SVG diagram, and
returns structured feedback the AI can use to repair its own code.

Usage:
    python3 ai_runner.py examples/cup.ori          # file
    echo 'PAPER 100' | python3 ai_runner.py -      # stdin / AI output
    python3 ai_runner.py --json examples/cup.ori   # machine-readable feedback
"""
from __future__ import annotations
import json, math, re, sys, pathlib
from orilang import OrigamiState, parse_program, render_svg, area, clip

def extract_code(text: str) -> str:
    """Pull OriLang out of an AI reply: prefer a fenced block, else raw text."""
    blocks = re.findall(r"```(?:orilang|ori)?\s*\n(.*?)```", text, re.S | re.I)
    for b in blocks:
        if "PAPER" in b or "FOLD" in b:
            return b.strip()
    return text.strip()

def check_invariants(state: OrigamiState, expected_area: float) -> list[str]:
    problems = []
    total = sum(area(l.poly) for l in state.layers)
    if not math.isclose(total, expected_area, rel_tol=1e-6):
        problems.append(f"area not conserved: {total:.2f} != {expected_area:.2f} "
                        "(paper was created or destroyed)")
    for i, l in enumerate(state.layers):
        if len(l.poly) < 3:
            problems.append(f"layer {i} is degenerate ({len(l.poly)} points)")
        if l.side not in ("FRONT", "BACK"):
            problems.append(f"layer {i} has bad side {l.side!r}")
    return problems

def run_ai_code(text: str) -> dict:
    """Run AI-written OriLang. Never raises for bad AI code; reports instead."""
    code = extract_code(text)
    lines = [ln.split("#")[0].strip() for ln in code.splitlines()]
    lines = [ln for ln in lines if ln]
    result = {"ok": False, "steps": [], "error": None, "svg": None,
              "feedback_for_ai": ""}
    state, history, expected_area = None, [], None
    for step, line in enumerate(lines):
        try:
            cmds = parse_program(line)
            if len(cmds) != 1:
                raise SyntaxError(f"expected one command per line: {line!r}")
            name, args = cmds[0]
            if name == "PAPER":
                if state is not None:
                    raise ValueError("PAPER may only appear once, at the start")
                state = OrigamiState.paper(args[0])
                expected_area = args[0] ** 2
            elif state is None:
                raise ValueError("first command must be PAPER <size>")
            elif name in ("FOLD_LINE", "FOLD_P2P"):
                # A real fold line must cut the current shape: some paper
                # on both sides. Otherwise the whole sheet just teleports.
                if name == "FOLD_LINE":
                    a, b, move_pos, kind, *_ = args
                else:
                    (sx, sy), (dx, dy), kind, *_ = args
                    if (sx, sy) == (dx, dy):
                        raise ValueError("FOLD_P2P source and destination are identical")
                    mx, my = (sx+dx)/2, (sy+dy)/2
                    a = (mx-(dy-sy), my+(dx-sx)); b = (mx+(dy-sy), my-(dx-sx))
                    move_pos = None  # either side check below is symmetric
                pos = sum(area(clip(l.poly, a, b, True)) for l in state.layers)
                neg = sum(area(clip(l.poly, a, b, False)) for l in state.layers)
                if min(pos, neg) < 1e-6:
                    raise ValueError(
                        f"fold line does not cut the paper "
                        f"(area on each side: {pos:.1f} / {neg:.1f}); "
                        f"coordinates are probably outside the current shape")
                state = (state.fold_line(*args) if name == "FOLD_LINE"
                         else state.fold_p2p(*args))
            elif name == "TURN_OVER":
                state = state.turn_over()
            elif name == "ROTATE":
                state = state.rotate(args[0])
            elif name == "UNDO":
                if len(history) < 2:
                    raise ValueError("UNDO with nothing to undo")
                history.pop(); result["steps"].pop()
                state = history[-1][1]
                continue
        except Exception as e:  # syntax or geometry error in AI code
            result["error"] = {"step": step, "line": line, "message": str(e)}
            result["feedback_for_ai"] = (
                f"Step {step} failed: `{line}` -> {e}. "
                f"Steps 0..{step-1} were fine. Fix only this line "
                f"(check coordinates exist on the current shape) and resend "
                f"the whole program.")
            break
        problems = check_invariants(state, expected_area)
        history.append((name, state))
        result["steps"].append({
            "step": step, "command": line, "layers": len(state.layers),
            "total_area": round(sum(area(l.poly) for l in state.layers), 2),
            "problems": problems,
            "state": state.to_orilang(step),
        })
        if problems:
            result["error"] = {"step": step, "line": line,
                               "message": "; ".join(problems)}
            result["feedback_for_ai"] = (
                f"Step {step} (`{line}`) broke an invariant: "
                f"{'; '.join(problems)}. Revise that fold and resend.")
            break
    else:
        if state is None:
            result["error"] = {"step": 0, "line": "", "message": "empty program"}
            result["feedback_for_ai"] = "No OriLang found. Start with `PAPER 100`."
        else:
            result["ok"] = True
            result["feedback_for_ai"] = (
                f"All {len(lines)} steps ran. Final shape has "
                f"{len(state.layers)} layers; paper area conserved. "
                f"Compare the diagram with the target shape.")
    if history:
        result["svg"] = render_svg(history)
    return result

def main(argv: list[str]) -> int:
    as_json = "--json" in argv
    args = [a for a in argv if a != "--json"]
    if not args or args[0] == "-":
        text, stem = sys.stdin.read(), "ai_output"
    else:
        text, stem = pathlib.Path(args[0]).read_text(), pathlib.Path(args[0]).stem
    r = run_ai_code(text)
    if r["svg"]:
        out = pathlib.Path("output") / f"{stem}_checked.svg"
        out.parent.mkdir(exist_ok=True)
        out.write_text(r["svg"])
        r["svg_path"] = str(out)
    if as_json:
        print(json.dumps({k: v for k, v in r.items() if k != "svg"},
                         ensure_ascii=False, indent=2))
    else:
        for s in r["steps"]:
            print(f"step {s['step']}: {s['command']}  -> {s['layers']} layers, "
                  f"area {s['total_area']}")
        print("OK" if r["ok"] else f"ERROR: {r['error']}")
        print("feedback_for_ai:", r["feedback_for_ai"])
        if r.get("svg_path"):
            print("SVG:", r["svg_path"])
    return 0 if r["ok"] else 1

if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
