"""储存细化（storage_tuner）0.2.1 兼容测试：复制自 visual_privacy-0.1.0/tests/compat_vpp_test.py（第 1-4 节同源），
第 5 节换成本插件的入口（Java 层是 Fake：所有 jclass 调用都返回空对象，验证每个入口在真实 SDK 上不抛异常）。"""
import sys, types, ast, inspect, traceback, importlib
SDK = sys.argv[1]; NAME = sys.argv[2]
PLUG = sys.argv[3] if len(sys.argv)>3 else __import__("os").path.join(__import__("os").path.dirname(__import__("os").path.abspath(__file__)), "..", "storage_tuner.plugin")

class Fake:
    def __init__(s, n="J"): s._n = n
    def __getattr__(s, a):
        if a.startswith("__"): raise AttributeError(a)
        return Fake(s._n + "." + a)
    def __call__(s, *a, **k):
        for v in a:
            _p2j(v)
        return Fake(s._n + "()")
    def __int__(s): return 1
    def __index__(s): return 1
    def __bool__(s): return False
    def __str__(s): return ""
    def __iter__(s): return iter(())
    def __len__(s): return 0
    def __eq__(s, o): return False
    def __hash__(s): return id(s)
    def size(s): return 0
# 0.2.1：同设备（Chaquopy）规则——代理交给 Java 前必须已调过父类 __init__；经类属性取的 Base.__init__ 不算（见 fake_world.py）
class _PMeta(type):
    def __getattribute__(cls, name):
        if name == "__init__":
            return lambda *a, **k: None
        return type.__getattribute__(cls, name)
PROXIES = []
def _p2j(v):
    if getattr(type(v), "_stg_proxy", False):
        PROXIES.append(type(v).__name__)
        if "_chaquopy_this" not in getattr(v, "__dict__", {}):
            raise AttributeError(f"'{type(v).__name__}' object's superclass __init__ must be called before using it as a Java object")
    return v
def dynamic_proxy(*ifaces):
    class P(metaclass=_PMeta):
        _stg_proxy = True
        def __init__(s, *a, **k): object.__setattr__(s, "_chaquopy_this", 1)
        h = property(lambda s: "PyInvocationHandler")   # 0.2.5: Java field java.lang.reflect.Proxy.h wins over __dict__
    return P
def static_proxy(*a, **k): return dynamic_proxy()
jmod = types.ModuleType("java"); jmod.jclass = lambda n: Fake(n); jmod.dynamic_proxy = dynamic_proxy
jmod.static_proxy = static_proxy; jmod.jarray = lambda t: (lambda x: x); jmod.cast = lambda c, o: o; jmod.jint = int; jmod.jboolean = bool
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
    for attr, val in (("id", "storage_tuner"),):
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
storage = set(ns.get("_STORAGE_KEYS", ())) - {"ui_rev"}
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
        P.set_setting("f1_on", True); P.set_setting("f6_on", True); P.set_setting("f3_group", "12h")
        rows1 = ser_all()
        lost = []
        for i, rid, t in holders:
            if resolve(rows1, i, rid) is None:
                lost.append(t)
        check("open sub pages still resolvable after their summary changed", not lost, str(lost))
        P.set_setting("f1_on", False); P.set_setting("f6_on", False); P.set_setting("f3_group", "14")
except ModuleNotFoundError:
    print("  --   no extera_utils.plugin_loader in this SDK (serializer lives in Java)")
except Exception:
    check("SDK serializer", False, traceback.format_exc()[-300:])


def sub_ser(fn):
    """每个子页：exteraless 用 SDK 序列化器（全部行都能序列化）；其它 SDK 只检查行类型。"""
    rows = P._fix_rows(fn())
    assert all(isinstance(r, allowed) for r in rows), "row type"
    try:
        pl = importlib.import_module("extera_utils.plugin_loader")
    except ModuleNotFoundError:
        return
    if not hasattr(pl, "_serialize_setting_item"):
        return
    r2 = types.SimpleNamespace(instance=P, click_callbacks={}, change_callbacks={}, custom_views={})
    out = [pl._serialize_setting_item(it, r2, "", i, {}) for i, it in enumerate(rows)]
    assert all(o is not None for o in out), "row not serialized"

def hook_iso():
    MH = mods["MethodHook"] if "MethodHook" in mods else importlib.import_module("base_plugin").MethodHook
    H = ns["_H"]
    assert issubclass(H, MH)
    hit = []
    h = H(P, "km", before=lambda prm: hit.append("b"), after=lambda prm: (_ for _ in ()).throw(RuntimeError("x")))
    saved = dict(P._hk_state)
    P._hk_state["km"] = "on"; P._hk["km"] = []
    prm = types.SimpleNamespace(thisObject=None, args=[0, 1])
    h.before_hooked_method(prm); h.after_hooked_method(prm)
    assert hit == ["b"] and P._hk_state["km"] == "dead", P._hk_state
    h.before_hooked_method(prm)
    assert hit == ["b"], "dead part still called"
    P._hk_state.clear(); P._hk_state.update(saved); P._hk.pop("km", None)


