"""媒体传输增强 video_max_quality 兼容测试。接口与 compat_vpp_test.py 一致：
    python3 compat_vmq_test.py <SDK> <exteraless|NagramXF> [插件文件]
<SDK> 可以是下面三种之一：
  · Python SDK 目录（exteraless：TMessagesProj/src/main/python）
  · NagramXF 的 plugins_pysdk/sdk-*.zip（自动解压到临时目录）
  · 客户端仓库根目录（含 TMessagesProj；NagramXF 会自动找 sdk-arm64-v8a.zip）
客户端 Java 源码从 <SDK> 向上查找 TMessagesProj/src/main/java，也可以用环境变量 VMQ_JAVA_SRC 直接指定。
第 A 节：只读 Java 源码，核对插件用到的类、方法（含参数个数）、字段和静态成员是否存在，
以及插件里照抄的客户端判断（cancelLoading 跳过条件、changePriority 参数顺序）是否还成立。
第 B 节：用真实 SDK 的 Python 模块加载插件（java 层换成假对象），核对 import、调用签名、生命周期和设置页。
最后输出 RESULT <client> PASS/FAIL。不改任何文件。"""
import sys, os, re, types, ast, inspect, traceback, importlib, zipfile, tempfile

SDK = os.path.abspath(sys.argv[1]); NAME = sys.argv[2]
HERE = os.path.dirname(os.path.abspath(__file__))
PLUG = os.path.abspath(sys.argv[3]) if len(sys.argv) > 3 else os.path.join(HERE, "..", "src", "video_max_quality.py")

ok = True
def check(label, cond, extra=""):
    global ok
    print(("  OK   " if cond else "  FAIL ") + label + (" " + extra if extra else ""))
    ok &= bool(cond)

# ---------- 定位 SDK 与 Java 源码 ----------
def find_up(start, rel):
    d = start if os.path.isdir(start) else os.path.dirname(start)
    while True:
        if os.path.isdir(os.path.join(d, rel)):
            return os.path.join(d, rel)
        nd = os.path.dirname(d)
        if nd == d:
            return None
        d = nd

if os.path.isdir(os.path.join(SDK, "TMessagesProj")):
    root = SDK
    py = os.path.join(root, "TMessagesProj/src/main/python")
    zp = os.path.join(root, "TMessagesProj/src/plugin/assets/plugins_pysdk/sdk-arm64-v8a.zip")
    if os.path.isfile(os.path.join(py, "base_plugin.py")):
        SDK = py
    elif os.path.isfile(zp):
        SDK = zp
JAVA = os.environ.get("VMQ_JAVA_SRC") or find_up(SDK, "TMessagesProj/src/main/java")
if SDK.endswith(".zip"):
    tmp = tempfile.mkdtemp(prefix="vmq_sdk_")
    zipfile.ZipFile(SDK).extractall(tmp)
    SDK = tmp
print(f"[{NAME}] SDK={SDK}")
print(f"[{NAME}] JAVA={JAVA}")

src = open(PLUG, encoding="utf-8").read()
tree = ast.parse(src)
meta = {t.targets[0].id: ast.literal_eval(t.value) for t in tree.body if isinstance(t, ast.Assign)
        and isinstance(t.targets[0], ast.Name) and t.targets[0].id.startswith("__")}
print(f"[{NAME}] metadata id={meta.get('__id__')!r} author={meta.get('__author__')!r} version={meta.get('__version__')} "
      f"min={meta.get('__min_version__')} perms={meta.get('__permissions__')}")
check("metadata id / author / permissions", meta.get("__id__") == "video_max_quality" and meta.get("__author__") == "@XVSVT"
      and meta.get("__permissions__") == ["hooks", "messages.send"])

