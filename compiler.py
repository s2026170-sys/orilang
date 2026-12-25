"""OriLang compiler: source -> bytecode -> VM.

A real programming language, not markup:
  let x = 50;
  fn kite(corner) { fold_p2p(corner, (50, 120.7), VALLEY, at(10, 95)); }
  for i in range(2) { kite((0,100)); turn_over(); }

Pipeline: lexer -> parser (AST) -> bytecode compiler -> stack VM.
The VM drives the face-graph engine (engine2), so impossible folds
are rejected at run time with the source line.
"""
from __future__ import annotations
import re, json, struct
from engine2 import FaceState, narrow_lower_geometry
from orilang import render_svg

# ---------- lexer ----------
TOKEN_RE = re.compile(r"""
    (?P<ws>\s+)|(?P<comment>\#[^\n]*)|
    (?P<str>"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*')|(?P<num>\d+(?:\.\d+)?)|
    (?P<name>[^\W\d]\w*)|
    (?P<op>==|!=|<=|>=|&&|\|\||\+=|-=|\*=|/=|[-+*/%<>=(){}\[\],;:!?.])""", re.X)

def lex(src):
    toks, line = [], 1
    pos = 0
    for m in TOKEN_RE.finditer(src):
        if m.start() != pos:
            raise SyntaxError(f"line {line}: unexpected {src[pos:m.start()]!r}")
        pos = m.end()
        kind = m.lastgroup; text = m.group()
        line += text.count("\n")
        if kind in ("ws", "comment"): continue
        toks.append((kind, text, line))
    toks.append(("eof", "", line))
    return toks

# ---------- parser (AST as tuples) ----------
class Parser:
    def __init__(self, toks): self.toks, self.i = toks, 0
    def peek(self): return self.toks[self.i]
    def next(self): t = self.toks[self.i]; self.i += 1; return t
    def expect(self, text):
        t = self.next()
        if t[1] != text: raise SyntaxError(f"line {t[2]}: expected {text!r}, got {t[1]!r}")
        return t
    def parse_program(self):
        body = []
        while self.peek()[0] != "eof": body.append(self.parse_stmt())
        return ("program", body)
    def parse_block(self):
        self.expect("{"); body = []
        while self.peek()[1] != "}": body.append(self.parse_stmt())
        self.expect("}"); return body
    def parse_stmt(self):
        kind, text, line = self.peek()
        if text == "let":
            self.next(); name = self.next()[1]; self.expect("=")
            e = self.parse_expr(); self.expect(";")
            return ("let", name, e, line)
        if text == "fn":
            self.next(); name = self.next()[1]; self.expect("(")
            params = []
            if self.peek()[1] != ")":
                params.append(self.next()[1])
                while self.peek()[1] == ",": self.next(); params.append(self.next()[1])
            self.expect(")"); body = self.parse_block()
            return ("fn", name, params, body, line)
        if text == "return":
            self.next(); e = self.parse_expr(); self.expect(";")
            return ("return", e, line)
        if text == "for":
            self.next(); var = self.next()[1]; self.expect("in")
            e = self.parse_expr(); body = self.parse_block()
            return ("for", var, e, body, line)
        if text == "while":
            self.next(); cond = self.parse_expr(); body = self.parse_block()
            return ("while", cond, body, line)
        if text in ("break", "continue"):
            self.next(); self.expect(";"); return (text, line)
        if kind == "name" and self.toks[self.i+1][1] in ("+=", "-=", "*=", "/="):
            name = self.next()[1]; op = self.next()[1][0]
            e = self.parse_expr(); self.expect(";")
            return ("assign", name, ("bin", op, ("name", name), e), line)
        if kind == "name" and self.toks[self.i+1][1] == "=":
            name = self.next()[1]; self.expect("=")
            e = self.parse_expr(); self.expect(";")
            return ("assign", name, e, line)
        if text == "if":
            self.next(); cond = self.parse_expr(); body = self.parse_block()
            other = []
            if self.peek()[1] == "else": self.next(); other = self.parse_block()
            return ("if", cond, body, other, line)
        e = self.parse_expr(); self.expect(";")
        return ("expr", e, line)
    def parse_expr(self):
        e = self.parse_or()
        if self.peek()[1] == "?":
            self.next(); a = self.parse_expr(); self.expect(":")
            b = self.parse_expr(); return ("ternary", e, a, b)
        return e
    def parse_or(self):
        left = self.parse_and()
        while self.peek()[1] == "||":
            self.next(); left = ("bin", "||", left, self.parse_and())
        return left
    def parse_and(self):
        left = self.parse_cmp()
        while self.peek()[1] == "&&":
            self.next(); left = ("bin", "&&", left, self.parse_cmp())
        return left
    def parse_cmp(self):
        left = self.parse_add()
        while self.peek()[1] in ("==","!=","<",">","<=",">="):
            op = self.next()[1]; left = ("bin", op, left, self.parse_add())
        return left
    def parse_add(self):
        left = self.parse_mul()
        while self.peek()[1] in ("+","-"):
            op = self.next()[1]; left = ("bin", op, left, self.parse_mul())
        return left
    def parse_mul(self):
        left = self.parse_unary()
        while self.peek()[1] in ("*","/","%"):
            op = self.next()[1]; left = ("bin", op, left, self.parse_unary())
        return left
    def parse_unary(self):
        if self.peek()[1] == "-":
            self.next(); return ("neg", self.parse_unary())
        if self.peek()[1] == "!":
            self.next(); return ("not", self.parse_unary())
        return self.parse_postfix()
    def parse_postfix(self):
        e = self.parse_atom()
        while True:
            if self.peek()[1] == "(":
                self.next(); args = []
                if self.peek()[1] != ")":
                    args.append(self.parse_expr())
                    while self.peek()[1] == ",": self.next(); args.append(self.parse_expr())
                self.expect(")"); e = ("call", e, args)
            elif self.peek()[1] == ".":
                self.next(); member = self.next()[1]
                e = ("member", e, member)
            elif self.peek()[1] == "[":
                self.next(); idx = self.parse_expr(); self.expect("]")
                e = ("index", e, idx)
            else: return e
    def parse_atom(self):
        kind, text, line = self.next()
        if kind == "num": return ("num", float(text))
        if kind == "str":
            return ("str", text[1:-1].encode().decode("unicode_escape")
                    if "\\" in text else text[1:-1])
        if text == "(":
            first = self.parse_expr()
            if self.peek()[1] == ",":
                self.next(); second = self.parse_expr(); self.expect(")")
                return ("point", first, second)
            self.expect(")"); return first
        if text == "[":
            items = []
            if self.peek()[1] != "]":
                items.append(self.parse_expr())
                while self.peek()[1] == ",": self.next(); items.append(self.parse_expr())
            self.expect("]"); return ("list", items)
        if kind == "name": return ("name", text)
        raise SyntaxError(f"line {line}: unexpected {text!r}")

