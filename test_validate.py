"""Validator panel semantics: one panel per state-changing
builtin execution, wherever it runs.

The old validator re-ran the source line by line, so a multi-line
while/fn block was INVALID (each prefix was a syntax error) even
though the compiler ran it fine -- examples/accordion.ori2 and
examples/cup.ori2 could not be validated at all.  Panels are now
the snapshots the VM records per builtin execution, in execution
order.  These tests pin both halves: multi-line programs validate
panel by panel, and deliberately wrong diagrams are still
rejected, including wrong operations inside blocks.
"""
import pathlib

from engine2 import Face
from validate import (panel_records, panel_states, validate_arrow,
                      validate_source, validate_state)

HERE = pathlib.Path(__file__).parent

# --- every shipped example validates, accordion/cup included ---
EXPECTED_PANELS = {
    "accordion.ori2": 5, "balloon.ori2": 19, "boat.ori2": 13,
    "crane.ori2": 16, "crane_kohaku.ori2": 19, "cup.ori2": 4,
    "cup2.ori2": 7, "japanese.ori2": 2, "kabuto.ori2": 11,
    "macros.ori2": 3, "sink_closed.ori2": 9, "wani.ori2": 23,
}
for path in sorted((HERE / "examples").glob("*.ori2")):
    src = path.read_text(encoding="utf-8")
    problems = validate_source(src)
    assert not problems, f"{path.name}: {problems}"
    panels, _vm = panel_records(src)
    assert len(panels) == EXPECTED_PANELS[path.name], \
        f"{path.name}: {len(panels)} panels"
print("all examples validate (accordion/cup included)")

# --- while body: each iteration is its own panel ---
WHILE = """
paper(100);
let i = 1;
while i < 3 {
    fold_line((i * 25, 0), (i * 25, 100), 1, VALLEY);
    i = i + 1;
}
"""
panels, _ = panel_records(WHILE)
assert [p.name for p in panels] == ["PAPER", "FOLD_LINE", "FOLD_LINE"]
assert [p.line for p in panels] == [2, 5, 5]
assert validate_source(WHILE) == []

# --- fn body: each call is its own panel, line = inside the fn ---
FN = """
paper(100);
fn diag(a, b) {
    fold_p2p(a, b, VALLEY);
}
diag((0, 0), (100, 100));
diag((100, 0), (0, 100));
"""
panels, _ = panel_records(FN)
assert [p.name for p in panels] == ["PAPER", "FOLD_P2P", "FOLD_P2P"]
assert [p.line for p in panels] == [2, 4, 4]
assert validate_source(FN) == []

# --- several operations on one line are several panels;
#     pure computation makes none ---
panels, _ = panel_records(
    "paper(100); let x = 1 + 2; print(x);"
    " fold_p2p((0,0),(100,100),VALLEY); turn_over();")
assert [p.name for p in panels] == ["PAPER", "FOLD_P2P", "TURN_OVER"]

# --- panel_states keeps the old API and indices for
#     one-operation-per-line programs ---
states, vm = panel_states((HERE / "examples" / "kabuto.ori2")
                          .read_text(encoding="utf-8"))
assert len(states) == len(vm.history) == 11
assert states[-1] is vm.state

# --- outlines must cover every panel: a short/long list fails ---
assert validate_source(FN, outlines=[[(0, 0), (100, 0), (100, 100),
                                      (0, 100)]])
assert any("outlines" in p for p in validate_source(
    FN, outlines=[[(0, 0), (100, 0), (100, 100), (0, 100)]] * 4))

# --- no paper, no diagram ---
assert validate_source("let x = 1;")
assert validate_source("# only a comment\n")

# --- reorient without show(): arrows would land on the stale
#     pre-reorient panel, so it is rejected; with show() it is fine ---
REORIENT = """
paper(100);
fold_p2p((0, 0), (100, 100), VALLEY);
reorient(180); %s
fold_p2p((0, 100), (100, 0), VALLEY);
"""
assert any("reorient" in p for p in validate_source(REORIENT % ""))
assert validate_source(REORIENT % "show();") == []

# --- deliberately wrong: arrow outside the paper, inside a block ---
BAD_ARROW_WHILE = """
paper(100);
let i = 0;
while i < 2 {
    annotate_arrow((200, 200), (50, 50), (0, 0), (100, 0));
    i = i + 1;
}
"""
problems = validate_source(BAD_ARROW_WHILE)
assert len(problems) == 2 and all("arrow tail" in p for p in problems), \
    problems

BAD_ARROW_FN = """
paper(100);
fn bad() {
    annotate_arrow((50, 50), (300, 300), (0, 0), (100, 0));
}
bad();
"""
problems = validate_source(BAD_ARROW_FN)
assert len(problems) == 1 and "arrow head" in problems[0], problems
assert "source line 4" in problems[0], problems

# --- deliberately wrong: impossible fold inside a block is
#     rejected (engine refuses; validator reports it) ---
TEAR_IN_WHILE = """
paper(100);
fold_p2p((0, 0), (100, 100), VALLEY);
let i = 0;
while i < 2 {
    collapse_pocket((50, 50), (0, 100), (0, 0));
    i = i + 1;
}
"""
assert validate_source(TEAR_IN_WHILE)

# --- deliberately wrong states, checked directly ---
# torn hinge: two halves of the sheet, one shifted 10 units
torn = [Face([(0, 0), (50, 0), (50, 100), (0, 100)]),
        Face([(50, 0), (100, 0), (100, 100), (50, 100)],
             (1, 0, 0, 1, 10, 0))]
assert any("torn" in p for p in validate_state(torn))
# paper created from nothing: area sum exceeds the sheet
extra = [Face([(0, 0), (100, 0), (100, 100), (0, 100)]),
         Face([(0, 0), (50, 0), (50, 50)])]
assert any("area sum" in p for p in validate_state(extra))
# stretched face: not a rigid transform
stretched = [Face([(0, 0), (100, 0), (100, 100), (0, 100)],
                  (1.2, 0, 0, 1, 0, 0))]
assert any("not rigid" in p for p in validate_state(stretched))
# footprint larger than the sheet (two halves pulled apart,
# area sum still right, union still 10000 -- so use a face that
# is rigid but scaled in orig: orig itself bigger than paper)
big = [Face([(0, 0), (200, 0), (200, 100), (0, 100)])]
assert any("footprint" in p for p in validate_state(big))
# arrow tail/head and crease outside the paper
sheet = [Face([(0, 0), (100, 0), (100, 100), (0, 100)])]
assert validate_arrow(((200, 200), (50, 50), "VALLEY"), sheet)
assert validate_arrow(((50, 50), (200, 200), "VALLEY"), sheet)
assert validate_arrow(((50, 50), (60, 60), "VALLEY",
                       (200, 0), (200, 100)), sheet)
assert validate_arrow(((0, 0), (100, 100), "VALLEY"), sheet) == []

print("validate OK: panel semantics + wrong fixtures rejected")
