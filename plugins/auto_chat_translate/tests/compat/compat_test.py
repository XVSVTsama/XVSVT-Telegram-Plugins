"""在两套真实 SDK（exteraless 源码 / NagramXF plugins_pysdk 1.4.8.0）的 Python 模块上加载插件：
java 层用通用假对象替代，检查 import、元数据、类/函数签名、设置页结构、事件处理是否报错。"""
import sys, os, types, ast, inspect, traceback, importlib
SDK = sys.argv[1]; NAME = sys.argv[2]
PLUG = sys.argv[3] if len(sys.argv)>3 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "auto_chat_translate.plugin")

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
    for attr, val in (("id", "auto_chat_translate"),):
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
storage = {"dialog_sources", "dev_log_lines", "plugin_records", "manual_meta", "exc_chat", "exc_bio", "allow_chat", "allow_bio"}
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
        title = P._t("exc_open_bio") if "exc_open_bio" in P.__class__.__dict__.get("_T_keys", ()) else None
        rows0 = ser_all()
        holders = [(i, r.get("row_id"), r.get("text")) for i, r in enumerate(rows0) if r and r.get("sub_page")]
        before = {t: rid for i, rid, t in holders}
        P.set_setting("bio_dc5", True); P.set_setting("chat_dc1", True)
        rows1 = ser_all()
        lost = []
        for i, rid, t in holders:
            if resolve(rows1, i, rid) is None:
                lost.append(t)
        check("open sub pages still resolvable after their summary changed", not lost, str(lost))
        P.set_setting("bio_dc5", False); P.set_setting("chat_dc1", False)
except ModuleNotFoundError:
    print("  --   no extera_utils.plugin_loader in this SDK (serializer lives in Java)")
except Exception:
    check("SDK serializer", False, traceback.format_exc()[-300:])

# 4b) 1.9.4：例外子页搜索词的生命周期（用 SDK 自己的设置类；exteraless 再走真实的序列化 + notify_setting_changed）
try:
    import json
    QK = ns["_Q_KEYS"]; FR = [None]
    class Pg:
        def __init__(s): s.isFinished = False
        def getParentLayout(s):
            if s.isFinished: return None
            st = types.SimpleNamespace(contains=lambda f: f is FR[0])
            return types.SimpleNamespace(getFragmentStack=lambda: st)
    ns["get_last_fragment"] = lambda: FR[0]
    P.get_setting = lambda k, d=None: cls.get_setting(P, k, d) if k in QK else store.get(k, d)
    P.set_setting = lambda k, v, reload_settings=False: cls.set_setting(P, k, v) if k in QK else store.__setitem__(k, v)
    FR[0] = Pg()
    key = "chat_q_private"
    page = lambda: P._exc_cat_page("chat", "private")
    it = next(i for i in page() if isinstance(i, S.Input) and i.key == key)
    pl = sys.modules.get("extera_utils.plugin_loader")
    if pl is not None and hasattr(pl, "notify_setting_changed"):
        rec = types.SimpleNamespace(instance=P, click_callbacks={}, change_callbacks={}, custom_views={})
        pl.plugins["auto_chat_translate"] = rec
        ser = lambda: [pl._serialize_setting_item(x, rec, "", i, {}) for i, x in enumerate(page())]
        ser()
        pl.notify_setting_changed("auto_chat_translate", key, json.dumps("ali"))
        rows = ser()
        val = next(r for r in rows if r and r.get("type") == "input")["value"]
        check("exteraless notify_setting_changed: value kept in memory, not persisted", val == "ali" and key not in store, repr(val))
        clr = next((r for r in rows if r and r.get("type") == "text" and r.get("icon") == "msg_clear"), None)
        check("exteraless: clear row serialized with a click callback", clr is not None and clr.get("callback_id") in rec.click_callbacks)
        pl.dispatch_setting_click("auto_chat_translate", clr["callback_id"], None)
        val = next(r for r in ser() if r and r.get("type") == "input")["value"]
        check("exteraless dispatch_setting_click on clear row empties search", val == "", repr(val))
        pl.notify_setting_changed("auto_chat_translate", key, json.dumps("ali"))
        FR[0].isFinished = True
        val = next(r for r in ser() if r and r.get("type") == "input")["value"]
        check("exteraless: search cleared after the sub page was left", val == "" and not P._q, repr(val))
        pl.plugins.pop("auto_chat_translate", None)
    else:
        store[key] = "ali"; it.on_change("ali")            # Nagram：Java 先写设置，再 triggerOnChange
        sub = next(i for i in page() if isinstance(i, S.Input)).subtext
        clr = next((i for i in page() if isinstance(i, S.Text) and i.icon == "msg_clear"), None)
        check("NagramXF: search kept while the sub page is open, clear row shown", sub == P._t("search_cur", q="ali") and clr is not None)
        clr.on_click(None)
        check("NagramXF: clear row empties search", not P._q)
        store[key] = "ali"; it.on_change("ali"); FR[0].isFinished = True
        sub = next(i for i in page() if isinstance(i, S.Input)).subtext
        check("NagramXF: search cleared when the sub page is opened again", sub == P._t("search_sub") and not P._q)
    P.get_setting = lambda k, d=None: store.get(k, d)
    P.set_setting = lambda k, v, reload_settings=False: store.__setitem__(k, v)
except Exception:
    check("search lifecycle", False, traceback.format_exc()[-400:])

# 5) event handlers & status page don't raise with fake Java objects
for label, fn in (("dialogIsTranslatable", lambda: P._on_translatable(0, -100123)),
                  ("dialogTranslate", lambda: P._on_translate_changed(0, -100123, True)),
                  ("messagesDidLoad", lambda: P._on_chat_loaded(0, -100123)),
                  ("profile hint", lambda: P._on_profile_hint(0, "userInfoDidLoad")),
                  ("status text", lambda: P._status_text(0, -100123)),
                  ("report", lambda: P._report()),
                  ("unload", lambda: P.on_plugin_unload())):
    try: fn(); check(label, True)
    except Exception: check(label, False, traceback.format_exc()[-300:])
errs = [l for l in P._logs if " ERROR " in l]
check("no ERROR lines in dev log", not errs, (errs[0][:200] if errs else ""))
print("RESULT", NAME, "PASS" if ok else "FAIL")