# ---------- bytecode compiler ----------
# Instruction: (opcode, arg, line)
class Compiler:
    def __init__(self):
        self.code = []          # main chunk
        self.functions = {}     # name -> (params, code)
        self.loops = []         # stack of (break_patches, continue_target)
        self.line = 1           # current statement line (expr nodes carry none)
    def emit(self, code, op, arg, line): code.append([op, arg, line])
    def compile(self, ast):
        for stmt in ast[1]: self.stmt(self.code, stmt)
        self.emit(self.code, "HALT", None, 0)
        return {"main": self.code, "functions": self.functions}
    def stmt(self, code, s):
        tag = s[0]
        if isinstance(s[-1], int): self.line = s[-1]
        if tag == "let":
            self.expr(code, s[2]); self.emit(code, "STORE", s[1], s[3])
        elif tag == "fn":
            body = []
            for st in s[3]: self.stmt(body, st)
            self.emit(body, "CONST", None, s[4]); self.emit(body, "RETURN", None, s[4])
            self.functions[s[1]] = [s[2], body]
        elif tag == "return":
            self.expr(code, s[1]); self.emit(code, "RETURN", None, s[2])
        elif tag == "expr":
            self.expr(code, s[1]); self.emit(code, "POP", None, s[2])
        elif tag == "assign":
            self.expr(code, s[2]); self.emit(code, "STORE", s[1], s[3])
        elif tag == "while":
            start = len(code)
            self.expr(code, s[1])
            jf = len(code); self.emit(code, "JUMP_IF_FALSE", None, s[3])
            breaks = []
            self.loops.append((breaks, start))
            for st in s[2]: self.stmt(code, st)
            self.loops.pop()
            self.emit(code, "JUMP", start, s[3])
            code[jf][1] = len(code)
            for b in breaks: code[b][1] = len(code)
        elif tag == "break":
            breaks, _ = self.loops[-1]
            breaks.append(len(code)); self.emit(code, "JUMP", None, s[1])
        elif tag == "continue":
            _, target = self.loops[-1]
            self.emit(code, "JUMP", target, s[1])
        elif tag == "for":
            # for var in expr { body }  -> iterator protocol via FOR_ITER
            self.expr(code, s[2])
            self.emit(code, "GET_ITER", None, s[4])
            loop_start = len(code)
            self.emit(code, "FOR_ITER", None, s[4])   # arg patched to end
            self.emit(code, "STORE", s[1], s[4])
            breaks = []
            self.loops.append((breaks, loop_start))
            for st in s[3]: self.stmt(code, st)
            self.loops.pop()
            self.emit(code, "JUMP", loop_start, s[4])
            code[loop_start][1] = len(code)
            for b in breaks: code[b][1] = len(code)
        elif tag == "if":
            self.expr(code, s[1])
            jf = len(code); self.emit(code, "JUMP_IF_FALSE", None, s[4])
            for st in s[2]: self.stmt(code, st)
            j = len(code); self.emit(code, "JUMP", None, s[4])
            code[jf][1] = len(code)
            for st in s[3]: self.stmt(code, st)
            code[j][1] = len(code)
    def expr(self, code, e):
        tag = e[0]
        if tag in ("num", "str"): self.emit(code, "CONST", e[1], self.line)
        elif tag == "name": self.emit(code, "LOAD", e[1], self.line)
        elif tag == "point":
            self.expr(code, e[1]); self.expr(code, e[2]); self.emit(code, "POINT", None, self.line)
        elif tag == "list":
            for it in e[1]: self.expr(code, it)
            self.emit(code, "LIST", len(e[1]), self.line)
        elif tag == "not":
            self.expr(code, e[1]); self.emit(code, "NOT", None, self.line)
        elif tag == "member":
            self.expr(code, e[1]); self.emit(code, "MEMBER", e[2], self.line)
        elif tag == "ternary":
            self.expr(code, e[1])
            jf = len(code); self.emit(code, "JUMP_IF_FALSE", None, self.line)
            self.expr(code, e[2])
            j = len(code); self.emit(code, "JUMP", None, self.line)
            code[jf][1] = len(code); self.expr(code, e[3]); code[j][1] = len(code)
        elif tag == "neg":
            self.expr(code, e[1]); self.emit(code, "NEG", None, self.line)
        elif tag == "bin":
            self.expr(code, e[2]); self.expr(code, e[3]); self.emit(code, "BINOP", e[1], self.line)
        elif tag == "index":
            self.expr(code, e[1]); self.expr(code, e[2]); self.emit(code, "INDEX", None, self.line)
        elif tag == "call":
            for a in e[2]: self.expr(code, a)
            self.expr(code, e[1]); self.emit(code, "CALL", len(e[2]), self.line)

def compile_source(src: str) -> dict:
    return Compiler().compile(Parser(lex(src)).parse_program())

