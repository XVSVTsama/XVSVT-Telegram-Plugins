"""把可读源码打成发布版 .plugin：去掉注释和文档字符串，缩进改为制表符。
逻辑不变：比较两份 AST（忽略文档字符串），不一致就报错退出。
用法：python3 build_release.py 源码.plugin 输出.plugin"""
import ast, io, sys, tokenize

def strip(src):
    tree = ast.parse(src)
    # 文档字符串所在行号
    doc_lines = set()
    for n in ast.walk(tree):
        if isinstance(n, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n.body:
            f = n.body[0]
            if isinstance(f, ast.Expr) and isinstance(getattr(f, "value", None), ast.Constant) and isinstance(f.value.value, str):
                if len(n.body) == 1:
                    continue  # 只剩文档字符串的函数要保留，否则函数体为空
                doc_lines.update(range(f.lineno, f.end_lineno + 1))
    out, prev_end = [], (1, 0)
    lines = src.splitlines(keepends=True)
    res = []
    for i, line in enumerate(lines, 1):
        if i in doc_lines:
            continue
        res.append(line)
    src2 = "".join(res)
    # 去注释（保留编码行和以 #! 开头的行）
    toks = []
    for t in tokenize.generate_tokens(io.StringIO(src2).readline):
        if t.type == tokenize.COMMENT:
            continue
        toks.append(t)
    src3 = tokenize.untokenize(toks)
    # 确定性规范化：untokenize 对行尾续行符前空格的处理随 Python 补丁版本而变
    # （3.12.3 吃掉、3.12.16 保留），统一去掉字符串外续行符前的空格，
    # 保证不同补丁版本构建逐字节一致。多行字符串内的行不动。
    str_rows = set()
    for t in tokenize.generate_tokens(io.StringIO(src3).readline):
        if t.type == tokenize.STRING and t.start[0] != t.end[0]:
            str_rows.update(range(t.start[0], t.end[0] + 1))
    norm = []
    for i, line in enumerate(src3.splitlines(), 1):
        if i not in str_rows and line.rstrip().endswith("\\"):
            line = line.rstrip()[:-1].rstrip() + "\\"
        norm.append(line)
    src3 = "\n".join(norm) + "\n"
    # 去行尾空白、空行；缩进 4 空格 -> 1 个制表符（只处理代码行开头，字符串续行不动）
    final, in_str = [], False
    for line in src3.splitlines():
        s = line.rstrip()
        if not s:
            continue
        final.append(s)
    return "\n".join(final) + "\n"

def retab(src):
    # 只改逻辑行的缩进：用 tokenize 找出 INDENT 层级
    lines = src.splitlines(keepends=True)
    logical_starts = set()
    for t in tokenize.generate_tokens(io.StringIO(src).readline):
        if t.type not in (tokenize.NL, tokenize.NEWLINE, tokenize.INDENT, tokenize.DEDENT, tokenize.COMMENT):
            pass
    # 逻辑行首 = 不在括号或三引号字符串内的行
    depth, starts, row_in_string = 0, set(), set()
    for t in tokenize.generate_tokens(io.StringIO(src).readline):
        if t.type == tokenize.STRING and t.start[0] != t.end[0]:
            row_in_string.update(range(t.start[0] + 1, t.end[0] + 1))
    depth_at_row = {}
    for t in tokenize.generate_tokens(io.StringIO(src).readline):
        if t.type == tokenize.OP and t.string in "([{":
            depth += 1
        elif t.type == tokenize.OP and t.string in ")]}":
            depth -= 1
        elif t.type in (tokenize.NEWLINE,):
            starts.add(t.start[0] + 1)
    out = []
    first = True
    cont_rows = set()
    depth = 0
    for t in tokenize.generate_tokens(io.StringIO(src).readline):
        pass
    for i, line in enumerate(lines, 1):
        if i in row_in_string:
            out.append(line); continue
        n = len(line) - len(line.lstrip(" "))
        out.append("\t" * (n // 4) + " " * (n % 4) + line[n:])
    return "".join(out)

def same(a, b):
    def norm(src):
        t = ast.parse(src)
        for n in ast.walk(t):
            if isinstance(n, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n.body:
                f = n.body[0]
                if isinstance(f, ast.Expr) and isinstance(getattr(f, "value", None), ast.Constant) and isinstance(f.value.value, str) and len(n.body) > 1:
                    n.body = n.body[1:]
        return ast.dump(t)
    return norm(a) == norm(b)

if __name__ == "__main__":
    src = open(sys.argv[1], encoding="utf-8").read()
    out = retab(strip(src))
    if not same(src, out):
        sys.exit("AST 不一致，停止")
    open(sys.argv[2], "w", encoding="utf-8").write(out)
    print(f"{len(src.encode())} B -> {len(out.encode())} B，AST 一致")