# ---------- A. Java 源码核对 ----------
print("A) client Java source")
_cache = {}
def jsrc(cls):
    if cls not in _cache:
        p = os.path.join(JAVA or "", "org/telegram", cls.replace(".", "/") + ".java")
        try:
            t = open(p, encoding="utf-8", errors="replace").read()
            t = re.sub(r"/\*.*?\*/", " ", t, flags=re.S)
            t = re.sub(r"//[^\n]*", " ", t)
            _cache[cls] = t
        except OSError:
            _cache[cls] = None
    return _cache[cls]

def _params(text, i):
    """i 指向 '('，返回括号内文本和结束位置。"""
    depth, j = 0, i
    while j < len(text):
        c = text[j]
        if c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
            if depth == 0:
                return text[i + 1:j], j
        j += 1
    return "", j

def _count(p):
    p = p.strip()
    if not p:
        return 0
    depth, n = 0, 1
    for c in p:
        if c in "<([":
            depth += 1
        elif c in ">)]":
            depth -= 1
        elif c == "," and depth == 0:
            n += 1
    return n

def decls(cls, name):
    """返回 (参数个数, 参数文本, 方法体开头) 列表：只认声明（后面跟 '{' 或 throws），不认调用。"""
    t = jsrc(cls)
    out = []
    if t is None:
        return out
    for m in re.finditer(r"[\w>\]]\s+" + re.escape(name) + r"\s*\(", t):
        p, end = _params(t, m.end() - 1)
        rest = t[end + 1:end + 200].lstrip()
        if rest.startswith("{") or rest.startswith("throws"):
            pre = t[max(0, m.start() - 120):m.start() + 1].split("\n")[-1]
            if re.search(r"\b(return|new|=)\b", pre):
                continue
            out.append((_count(p), " ".join(p.split()), t[end + 1:end + 4000]))
    return out

def has_field(cls, name):
    t = jsrc(cls)
    return bool(t) and re.search(r"(?m)^\s*(?:(?:public|private|protected|static|final|volatile|transient)\s+)*"
                                 r"[\w.<>\[\], ]+?\s+(?:\w+\s*(?:=[^;,]*)?,\s*)*\b" + re.escape(name) + r"\b\s*(?:=|;|,)", t) is not None

def method(cls, name, n=None, label=None):
    ds = decls(cls, name)
    hit = [d for d in ds if n is None or d[0] == n]
    check(label or f"{cls}.{name}" + (f" ({n} params)" if n is not None else ""), bool(hit),
          "" if hit else ("not found" if not ds else "params: " + "; ".join(f"{d[0]}({d[1][:80]})" for d in ds)))
    return hit

if not JAVA or not os.path.isdir(JAVA):
    check("client Java source found", False, "set VMQ_JAVA_SRC=<client>/TMessagesProj/src/main/java")
