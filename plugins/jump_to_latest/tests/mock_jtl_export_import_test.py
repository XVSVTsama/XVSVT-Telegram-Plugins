"""0.5.8 新增测试：中文only + 剪贴板 JSON 导出/导入（校验/确认/拒绝/[SET] 日志只记数量）。
用法：python3 mock_jtl_export_import_test.py <插件路径>。旧版（0.5.6）上必须失败。"""
import json, sys, types

PLUG = sys.argv[1]
ok = True
def check(label, cond):
    global ok
    print(("  OK   " if cond else "  FAIL ") + label)
    ok = ok and bool(cond)

store, clip, dialogs, bulletins = {}, {"text": ""}, [], []

bp = types.ModuleType("base_plugin")
class BasePlugin:
    def get_setting(self, k, d=None): return store.get(k, d)
    def set_setting(self, k, v, reload_settings=False): store[k] = v
    def add_menu_item(self, d): return "m"
    def remove_menu_item(self, i): pass
bp.BasePlugin = BasePlugin
bp.MenuItemData = type("MenuItemData", (), {"__init__": lambda s, **k: s.__dict__.update(k)})
bp.MenuItemType = types.SimpleNamespace(CHAT_ACTION_MENU=1)
sys.modules["base_plugin"] = bp

au = types.ModuleType("android_utils")
au.run_on_ui_thread = lambda f, delay=0: None
au.copy_to_clipboard = lambda s: clip.__setitem__("text", s)
sys.modules["android_utils"] = au
cu = types.ModuleType("client_utils")
cu.get_messages_controller = lambda a=0: None
cu.get_notification_center = lambda a=0: None
cu.get_last_fragment = lambda: types.SimpleNamespace(getParentActivity=lambda: "act")
sys.modules["client_utils"] = cu
hu = types.ModuleType("hook_utils")
hu.get_private_field = lambda o, n: getattr(o, n, None)
hu.set_private_field = lambda o, n, v: setattr(o, n, v)
sys.modules["hook_utils"] = hu
ui = types.ModuleType("ui"); ui.__path__ = []; sys.modules["ui"] = ui
st = types.ModuleType("ui.settings")
class Item:
    def __init__(self, *a, **k): self.__dict__.update(k)
for n in ("Header", "Switch", "Divider", "Text", "Selector", "Input"):
    setattr(st, n, type(n, (Item,), {}))
sys.modules["ui.settings"] = st
al = types.ModuleType("ui.alert")
class AlertDialogBuilder:
    def __init__(self, *a): self.btn = {}; dialogs.append(self)
    def set_title(self, t): self.title = t
    def set_message(self, m): self.msg = m
    def set_positive_button(self, t, l): self.btn["pos"] = (t, l)
    def set_negative_button(self, t, l): self.btn["neg"] = (t, l)
    def set_neutral_button(self, t, l): self.btn["neu"] = (t, l)
    def set_cancelable(self, b): pass
    def set_canceled_on_touch_outside(self, b): pass
    def show(self): self.shown = True
al.AlertDialogBuilder = AlertDialogBuilder
sys.modules["ui.alert"] = al
bu = types.ModuleType("ui.bulletin")
bu.BulletinHelper = types.SimpleNamespace(
    show_info=lambda t: bulletins.append(("info", t)),
    show_error=lambda t: bulletins.append(("err", t)))
sys.modules["ui.bulletin"] = bu

class ClipItem:
    def coerceToText(self, ctx): return clip["text"]
    def getText(self): return clip["text"]
class Clip:
    def getItemCount(self): return 1 if clip["text"] else 0
    def getItemAt(self, i): return ClipItem()
CM = types.SimpleNamespace(getPrimaryClip=lambda: Clip())
CTX = types.SimpleNamespace(getSystemService=lambda name: CM if name == "clipboard" else None)
classes = {"org.telegram.messenger.ApplicationLoader": types.SimpleNamespace(applicationContext=CTX),
           "java.lang.Long": int,
           "java.lang.System": types.SimpleNamespace(identityHashCode=lambda o: id(o))}
class Obj:
    def __init__(self, n="o"): self._n = n
    def __getattr__(self, a):
        if a.startswith("__"): raise AttributeError(a)
        return Obj(self._n + "." + a)
    def __call__(self, *a, **k): return Obj(self._n + "()")
jmod = types.ModuleType("java")
jmod.jclass = lambda n: classes.get(n, Obj(n))
jmod.dynamic_proxy = lambda *i: type("P", (), {"__init__": lambda s, *a, **k: None})
jmod.cast = lambda c, o: o
sys.modules["java"] = jmod

src = open(PLUG, encoding="utf-8").read()
ns = {"__name__": "plug"}
exec(compile(src, "plug", "exec"), ns)
P = ns["JumpToLatestPlugin"]()
P.on_plugin_load()

# --- 中文only ---
check("version 0.5.8", ns.get("__version__") == "0.5.8")
check("__name__/__description__ bilingual kept", "Jump To Latest" in ns["__name__"] and "自动到底" in ns["__name__"])
check("no _LANGS/_LANG_NAMES/_lang/ui_lang", not any(hasattr(P, x) or x in ns for x in ("_LANGS", "_LANG_NAMES"))
      and not hasattr(P, "_lang") and "ui_lang" not in src)
check("_T flat Chinese only", isinstance(ns.get("_T"), dict)
      and not any(isinstance(v, dict) for v in ns["_T"].values())
      and ns["_T"].get("jump") == "打开聊天直接到底")
