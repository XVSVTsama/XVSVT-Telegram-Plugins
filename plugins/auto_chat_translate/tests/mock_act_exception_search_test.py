# 1.9.4：例外子页的搜索词只在内存里；离开 / 再次打开 / 设置页重新生成时自动清空；「清除搜索」一行；旧键迁移
# 两个客户端的生命周期分别模拟（依据 exteraless 979e175 / Nagram XF 9d736f2 的 PluginSettingsActivity）：
#   exteraless：每次生成设置树都调用 create_settings 并立即生成所有子页；Input 的值来自 instance.get_setting；
#     点「完成」→ notify_setting_changed：instance.set_setting(key, v) 再调 on_change，不重建；
#     返回上一页 → 上一页 onResume 重新取树（这时被关的子页还在栈里，动画结束才 onFragmentDestroy）。
#   Nagram XF：子页函数在点开入口时调用（新页还没压栈），刷新（pluginSettingsRegistered）时再调；
#     Input 的值由 Java 直接读写设置（PluginsController.get/setPluginSettingString），然后 triggerOnChange。
# 用法：python3 mock_act_exception_search_test.py [插件路径]
import sys, os, types
def mod(n, **kw):
    m = types.ModuleType(n); m.__dict__.update(kw); sys.modules[n] = m; return m
class Item:
    def __init__(s, **k): s.__dict__.update(k)
class Any:
    def __init__(s, *a, **k): pass
    def __getattr__(s, n): return Any()
    def __call__(s, *a, **k): return Any()
RELOADS = []
class BasePlugin:
    def __init__(s): s._st = {}
    def get_setting(s, k, d=None): return s._st.get(k, d)
    def set_setting(s, k, v, reload_settings=False):
        s._st[k] = v
        if reload_settings: RELOADS.append(k)
    def add_menu_item(s, *a, **k): return "m"
    def remove_menu_item(s, *a, **k): pass
    def log(s, *a): pass
mod("base_plugin", BasePlugin=BasePlugin, MenuItemData=Item, MenuItemType=Item(CHAT_ACTION_MENU=1))
mod("android_utils", run_on_ui_thread=lambda f, *a: None, copy_to_clipboard=lambda t: None)
STACK = []
class Stack:
    def __init__(s, l): s.l = l
    def size(s): return len(s.l)
    def get(s, i): return s.l[i]
    def contains(s, f): return any(f is x for x in s.l)
class Layout:
    def getFragmentStack(s): return Stack(STACK)
class Page:
    """PluginSettingsActivity：公开字段 isFinished，onFragmentDestroy 时置真，之后 parentLayout 为空。"""
    def __init__(s, title): s.title = title; s.isFinished = False
    def getParentLayout(s): return None if s.isFinished else Layout()
    def getClass(s): return Item(getName=lambda: "app.exteraless.plugins.ui.PluginSettingsActivity")
TOP = [True]
def top(): return STACK[-1] if (STACK and TOP[0]) else None
NAMES = {5: "Alice", 6: "Bob", 7: "Alina", 8: "Carl"}
class MC:
    def getTranslateController(s): return Any()
    def getUser(s, i): return Item(first_name=NAMES.get(i, "U"), last_name=None, bot=False, username={5: "alice"}.get(i), photo=None)
    def getChat(s, i): return Item(title="Chan%d" % -i, megagroup=False, forum=False, username=None, photo=None)
    def getChatFull(s, i): return None
    def getEncryptedChat(s, i): return None
    def getAllDialogs(s):
        ids = [5, 6, 7, 8, -100, -200]
        return Item(size=lambda: len(ids), get=lambda i: Item(id=ids[i]))
mod("client_utils", get_messages_controller=lambda a: MC(), get_notification_center=lambda a: Any(), get_last_fragment=top)
mod("hook_utils", get_private_field=lambda o, n: None)
mod("ui"); mod("ui.settings", Header=type("Header", (Item,), {}), Switch=type("Switch", (Item,), {}),
               Divider=type("Divider", (Item,), {}), Text=type("Text", (Item,), {}), Selector=Item,
               Input=type("Input", (Item,), {}))
mod("ui.alert", AlertDialogBuilder=Any)
mod("ui.bulletin", BulletinHelper=Any)
mod("java", jclass=lambda n: Any(), dynamic_proxy=lambda *c: object)
S = sys.modules["ui.settings"]

path = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "auto_chat_translate.plugin")
ns = {"__name__": "plug"}; exec(compile(open(path, encoding="utf-8").read(), "plug", "exec"), ns)
C = ns["AutoChatTranslatePlugin"]
fails = []; n_pass = [0]
def chk(name, cond):
    print(("PASS " if cond else "FAIL ") + name)
    if cond: n_pass[0] += 1
    else: fails.append(name)