def hook_sim():
    saved_hm, saved_m = P.hook_method, P._meth
    P.hook_method = lambda m, h: ("tok", h)
    P._meth = lambda c, n, pt: Fake(c + "." + n)
    saved = dict(P._hk_state)
    try:
        P._hk_state.clear(); P._hk.clear()
        P._hk_install()
        assert all(P._hk_state.get(x) == "on" for x in ns["_PARTS"]), P._hk_state
        assert P._rows_ok() and not any(getattr(i, "text", "") == P._t("integ_off") for i in P.create_settings())
        hs = [h for part in P._hk.values() for _tok, h in part]
        for h in hs:
            for n in range(3):
                prm = types.SimpleNamespace(thisObject=Fake("this"), args=[Fake("a0"), n, Fake("a2")],
                                            getResult=lambda: Fake("r"), setResult=lambda v: None)
                h.before_hooked_method(prm)
                h.after_hooked_method(prm)
        P._f3_page(); P._row_tv("f4"); P._cca_refresh(); P._cca_rebuild(); P._cca_detach()
    finally:
        P.hook_method, P._meth = saved_hm, saved_m
        P._hk_remove("test") if False else None
        P._hk.clear(); P._hk_state.clear(); P._hk_state.update(saved)
        P._logs[:] = [l for l in P._logs if " ERROR " not in l and "[HOOK]" not in l]


def no_bg():
    """后台工作结束。没有 Android UI 线程时 run_on_ui_thread 不执行，下载列表的 _ui_call 会等满 8 秒超时（预期）。"""
    import time as _t
    for _ in range(1500):
        if not P._busy.locked():
            return
        _t.sleep(0.02)
    raise AssertionError("background job did not finish")

# 5) storage_tuner entry points with fake Java objects
for k in ("f1_on", "f3_on", "f5_on", "f6_on"):
    store[k] = True
store.update({"f2_video": "100", "f3_group": "12h", "f6_days": "1"})   # f2_* = 0.2.4 removed category caps (ignored)
for t in list(P._timers):
    t.cancel()