items = P.create_settings()
check("settings: no language selector, export/import rows",
      not any(getattr(i, "key", "") == "ui_lang" for i in items)
      and {"导出设置到剪贴板", "从剪贴板导入设置"} <= {getattr(i, "text", "") for i in items})

has_cfg = all(hasattr(P, m) for m in ("_cfg_export", "_cfg_import", "_cfg_parse", "_cfg_apply"))
check("export/import methods exist", has_cfg)
if has_cfg:
    # --- 导出 ---
    store.update({"jump": False, "cool_sec": "42", "peek_mode": 0, "sc_bot": False,
                  "pending": {"0:1": {}}, "anon_salt": "secret-salt", "dev_log_lines": ["x"]})
    P._exc = {"0:-100": ["群组甲", "basic"]}
    P._cfg_export()
    data = json.loads(clip["text"])
    s = data.get("settings", {})
    check("export: plugin/version/settings envelope",
          data.get("plugin") == "jump_to_latest" and data.get("version") == "0.5.8" and isinstance(s, dict))
    check("export: values incl. exceptions, numbers as ints",
          s.get("jump") is False and s.get("cool_sec") == 42 and s.get("peek_mode") == 0
          and s.get("sc_bot") is False and s.get("exc_jump") == {"0:-100": ["群组甲", "basic"]})
    check("export: no runtime data / secrets",
          not ({"pending", "anon_salt", "dev_log_lines", "ui_rev", "jump_records", "exc_q"} & set(s))
          and "secret-salt" not in clip["text"])
    check("export: [SET] log count only, no content",
          any("[SET] settings exported count=" in l for l in P._logs)
          and not any("群组甲" in l for l in P._logs))

    # --- 导入：确认后应用 ---
    payload = {"plugin": "jump_to_latest", "version": "0.5.8",
               "settings": {"jump": True, "resume": True, "resume_min": "7", "undo_sec": 30,
                            "sc_bot": True, "peek_mode": 1, "from_link": False,
                            "exc_jump": {"0:5": ["Alice", "contact"]}}}
    clip["text"] = json.dumps(payload, ensure_ascii=False)
    store["jump"] = False; dialogs.clear()
    P._cfg_import()
    check("import: confirm dialog shown, not applied yet",
          len(dialogs) == 1 and getattr(dialogs[0], "shown", False) and store["jump"] is False
          and "8" in dialogs[0].msg)
    dialogs[0].btn["pos"][1]()
    check("import: applied after confirm (types normalized)",
          store["jump"] is True and store["resume"] is True and store["resume_min"] == "7"
          and store["undo_sec"] == "30" and store["peek_mode"] == 1 and store["from_link"] is False
          and P._exc == {"0:5": ["Alice", "contact"]} and store.get("xj_0:5") is True
          and store.get("xj_0:-100") is False)
    check("import: [SET] log count only, no content",
          any("[SET] settings imported count=8" in l for l in P._logs)
          and not any("Alice" in l for l in P._logs))

    # --- 导入：取消不应用 ---
    clip["text"] = json.dumps({"plugin": "jump_to_latest", "settings": {"jump": False}})
    dialogs.clear(); P._cfg_import(); dialogs[0].btn["neg"][1]()
    check("import: cancel keeps current settings", store["jump"] is True
          and any("[SET] settings import cancelled count=1" in l for l in P._logs))

    # --- 导入：非法拒绝 ---
    bad = ["", "not json", "[]", "{}", '{"plugin":"other","settings":{"jump":true}}',
           '{"settings":{}}', '{"settings":{"nope":true}}', '{"settings":{"jump":"yes"}}',
           '{"settings":{"jump":1}}', '{"settings":{"cool_sec":0}}', '{"settings":{"cool_sec":601}}',
           '{"settings":{"cool_sec":"１２"}}', '{"settings":{"cool_sec":1.5}}',
           '{"settings":{"peek_mode":2}}', '{"settings":{"peek_mode":true}}',
           '{"settings":{"exc_jump":{"x":[1,2]}}}', '{"settings":{"exc_jump":{"0:5":["A","bogus"]}}}',
           '{"settings":{"exc_jump":{"0:5":["' + "x" * 41 + '","bot"]}}}',
           '{"settings":{"jump":true},"extra":1}']
    for b in bad:
        clip["text"] = b; dialogs.clear(); bulletins.clear(); store["jump"] = True
        P._cfg_import()
        check(f"import rejects {b[:44]!r}", store["jump"] is True and not dialogs
              and any(k == "err" for k, _t in bulletins))
    check("import: rejections logged [SET] without content",
          any("[SET] settings import rejected" in l for l in P._logs))

    # --- 设置操作 [SET] 日志 ---
    sw = next(i for i in P.create_settings() if getattr(i, "key", "") == "long_top")
    store["long_top"] = False; sw.on_change(False)
    check("switch change logs [SET]", any("[SET] setting long_top=False" in l for l in P._logs))
    P._num_changed("cool_sec", "15")
    check("number change logs [SET]", any("[SET] setting cool_sec=15" in l for l in P._logs))
    check("log title carries version", all(" v0.5.8 " in l or " v0.5.8 [" in l for l in P._logs if "] " in l))

print("ALL PASS" if ok else "SOME FAILED")
sys.exit(0 if ok else 1)
