# Visual Privacy 0.1.8 新增测试：中文only + 剪贴板 JSON 导出/导入。Java 层全部用假对象。
# 用法：python3 mock_vpp_export_import_test.py [插件路径]
# 旧版（0.1.6 .plugin）上必须失败：无导出/导入、无中文only。
import sys, os, types, json, copy, threading

def mod(n, **kw):
    m = types.ModuleType(n); m.__dict__.update(kw); sys.modules[n] = m; return m

class Item:
    def __init__(s, **k): s.__dict__.update(k)
class Any:
    def __init__(s, *a, **k): pass
    def __getattr__(s, n): return Any()
    def __call__(s, *a, **k): return Any()

class BasePlugin:
    def __init__(s): s._st = {}; s.menus = {}
    def get_setting(s, k, d=None): return s._st.get(k, d)
    def set_setting(s, k, v, reload_settings=False): s._st[k] = v
    def add_menu_item(s, data): s.menus[data.item_id] = data; return data.item_id
    def remove_menu_item(s, i): s.menus.pop(i, None)
    def log(s, *a): pass
mod("base_plugin", BasePlugin=BasePlugin, MenuItemData=Item,
    MenuItemType=Item(CHAT_ACTION_MENU="CHAT_ACTION_MENU"), MethodHook=object)
CLIP = {"text": ""}
def copy_to_clipboard(t): CLIP["text"] = t
mod("android_utils", run_on_ui_thread=lambda f, *a: f(), copy_to_clipboard=copy_to_clipboard)
mod("client_utils", get_messages_controller=lambda a: Any(), get_notification_center=lambda a: Any(),
    get_last_fragment=lambda: None)
mod("ui"); mod("ui.settings", Header=Item, Switch=Item, Divider=Item, Text=Item, Selector=Item, Input=Item)
mod("ui.alert", AlertDialogBuilder=Any)
mod("ui.bulletin", BulletinHelper=Item(show_info=lambda t: None))
mod("java", jclass=lambda n: Any(), dynamic_proxy=lambda c: object)

path = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "src", "visual_privacy.py")
SRC = open(path, encoding="utf-8").read()
ns = {"__name__": "plug"}
exec(compile(SRC, "plug", "exec"), ns)
C = ns["VisualPrivacyPlugin"]

fails = []; npass = [0]
def chk(name, cond):
    print(("PASS " if cond else "FAIL ") + name)
    if cond: npass[0] += 1
    else: fails.append(name)

ALERTS, BUL, CALLS = [], [], []
def fresh(st=None):
    p = C()
    if st: p._st.update(st)
    p._alive = True; p._memo = None; p._memo_until = 0.0; p._cc = None
    p._exteraless = False; p._ssd = False; p._hook_dead = False; p._hook_fail = ""
    p._bd_dead = False; p._bd_state = "off"; p._bd_hook = None; p._hooks = []; p._mode = "none"
    p._logs = []; p._log_chars = 0; p._seen = {}; p._salt = b"test-salt"; p._anon_cache = {}
    p._vex = {}; p._vfw = {}; p._rec = {}; p._tip_keep = None
    p._scope_cache = {}; p._tb = {}; p._recov = {}; p._lock = threading.RLock()
    p._ui_lang = 0   # 旧版（0.1.6）需要；新版无此属性也不影响
    if hasattr(p, "_vt_load"): p._vt_load()
    p._schedule_persist = lambda: None
    p._show_alert = lambda title, msg, buttons=None: ALERTS.append((title, msg, buttons))
    p._bulletin = lambda t: BUL.append(t)
    p._apply_mode = lambda why: CALLS.append(("mode", why))
    p._bd_apply = lambda why: CALLS.append(("badge", why))
    p._reapply = lambda why: CALLS.append(("reapply", why))
    p._ui_refresh = lambda why="", from_switch=False: CALLS.append(("ui", why))
    ALERTS.clear(); BUL.clear(); CALLS.clear(); CLIP["text"] = ""
    return p

def logs(p): return "\n".join(p._logs)
def find(items, text=None, key=None):
    for it in items:
        if text is not None and getattr(it, "text", None) == text: return it
        if key is not None and getattr(it, "key", None) == key: return it

# ================================================================ 中文only
chk("version 0.1.8, author @XVSVT, bilingual name kept",
    ns.get("__version__") == "0.1.8" and ns.get("__author__") == "@XVSVT"
    and "视觉隐私" in ns.get("__name__", "") and "Visual Privacy" in ns.get("__name__", ""))
T = ns.get("_T") or {}
chk("zh-only: flat Chinese _T, no language tables/months/switch",
    bool(T) and all(isinstance(v, str) for v in T.values()) and "lang" not in T
    and not any(k in ns for k in ("_LANGS", "_LANG_CODES", "_MONTHS", "_T13", "_T14", "_T15"))
    and not hasattr(C, "_on_lang_change") and not hasattr(C, "_lang"))
chk("zh-only: no Russian/Persian UI strings or forbidden config names in source",
    "Русский" not in SRC and "فارسی" not in SRC
    and not any(x in SRC for x in ("NaConfig", "NekoConfig", "ExteraConfig")))
