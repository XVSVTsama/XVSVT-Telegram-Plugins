"""在两套真实 SDK（exteraless 源码 / NagramXF plugins_pysdk 1.4.8.0）的 Python 模块上加载插件：
java 层用通用假对象替代，检查 import、元数据、类/函数签名、设置页结构、事件处理是否报错。"""
import sys, types, ast, inspect, traceback, importlib, os
SDK = sys.argv[1]; NAME = sys.argv[2]
PLUG = sys.argv[3]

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
jmod.jlong = int; jmod.cast = lambda t, o: o; jmod.jfloat=float; jmod.jvoid=None; jmod.Override=lambda *a,**k:(lambda f:f)
jmod.method = lambda *a, **k: (lambda f: f); jmod.constructor = jmod.method
sys.modules["java"] = jmod
for sub in ("java.lang", "java.util"):
    m = types.ModuleType(sub); m.__getattr__ = lambda a: Fake(a); sys.modules[sub] = m
sys.modules["com"] = types.ModuleType("com"); 
cq = types.ModuleType("com.chaquo"); cq.__path__=[]; sys.modules["com.chaquo"]=cq
cqp = types.ModuleType("com.chaquo.python"); cqp.Python = Fake("Python"); sys.modules["com.chaquo.python"]=cqp
sys.path.insert(0, SDK)

ok = True
def check(label, cond, extra=""):
    global ok
    print(("  OK   " if cond else "  FAIL ") + label + (" " + extra if extra else ""))
    ok &= bool(cond)

src = open(PLUG, encoding="utf-8").read()
tree = ast.parse(src)
meta = {t.targets[0].id: ast.literal_eval(t.value) for t in tree.body if isinstance(t, ast.Assign)
        and isinstance(t.targets[0], ast.Name) and t.targets[0].id.startswith("__")}
print(f"[{NAME}] metadata author={meta.get('__author__')!r} version={meta.get('__version__')} min={meta.get('__min_version__')}")

# 1) imports used by the plugin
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

# 2) keyword args of every SDK class/function call match the SDK signature
for node in ast.walk(tree):
    if isinstance(node, ast.Call):
        fn = node.func
        name = fn.id if isinstance(fn, ast.Name) else (fn.attr if isinstance(fn, ast.Attribute) else None)
        target = mods.get(name)
        if isinstance(fn, ast.Attribute) and isinstance(fn.value, ast.Name) and fn.value.id in mods:
            target = getattr(mods[fn.value.id], fn.attr, None); name = fn.value.id + "." + fn.attr
        if target is None or name in ("jclass", "dynamic_proxy"):
            continue
        try:
            sig = inspect.signature(target)
        except Exception:
            continue
        kws = [k.arg for k in node.keywords if k.arg]
        params = sig.parameters
        varkw = any(p.kind == p.VAR_KEYWORD for p in params.values())
        bad = [k for k in kws if k not in params and not varkw]
        if bad:
            check(f"line {node.lineno} {name}({', '.join(kws)})", False, f"unknown kw {bad}")
print("  (keyword/signature scan done)")

# 3) load plugin with real BasePlugin, run lifecycle & settings
ns = {"__name__": "plug"}
try:
    exec(compile(src, "plug", "exec"), ns)
    cls = next(v for v in ns.values() if isinstance(v, type) and v.__name__ != "BasePlugin"
               and issubclass(v, mods["BasePlugin"]) and v is not mods["BasePlugin"])
    P = cls()
    for attr, val in (("id", "jump_to_latest"),):
        try: setattr(P, attr, val)
        except Exception: pass
    check("plugin class instantiated", True, cls.__name__)
except Exception as e:
    check("plugin exec/instantiate", False, traceback.format_exc()[-400:]); print("RESULT", NAME, "FAIL"); sys.exit(1)

# settings storage: use in-memory store so both SDKs behave identically here
store = {}
P.get_setting = lambda k, d=None: store.get(k, d)
P.set_setting = lambda k, v, reload_settings=False: store.__setitem__(k, v)
try:
    P.on_plugin_load(); check("on_plugin_load", True)
except Exception:
    check("on_plugin_load", False, traceback.format_exc()[-400:])

