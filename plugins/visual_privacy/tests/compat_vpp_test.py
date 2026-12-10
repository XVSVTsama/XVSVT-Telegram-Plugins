"""Visual Privacy 版兼容测试：复制自 plugins/auto_chat_translate/tests/compat/compat_test.py（第 1-4 节原样），第 5 节换成本插件的入口，
另加 hook_method / unhook_method 在真实 SDK 上的调用签名检查。原脚本未改动。"""
import sys, types, ast, inspect, traceback, importlib
SDK = sys.argv[1]; NAME = sys.argv[2]
PLUG = sys.argv[3] if len(sys.argv)>3 else __import__("os").path.join(__import__("os").path.dirname(__import__("os").path.abspath(__file__)), "..", "visual_privacy.plugin")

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
    for attr, val in (("id", "visual_privacy"),):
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
storage = set(ns.get("_STORAGE_KEYS", ())) | {"dev_log_lines", "vpp_marks", "anon_salt", "ui_rev", "vex", "vfw", "vpp_fsrc"}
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

def rec_ser():
    """exteraless：记录行序列化后带 long_callback_id（长按能回到插件）；其它 SDK 只检查行类型。"""
    rows = P._fix_rows(P._records_page())
    try:
        pl = importlib.import_module("extera_utils.plugin_loader")
    except ModuleNotFoundError:
        pl = None
    if pl is None or not hasattr(pl, "_serialize_setting_item"):
        assert any(getattr(r, "on_long_click", None) for r in rows) and all(isinstance(r, allowed) for r in rows)
        return
    r2 = types.SimpleNamespace(instance=P, click_callbacks={}, change_callbacks={}, custom_views={})
    out = [pl._serialize_setting_item(it, r2, "", i, {}) for i, it in enumerate(rows)]
    assert all(o is not None for o in out), "row not serialized"
    lc = [o for o in out if o.get("long_callback_id")]
    assert lc and all(o.get("callback_id") or o.get("sub_page") for o in lc), f"no long_callback_id: {out[:3]}"

def det_ser():
    """明细子页的行：exteraless 序列化后带 long_callback_id 和 callback_id；其它 SDK 只检查行类型。"""
    rows = P._fix_rows(P._rec_detail_page("0:123456"))
    try:
        pl = importlib.import_module("extera_utils.plugin_loader")
    except ModuleNotFoundError:
        pl = None
    if pl is None or not hasattr(pl, "_serialize_setting_item"):
        assert all(isinstance(r, allowed) for r in rows)
        assert not any(getattr(r, "link_alias", None) for r in rows if getattr(r, "on_long_click", None))
        return
    r2 = types.SimpleNamespace(instance=P, click_callbacks={}, change_callbacks={}, custom_views={})
    out = [pl._serialize_setting_item(it, r2, "", i, {}) for i, it in enumerate(rows)]
    assert all(o is not None for o in out), "row not serialized"
    lc = [o for o in out if o.get("long_callback_id")]
    assert lc and all(o.get("callback_id") for o in lc), f"detail rows: {out[:4]}"

def type_ser(t):
    """0.1.3 类型子页（Switch / Selector / Input）：exteraless 用 SDK 序列化器；其它 SDK 只检查行类型。"""
    rows = P._fix_rows(P._type_page(t))
    assert all(isinstance(r, allowed) for r in rows)
    try:
        pl = importlib.import_module("extera_utils.plugin_loader")
    except ModuleNotFoundError:
        return
    if not hasattr(pl, "_serialize_setting_item"):
        return
    r2 = types.SimpleNamespace(instance=P, click_callbacks={}, change_callbacks={}, custom_views={})
    out = [pl._serialize_setting_item(it, r2, "", i, {}) for i, it in enumerate(rows)]
    assert all(o is not None for o in out), "row not serialized"
    assert any(o.get("type") == "selector" for o in out)