P = fresh({"ui_lang": 2})   # 旧版残留语言设置
items = P.create_settings()
keys = [getattr(i, "key", None) for i in items]
chk("zh-only: settings page Chinese, no ui_lang selector, export/import rows present",
    "ui_lang" not in keys and find(items, text="导出设置") is not None and find(items, text="导入设置") is not None
    and find(items, key="enabled").text == "自动打码")
chk("export/import methods exist", all(hasattr(P, m) for m in
    ("_on_export", "_on_import", "_validate_import", "_apply_import", "_export_settings", "_clipboard_text")))

# ================================================================ 导出
P = fresh({"vs_groups": True, "vs_contacts": True, "recover_revealed": True,
           "vt_groups_mode": 3, "vt_groups_d": "5", "vt_secret_mode": 5,
           "vt_secret_from": "202601010000", "vt_secret_to": "202701010000"})
P._vex = {"0:201": {"title": "AliceSecretTitle", "cat": "private", "ts": 7}}
P._vfw = {"0:-700": {"title": "SrcTitle", "cat": "saved", "ts": 8}}
_row = find(P.create_settings(), text="导出设置")
if _row is not None: _row.on_click()
try:
    data = json.loads(CLIP["text"]); s = data["settings"]
except Exception:
    data, s = {}, {}
chk("export: clipboard holds JSON envelope for this plugin",
    data.get("plugin") == "visual_privacy" and data.get("version") == "0.1.8" and isinstance(s, dict))
chk("export: all settings (6 bool + 17 scope + 42 time + vex/vfw = 67 keys)", len(s) == 67)
chk("export: values match current settings incl. exceptions and time ranges",
    s.get("vs_groups") is True and s.get("vs_contacts") is True and s.get("recover_revealed") is True
    and s.get("enabled") is True and s.get("dev_log") is True
    and s.get("vt_groups_mode") == 3 and s.get("vt_groups_d") == "5"
    and s.get("vt_secret_from") == "202601010000" and s.get("vt_secret_to") == "202701010000"
    and s.get("vex") == P._vex and s.get("vfw") == P._vfw)
chk("export: no logs/records/marks/salt/ui_lang in JSON",
    not any(k in s for k in ("dev_log_lines", "vpp_rec", "vpp_marks", "anon_salt", "ui_lang", "ui_rev", "vpp_fsrc")))
chk("export: [SET] log with count only, no content; bulletin Chinese",
    "[SET] settings export ok keys=67" in logs(P) and "AliceSecretTitle" not in logs(P)
    and BUL and "已导出" in BUL[-1])
exported = CLIP["text"]

# ================================================================ 导入：确认后应用
P._st.update({"vs_groups": False, "vs_contacts": False, "recover_revealed": False,
              "vt_groups_mode": 0, "vt_groups_d": "7"})
P._vt[("groups", "mode")] = 0; P._vt[("groups", "d")] = "7"
P._vex = {"0:999": {"title": "Other", "cat": "private", "ts": 1}}; P._vfw = {}
P._clipboard_text = lambda: exported
_row = find(P.create_settings(), text="导入设置")
if _row is not None: _row.on_click()
chk("import: confirm dialog first (Chinese, count, 导入/取消), nothing applied yet",
    ALERTS and ALERTS[-1][0] == "导入设置" and "67" in ALERTS[-1][1]
    and [b[1] for b in ALERTS[-1][2]] == ["导入", "取消"]
    and P._st["vs_groups"] is False and "0:201" not in P._vex)
ALERTS and ALERTS[-1][2][0][2]()   # 点「导入」
chk("import: applied after confirm (switches, time range memory, exceptions)",
    P._st["vs_groups"] is True and P._st["vs_contacts"] is True and P._st["recover_revealed"] is True
    and P._tm_mode("groups") == 3 and P._tm_val("groups", "d") == "5"
    and P._vex.get("0:201", {}).get("title") == "AliceSecretTitle" and "0:999" not in P._vex
    and P._vfw.get("0:-700") is not None and P._st.get("vex") == P._vex)
chk("import: exception control keys synced (added True, removed False)",
    P._st.get("vx_0:201") is True and P._st.get("vx_0:999") is False and P._st.get("vf_0:-700") is True)
chk("import: mode/badge/reapply/ui-refresh triggered, bulletin + [SET] log count only",
    ("mode", "import") in CALLS and ("badge", "import") in CALLS and ("reapply", "import") in CALLS
    and BUL and "已导入 67 项" in BUL[-1]
    and "[SET] settings import ok keys=67" in logs(P) and "AliceSecretTitle" not in logs(P))

# 取消
P._st["vs_groups"] = False
P._clipboard_text = lambda: exported
hasattr(P, "_on_import") and P._on_import()
ALERTS and ALERTS[-1][2][1][2]()   # 点「取消」
chk("import cancel: nothing applied, [SET] log cancelled with count",
    P._st["vs_groups"] is False and "settings import cancelled keys=67" in logs(P))