def fresh(extera, st=None):
    global P
    STACK.clear(); RELOADS.clear(); TOP[0] = True
    if extera: C._exteraless_bridge_available = lambda s: True
    elif hasattr(C, "_exteraless_bridge_available"): del C._exteraless_bridge_available
    P = C()
    if st: P._st.update(st)
    P.on_plugin_load(); P._accounts = [(0,)]; P._bulletin = lambda t: None
    P._dlg_idx = None
    return P

def walk(items, out):
    for it in items or []:
        out.append(it)
        f = getattr(it, "create_sub_fragment", None)
        if f: walk(f(), out)
    return out
def inp(items, key): return next(i for i in items if isinstance(i, S.Input) and i.key == key)
def clr_row(items): return next((i for i in items if isinstance(i, S.Text) and i.text.startswith(P._t("search_clr", n=0)[:3])
                                  and getattr(i, "icon", "") == "msg_clear"), None)
def names(items): return [i.text for i in items if isinstance(i, S.Switch)]

# ---------------- exteraless ----------------
def x_tree():
    """exteraless 生成一次设置树（create_settings + 所有子页），返回所有行。"""
    return walk(P.create_settings(), [])
def x_page(scope, cat):
    """在完整树里找出该子页的行（exteraless 子页从根树里解析）。"""
    P.create_settings()
    return P._exc_cat_page(scope, cat)
def x_type(scope, cat, text):
    """exteraless：Input 对话框「完成」→ notify_setting_changed：instance.set_setting 再 on_change。"""
    key = f"{scope}_q_{cat}"
    it = inp(P._exc_cat_page(scope, cat), key)
    P.set_setting(key, text)
    it.on_change(text)

fresh(True)
ALL = names(P._exc_cat_page("chat", "private"))   # 没有搜索词时的完整列表
main, exc, cat = Page("main"), Page("exc chat"), Page("private")
STACK[:] = [main, exc, cat]
x_type("chat", "private", "ali")
chk("exteraless: typed text not persisted", "chat_q_private" not in P._st)
chk("exteraless: typing triggers one reload via ui_rev", RELOADS == ["ui_rev"])
x_tree()
pg = x_page("chat", "private")
chk("exteraless: text kept while typing / list refresh", inp(pg, "chat_q_private").subtext == P._t("search_cur", q="ali")
    and P.get_setting("chat_q_private", "") == "ali")
chk("exteraless: list filtered", names(pg) == ["Alice", "Alina"])
row = clr_row(pg)
chk("exteraless: clear row shown right under the search box with count", row is not None and pg.index(row) == 1
    and row.text == P._t("search_clr", n=2))
x_tree(); x_tree()
chk("exteraless: several rebuilds while open keep it", P.get_setting("chat_q_private", "") == "ali")
# 返回上一页：上一页 onResume 重建时子页还在栈里（关闭动画未结束）
x_tree()
chk("exteraless: during close animation still in memory", P._q.get("chat_q_private") is not None)
cat.isFinished = True; STACK.remove(cat)          # 动画结束 → onFragmentDestroy
items = x_tree()
chk("exteraless: cleared after leaving (settings tree rebuilt)", P.get_setting("chat_q_private", "") == "" and not P._q)
chk("exteraless: Input value empty in rebuilt tree", inp(items, "chat_q_private").subtext == P._t("search_sub"))
# 再次打开，中间没有重建（例如关闭动画中就点回来）：新页的第一次重建要清掉
x_type_page = Page("private"); STACK.append(x_type_page)
x_type("chat", "private", "bob")
old = x_type_page; old_entry = P._q["chat_q_private"]
x_tree()                                          # 返回上一页，旧页仍在栈里
again = Page("private"); STACK.append(again)      # 立刻再次打开（新 fragment）
old.isFinished = True; STACK.remove(old)
pg = x_page("chat", "private")
chk("exteraless: cleared on reopen", inp(pg, "chat_q_private").subtext == P._t("search_sub") and clr_row(pg) is None)
chk("exteraless: empty query shows normal list", names(pg) == ALL
    and any(isinstance(i, S.Header) and i.text == P._t("h_all", n=len(ALL)) for i in pg))
# 清除搜索一行
x_type("chat", "private", "car")
pg = x_page("chat", "private"); RELOADS.clear()
clr_row(pg).on_click(None)
pg = x_page("chat", "private")
chk("exteraless: clear row clears in one tap and reloads", not P._q and RELOADS == ["ui_rev"]
    and clr_row(pg) is None and len(names(pg)) == len(ALL))