else:
    for cls in ("messenger.SendMessagesHelper", "messenger.VideoEditedInfo", "messenger.MediaController",
                "ui.Cells.ChatMessageCell", "messenger.FileLoader", "ui.ActionBar.Theme", "messenger.AndroidUtilities",
                "messenger.MessageObject", "messenger.DownloadController", "ui.PhotoViewer", "messenger.UserConfig",
                "messenger.ApplicationLoader"):
        check(f"file {cls}.java", jsrc(cls) is not None)
    # 1 视频画质
    h = method("messenger.SendMessagesHelper", "createCompressionSettings", 2)
    check("createCompressionSettings returns VideoEditedInfo, arg0 is String path",
          bool(h) and h[0][1].startswith("String") and
          re.search(r"VideoEditedInfo\s+createCompressionSettings\s*\(", jsrc("messenger.SendMessagesHelper") or "") is not None)
    for f in ("originalWidth", "originalHeight", "resultWidth", "resultHeight", "bitrate", "estimatedSize", "estimatedDuration"):
        check(f"field VideoEditedInfo.{f}", has_field("messenger.VideoEditedInfo", f))
    method("messenger.MediaController", "getVideoBitrate", 1)
    method("messenger.MediaController", "makeVideoBitrate", 5)
    method("messenger.MediaController", "extractRealEncoderBitrate", 4)
    # 2 传输进度
    h = method("ui.Cells.ChatMessageCell", "createLoadingProgressLayout", 2)
    check("createLoadingProgressLayout(long, long) writes loadingProgressLayout",
          bool(h) and "long" in h[0][1] and "loadingProgressLayout" in h[0][2][:1500])
    for f in ("documentAttach", "loadingProgressLayout", "backgroundWidth", "infoWidth", "docTitleWidth"):
        check(f"field ChatMessageCell.{f}", has_field("ui.Cells.ChatMessageCell", f))
    method("ui.Cells.ChatMessageCell", "getMessageObject", 0)
    check("static Theme.chat_infoPaint", has_field("ui.ActionBar.Theme", "chat_infoPaint"))
    method("messenger.AndroidUtilities", "dp", 1)
    method("messenger.FileLoader", "getAttachFileName", label="FileLoader.getAttachFileName")
    method("messenger.FileLoader", "getDocumentFileName", 1)
    # 3 后台下载
    h = method("ui.Cells.ChatMessageCell", "cancelLoading", 1)
    if h:
        body = h[0][2][:1500]
        miss = [w for w in ("mediaExists", "putInDownloadsStore", "isDownloading", "PhotoViewer") if w not in body]
        check("cancelLoading still checks the same skip conditions as the plugin", not miss, f"missing {miss}" if miss else "")
    h = method("messenger.FileLoader", "changePriority", 7)
    check("changePriority arg0 is int priority, arg1 is TLRPC.Document",
          bool(h) and re.match(r"int\s+\w+\s*,\s*(?:final\s+)?TLRPC\.Document\b", h[0][1]) is not None,
          h[0][1][:120] if h else "")
    t = jsrc("messenger.FileLoader") or ""
    check("FileLoader.PRIORITY_LOW == 0 (plugin treats arg0 == 0 as LOW)", re.search(r"PRIORITY_LOW\s*=\s*0\s*;", t) is not None)
    method("messenger.FileLoader", "getCurrentLoadingFiles", 1)
    method("messenger.FileLoader", "getInstance", 1)
    for f in ("mediaExists", "putInDownloadsStore", "loadingCancelled", "currentAccount", "messageOwner"):
        check(f"field MessageObject.{f}", has_field("messenger.MessageObject", f))
    for m_, n in (("isStickerDocument", 1), ("isAnimatedStickerDocument", 2), ("isGifDocument", 1),
                  ("isRoundVideoDocument", 1), ("getDocument", 0), ("getId", 0)):
        method("messenger.MessageObject", m_, n)
    method("messenger.DownloadController", "getInstance", 1)
    method("messenger.DownloadController", "isDownloading", 1)
    method("ui.PhotoViewer", "getInstance", 0)
    method("ui.PhotoViewer", "isVisible", 0)
    check("static UserConfig.MAX_ACCOUNT_COUNT", has_field("messenger.UserConfig", "MAX_ACCOUNT_COUNT"))
    method("messenger.UserConfig", "getInstance", 1)
    method("messenger.UserConfig", "isClientActivated", 0)
    check("static ApplicationLoader.applicationContext", has_field("messenger.ApplicationLoader", "applicationContext"))

# ---------- B. 真实 SDK 上加载 ----------
print("B) Python SDK")
class Fake:
    def __init__(s, n="J"): s._n = n
    def __getattr__(s, a):
        if a.startswith("__"): raise AttributeError(a)
        return Fake(s._n + "." + a)
    def __call__(s, *a, **k): return Fake(s._n + "()")
    def __int__(s): return 1
    def __index__(s): return 1
    def __bool__(s): return False
    def __str__(s): return ""
    def __iter__(s): return iter(())
    def __len__(s): return 0
    def __eq__(s, o): return False
    def __hash__(s): return id(s)
    def size(s): return 0
def dynamic_proxy(*ifaces):
    class P:
        def __init__(s, *a, **k): pass
    return P