S = importlib.import_module("ui.settings")
allowed = tuple(getattr(S, n) for n in ("Header", "Switch", "Divider", "Text", "Selector", "Input"))
count = [0]; keys = []
def walk(items, depth=0):
    for it in items or []:
        count[0] += 1
        if not isinstance(it, allowed): check("item type", False, repr(it)[:80])
        if getattr(it, "key", None): keys.append(it.key)
        f = getattr(it, "create_sub_fragment", None)
        if f: walk(f(), depth + 1)
try:
    walk(P.create_settings()); check("create_settings + all sub pages", True, f"{count[0]} items")
except Exception:
    check("create_settings", False, traceback.format_exc()[-500:])
storage = {"dev_log_lines", "ui_rev"}
check("no setting key collides with storage keys", not (set(keys) & storage), str(set(keys) & storage))

# 4) settings serialization with the SDK's own serializer when available
try:
    pl = importlib.import_module("extera_utils.plugin_loader")
    if hasattr(pl, "_serialize_setting_item"):
        rec = types.SimpleNamespace(instance=P, click_callbacks={}, change_callbacks={}, custom_views={})
        out = [pl._serialize_setting_item(it, rec, "", i, {}) for i, it in enumerate(P.create_settings())]
        check("SDK serializer (_serialize_setting_item)", all(o is not None for o in out), f"{len(out)} rows")
        # 1.8.3：模拟 Java 按 row_id（owner）找回已打开的子页：入口行副标题变了也要找得到
        def ser_all():
            r2 = types.SimpleNamespace(instance=P, click_callbacks={}, change_callbacks={}, custom_views={})
            return [pl._serialize_setting_item(it, r2, "", i, {}) for i, it in enumerate(P.create_settings())]
        def owner_path(rows, title):
            for i, r in enumerate(rows):
                if r and r.get("sub_page") and r.get("text") == title:
                    return i, r.get("row_id") or r.get("text")
        def resolve(rows, idx, owner):
            c = rows[idx] if idx < len(rows) else None
            if c and c.get("sub_page") and (c.get("row_id") or c.get("text")) == owner:
                return c["sub_page"]
            for r in rows:
                if r and r.get("sub_page") and (r.get("row_id") or r.get("text")) == owner:
                    return r["sub_page"]
            return None
        rows0 = ser_all()
        holders = [(i, r.get("row_id"), r.get("text")) for i, r in enumerate(rows0) if r and r.get("sub_page")]
        P.set_setting("jump_pm", False)
        rows1 = ser_all()
        lost = [t for i, rid, t in holders if resolve(rows1, i, rid) is None]
        check("open sub pages still resolvable after their summary changed", not lost, str(lost))
        P.set_setting("jump_pm", True)
except ModuleNotFoundError:
    print("  --   no extera_utils.plugin_loader in this SDK (serializer lives in Java)")
except Exception:
    check("SDK serializer", False, traceback.format_exc()[-300:])

# 5) event handlers don't raise with fake Java objects
for label, fn in (("messagesDidLoad", lambda: P._on_loaded(0, (-100123, 30, Fake(), False, 5, 9, 3, 0, 2, False, 77, 0, 0, 0, 0))),
                  ("after_load", lambda: P._after_load(0, -100123, 2, 77, 0, 3, 5)),
                  ("refresh all", lambda: [P._refresh(s) for s in list(P._chats.values())]),
                  ("report", lambda: P._report()),
                  ("unload", lambda: P.on_plugin_unload())):
    try: fn(); check(label, True)
    except Exception: check(label, False, traceback.format_exc()[-300:])
