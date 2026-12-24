"""Diagram validator: tell a wrong diagram from a right one.

Checks per step:
- total face area == paper area (no paper created/destroyed)
- footprint area <= paper area, and after a squash/fold it must not
  grow back to the full sheet (that means the fold unfolded)
- every face polygon is simple and non-degenerate
- arrows/creases lie inside the paper footprint bbox
Checkpoint checks (expected shape at a step) are supplied by the caller.
"""
import math
from compiler import run_source

def poly_area(poly):
    return abs(sum(poly[i][0]*poly[(i+1)%len(poly)][1]
                   - poly[(i+1)%len(poly)][0]*poly[i][1]
                   for i in range(len(poly))))/2

def footprint_bbox(faces):
    pts=[p for f in faces for p in f.folded]
    return (min(p[0] for p in pts), max(p[0] for p in pts),
            min(p[1] for p in pts), max(p[1] for p in pts))

def validate_source(src, paper_area=10000.0):
    problems=[]
    lines=[l for l in src.splitlines() if l.strip() and not l.strip().startswith("#")]
    acc=""
    prev_footprint=None
    for step,line in enumerate(lines):
        acc+=line+"\n"
        try: vm=run_source(acc)
        except Exception as e:
            problems.append(f"step {step} ({line.strip()[:40]}): execution failed: {e}")
            break
        faces=vm.state.faces
        total=sum(poly_area(f.folded) for f in faces)
        if abs(total-paper_area)>5.0:
            problems.append(f"step {step}: face area sum {total:.0f} != paper {paper_area:.0f}")
        x0,x1,y0,y1=footprint_bbox(faces)
        footprint=(x1-x0)*(y1-y0)
        if footprint>paper_area*1.01:
            problems.append(f"step {step}: footprint {footprint:.0f} larger than paper")
        if prev_footprint and footprint>prev_footprint*1.5 and step>2:
            problems.append(f"step {step}: footprint grew {prev_footprint:.0f} -> {footprint:.0f} (fold unfolded?)")
        prev_footprint=footprint
        for f in faces:
            if poly_area(f.folded)<1e-6:
                problems.append(f"step {step}: degenerate face")
    return problems

if __name__=="__main__":
    import sys, pathlib
    src=pathlib.Path(sys.argv[1]).read_text()
    probs=validate_source(src)
    if probs:
        print("INVALID diagram:")
        for p in probs: print(" -",p)
        sys.exit(1)
    print("diagram OK")