# 5) VPP entry points with fake Java objects
hk = ns["_Hook"](P, "bind")
for label, fn in (("hook class is SDK MethodHook", lambda: isinstance(hk, mods["MethodHook"]) or (_ for _ in ()).throw(TypeError("not MethodHook"))),
                  ("hook_method(member, MethodHook()) positional call", lambda: P.hook_method(Fake("Method"), hk)),
                  ("unhook_method(None)", lambda: P.unhook_method(None)),
                  ("hook callback swallows errors", lambda: hk.before_hooked_method(Fake("Param"))),
                  ("apply_mode (no runtime -> fallback)", lambda: P._apply_mode("compat")),
                  ("fallback handler", lambda: P._fb_messages(0, -100123, [], "messagesDidLoad")),
                  ("reapply", lambda: P._reapply("compat")),
                  ("show-all menu", lambda: P._on_show_all({"account": 0, "dialog_id": -100123})),
                  ("edit hook", lambda: P._on_edit(type("Pm", (), {"args": [None] * 11})())),
                  ("send hook (SendMessageParams, no reply)", lambda: P._on_send(type("Pm", (), {"args": [Fake("SendMessageParams")]})())),
                  ("send hook (params None)", lambda: P._on_send(type("Pm", (), {"args": [None]})())),
                  ("dialog index build", lambda: P._build_dialog_index()),
                  ("exception pages", lambda: [P._exc_cat_page(c) for c in ("private", "groups", "channels", "bots", "saved")]),
                  ("exception toggle on/off", lambda: (P._exc_toggle("private", "0:123456", "x", True),
                                                       P._exc_toggle("saved", "0:-100123", "y", True),
                                                       P._exc_toggle("private", "0:123456", "x", False))),
                  ("exception search", lambda: (P._exc_search("vq_private", "abc"), P._exc_search_clear("vq_private"))),
                  ("settings with exceptions", lambda: walk(P.create_settings())),
                  ("clear exceptions", lambda: P._exc_clear()),
                  ("records: add via first mark path", lambda: P._rec_add("0:123456:7", type("MO", (), {"currentAccount": 0,
                                                                     "getDialogId": lambda s: 123456})())),
                  ("records page + main row", lambda: (walk(P._records_page()), walk(P.create_settings()))),
                  ("records long-press / open", lambda: (P._rec_options("0:123456"), P._rec_open("0:123456"))),
                  ("records serialized with long-press callback (exteraless serializer if any)", lambda: rec_ser()),
                  ("records detail page: build, tap (message_id), long-press delete", lambda: (
                      P._rec.setdefault("0:123456", {"name": "", "type": "private", "count": 1, "first_ts": 1, "last_ts": 1, "msgs": []})["msgs"].append(
                          {"mid": 5, "kind": "photo", "from": 123456, "date": 1, "ts": 1}),
                      walk(P._rec_detail_page("0:123456")), det_ser(),
                      [i.on_click() for i in P._rec_detail_page("0:123456") if getattr(i, "on_long_click", None)],
                      P._rec_del_msg("0:123456", 5), walk(P._rec_detail_page("0:123456")))),
                  ("records delete one / delete all / flush", lambda: (P._rec_add("0:-100777:8", type("MO", (), {"currentAccount": 0,
                                                                     "getDialogId": lambda s: -100777})()),
                                                                     P._rec_delete("0:123456"), P._rec_clear(),
                                                                     P._rec_flush(final=True))),
                  ("0.1.3 type pages build (all 6) + serializer", lambda: [type_ser(t) for t in P._SCOPE_ROWS]),
                  ("0.1.3 time mode / input callbacks (valid, invalid, exact)", lambda: (
                      P._tm_mode_cb("groups")(3), P._tm_input_cb("groups", "d")("3"), P._tm_input_cb("groups", "d")("99"),
                      P._tm_mode_cb("groups")(5), P._tm_input_cb("groups", "from")("202601010000"),
                      P._tm_input_cb("groups", "to")("bad"), P._tbounds("groups"), type_ser("groups"),
                      P._tm_mode_cb("groups")(0), P._scope_all_on("private"), P._scope_all_on())),
                  ("0.1.4 AlertDialogBuilder has positive / neutral / negative buttons", lambda: [
                      getattr(mods["AlertDialogBuilder"], m) for m in ("set_positive_button", "set_neutral_button", "set_negative_button")]),
                  ("0.1.4 status dialog: menu click builds text + buttons (group / private / saved / unknown)", lambda: (
                      P._on_status({"account": 0, "dialog_id": -100123}), P._on_status({"account": 0, "dialog_id": 123456}),
                      P._on_status({"account": 0}),
                      [P._status_text(P._status_info(0, d)) for d in (-100123, 123456, 1)],
                      [P._status_buttons(P._status_info(0, d)) for d in (-100123, 123456)])),
                  ("0.1.4 status dialog: every primary action + show-all button", lambda: (
                      store.__setitem__("enabled", False), P._status_act("enable", 0, -100123),
                      store.__setitem__("vs_groups", False), P._status_act("type", 0, -100123),
                      store.__setitem__("vs_groups_peer", False), P._status_act("sender", 0, -100123),
                      P._vex.__setitem__("0:-100123", {"title": "x", "cat": "groups", "ts": 1}), P._status_act("unexc", 0, -100123),
                      [f() for _k, _l, f in P._status_buttons(P._status_info(0, -100123))],
                      [f() for _k, _l, f in P._status_buttons(P._status_info(0, -100123))])),
                  ("0.1.4 status actions wrote [SET] lines", lambda: None if sum("via=status_menu" in l for l in P._logs) >= 4
                      else (_ for _ in ()).throw(AssertionError("missing [SET] via=status_menu"))),
                  ("0.1.4 menu item is the status dialog (single item, id kept)", lambda: None if (P._menu_id is not None
                      and P._refresh_menu() is None) else (_ for _ in ()).throw(AssertionError("menu"))),
                  ("0.1.4 dialog index: needed check + stale cache path (no build on caller thread)", lambda: (
                      P._idx_needed(), P.__setattr__("_dlg_idx", (0.0, {c: [] for c in ns["_EXC_CATS"]}, {})), P._dialog_index())),
                  ("0.1.4 partial count excludes 我发出", lambda: None if P._scope_count()[1] == 12
                      else (_ for _ in ()).throw(AssertionError(str(P._scope_count())))),
                  ("0.1.5 badge hook class is SDK MethodHook (after-hook only)", lambda: None if (isinstance(ns["_BadgeHook"](P), mods["MethodHook"])
                      and "before_hooked_method" not in ns["_BadgeHook"].__dict__) else (_ for _ in ()).throw(TypeError("badge hook"))),
                  ("0.1.5 badge apply without runtime → feature off, no exception", lambda: (P._bd_apply("compat"),
                      None if not P._bd_on else (_ for _ in ()).throw(AssertionError("badge on without runtime")))),
                  ("0.1.5 badge draw callback: off / empty table returns", lambda: (ns["_BadgeHook"](P).after_hooked_method(Fake("Param")),
                      P.__setattr__("_bd_on", True), ns["_BadgeHook"](P).after_hooked_method(Fake("Param")), P.__setattr__("_bd_on", False))),
                  ("0.1.5 badge switch callbacks + settings row", lambda: (P._on_badge(False), P._on_badge(True),
                      P._switch_cb("badge_on", pre=P._on_badge)(False), walk(P.create_settings()))),
                  ("0.1.5 status buttons: no show-all when 0 marks", lambda: None if all(k != "neu" for k, _l, _f in
                      P._status_buttons(P._status_info(0, -100999))) else (_ for _ in ()).throw(AssertionError("neu shown"))),
                  ("report", lambda: P._report()),
                  ("unload", lambda: P.on_plugin_unload())):
    try: fn(); check(label, True)
    except Exception: check(label, False, traceback.format_exc()[-300:])
errs = [en[0] for en in P._log_entries() if " ERROR " in en[0]
        and not any(x in en[0] for x in ("hook_install failed", "hook_bind failed", "hook_badge failed"))]   # 后两种是这里故意触发 / 无 Android 运行时
check("no unexpected ERROR lines in dev log", not errs, (errs[0][:200] if errs else ""))
print("  info: mode after apply_mode =", P._mode, "| hook install errors (expected without Android):",
      sum(1 for l in P._logs if "hook_install failed" in l))
print("RESULT", NAME, "PASS" if ok else "FAIL")