# ---------- VM ----------
class VM:
    def __init__(self, bytecode):
        self.bc = bytecode
        self.state: FaceState | None = None
        self.history = []
        # Validator hook: one FaceState snapshot per history panel,
        # in execution order (parallel to history), plus the source
        # line of the builtin call that recorded each panel.  A panel
        # is one state-changing builtin execution, wherever it runs
        # (top level, while/for body, user function) -- validate.py
        # checks these snapshots instead of re-running source lines.
        self.panel_states = []
        self.panel_lines = []
        self.arrow_lines = {}   # panel index -> line of the call
        #                         that drew the arrow on that panel
        #                         (usually the NEXT operation)
        self._call_line = None
        # Set by reorient() (state change with no panel); cleared by
        # the next recorded panel.  If that panel is not a same-state
        # panel (show/annotate/kite), its arrows/symbol land on the
        # stale pre-reorient panel, which the validator must reject.
        self._unrecorded_change = False
        self.stale_panel_problems = []
        # Composite diagram step (begin_group/end_group): while a
        # group is open, operations execute and are checked as
        # usual but record no panel; their arrows gather on the
        # pre-group panel (history[-1], which does not change
        # while the group is open) and end_group records the one
        # result panel.  None = no group open (nesting is an
        # error, so a single slot is enough).
        self._group = None
        self.globals = {
            "VALLEY": "VALLEY", "MOUNTAIN": "MOUNTAIN",
            # TOP/BOTTOM are placements (above/below every staying
            # face), not layer selectors; there is no global
            # top-half/top-n selector in a partial layer order.
            "ALL": "ALL", "TOP": "TOP", "BOTTOM": "BOTTOM",
            "FRONT": "FRONT", "BACK": "BACK",
            "range": lambda n: list(range(int(n))),
            "print": lambda *a: print(*a),
            "at": lambda x, y: f"AT({x},{y})",
            "front_at": lambda pt, n=1: ("SEL", "FRONT_AT", [list(pt), int(n)]),
            "back_at": lambda pt, n=1: ("SEL", "BACK_AT", [list(pt), int(n)]),
            "orig_rect": lambda x1, y1, x2, y2: ("SEL", "ORIG_RECT", [x1, y1, x2, y2]),
            "union": lambda *sels: ("SEL", "UNION", list(sels)),
            "below": lambda sel: ("PLACE", "BELOW", sel),
            "above": lambda sel: ("PLACE", "ABOVE", sel),
            "face_at": lambda pt: self._face_at(pt),
            "bundle_at": lambda pt, n=1: self._bundle_at(pt, n),
            "vertex": lambda pt, tol=2.0: self._vertex(pt, tol),
            "tip": lambda dx, dy: self._tip(dx, dy),
            "midpoint": lambda a, b: ((a[0]+b[0])/2, (a[1]+b[1])/2),
            "along": lambda a, b, t: (a[0]+(b[0]-a[0])*t, a[1]+(b[1]-a[1])*t),
            "paper": self._paper, "paper_rect": self._paper_rect, "turn_over": self._turn_over,
            "rotate": self._rotate, "fold_p2p": self._fold_p2p,
            "fold_line": self._fold_line, "inside_reverse": self._inside_reverse,
            "outside_reverse": self._outside_reverse, "undo": self._undo,
            "faces": lambda: len(self.state.faces) if self.state else 0,
            "crimp": self._crimp, "petal": self._petal,
            "squash": self._squash, "sink": self._sink, "sink_closed": self._sink_closed,
            "rabbit_ear": self._rabbit_ear, "lift": self._lift, "squash_pocket": self._squash_pocket, "collapse_pocket": self._collapse_pocket, "precrease": self._precrease, "precrease_line": self._precrease_line, "collapse_waterbomb": self._collapse_waterbomb, "open_pocket_squash": self._open_pocket_squash, "squash_to": self._squash_to, "split_line": self._split_line, "petal_fold": self._petal_fold, "kite_precrease": self._kite_precrease, "annotate_arrow": self._annotate_arrow, "fold_to_center": self._fold_to_center, "fold_lower_to_center": self._fold_lower_to_center, "reverse_point": self._reverse_point, "reverse_points": self._reverse_points, "show": self._show, "fold_flap": self._fold_flap, "tuck_into_pocket": self._tuck_into_pocket, "fold_points": self._fold_points, "reorient": self._reorient, "show_turn_over": self._show_turn_over, "mark_turn_over": self._mark_turn_over, "export_fold": self._export_fold, "check_creases": self._check_creases,
            "refold": self._refold, "begin_group": self._begin_group, "end_group": self._end_group,
        }
    # --- argument validation: errors name the builtin and the
    # expected type instead of leaking Python tracebacks ---
    def _need_state(self, name):
        if self.state is None:
            raise ValueError(f"{name}: no paper yet -- call paper(100) first")
    @staticmethod
    def _pt(name, v):
        if (isinstance(v, (list, tuple)) and len(v) == 2
                and all(isinstance(c, (int, float)) for c in v)):
            return (float(v[0]), float(v[1]))
        raise TypeError(f"{name}: expected a point (x, y), got {v!r}")
    @staticmethod
    def _num(name, v):
        if isinstance(v, (int, float)): return float(v)
        raise TypeError(f"{name}: expected a number, got {v!r}")
    @staticmethod
    def _kind(name, v):
        if v in ("VALLEY", "MOUNTAIN"): return v
        raise ValueError(f"{name}: kind must be VALLEY or MOUNTAIN, got {v!r}")
    def _face_at(self, pt):
        self._need_state("face_at")
        return self.state.face_region_at(self._pt("face_at", pt))
    def _bundle_at(self, pt, n=1):
        """Capture the top n faces at pt by sheet identity (see
        FaceState.bundle_region_at): the selector keeps naming
        that bundle after precreases split it, unlike front_at
        which re-evaluates by place at each use."""
        self._need_state("bundle_at")
        return self.state.bundle_region_at(
            self._pt("bundle_at", pt), n)
    def _vertex(self, pt, tol=2.0):
        self._need_state("vertex")
        return self.state.vertex_near(self._pt("vertex", pt), float(tol))
    def _tip(self, dx, dy):
        self._need_state("tip")
        return self.state.tip(float(dx), float(dy))
    def _attach_arrow(self, arrow):
        # arrow: (src, dst, kind) or (src, dst, kind, crease_a, crease_b);
        # a panel may carry several arrows (list).  Inside a group
        # history[-1] is still the pre-group panel (intermediate
        # operations record no panel), so arrows gather there --
        # which is why an arrow after a turn_over/rotate inside
        # the group is an error: its coordinates are in the new
        # orientation and cannot be drawn on the pre-group shape.
        if self._group is not None \
                and self._group["orientation_changed"]:
            raise ValueError(
                "group: arrow after turn_over/rotate inside a "
                "group cannot be drawn on the pre-group panel; "
                "end the group before the turn, or put the turn "
                "at the end of the group")
        if self.history:
            name, layers, old = self.history[-1]
            arrows = old if isinstance(old, list) else ([old] if old else [])
            arrows.append(arrow)
            self.history[-1] = (name, layers, arrows)
            self.arrow_lines[len(self.history) - 1] = self._call_line
    def _record(self, name, push=True, arrow=None):
        if self._group is not None:
            # Inside a group: the operation has already executed
            # (and been checked by the engine); it records no
            # panel.  An annotation arrow gathers on the
            # pre-group panel like every other group arrow.
            if arrow is not None:
                for a in (arrow if isinstance(arrow, list)
                          else [arrow]):
                    self._attach_arrow(a)
            if name == "SHOW":
                return      # no fresh panel inside a group
            self._group["ops"] += 1
            if name in ("TURN_OVER", "TURNED_OVER", "ROTATE"):
                self._group["orientation_changed"] = True
            if self._unrecorded_change and name not in (
                    "SHOW", "ANNOTATE", "KITE_PRECREASE", "PAPER"):
                self.stale_panel_problems.append(
                    f"panel {len(self.panel_states)}: state changed "
                    f"without a panel (reorient) before {name} in "
                    "a group, so its arrows would be drawn on the "
                    "pre-change panel -- call show() before "
                    "begin_group()")
                self._unrecorded_change = False
            return
        if push:
            if not hasattr(self, "_states"): self._states = []
            self._states.append(self.state)
        if self._unrecorded_change and name not in (
                "SHOW", "ANNOTATE", "KITE_PRECREASE", "PAPER"):
            self.stale_panel_problems.append(
                f"panel {len(self.panel_states)}: state changed "
                f"without a panel (reorient) before {name}, so its "
                "arrows/symbol would be drawn on the pre-change "
                "panel -- call show() after reorient()")
        self._unrecorded_change = False
        if arrow is not None:
            self.arrow_lines[len(self.history)] = self._call_line
        self.history.append((name, self.state.to_layers(), arrow))
        self.panel_states.append(self.state)
        self.panel_lines.append(self._call_line)
    def _paper(self, size=100, side="FRONT"):
        """Start a sheet with the FRONT (coloured) side up, or with
        side=BACK for the white side up (kabuto: white side up, so
        the finished body is coloured and the band is white).  The
        sheet is flipped before the first panel is recorded, so the
        starting orientation is part of panel 1, not an extra step."""
        if self._group is not None:
            raise ValueError("paper: cannot start a new sheet "
                             "inside a group; end_group() first")
        if side not in ("FRONT", "BACK"):
            raise ValueError(f"paper: bad side {side!r} (FRONT or BACK)")
        self.state = FaceState.paper(float(size))
        if side == "BACK":
            self.state = self.state.turn_over()
        self._record("PAPER")
    def _paper_rect(self, width, height, side="FRONT"):
        """Start a rectangular sheet (boat).  Same side convention
        as paper()."""
        if self._group is not None:
            raise ValueError("paper_rect: cannot start a new sheet "
                             "inside a group; end_group() first")
        if side not in ("FRONT", "BACK"):
            raise ValueError(f"paper_rect: bad side {side!r} (FRONT or BACK)")
        self.state = FaceState.paper_rect(float(width), float(height))
        if side == "BACK":
            self.state = self.state.turn_over()
        self._record("PAPER")
    def _turn_over(self, rotate_deg=0, symbol=1):
        # symbol=0 when the turn-over symbol was already shown on the
        # pre-turn panel via show_turn_over() (reference diagrams
        # draw the symbol on the shape before it is flipped)
        self.state = self.state.turn_over(float(rotate_deg))
        self._record("TURN_OVER" if symbol else "TURNED_OVER")
    def _rotate(self, deg):
        self.state = self.state.rotate(float(deg)); self._record("ROTATE")
    def _fold_p2p(self, src, dst, kind="VALLEY", layers="ALL", place="AUTO"):
        self._need_state("fold_p2p")
        src, dst = self._pt("fold_p2p src", src), self._pt("fold_p2p dst", dst)
        kind = self._kind("fold_p2p", kind)
        self._attach_arrow((src, dst, kind))
        self.state = self.state.fold_p2p(src, dst, kind, layers, place)
        self._record("FOLD_P2P")
    def _fold_line(self, a, b, move, kind="VALLEY", layers="ALL", place="AUTO"):
        self._need_state("fold_line")
        a, b = self._pt("fold_line a", a), self._pt("fold_line b", b)
        kind = self._kind("fold_line", kind)
        self.state = self.state.fold_line(a, b, self._num("fold_line move", move) > 0, kind, layers, place)
        self._record("FOLD_LINE")
    def _inside_reverse(self, src, dst):
        """中割り折り: every distinct point at src reverses as a
        whole to dst, tucked INSIDE the stack (reverse_points
        semantics).  The old TOP/INSIDE fold with allow_bend tore
        points in half and skipped the hinge check."""
        self._need_state("inside_reverse")
        src, dst = self._pt("inside_reverse src", src), self._pt("inside_reverse dst", dst)
        groups = self.state.point_groups(src)
        if not groups:
            raise ValueError(f"inside_reverse: no point at {src}")
        ca, cb = self.state.point_crease_segment(src, dst)
        self._attach_arrow((src, dst, "VALLEY", ca, cb))
        self.state = self.state.reverse_points(src, [dst] * len(groups)
                                               if len(groups) != 2 else [dst, dst],
                                               "INSIDE")
        self._record("INSIDE_REVERSE")
    def _outside_reverse(self, src, dst):
        """かぶせ折り: same crease, but the point wraps around the
        OUTSIDE of the stack and lands on top of it."""
        self._need_state("outside_reverse")
        src, dst = self._pt("outside_reverse src", src), self._pt("outside_reverse dst", dst)
        groups = self.state.point_groups(src)
        if not groups:
            raise ValueError(f"outside_reverse: no point at {src}")
        ca, cb = self.state.point_crease_segment(src, dst)
        self._attach_arrow((src, dst, "MOUNTAIN", ca, cb))
        self.state = self.state.reverse_points(src, [dst] * len(groups)
                                               if len(groups) != 2 else [dst, dst],
                                               "OUTSIDE")
        self._record("OUTSIDE_REVERSE")
    # --- macros: defined as checked sequences of primitive folds ---
    def _crimp(self, a, b, offset, layers="ALL"):
        """段折り: valley fold along a-b, then mountain fold parallel, offset away."""
        import math
        a, b = tuple(a), tuple(b)
        d = (b[0]-a[0], b[1]-a[1]); n = math.hypot(*d)
        normal = (-d[1]/n, d[0]/n)
        a2 = (a[0]+normal[0]*offset, a[1]+normal[1]*offset)
        b2 = (b[0]+normal[0]*offset, b[1]+normal[1]*offset)
        self._need_state("crimp")
        if offset == 0:
            raise ValueError("crimp: offset must be non-zero")
        self.state = self.state.fold_line(a, b, True, "VALLEY", layers)
        self.state = self.state.fold_line(a2, b2, False, "MOUNTAIN", layers)
        self._record("CRIMP")
    def _petal(self, *args):
        raise ValueError("petal() was a flat approximation and is removed: "
                         "use petal_fold(closed, open, left, right), the "
                         "face-graph rewrite (crane steps 9/11)")
    def _squash(self, *args):
        raise ValueError("squash() was a flat approximation and is removed: "
                         "use collapse_pocket(apex, corner, base), the "
                         "face-graph rewrite (crane steps 3-6)")
    def _sink(self, tip, dst, mode="OPEN"):
        """沈め折り: push the point at tip inside the model to dst.
        OPEN sink: the point groups at tip reverse inside the stack
        (crease across the point, tip hidden inside; layers are
        spread so they do not overlap and can be reopened).
        CLOSED sink: sink_closed() -- the point is a closed point
        (one interior sheet vertex, faces around it summing to
        360 degrees), the sink crease connects to existing
        vertices at both ends so the layers lock overlapped
        between the pocket walls, and the outline loses exactly
        the sunk cap.  The old sink() was one mountain fold to
        BOTTOM, which is neither."""
        self._need_state("sink")
        if mode == "CLOSED":
            self._sink_closed(tip, dst)
            return
        if mode != "OPEN":
            raise ValueError(f"sink: mode must be OPEN or CLOSED, got {mode!r}")
        self._inside_reverse(tip, dst)
    def _sink_closed(self, tip, dst):
        """閉じた沈め折り: push the closed point at tip inside to
        dst without opening the layers (preliminary-base sink:
        closed corner to open corner along the crease joining the
        side points).  The engine checks the closed point, the
        crease connecting to existing vertices at both ends, the
        equal-area pocket walls with the sunk bundle locked
        between them in original order, and the outline losing
        exactly the cap.  Diagram: push arrow from the tip, head
        stopping at the sink crease (mountain dash-dot across the
        point), dashed hidden line continuing to the sunk tip
        inside -- an arrow all the way to dst would misread as
        folding the point down on top."""
        self._need_state("sink_closed")
        tip, dst = (self._pt("sink_closed tip", tip),
                    self._pt("sink_closed dst", dst))
        self.state, info = self.state.sink_closed(tip, dst)
        self._attach_arrow((tip, info["crease_mid"], "SINK",
                            info["crease_a"], info["crease_b"], 1, dst,
                            [(info["crease_a"], info["crease_b"])],
                            "MOUNTAIN"))
        self._record("SINK_CLOSED")
    def _rabbit_ear(self, a, b, tip, dst, layers="ALL"):
        """うさぎの耳折り: fold both edges a-tip and b-tip to the
        centre line (kite precreases), then fold the ear point at
        tip down to dst as one panel.  All folds are checked
        primitives; if the flap geometry is not a rabbit ear the
        hinge check raises.  (Old signature rabbit_ear(a,b,tip)
        folded a and b ONTO tip, which is not a rabbit ear.)"""
        self._need_state("rabbit_ear")
        a, b, tip, dst = (self._pt("rabbit_ear", p) for p in (a, b, tip, dst))
        mid = ((a[0]+b[0])/2, (a[1]+b[1])/2)
        # kite folds: a and b land on the tip-mid axis at tip's height
        self.state = self.state.fold_p2p(a, tip, "VALLEY", layers, "TOP",
                                         allow_bend=True)
        self.state = self.state.fold_p2p(b, tip, "VALLEY", layers, "TOP",
                                         allow_bend=True)
        self._attach_arrow((tip, dst, "VALLEY"))
        self.state = self.state.fold_p2p(tip, dst, "VALLEY", layers, "TOP",
                                         allow_bend=True)
        self._record("RABBIT_EAR")
    def _lift(self, src, dst, layers=None):
        """Petal lift: paper bends along existing creases
        (allow_bend).  The lifted bundle is the front layer at
        src by default -- named by place, not by global list
        position; pass front_at(src, n) for a thicker bundle."""
        if layers is None:
            layers = ("SEL", "FRONT_AT", [list(src), 1])
        self._attach_arrow((tuple(src), tuple(dst), "VALLEY"))
        self.state = self.state.fold_p2p(tuple(src), tuple(dst), "VALLEY",
                                         layers, "TOP", allow_bend=True)
        self._record("LIFT")
    def _squash_pocket(self, apex, corner, inside):
        self._attach_arrow((tuple(corner), tuple(apex), "VALLEY"))
        self.state = self.state.squash_pocket(tuple(apex), tuple(corner), tuple(inside))
        self._record("SQUASH_POCKET")
    def _collapse_pocket(self, apex, corner, base):
        # arrow: pocket corner lands on base; crease is its perpendicular
        # bisector clipped to the paper (apex -> midpoint(corner, base))
        self._attach_arrow((tuple(corner), tuple(base), "VALLEY"))
        self.state = self.state.collapse_pocket(tuple(apex), tuple(corner), tuple(base))
        self._record("SQUASH_POCKET")
    def _precrease(self, src, dst, kind="VALLEY", layers="ALL"):
        """Fold src to dst to make a crease, then unfold, as one
        diagram step: the arrow and the crease (valley dashed /
        mountain dash-dot, clipped to the paper) go on the
        pre-operation panel, and the result panel is the same
        shape with faces split along the crease.  The crease is
        recorded in the state (original-sheet segment + kind), so
        it survives unfolding -- the old precrease()+undo() lost
        it, which made collapse_waterbomb inexpressible."""
        self._need_state("precrease")
        src, dst = self._pt("precrease src", src), self._pt("precrease dst", dst)
        kind = self._kind("precrease", kind)
        mid = ((src[0] + dst[0]) / 2, (src[1] + dst[1]) / 2)
        d = (dst[0] - src[0], dst[1] - src[1])
        seg = self.state.line_segment_on_paper(
            (mid[0] - d[1], mid[1] + d[0]), (mid[0] + d[1], mid[1] - d[0]),
            layers)
        self._attach_arrow((src, dst, kind, seg[0], seg[1]))
        self.state = self.state.precrease(src, dst, kind, layers)
        self._record("PRECREASE")
    def _precrease_line(self, a, b, kind="VALLEY", layers="ALL"):
        """Precrease along the explicit line a-b and unfold; the
        crease segment drawn is a-b clipped to the paper (to the
        named faces, when layers names a local flap).  No arrow:
        the line itself is the instruction, so the annotation is
        a CREASE-only arrow (dashed/dash-dot segment, no curved
        arrow along it); pair it with annotate_arrow if a motion
        must be shown."""
        self._need_state("precrease_line")
        a, b = self._pt("precrease_line a", a), self._pt("precrease_line b", b)
        kind = self._kind("precrease_line", kind)
        seg = self.state.line_segment_on_paper(a, b, layers)
        self._attach_arrow((seg[0], seg[1], "CREASE", seg[0], seg[1],
                            1, None, None, kind))
        self.state = self.state.precrease_line(a, b, kind, layers)
        self._record("PRECREASE")
    def _collapse_waterbomb(self, apex, left, right):
        """Collapse the precreased square into the waterbomb base:
        apex is the sheet centre, left/right the base corners.
        Arrows show the far corners travelling to the base
        corners; the crease drawn is the midline (its recorded
        kind decides dashed vs dash-dot).  The engine checks the
        recorded diagonal/midline precreases and their kinds, so
        collapsing an unprecreased sheet raises."""
        self._need_state("collapse_waterbomb")
        apex = self._pt("collapse_waterbomb apex", apex)
        left = self._pt("collapse_waterbomb left", left)
        right = self._pt("collapse_waterbomb right", right)
        self.state, info = self.state.collapse_waterbomb(
            apex, left, right)
        kind = info["midline_kind"]
        self._attach_arrow((info["far_left"], left, kind,
                            info["mid_left"], info["mid_right"]))
        self._attach_arrow((info["far_right"], right, kind,
                            info["mid_left"], info["mid_right"]))
        self._record("COLLAPSE_WATERBOMB")
    def _open_pocket_squash(self, apex, left, right, front_wall):
        """Open the pocket triangle apex/left/right and squash it
        into a square (boat hat -> square).  front_wall names the
        front wall group (face-relative selector: front_at at a
        point in the wall, union(...) over both halves);
        arrows show the base corners travelling together to the
        square's bottom point, crease is the pocket axis."""
        self._need_state("open_pocket_squash")
        apex = self._pt("open_pocket_squash apex", apex)
        left = self._pt("open_pocket_squash left", left)
        right = self._pt("open_pocket_squash right", right)
        self.state, info = self.state.open_pocket_squash(
            apex, left, right, front_wall)
        self._attach_arrow((left, info["bottom"], "VALLEY",
                            apex, info["base_mid"]))
        self._attach_arrow((right, info["bottom"], "VALLEY",
                            apex, info["base_mid"]))
        self._record("OPEN_POCKET_SQUASH")
    def _squash_to(self, a, b, c, d, e, f):
        self._attach_arrow((tuple(b), tuple(e), "VALLEY"))
        self.state = self.state.squash_to(
            [tuple(a), tuple(b), tuple(c)], [tuple(d), tuple(e), tuple(f)])
        self._record("SQUASH")
    def _split_line(self, a, b, layers="ALL"):
        self.state = self.state.split_line(tuple(a), tuple(b), layers)
        self._record("CREASE")
    def _petal_fold(self, closed, open_pt, left, right, layers=None):
        """Petal fold; layers optionally names the outer+inner
        walls of a local flap (selector, e.g. union of bundle_at
        captures), without it the square-base walls are identified
        by sheet area as before.  Lift arrow on the previous
        panel: open point to T, where it actually lands (beyond
        the closed corner -- wani step 7's arrow head is outside
        the square, past its closed corner), crease is the hinge
        line A-B (not the arrow's bisector)."""
        import math as _m
        self._need_state("petal_fold")
        C, O, L, R = (self._pt("petal_fold", p)
                      for p in (closed, open_pt, left, right))
        frac = _m.sqrt(2) - 1
        A = (L[0] + (C[0]-L[0])*frac, L[1] + (C[1]-L[1])*frac)
        B = (R[0] + (C[0]-R[0])*frac, R[1] + (C[1]-R[1])*frac)
        T = (O[0] + (C[0]-O[0]) * _m.sqrt(2),
             O[1] + (C[1]-O[1]) * _m.sqrt(2))
        if self._group is not None or not (self.history and self.history[-1][2]):
            # in a group, an arrow already on the pre-group panel
            # may belong to an earlier sub-operation, not to this
            # lift, so the lift arrow is always drawn
            self._attach_arrow((O, T, "VALLEY", A, B))
        self.state = self.state.petal_fold(C, O, L, R, layers)
        self._record("PETAL_FOLD")
    def _kite_precrease(self, closed, open_pt, left, right):
        """Panel: kite-fold both side corners to the centre line and
        unfold (reference step 7). State unchanged; arrows show the
        corners landing on M, creases are open->A and open->B."""
        import math as _m
        C, O, L, R = (tuple(map(float, p)) for p in (closed, open_pt, left, right))
        frac = _m.sqrt(2) - 1
        A = (L[0] + (C[0]-L[0])*frac, L[1] + (C[1]-L[1])*frac)
        B = (R[0] + (C[0]-R[0])*frac, R[1] + (C[1]-R[1])*frac)
        M = (O[0] + (C[0]-O[0])/_m.sqrt(2), O[1] + (C[1]-O[1])/_m.sqrt(2))
        self._record("KITE_PRECREASE", arrow=[(L, M, "VALLEY", O, A),
                                              (R, M, "VALLEY", O, B)])
    def _annotate_arrow(self, src, dst, crease_a, crease_b):
        """Panel with the same state and one arrow (e.g. lift the point,
        reference step 8, before the squash panel)."""
        self._record("ANNOTATE", arrow=[(tuple(src), tuple(dst), "VALLEY",
                                         tuple(crease_a), tuple(crease_b))])
    def _fold_to_center(self, a, b, dst, layers="ALL"):
        """Reference step 12, one side at a time: fold that side's two
        flaps to the centre line. layers selects the flap stack
        (front = TOP10 of the bird base; after turn_over the back
        flap is the top 18 faces, the folded front pieces sit below)."""
        a, b, dst = tuple(a), tuple(b), tuple(dst)
        self._attach_arrow((a, dst, "VALLEY"))
        self._attach_arrow((b, dst, "VALLEY"))
        self.state = self.state.fold_p2p(a, dst, "VALLEY", layers, "TOP",
                                         allow_bend=True)
        self.state = self.state.fold_p2p(b, dst, "VALLEY", layers, "TOP",
                                         allow_bend=True)
        self._record("FOLD_TO_CENTER")
    def _fold_lower_to_center(self, left, right, bottom, axis, which="FRONT"):
        """Reference step 12: fold the lower edges of the bird base to
        the centre line, one side at a time.  The central part of
        the upper thick triangle (wings/body) stays wide, but each
        crease runs past the side-corner line and ends on the upper
        edge, so the upper triangle's lower corners (the small
        triangles just above the side-corner line) fold in together
        with the lower point.  which=FRONT folds the front layer
        group (upper half of the local stack everywhere on each
        wide face), then after turn_over which="ALL" folds the
        remaining wide side-corner faces (the back group, now
        facing front).  Arrows go from the side corners to their
        landing point on the centre line, with the explicit crease
        segment bottom -> crease top on the upper edge, so the
        dashed line extends into the upper triangle's lower corner
        exactly as far as the flap boundary does."""
        left, right, bottom, axis = (tuple(left), tuple(right),
                                     tuple(bottom), tuple(axis))
        dst, crease_l, crease_r = narrow_lower_geometry(left, right, bottom, axis)
        self._attach_arrow((left, dst, "VALLEY", bottom, crease_l))
        self._attach_arrow((right, dst, "VALLEY", bottom, crease_r))
        self.state = self.state.narrow_lower_point(left, right, bottom, axis, which)
        self._record("FOLD_LOWER_TO_CENTER")
    def _reverse_point(self, src, dst, skip=0, take=8):
        """Reference step 13: inside-reverse only the neck/tail point
        layers (skip/take select them in the stack at src); the wing
        layers sharing the point stay, keeping the long lower point.
        dst may be a list of destinations: each takes `take` layers,
        so the two points split diagonally outward (neck and tail)."""
        src = tuple(src)
        dsts = [tuple(d) for d in dst] if isinstance(dst, list) else [tuple(dst)]
        for d in dsts:
            self._attach_arrow((src, d, "VALLEY"))
            self.state = self.state.reverse_point(src, d, int(skip), int(take))
        self._record("INSIDE_REVERSE_POINTS")
    def _reverse_points(self, src, dsts):
        """Reference step 13: inside-reverse both neck/tail points.
        Each distinct point at src folds as a whole diagonally
        up/out, tucked inside the wing stack.  Arrows attach to the
        current (pre-operation) panel, which must show the lower
        point still pointing down; each arrow carries its explicit
        crease segment across the base of the point, so no dashed
        line is drawn across the body triangle."""
        src = tuple(src)
        dsts = [tuple(d) for d in dsts]
        for d in dsts:
            ca, cb = self.state.point_crease_segment(src, d)
            # bend=-1: arrow sweeps around the outside of the body
            self._attach_arrow((src, d, "VALLEY", ca, cb, -1))
        self.state = self.state.reverse_points(src, dsts)
        self._record("INSIDE_REVERSE_POINTS")
    def _fold_flap(self, arrows, crease_a, crease_b, layers="ALL",
                   place="TOP", kind="VALLEY"):
        """Fold only the selected layers across an explicit crease.

        arrows is a list of [src, dst] pairs drawn on the current
        (pre-operation) panel with the explicit crease segment
        crease_a-crease_b; the moving side is the side of the first
        src.  layers selects the physical layers that move (see
        FaceState._select_layers: "ALL", front_at(pt, n) for a
        front bundle, union(...) over points, orig_rect for one
        region of the sheet); place is where the moved pieces land
        ("TOP" above every staying face, "BOTTOM" below every
        staying face, below(selector) / above(selector) relative
        to named faces).  The engine checks
        area conservation and hinge coincidence/bending, so a flap
        that is attached elsewhere raises instead of tearing."""
        pairs = arrows if arrows and isinstance(arrows[0], list) else [arrows]
        crease_a, crease_b = tuple(crease_a), tuple(crease_b)
        for src, dst in pairs:
            self._attach_arrow((tuple(src), tuple(dst), kind,
                                crease_a, crease_b))
        self.state = self.state.fold_selected(
            crease_a, crease_b, tuple(pairs[0][0]), kind, layers, place)
        self._record("FOLD_FLAP")
    def _tuck_into_pocket(self, src, dst, crease_a, crease_b, layers, pocket, kind="MOUNTAIN"):
        """Tuck src into the pocket named by the pocket selector,
        folding across crease_a-crease_b so src lands on dst hidden
        inside the model (kabuto step 7: back point into the band).
        The pocket is a named part of the model, not a stack depth:
        the engine checks the reflection, that the path enters the
        pocket at a mouth, and that dst ends up hidden under the
        pocket faces.  Diagram annotation follows the semantics:
        the arrow head stops at the pocket mouth (where the tip
        disappears inside), a dashed hidden line continues to dst,
        and only the crease segments not covered by the pocket are
        drawn -- an arrow all the way to the hidden tip, or a crease
        drawn across the band, would misread as folding on top."""
        src, dst = tuple(src), tuple(dst)
        kind = self._kind("tuck_into_pocket", kind)
        self.state, info = self.state.tuck_into_pocket(
            tuple(crease_a), tuple(crease_b), src, dst, layers, pocket,
            kind)
        segs = info["crease_segments"] or [(tuple(crease_a), tuple(crease_b))]
        # arrow[8] is the crease kind: kabuto's point folds behind
        # the band (mountain dash-dot, the default), the balloon's
        # top flap folds down in front (valley dashed, passed in)
        self._attach_arrow((src, info["mouth"], "TUCK",
                            segs[0][0], segs[0][1], 1, dst, segs, kind))
        self._record("TUCK_INTO_POCKET")

    def _fold_points(self, pairs, kind="VALLEY", layers="ALL", place="AUTO"):
        """Fold several points in one diagram step (e.g. both right
        corners to the centre, kohaku step 1): all arrows attach to
        the current pre-operation panel, the folds apply in order,
        and one result panel is recorded."""
        pairs = [(tuple(src), tuple(dst)) for src, dst in pairs]
        for src, dst in pairs:
            self._attach_arrow((src, dst, kind))
        for src, dst in pairs:
            self.state = self.state.fold_p2p(src, dst, kind, layers, place)
        self._record("FOLD_POINTS")
    def _refold(self, fixed, toggles, src, dst, kind="VALLEY",
                place="TOP", above=None):
        """General local squash/refold (SPEC 22): flip the
        folded/open state of the hinges named by toggles
        (original-sheet segments, faces already split along them
        by precrease), holding the fixed-selected faces in place.
        Every other face's new position follows by BFS over the
        hinge graph; an inconsistent toggle set tears the paper
        and is rejected.  This is the operation collapse_pocket
        (preliminary-base flap only) and open_pocket_squash
        (whole pocket to a square) are special cases of: a local
        pocket squash anywhere in the model is one refold.
        src -> dst is the arrow, checked to be a material point
        of a moved face landing at dst; the crease drawn is the
        current image of the hinge at the start of the first
        toggle, in the given kind.  place TOP/BOTTOM is where
        the moved faces land relative to the staying faces, or
        below(selector)/above(selector) inserts the moved block
        into the staying stack under/over the named staying
        faces (a weave between staying layers, wani steps
        14/17/19; naming a moved face is an error);
        the order among the moved faces themselves is derived
        from hinge contact (bundle/wall, pocket axiom, depth,
        recorded crease kind), not from place.  above is an
        optional list of original-sheet point pairs
        [[(x, y), (x, y)], ...] naming a moved face that must
        land above another moved face where they overlap: the
        toggle set does not determine the motion path, so a
        weave the depth convention would choose wrongly (a
        gusset folding under a nearer flipping face, wani
        step 7) is named explicitly and checked, never
        silently dropped."""
        self._need_state("refold")
        src = self._pt("refold src", src)
        dst = self._pt("refold dst", dst)
        kind = self._kind("refold", kind)
        if not isinstance(toggles, list):
            raise TypeError("refold toggles: expected a list of "
                            "segments [[(x, y), (x, y)], ...] in "
                            f"original-sheet coordinates, got {toggles!r}")
        segs = []
        for t in toggles:
            if not isinstance(t, (list, tuple)) or len(t) != 2:
                raise TypeError("refold toggles: each toggle is a "
                                f"segment [(x, y), (x, y)], got {t!r}")
            segs.append([self._pt("refold toggle", t[0]),
                         self._pt("refold toggle", t[1])])
        above_pairs = []
        if above is not None:
            if not isinstance(above, list) or not above:
                raise TypeError(
                    "refold above: expected a non-empty list of "
                    "point pairs [[(x, y), (x, y)], ...] in "
                    f"original-sheet coordinates, got {above!r}")
            for t in above:
                if not isinstance(t, (list, tuple)) or len(t) != 2:
                    raise TypeError(
                        "refold above: each pair is "
                        f"[(x, y), (x, y)], got {t!r}")
                above_pairs.append(
                    (self._pt("refold above", t[0]),
                     self._pt("refold above", t[1])))
        self.state, info = self.state.refold(
            fixed, segs, place, src, dst, above=above_pairs)
        ca, cb = info["crease"]
        self._attach_arrow((src, dst, kind, ca, cb))
        self._record("REFOLD")
    def _begin_group(self):
        """Start a composite diagram step: operations until
        end_group() execute (and are checked) one by one, but
        make one diagram step -- all their arrows gather on the
        panel showing the shape before the group, and end_group
        records the single result panel.  Intermediate shapes
        are not panels, exactly as the intermediate primitive
        folds of crimp/fold_points are not.  Arrows must
        therefore be drawable on the pre-group shape (the
        validator checks arrow tails/heads and crease ends
        against it and the result), and a turn_over/rotate can
        only come at the end of the group, after the last
        arrow.  Groups do not nest."""
        self._need_state("begin_group")
        if self._group is not None:
            raise ValueError(
                "begin_group: groups do not nest (a group is "
                f"already open from line {self._group['line']}); "
                "end_group() first")
        self._group = {"ops": 0, "orientation_changed": False,
                       "line": self._call_line}
    def _end_group(self):
        """Close a composite diagram step and record its result
        panel (see begin_group)."""
        if self._group is None:
            raise ValueError("end_group: no group is open "
                             "(begin_group() first)")
        group, self._group = self._group, None
        if group["ops"] == 0:
            raise ValueError(
                "end_group: empty group (no operation between "
                f"begin_group() on line {group['line']} and "
                "end_group())")
        self._record("GROUP")
    def _reorient(self, deg):
        """Rotate the model in the hand between diagram steps.
        Records no panel; combine with show() on the same line to
        get an operation panel in the new orientation."""
        if self._group is not None:
            raise ValueError("reorient: cannot reorient inside a "
                             "group (the group panel shows the "
                             "pre-group orientation); end_group() "
                             "first, then reorient(); show()")
        self.state = self.state.rotate(float(deg))
        self._unrecorded_change = True
    def _show_turn_over(self):
        """Record the current state as a turn-over panel: the symbol
        is drawn on the pre-turn shape, as in the reference, and the
        following turn_over(..., self.line) records the flipped result.
        Inside a group there is no new panel: the symbol goes on
        the pre-group panel, as mark_turn_over() does."""
        if self._group is not None:
            self._mark_turn_over()
            return
        self._record("TURN_OVER")
    def _mark_turn_over(self):
        """Draw the turn-over symbol on the current panel (the shape
        before flipping, as in the reference); the following
        turn_over(..., self.line) records the flipped result panel."""
        if self.history:
            name, layers, arrow = self.history[-1]
            self.history[-1] = ("TURN_OVER", layers, arrow)
    def _export_fold(self, path):
        """Write the current state's crease pattern as FOLD JSON."""
        self._need_state("export_fold")
        from fold_io import write_fold
        write_fold(self.state, str(path))
        return str(path)
    def _check_creases(self):
        """Maekawa/Kawasaki + layer-order checks on the current
        state; returns the list of problem strings (empty = clean).
        Mountain/valley assignment comes from crease history, the
        layer order is the region-wise partial order -- see
        crease_check.py semantics (SPEC section 19)."""
        self._need_state("check_creases")
        from crease_check import check_state
        out = []
        for kind, violations in check_state(self.state).items():
            out += [f"{kind}: {v}" for v in violations]
        return out
    def _show(self):
        """Record the current state again as its own panel, so the next
        operation's arrows land on a fresh copy of the pre-operation
        shape instead of on the previous result/turn-over panel.
        Rule: an operation panel always shows the pre-operation shape;
        the following panel shows the result."""
        self._record("SHOW")
    def _undo(self):
        # Restore the previous shape, but keep the creases made
        # since: unfolding does not erase a crease.  The restored
        # state's faces are split along the recorded crease lines
        # (original-sheet lines) and the crease record is merged,
        # so fold + undo leaves the same subdivision precrease()
        # leaves.  (The old undo restored the crease-free state.)
        if self._group is not None:
            raise ValueError("undo: cannot undo inside a group; "
                             "end_group() first (undo then undoes "
                             "the whole group)")
        if len(self._states) < 2: raise RuntimeError("nothing to undo")
        current = self.state
        self._states.pop()
        self.state = self._states[-1].with_creases_from(current)
        self._states[-1] = self.state
        self._record("UNDO", push=False)

    def run(self):
        self._exec(self.bc["main"], {})
        if self._group is not None:
            raise ValueError(
                "begin_group: group opened on line "
                f"{self._group['line']} is never closed "
                "(end_group() missing)")
        return self.state

    def _exec(self, code, env):
        stack, pc = [], 0
        while pc < len(code):
            op, arg, line = code[pc]; pc += 1
            try:
                if op == "CONST": stack.append(arg)
                elif op == "LOAD":
                    if arg in env: stack.append(env[arg])
                    elif arg in self.globals: stack.append(self.globals[arg])
                    elif arg in self.bc["functions"]: stack.append(("fn", arg))
                    else:
                        import difflib
                        near = difflib.get_close_matches(
                            arg, list(self.globals) + list(self.bc["functions"]),
                            n=1)
                        hint = f" (did you mean {near[0]!r}?)" if near else ""
                        raise NameError(f"undefined name {arg!r}{hint}")
                elif op == "STORE": env[arg] = stack.pop()
                elif op == "POP": stack.pop()
                elif op == "POINT":
                    y = stack.pop(); x = stack.pop(); stack.append((x, y))
                elif op == "LIST":
                    items = list(stack[-arg:]) if arg else []
                    if arg: del stack[-arg:]
                    stack.append(items)
                elif op == "NEG": stack.append(-stack.pop())
                elif op == "NOT": stack.append(not stack.pop())
                elif op == "MEMBER":
                    obj = stack.pop()
                    stack.append(obj[0] if arg == "x" else obj[1] if arg == "y"
                                 else getattr(obj, arg))
                elif op == "BINOP":
                    r = stack.pop(); l = stack.pop()
                    ops = {"+": lambda: l+r, "-": lambda: l-r, "*": lambda: l*r,
                           "/": lambda: l/r, "%": lambda: l%r, "==": lambda: l==r,
                           "!=": lambda: l!=r, "<": lambda: l<r, ">": lambda: l>r,
                           "<=": lambda: l<=r, ">=": lambda: l>=r,
                           "&&": lambda: bool(l and r), "||": lambda: bool(l or r)}
                    stack.append(ops[arg]())
                elif op == "INDEX":
                    idx = stack.pop(); obj = stack.pop(); stack.append(obj[int(idx)])
                elif op == "GET_ITER": stack.append(iter(stack.pop()))
                elif op == "FOR_ITER":
                    try: stack.append(next(stack[-1]))
                    except StopIteration:
                        stack.pop(); pc = arg
                elif op == "JUMP": pc = arg
                elif op == "JUMP_IF_FALSE":
                    if not stack.pop(): pc = arg
                elif op == "CALL":
                    fn = stack.pop()
                    args = stack[-arg:] if arg else []
                    if arg: del stack[-arg:]
                    # track the innermost call line so _record can
                    # attribute each panel to its builtin call site
                    prev_line, self._call_line = self._call_line, line
                    try:
                        if isinstance(fn, tuple) and fn[0] == "fn":
                            params, body = self.bc["functions"][fn[1]]
                            if len(args) != len(params):
                                raise TypeError(f"{fn[1]} takes {len(params)} args, got {len(args)}")
                            stack.append(self._exec(body, dict(zip(params, args))))
                        else:
                            stack.append(fn(*args))
                    finally:
                        self._call_line = prev_line
                elif op == "RETURN": return stack.pop() if stack else None
                elif op == "HALT": return None
                else: raise RuntimeError(f"bad opcode {op}")
            except Exception as e:
                raise RuntimeError(f"line {line}: {e}") from e
        return None

