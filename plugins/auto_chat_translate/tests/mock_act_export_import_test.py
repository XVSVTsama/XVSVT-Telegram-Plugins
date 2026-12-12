"""1.9.11 新增测试：中文only + 剪贴板 JSON 导出/导入（校验/确认/拒绝/[SET] 日志只记数量）。
用法：python3 mock_act_export_import_test.py <插件路径>。旧版（1.9.9）上必须失败。"""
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
    show_error=lambda t: bulletins.append(("error", t)))
sys.modules["ui.bulletin"] = bu
class Fake:
    def __init__(s, n="J"): s._n = n
    def __getattr__(s, a):
        if a.startswith("__"): raise AttributeError(a)
        return Fake(s._n + "." + a)
    def __call__(s, *a, **k): return Fake(s._n + "()")
    def __bool__(s): return False
    def __str__(s): return ""
    def __iter__(s): return iter(())
    def __len__(s): return 0
    def __hash__(s): return id(s)
def dynamic_proxy(*i):
    class P:
        def __init__(s, *a, **k): pass
    return P
jmod = types.ModuleType("java")
jmod.jclass = lambda n: Fake(n); jmod.dynamic_proxy = dynamic_proxy
sys.modules["java"] = jmod

src = open(PLUG, encoding="utf-8").read()
ns = {"__name__": "plug"}; exec(compile(src, "plug", "exec"), ns)
check("version 1.9.11", ns["__version__"] == "1.9.11")
check("bilingual name/description kept", "Auto Chat Translate" in ns["__name__"] and "自动翻译" in ns["__name__"])
check("no interface-language selector data", "_LANGS" not in ns and "_LANG_CODES" not in ns)
check("string table is flat Chinese only", isinstance(ns["_T"].get("auto"), str) and "ru" not in ns["_T"])
check("no banned config names", not any(x in src for x in ("NaConfig", "NekoConfig", "ExteraConfig")))

C = ns["AutoChatTranslatePlugin"]
P = C.__new__(C)
P._excs = {"chat": {"0:-100": {"title": "G", "type": "group", "ts": 5}}, "bio": {}}
P._allows = {"chat": {}, "bio": {"0:42": {"title": "U", "type": "private", "ts": 6}}}
P._logs = []; P._memo = None; P._memo_until = 0.0; P._exteraless = False
logs = []
P._log = lambda lv, msg, force=False, mod=None, steps=None, tid=None: logs.append((lv, mod, msg))
P._ui_refresh = lambda why="", from_switch=False: None
store.update({"enabled": False, "chat_dc2": True, "scope_bots": True,
              "anon_salt": "deadbeef", "dev_log_lines": ["x"], "plugin_records": [1],
              "dialog_sources": {"0:1": "p"}, "ui_lang": 2, "ui_rev": 9})

# 导出
P._cfg_export()
data = json.loads(clip["text"]); s = data["settings"]
check("export envelope", data["plugin"] == "auto_chat_translate" and data["version"] == "1.9.11")
check("export includes settings", s["enabled"] is False and s["chat_dc2"] is True and s["scope_bots"] is True
      and s["exc_chat"]["0:-100"]["title"] == "G" and s["allow_bio"]["0:42"]["type"] == "private")
check("export excludes runtime/sensitive", not ({"anon_salt", "dev_log_lines", "plugin_records",
      "dialog_sources", "ui_lang", "ui_rev"} & set(s)))
check("export log count only", logs[-1][1] == "SET" and "exported count=" in logs[-1][2]
      and "deadbeef" not in logs[-1][2])

# 导入：合法 -> 弹窗确认后才应用
good = json.dumps({"plugin": "auto_chat_translate", "version": "1.9.11",
                   "settings": {"enabled": True, "bio_dc5": True,
                                "exc_bio": {"0:7": {"title": "B", "type": "bot", "ts": 1}}}})
P._clip_text = lambda: good
dialogs.clear(); P._cfg_import()
check("import shows confirm dialog", len(dialogs) == 1 and getattr(dialogs[0], "shown", False))
check("not applied before confirm", store["enabled"] is False)
dialogs[0].btn["pos"][1]()
check("applied after confirm", store["enabled"] is True and store["bio_dc5"] is True
      and P._excs["bio"]["0:7"]["title"] == "B" and store.get("x_bio_0:7") is True)
check("import log count only", logs[-1][1] == "SET" and "imported count=3" in logs[-1][2])

# 取消
dialogs.clear(); P._clip_text = lambda: good; P._cfg_import()
store["enabled"] = False; dialogs[0].btn["neg"][1]()
check("cancel leaves settings", store["enabled"] is False and "cancelled" in logs[-1][2])

# 非法整包拒绝
for label, bad in [
    ("not json", "hello"),
    ("wrong plugin", json.dumps({"plugin": "other", "settings": {"enabled": True}})),
    ("unknown key", json.dumps({"settings": {"anon_salt": "x"}})),
    ("bad bool", json.dumps({"settings": {"enabled": 1}})),
    ("bad exc key", json.dumps({"settings": {"exc_chat": {"x": {"title": "t", "type": "group", "ts": 0}}}})),
    ("bad exc entry", json.dumps({"settings": {"exc_chat": {"0:1": {"title": 3, "type": "group", "ts": 0}}}})),
    ("empty settings", json.dumps({"settings": {}})),
]:
    dialogs.clear(); store["enabled"] = False
    P._clip_text = lambda b=bad: b; P._cfg_import()
    check("reject " + label, not dialogs and store["enabled"] is False and "rejected" in logs[-1][2])

print("ALL PASS" if ok else "SOME FAIL")
sys.exit(0 if ok else 1)