for label, fn in (("Java layer: accounts/dirs/locked/playing/uploading/forever/lookup/kind/title/env", lambda: (
                      P._j.accounts(), P._j.dirs(), P._j.locked(), P._j.playing(), P._j.uploading([0]), P._j.forever([0]),
                      P._j.lookup([0], ["/x/a.jpg"]), P._j.kind("0:-100"), P._j.kind("0:5"), P._j.title("0:5"),
                      P._j.title("0:-100"), P._j.loading([0], "a"), P._j.progress("a"), P._j.env(True))),
                  ("Java layer: download snapshot / save base / save name / ayu dir", lambda: (
                      P._j.dl_snapshot([0]), P._j.save_base(), P._j.save_name(), P._j.ayu_dir())),
                  ("save folder: no Download dir → refused, nothing deleted", lambda: (
                      P._dirs.clear(), None if P._run_save("manual", None)[0] == 0 and P._save_info.get("why") else
                      (_ for _ in ()).throw(AssertionError(str(P._save_info))))),
                  ("rule run (all features on, fake Java) no exception", lambda: P._run("manual")),
                  ("async run + measure finish", lambda: (P._run_async("manual", notify=True), no_bg(),
                                                          P._measure_async("manual", notify=True), no_bg())),
                  ("download snapshot without UI thread → skipped, not crashed", lambda: None if any(
                      "snapshot unavailable" in l for l in P._logs) else (_ for _ in ()).throw(AssertionError("no f5 step"))),
                  ("tick (interval + low space)", lambda: (P.__setattr__("_last_auto", 0), P._tick(), no_bg(),
                                                          P.__setattr__("_last_low_chk", 0), P._tick(), no_bg())),
                  ("sub pages build + serializer (hub, f1-f6, log)", lambda: [sub_ser(f) for f in (
                      P._hub_page, P._f1_page, P._f3_page, P._f4_page, P._f5_page, P._f6_page, lambda: P._f6_page(False), P._log_items)]),
                  ("exception + record pages for every feature", lambda: [(sub_ser(lambda f=f: P._x_page(f)), sub_ser(lambda f=f: P._rec_page(f)))
                                                                         for f in ns["_FEATS"]]),
                  ("exception toggle / clear", lambda: (P._x_toggle("f1", "0:5", "x", True), P._x_toggle("f6", "Chat", "Chat", True),
                                                        P._x_clear("f1"), P._x_clear("f6"))),
                  ("records add / show / clear", lambda: (P._rec_add("f1", "manual", 1, 10, 0, ["a"]), P._rec_show(P._rec[-1]),
                                                          P._rec_clear("f1"), P._rec_flush(final=True))),
                  ("AlertDialogBuilder has positive / negative / neutral buttons", lambda: [
                      getattr(mods["AlertDialogBuilder"], m) for m in ("set_positive_button", "set_neutral_button", "set_negative_button")]),
                  ("AlertDialogBuilder.get_dialog exists (keep-media custom dialog stays open: setDismissDialogByButtons)", lambda: [
                      getattr(mods["AlertDialogBuilder"], m) for m in ("get_dialog", "dismiss", "show")]),
                  ("input callbacks (valid / rejected) + switch callback", lambda: (
                      P._input_cb("f1_mb", lambda s: s if ns["_parse_int"](s, 1, 9999999) else None, str)("１００"),
                      P._input_cb("f1_mb", lambda s: s if ns["_parse_int"](s, 1, 9999999) else None, str)("300"),
                      P._switch_cb("f1_on")(False))),
                  ("[SET] lines written", lambda: None if sum("[SET]" in l for l in P._logs) >= 5
                      else (_ for _ in ()).throw(AssertionError("missing [SET]"))),
                  ("settings page (Chinese only, 0.3.0) + export / import rows", lambda: None if (
                      walk(P.create_settings()) or True) and any(getattr(i, "on_click", None) == P._export for i in P.create_settings())
                      and any(getattr(i, "on_click", None) == P._import for i in P.create_settings()) else
                      (_ for _ in ()).throw(AssertionError("no export/import rows"))),
                  ("export data round-trips through the import check (0.3.0)", lambda: None if (
                      P._imp_check(__import__("json").dumps(P._exp_data()))[1] is None and
                      P._imp_check("{bad")[1][0] == "invalid_json") else (_ for _ in ()).throw(AssertionError("export/import check"))),
                  ("report / copy / clear log", lambda: (P._report(), P._copy_report(), P._clear_logs())),
                  ("hooks on SDK without runtime: every part failed/skipped, WARN logged", lambda: None if (
                      all(P._hk_state.get(x) in ("failed", "skipped") for x in ns["_PARTS"])) else
                      (_ for _ in ()).throw(AssertionError(str(P._hk_state)))),
                  ("plugin settings: integration-off row + fallback hub reachable", lambda: None if (
                      any(getattr(i, "text", "") == P._t("integ_off") for i in P.create_settings()) and
                      any(getattr(i, "text", "") == P._t("hub") for i in P.create_settings())) else
                      (_ for _ in ()).throw(AssertionError("no fallback"))),
                  ("f3 page has duration inputs while popup hook is unavailable", lambda: None if any(
                      isinstance(i, S.Input) for i in P._f3_page()) else (_ for _ in ()).throw(AssertionError("no inputs"))),
                  ("hint row opens storage page (fake Java) without exception", lambda: P._open_cca()),
                  ("_H subclasses the SDK MethodHook; callback errors stay inside the hook", hook_iso),
                  ("simulated install (all parts on) + every handler with fake Java params", hook_sim),
                  ("client sync helpers (keep media / cache limit / 3-stop slider / fine bar / row popups) with fake Java", lambda: (
                      store.update({"f3_group": "10d", "f1_on": True, "f1_mb": "3000"}), P._sync_all("test"),
                      P._km_input("group", "6", "h"), P._km_input("group", "６", "d"),
                      P._on_slider(1, 0), P._sl_end(1), P._fb_change(1, 0, 5), P._cap_set(0, 200, "test"), P._cap_set(1, 12300, "test"),
                      P._cap_set(2, 0, "test"), P._cap_state(), P._sl_all(), P._cap_after(),
                      [P._row_pop(Fake("act"), f, Fake("view"), 1.0, 2.0) for f in ("f4", "f5", "f6")],
                      [P._row_tv(f) for f in ("f4", "f5", "f6")], P._mb_txt(12300))),
                  ("dynamic_proxy objects handed to Java have called super().__init__() (device rule)", lambda: (
                      Fake("lv").set(Fake("f"), ns["_proxy"]("org.telegram.ui.Components.RecyclerListView$OnItemClickListenerExtended",
                                                               ns["_LC_M"])(Fake("orig"), p=P, a=Fake("act"))),
                      Fake("v").set(Fake("f"), ns["_proxy"]("org.telegram.ui.Components.SlideChooseView$Callback", ns["_SC_M"])(Fake("o"), p=P, sid=1)),
                      Fake("fb").set(1, ns["_proxy"]("org.telegram.messenger.Utilities$CallbackReturn", ns["_FT_M"])(None, p=P, k=100),
                                     ns["_proxy"]("org.telegram.messenger.Utilities$Callback", ns["_FC_M"])(None, p=P, sid=1, r=0)),
                      Fake("item").setOnClickListener(ns["_click_proxy"](lambda v: None)),
                      None if len(set(PROXIES)) >= 5 else (_ for _ in ()).throw(AssertionError(str(PROXIES))))),
                  ("unload", lambda: P.on_plugin_unload())):
    try: fn(); check(label, True)
    except Exception: check(label, False, traceback.format_exc()[-300:])
errs = [en[0] for en in P._log_entries() if " ERROR " in en[0]]
check("no unexpected ERROR lines in dev log", not errs, (errs[0][:200] if errs else ""))
print("RESULT", NAME, "PASS" if ok else "FAIL")