# 清空输入
x_type("chat", "private", "al"); x_type("chat", "private", "")
chk("exteraless: empty input = normal list", not P._q and len(names(x_page("chat", "private"))) == len(ALL))
# bio 套同样处理，两套互不影响
x_type("bio", "private", "bo"); x_type("chat", "private", "ali")
pg = x_page("bio", "private")
chk("exteraless: bio scope search works", names(pg) == ["Bob"] and clr_row(pg) is not None)
chk("exteraless: other categories not affected", P.get_setting("bio_q_group", "") == "")
again.isFinished = True; STACK.remove(again); x_tree()
chk("exteraless: leaving clears both scopes", not P._q)
chk("exteraless: search text never in log", not any("ali" in l.lower() or " bo" in l for l in P._logs if "exception search" in l))
chk("exteraless: log lines English with version", any("exception search chat_q_private cleared why=left" in l and f"v{ns['__version__']}" in l for l in P._logs))
# 取不到 fragment：保留（不会被误清），用清除一行清
TOP[0] = False; STACK.append(Page("private"))
x_type("chat", "private", "ali"); x_tree()
chk("exteraless: no fragment → kept", P.get_setting("chat_q_private", "") == "ali")
clr_row(x_page("chat", "private")).on_click(None)
chk("exteraless: no fragment → clear row still clears", not P._q)
TOP[0] = True
# 卸载丢掉 fragment 引用
x_type("chat", "private", "x"); P.on_plugin_unload()
chk("unload drops search state", P._q == {})

# ---------------- 迁移旧键 ----------------
old = {"chat_q_private": "ali", "bio_q_channel": "news", "chat_q_group": {"bad": 1}, "bio_q_bot": ""}
for extera in (True, False):
    fresh(extera, dict(old))
    tag = "exteraless" if extera else "NagramXF"
    chk(f"{tag}: old persisted search keys cleared on load",
        all(P._st.get(k) in (None, "") for k in old) and "bio_q_bot" in P._st and P._st["bio_q_bot"] == "")
    chk(f"{tag}: migration logged", any("cleared persisted exception search keys=3" in l for l in P._logs))
    chk(f"{tag}: no stale search after migration", P._exc_query("chat_q_private") == ""
        and inp(P._exc_cat_page("chat", "private"), "chat_q_private").subtext == P._t("search_sub"))
fresh(True)
chk("no migration write when nothing stored", not any(k in P._st for k in ns["_Q_KEYS"]))

# ---------------- Nagram XF ----------------
def n_open(scope, cat):
    """点开入口：子页函数在新页压栈前调用，然后 presentFragment；Input 显示读设置里的值。"""
    items = P._exc_cat_page(scope, cat)
    pg = Page(cat); STACK.append(pg)
    return pg, items, P._st.get(f"{scope}_q_{cat}", "")
def n_type(scope, cat, text):
    """showStringInputDialog「完成」：setPluginSetting 直接写设置，再 triggerOnChange。"""
    key = f"{scope}_q_{cat}"
    it = inp(P._exc_cat_page(scope, cat), key)
    P._st[key] = text
    it.on_change(text)
def n_reload(scope, cat):
    """pluginSettingsRegistered → reloadSubFragmentSettings：再调一次子页函数。"""
    items = P._exc_cat_page(scope, cat)
    return items, P._st.get(f"{scope}_q_{cat}", "")
def n_back(pg):
    pg.isFinished = True; STACK.remove(pg)          # Nagram 返回上一页不调用插件

fresh(False)
STACK[:] = [Page("main"), Page("exc chat")]
pg, items, shown = n_open("chat", "private")
n_type("chat", "private", "ali")
chk("NagramXF: typing triggers reload via ui_rev", RELOADS == ["ui_rev"])
items, shown = n_reload("chat", "private")
chk("NagramXF: text kept while typing / reload", shown == "ali" and names(items) == ["Alice", "Alina"]
    and clr_row(items) is not None and items.index(clr_row(items)) == 1)
n_reload("chat", "private")
chk("NagramXF: repeated reloads keep it", P._exc_query("chat_q_private") == "ali")
n_back(pg)
pg, items, shown = n_open("chat", "private")
chk("NagramXF: cleared on reopen (stored value wiped)", shown == "" and names(items) == ALL
    and clr_row(items) is None)
n_type("chat", "private", "car")
items, shown = n_reload("chat", "private")
RELOADS.clear(); clr_row(items).on_click(None)
items, shown = n_reload("chat", "private")
chk("NagramXF: clear row clears memory and the stored value", shown == "" and not P._q and RELOADS == ["ui_rev"]
    and len(names(items)) == len(ALL))
n_type("bio", "private", "bo")
n_back(pg)
P.create_settings()                                   # 重新打开插件设置页
chk("NagramXF: settings page rebuilt after leaving → cleared", not P._q and P._st.get("bio_q_private") == "")
n_type("chat", "private", "")
chk("NagramXF: empty input = normal list", not P._q and P._st.get("chat_q_private") == "")

# ---------------- 四种语言都有「清除搜索」 ----------------
T = ns["_T"]
chk("search_clr in all four languages", all("search_clr" in T[l] and "{n}" in T[l]["search_clr"] for l in ("zh", "ru", "en", "fa")))
chk("zh clear row text", T["zh"]["search_clr"].format(n=3) == "清除搜索（3 个结果）")

print(f"{n_pass[0]} passed, {len(fails)} failed")
print("ALL PASS" if not fails else "SOME FAIL: " + ", ".join(fails))