def static_proxy(*a, **k): return dynamic_proxy()
jmod = types.ModuleType("java"); jmod.jclass = lambda n: Fake(n); jmod.dynamic_proxy = dynamic_proxy
jmod.static_proxy = static_proxy; jmod.jarray = lambda t: (lambda x: x); jmod.jint = int; jmod.jboolean = bool
jmod.jlong = int; jmod.cast = lambda t, o: o; jmod.jfloat = float; jmod.jvoid = None; jmod.Override = lambda *a, **k: (lambda f: f)
jmod.method = lambda *a, **k: (lambda f: f); jmod.constructor = jmod.method
sys.modules["java"] = jmod
for sub in ("java.lang", "java.util"):
    m = types.ModuleType(sub); m.__getattr__ = lambda a: Fake(a); sys.modules[sub] = m
sys.modules["com"] = types.ModuleType("com")
cq = types.ModuleType("com.chaquo"); cq.__path__ = []; sys.modules["com.chaquo"] = cq
cqp = types.ModuleType("com.chaquo.python"); cqp.Python = Fake("Python"); sys.modules["com.chaquo.python"] = cqp
sys.path.insert(0, SDK)

# 1) import
mods = {}
for node in ast.walk(tree):
    if isinstance(node, ast.ImportFrom) and node.module and node.module != "java":
        for a in node.names:
            try:
                m = importlib.import_module(node.module)
                check(f"from {node.module} import {a.name}", hasattr(m, a.name))
                mods[a.name] = getattr(m, a.name, None)
            except Exception as e:
                check(f"import {node.module}", False, repr(e)[:150])

# 2) 调用 SDK 函数的位置参数个数与关键字参数（含 self.hook_method / unhook_method / get_setting）
def sig_ok(target, nargs, kws, bound=False):
    try:
        sig = inspect.signature(target)
    except Exception:
        return True, "no signature"
    ps = list(sig.parameters.values())
    if bound and ps and ps[0].name == "self":
        ps = ps[1:]
    if any(p.kind == p.VAR_POSITIONAL for p in ps):
        pos_ok = True
    else:
        pos = [p for p in ps if p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD)]
        need = [p for p in pos if p.default is p.empty]
        pos_ok = len(need) <= nargs + len([k for k in kws if k in {p.name for p in need}]) and nargs <= len(pos)
    varkw = any(p.kind == p.VAR_KEYWORD for p in ps)
    bad = [k for k in kws if k not in {p.name for p in ps} and not varkw]
    return pos_ok and not bad, f"sig{sig} args={nargs} kw={kws}"

seen = set()
for node in ast.walk(tree):
    if not isinstance(node, ast.Call):
        continue
    fn = node.func; name = target = None; bound = False
    if isinstance(fn, ast.Name) and fn.id in mods and fn.id not in ("jclass", "jfloat", "jint"):
        name, target = fn.id, mods[fn.id]
    elif isinstance(fn, ast.Attribute) and isinstance(fn.value, ast.Name) and fn.value.id == "self" and mods.get("BasePlugin") \
            and fn.attr in ("hook_method", "unhook_method", "get_setting", "set_setting"):
        name, target, bound = "BasePlugin." + fn.attr, getattr(mods["BasePlugin"], fn.attr, None), True
        if target is None:
            check(f"BasePlugin.{fn.attr} exists", False); continue
    if target is None:
        continue
    if inspect.isclass(target):
        target, bound = target.__init__, True
    kws = [k.arg for k in node.keywords if k.arg]
    good, info = sig_ok(target, len(node.args), kws, bound)
    key = (name, len(node.args), tuple(kws))
    if key in seen and good:
        continue
    seen.add(key)
    check(f"line {node.lineno} {name}(...)", good, "" if good else info)

# 3) 生命周期与设置页
ns = {"__name__": "plug"}
try:
    exec(compile(src, "plug", "exec"), ns)
    cls = next(v for v in ns.values() if isinstance(v, type) and v is not mods["BasePlugin"] and issubclass(v, mods["BasePlugin"]))
    P = cls()
    try: P.id = "video_max_quality"
    except Exception: pass
    check("plugin class instantiated", True, cls.__name__)
    check("hook class is SDK MethodHook", issubclass(ns["_Hk"], mods["MethodHook"]))