# 部分导入 + dev_log 关也留痕
P._clipboard_text = lambda: json.dumps({"plugin": "visual_privacy", "version": "0.1.8",
                                        "settings": {"enabled": False, "dev_log": False}})
hasattr(P, "_on_import") and P._on_import()
chk("partial import: confirm shows 2 keys", ALERTS and "2 项" in ALERTS[-1][1])
ALERTS and ALERTS[-1][2][0][2]()
chk("partial import: only given keys applied; import log forced even with dev_log off",
    P._st.get("enabled") is False and P._st.get("dev_log") is False and P._st.get("vs_groups") is False
    and "[SET] settings import ok keys=2" in logs(P))

# ================================================================ 导入：非法整包拒绝
def payload(settings, plugin="visual_privacy"):
    return json.dumps({"plugin": plugin, "version": "0.1.8", "settings": settings}, ensure_ascii=False)
bad_cases = [
    ("not json", "hello {", "not_json"),
    ("empty clipboard", "", "empty_or_too_large"),
    ("wrong plugin", payload({"enabled": True}, plugin="other_plugin"), "bad_envelope"),
    ("settings not a dict", json.dumps({"plugin": "visual_privacy", "settings": [1]}), "bad_envelope"),
    ("empty settings", payload({}), "empty_settings"),
    ("unknown key", payload({"enabled": True, "evil": 1}), "unknown_key"),
    ("storage key not importable", payload({"vpp_rec": {}}), "unknown_key"),
    ("bool as int", payload({"enabled": 1}), "bad_bool"),
    ("bool as string", payload({"vs_groups": "yes"}), "bad_bool"),
    ("mode out of range", payload({"vt_groups_mode": 6}), "bad_mode"),
    ("mode as bool", payload({"vt_groups_mode": True}), "bad_mode"),
    ("days out of range", payload({"vt_groups_d": "31"}), "bad_time_value"),
    ("full-width digits", payload({"vt_groups_d": "５"}), "bad_time_value"),
    ("time value not string", payload({"vt_groups_d": 5}), "bad_time_value"),
    ("bad exact datetime", payload({"vt_groups_from": "202602300000"}), "bad_time_value"),
    ("from later than to", payload({"vt_groups_from": "202701010000", "vt_groups_to": "202601010000"}), "time_order"),
    ("exception bad key", payload({"vex": {"bad": {"title": "x", "cat": "private", "ts": 1}}}), "bad_exceptions"),
    ("exception bad cat", payload({"vex": {"0:201": {"title": "x", "cat": "nope", "ts": 1}}}), "bad_exceptions"),
    ("exception ts bool", payload({"vex": {"0:201": {"title": "x", "cat": "private", "ts": True}}}), "bad_exceptions"),
    ("exception extra field", payload({"vex": {"0:201": {"title": "x", "cat": "private", "ts": 1, "z": 2}}}), "bad_exceptions"),
    ("exceptions not a dict", payload({"vex": [1, 2]}), "bad_exceptions"),
]
for name, raw, why in bad_cases:
    Q = fresh({"vs_groups": True})
    Q._vex = {"0:201": {"title": "KeepMe", "cat": "private", "ts": 3}}
    before = copy.deepcopy(Q._st)
    Q._clipboard_text = lambda raw=raw: raw
    if hasattr(Q, "_on_import"):
        Q._on_import()
    chk(f"import rejected: {name}",
        ALERTS and ALERTS[-1][0] == "无法导入" and Q._st == before and Q._vex.get("0:201", {}).get("title") == "KeepMe"
        and f"settings import rejected reason={why}" in logs(Q) and "KeepMe" not in logs(Q))

# ================================================================ 剪贴板读取路径（假 Java 对象）
class ClipItem:
    def __init__(s, t): s.t = t
    def getText(s): return s.t
    def coerceToText(s, ctx): return s.t
class Clip:
    def __init__(s, items): s.items = items
    def getItemCount(s): return len(s.items)
    def getItemAt(s, i): return s.items[i]
class Ctx:
    def __init__(s, clip): s.clip = clip
    def getSystemService(s, name):
        assert name == "clipboard"
        return Item(getPrimaryClip=lambda: s.clip)
R = fresh()
if hasattr(R, "_clipboard_text"):
    ns["jclass"] = lambda n: Item(applicationContext=Ctx(Clip([ClipItem('{"x":1}')])))
    got = R._clipboard_text()
    ns["jclass"] = lambda n: Item(applicationContext=Ctx(Clip([])))
    empty = R._clipboard_text()
    ns["jclass"] = lambda n: (_ for _ in ()).throw(RuntimeError("no java"))
    boom = R._clipboard_text()
else:
    got = empty = boom = None
chk("clipboard read: primary clip text / empty clip / Java failure → ''",
    got == '{"x":1}' and empty == "" and boom == "")

print(f"{npass[0]} checks passed")
print("ALL PASS" if not fails else "SOME FAIL: " + "; ".join(fails))
sys.exit(0 if not fails else 1)