def save_bytecode(bc: dict, path) -> None:
    """Binary .orib format: magic ORIB, version, JSON payload length, payload."""
    import json as _json, struct as _st
    payload = _json.dumps(bc).encode()
    with open(path, "wb") as f:
        f.write(b"ORIB"); f.write(_st.pack(">HI", 1, len(payload))); f.write(payload)

def load_bytecode(path) -> dict:
    import json as _json, struct as _st
    data = open(path, "rb").read()
    if data[:4] != b"ORIB": raise ValueError("not an OriLang bytecode file")
    version, length = _st.unpack(">HI", data[4:10])
    if version != 1: raise ValueError(f"bytecode version {version} unsupported")
    return _json.loads(data[10:10+length])

def run_source(src: str) -> VM:
    vm = VM(compile_source(src)); vm.run(); return vm

if __name__ == "__main__":
    import sys, pathlib
    src = pathlib.Path(sys.argv[1]).read_text()
    bc = compile_source(src)
    if "--dis" in sys.argv:
        for i, ins in enumerate(bc["main"]): print(i, ins)
        for name, (params, body) in bc["functions"].items():
            print(f"fn {name}({params})")
            for i, ins in enumerate(body): print(" ", i, ins)
    if "--compile" in sys.argv:
        out_bc = pathlib.Path(sys.argv[1]).with_suffix(".orib")
        save_bytecode(bc, out_bc); print("bytecode:", out_bc)
        bc = load_bytecode(out_bc)
    vm = VM(bc); vm.run()
    out = pathlib.Path("output") / (pathlib.Path(sys.argv[1]).stem + "_vm.svg")
    out.write_text(render_svg(vm.history))
    print(f"OK faces={len(vm.state.faces)} steps={len(vm.history)} SVG={out}")