except Exception:
    check("plugin exec/instantiate", False, traceback.format_exc()[-400:]); print("RESULT", NAME, "FAIL"); sys.exit(1)

store = {}
P.get_setting = lambda k, d=None: store.get(k, d)
P.set_setting = lambda k, v, *a, **k2: store.__setitem__(k, v)
hooked = []
P.hook_method = lambda m, h, *a, **k: hooked.append(h) or object()
P.unhook_method = lambda h: None
ns["_Hk"].__init__  # noqa
for label, fn in (("on_plugin_load", lambda: P.on_plugin_load()),):
    try: fn(); check(label, True)
    except Exception: check(label, False, traceback.format_exc()[-400:])
print("  info: hooks installed with fake Java =", len(hooked), "(0 expected: no real classes, failures are logged)")

S = importlib.import_module("ui.settings")
allowed = tuple(getattr(S, n) for n in ("Header", "Switch", "Divider", "Text", "Selector", "Input") if hasattr(S, n))
count = [0]; keys = []
def walk(items):
    for it in items or []:
        count[0] += 1
        if not isinstance(it, allowed): check("item type", False, repr(it)[:80])
        if getattr(it, "key", None): keys.append(it.key)
        f = getattr(it, "create_sub_fragment", None)
        if f: walk(f())
try:
    walk(P.create_settings()); check("create_settings + sub pages", True, f"{count[0]} items, keys={sorted(set(keys))}")
except Exception:
    check("create_settings", False, traceback.format_exc()[-500:])
check("no setting key collides with log storage key", "log" not in keys)
try:
    pl = importlib.import_module("extera_utils.plugin_loader")
    if hasattr(pl, "_serialize_setting_item"):
        rec = types.SimpleNamespace(instance=P, click_callbacks={}, change_callbacks={}, custom_views={})
        out = [pl._serialize_setting_item(it, rec, "", i, {}) for i, it in enumerate(P.create_settings())]
        check("SDK serializer (_serialize_setting_item)", all(o is not None for o in out), f"{len(out)} rows")
    else:
        print("  --   SDK has no _serialize_setting_item")
except ModuleNotFoundError:
    print("  --   no extera_utils.plugin_loader in this SDK (serializer lives in Java)")
except Exception:
    check("SDK serializer", False, traceback.format_exc()[-300:])

class Prm:
    def __init__(s, args, this=None, res=None): s.args, s.thisObject, s._r, s.set = args, this, res, False
    def getResult(s): return s._r
    def setResult(s, v): s._r, s.set = v, True
for label, fn in (
        ("video hook: client returned null", lambda: P._a_video(Prm(["/x.mp4", 0], res=None))),
        ("label hook: total 0 ignored", lambda: P._a_label(Prm([0, 0], this=Fake("Cell")))),
        ("cancel hook: None message", lambda: P._b_cancel(Prm([None]))),
        ("prio hook: non-LOW priority untouched", lambda: (lambda p: (P._b_prio(p), None if not p.set else
                                                    (_ for _ in ()).throw(AssertionError("changed")))[1])(Prm([3, Fake("Doc")]))),
        ("switch hooks wrapper swallow errors", lambda: ns["_Hk"](P, "t", lambda p: 1 / 0, None).before_hooked_method(Prm([]))),
        ("report", lambda: P._report() if hasattr(P, "_report") else None),
        ("unload", lambda: P.on_plugin_unload())):
    try: fn(); check(label, True)
    except Exception: check(label, False, traceback.format_exc()[-300:])
errs = [l for l in getattr(P, "_l", []) if " ERROR " in l and "[HOOK]" not in l and "[T]" not in l.upper()]
check("no unexpected ERROR lines in dev log", not errs, errs[0][:200] if errs else "")
print("RESULT", NAME, "PASS" if ok else "FAIL")
