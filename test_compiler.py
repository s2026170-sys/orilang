from compiler import run_source, compile_source, save_bytecode, load_bytecode
import tempfile, os
def check(src, expect_faces=None):
    vm = run_source(src)
    if expect_faces is not None:
        assert len(vm.state.faces) == expect_faces, (len(vm.state.faces), expect_faces)
    return vm
check("paper(100); fold_p2p((0,0),(100,100),VALLEY);", 2)
check("paper(100); let i=0; while i<3 { i=i+1; } print(i);")
check("paper(100); for i in range(10) { if i==2 { break; } print(i); }")
# impossible fold must be rejected
try:
    check("paper(100); fold_p2p((0,0),(100,100),VALLEY); fold_p2p((100,0),(0,100),VALLEY); fold_line((50,50),(50,100),1,VALLEY,front_at((25,75),1));")
    raise AssertionError("impossible fold was accepted")
except RuntimeError as e:
    assert "tear" in str(e), e
# bytecode roundtrip
bc = compile_source("paper(100);")
with tempfile.NamedTemporaryFile(suffix=".orib", delete=False) as f: path = f.name
save_bytecode(bc, path); assert load_bytecode(path) == bc; os.unlink(path)
print("all tests passed")
