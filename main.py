import sys, pathlib
from orilang import run, render_svg
src = pathlib.Path(sys.argv[1]).read_text()
history = run(src)
for i, (name, st) in enumerate(history):
    print(st.to_orilang(i))
out = pathlib.Path("output") / (pathlib.Path(sys.argv[1]).stem + ".svg")
out.parent.mkdir(exist_ok=True)
out.write_text(render_svg(history))
print("SVG:", out)
