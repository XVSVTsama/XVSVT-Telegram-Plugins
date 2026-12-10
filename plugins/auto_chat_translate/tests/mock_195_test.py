import ast, sys, re
p = sys.argv[1]
src = open(p, encoding="utf-8").read()
ok = True
def chk(c, m):
    global ok
    print(("PASS " if c else "FAIL ") + m); ok = ok and c
tree = ast.parse(src)
fn = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_isa"]
chk(len(fn) == 1, "_isa helper exists")
ns = {"jclass": lambda n: (_ for _ in ()).throw(Exception("no"))}
exec(compile(ast.Module(body=fn, type_ignores=[]), p, "exec"), ns)
_isa = ns["_isa"]
class View: pass
class AboutLinkCell(View): pass          # behaves like a Chaquopy jclass: a real type, no isInstance attr
class Anon(AboutLinkCell): pass          # ProfileActivity anonymous subclass
chk(_isa(Anon(), AboutLinkCell), "subclass instance matches without isInstance attr")
chk(not _isa(View(), AboutLinkCell), "plain view does not match")
chk(not _isa(None, AboutLinkCell), "None does not match")
class Fake:
    def isInstance(s, o): return isinstance(o, AboutLinkCell)
chk(_isa(Anon(), Fake()), "mock-style class object falls back to isInstance")
body = src.split("def _isa", 1)[0] + src.split("def _isa", 1)[1].split("\ndef ", 1)[-1] if False else src
outside = re.sub(r"def _isa\(.*?\n(?=\S)", "", src, flags=re.S)
chk(".isInstance(" not in outside, "no direct jclass.isInstance calls outside _isa")
chk('__version__ = "1.9.' in src, "version 1.9.x")
print("ALL PASS" if ok else "SOME FAIL")
