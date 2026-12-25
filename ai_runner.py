"""AI -> OriLang -> engine bridge (current language, .ori2).

The AI only writes code.  This module extracts OriLang from an AI
reply, compiles and runs it on the face-graph engine (compiler.py /
engine2.py), validates every panel (validate.py), renders an SVG
diagram, and returns structured feedback the AI can use to repair
its own code.  Impossible folds are rejected by the engine with a
source line; the feedback names that line.

(The previous version drove the old layer-stack engine in
orilang.py, which could not tell a pocket from a stack -- exactly
the model the user rejected.  It is gone.)

Usage:
    python3 ai_runner.py examples/crane.ori2
    echo 'paper(100);' | python3 ai_runner.py -
    python3 ai_runner.py --json examples/kabuto.ori2
"""
from __future__ import annotations
import json, re, sys, pathlib

from compiler import run_source
from orilang import render_svg
from validate import validate_source


def extract_code(text: str) -> str:
    """Pull OriLang out of an AI reply: prefer a fenced block, else raw."""
    blocks = re.findall(r"```(?:orilang|ori2?)?\s*\n(.*?)```", text, re.S | re.I)
    for b in blocks:
        if "paper(" in b:
            return b.strip()
    return text.strip()


def run_ai_code(text: str) -> dict:
    """Run AI-written OriLang.  Never raises for bad AI code."""
    code = extract_code(text)
    result = {"ok": False, "steps": [], "error": None, "svg": None,
              "feedback_for_ai": ""}
    if "paper(" not in code:
        result["error"] = {"step": 0, "line": "", "message": "no paper() call"}
        result["feedback_for_ai"] = (
            "No OriLang program found. Start with `paper(100);` and use "
            "the builtins (fold_p2p, collapse_pocket, petal_fold, "
            "fold_flap with front_at/face_at selectors, tuck_into_pocket).")
        return result
    try:
        vm = run_source(code)
    except Exception as e:
        result["error"] = {"message": str(e)}
        result["feedback_for_ai"] = (
            f"Execution failed: {e}. Fix that line (check the points "
            f"exist on the current shape -- tip()/vertex() name real "
            f"vertices -- and that the layers you move are not attached "
            f"elsewhere) and resend the whole program.")
        return result
    problems = validate_source(code)
    result["steps"] = [{"step": i, "command": name,
                        "faces": len(layers.layers)}
                       for i, (name, layers, _a) in enumerate(vm.history)]
    result["svg"] = render_svg(vm.history)
    if problems:
        result["error"] = {"message": "; ".join(problems)}
        result["feedback_for_ai"] = (
            "The program ran but the diagram is invalid: "
            + "; ".join(problems)
            + ". Revise those steps and resend.")
        return result
    result["ok"] = True
    result["feedback_for_ai"] = (
        f"All {len(vm.history)} panels ran and validated. Final state "
        f"has {len(vm.state.faces)} faces; area conserved, hinges "
        f"intact, arrows on paper. Compare the diagram with the target.")
    return result


def main(argv: list[str]) -> int:
    as_json = "--json" in argv
    args = [a for a in argv if a != "--json"]
    if not args or args[0] == "-":
        text, stem = sys.stdin.read(), "ai_output"
    else:
        text = pathlib.Path(args[0]).read_text()
        stem = pathlib.Path(args[0]).stem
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
            print(f"panel {s['step']}: {s['command']} -> {s['faces']} faces")
        print("OK" if r["ok"] else f"ERROR: {r['error']}")
        print("feedback_for_ai:", r["feedback_for_ai"])
        if r.get("svg_path"):
            print("SVG:", r["svg_path"])
    return 0 if r["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