# 6) 0.5.4 search box lifecycle on the real SDK modules (unpatched get_setting/set_setting)
try:
    import tempfile, json as _json
    I = S.Input
    check("0.5.4 Input has default + on_change", "default" in I.__dataclass_fields__ and "on_change" in I.__dataclass_fields__)
    ps = importlib.import_module("plugin_settings")
    P2 = cls()
    try: P2.id = "jump_to_latest"
    except Exception: pass
    P2.on_plugin_load()
    if hasattr(ps, "remove_setting"):
        # exteraless：loader 先 instance.set_setting 再 on_change；Input 的值取 instance.get_setting
        pl = importlib.import_module("extera_utils.plugin_loader")
        nsrc = inspect.getsource(pl.notify_setting_changed)
        check("0.5.4 exteraless notify_setting_changed persists via instance.set_setting then calls on_change",
              nsrc.find("instance.set_setting(key, value)") != -1 and nsrc.find("instance.set_setting(key, value)") < nsrc.find("callback = "))
        ssrc = inspect.getsource(pl)
        check("0.5.4 exteraless Input value read via instance.get_setting", "instance.get_setting(item.key, default)" in ssrc)
        calls_ss = []
        orig = type(P2).__mro__[1].set_setting
        type(P2).__mro__[1].set_setting = lambda self, k, v, *a, **kw: calls_ss.append(k)
        ep = P2._exc_page()
        inp = next(i for i in ep if isinstance(i, I))
        rec = types.SimpleNamespace(instance=P2, click_callbacks={}, change_callbacks={"exc_q": inp.on_change}, custom_views={})
        pl.plugins["jump_to_latest"] = rec
        pl.notify_setting_changed("jump_to_latest", "exc_q", _json.dumps("abc"))
        row = pl._serialize_setting_item(next(i for i in P2._exc_page() if isinstance(i, I)), types.SimpleNamespace(instance=P2, click_callbacks={}, change_callbacks={}, custom_views={}), "", 1, {})
        check("0.5.4 exteraless real notify: value kept in memory, shown in row, never persisted",
              P2._tq.get("exc_q") == "abc" and row.get("value") == "abc" and "exc_q" not in calls_ss)
        P2._tq_at["exc_q"] = (-1, 0)
        row = pl._serialize_setting_item(next(i for i in P2._exc_page() if isinstance(i, I)), types.SimpleNamespace(instance=P2, click_callbacks={}, change_callbacks={}, custom_views={}), "", 1, {})
        check("0.5.4 exteraless: other page on top -> row empty", row.get("value") == "")
        pl.plugins.pop("jump_to_latest", None)
        type(P2).__mro__[1].set_setting = orig
    else:
        # Nagram XF：Java setPluginSetting 写进 plugin_settings 模块（文件），再调 on_change；Input 显示 getPluginSettingString(key, default)
        d = tempfile.mkdtemp()
        ps.init(d, None)
        check("0.5.4 NagramXF plugin_settings has get_all_settings/set_all_settings", hasattr(ps, "get_all_settings") and hasattr(ps, "set_all_settings"))
        ps.set_setting("jump_to_latest", "exc_q", "legacy"); ps.set_setting("jump_to_latest", "keep_me", 1)
        P2._tq_migrate()
        f = os.path.join(d, "jump_to_latest", "settings.json")
        disk = _json.load(open(f, encoding="utf-8"))
        check("0.5.4 NagramXF migration removes key from settings.json, keeps others", "exc_q" not in disk and disk.get("keep_me") == 1)
        ep = P2._exc_page(); inp = next(i for i in ep if isinstance(i, I))
        ps.set_setting("jump_to_latest", "exc_q", "abc")        # Java Done
        inp.on_change("abc")                                     # triggerOnChange
        disk = _json.load(open(f, encoding="utf-8"))
        shown = ps.get_setting("jump_to_latest", "exc_q", None)
        inp2 = next(i for i in P2._exc_page() if isinstance(i, I))
        check("0.5.4 NagramXF after Done: key gone from disk, row falls back to default = typed text",
              "exc_q" not in disk and shown is None and inp2.default == "abc")
        P2._tq_at["exc_q"] = (-1, 0)
        inp3 = next(i for i in P2._exc_page() if isinstance(i, I))
        check("0.5.4 NagramXF reopen -> default empty", inp3.default == "" and ps.get_setting("jump_to_latest", "exc_q", None) is None)
    P2.on_plugin_unload()
except Exception:
    check("0.5.4 search lifecycle on real SDK", False, traceback.format_exc()[-500:])

errs = [l for l in P._logs if " ERROR " in l]
check("no ERROR lines in dev log", not errs, (errs[0][:200] if errs else ""))
print("RESULT", NAME, "PASS" if ok else "FAIL")
