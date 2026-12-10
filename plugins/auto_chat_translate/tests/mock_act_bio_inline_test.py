# 1.9.3：简介译文原位显示（AboutLinkCell）+ 新对话（不在对话列表里）的「翻译为…」
# 用法：python3 mock_act_bio_inline_test.py [插件路径]
import sys, os, types
def mod(n, **kw):
    m = types.ModuleType(n); m.__dict__.update(kw); sys.modules[n] = m; return m
class Item:
    def __init__(s, **k): s.__dict__.update(k)
class Any:
    def __init__(s, *a, **k): pass
    def __getattr__(s, n): return Any()
    def __call__(s, *a, **k): return Any()
class BasePlugin:
    def __init__(s): s._st = {}
    def get_setting(s, k, d=None): return s._st.get(k, d)
    def set_setting(s, k, v, reload_settings=False): s._st[k] = v
    def add_menu_item(s, *a, **k): return "m"
    def remove_menu_item(s, *a, **k): pass
    def log(s, *a): pass
mod("base_plugin", BasePlugin=BasePlugin, MenuItemData=Item, MenuItemType=Item(CHAT_ACTION_MENU=1))
LATER = []   # 带延时的 UI 任务
def run_ui(f, delay=0):
    if delay: LATER.append(f)
    else: f()
def flush_later():
    while LATER: LATER.pop(0)()
mod("android_utils", run_on_ui_thread=run_ui, copy_to_clipboard=lambda t: None)

# ------------------------------------------------------------------ Android View 假对象（只模拟插件用到的公开行为）
class View:
    def __init__(s, ctx=None):
        s.parent = None; s.tag = None; s.vis = 0; s.lp = None; s.left = s.top = 0; s.w = s.h = 0
        s.click = s.touch = None; s.bg = None; s.pad = (0, 0, 0, 0)
    def getParent(s): return s.parent
    def setTag(s, t): s.tag = t
    def getTag(s): return s.tag
    def getVisibility(s): return s.vis
    def setVisibility(s, v): s.vis = v
    def getLayoutParams(s): return s.lp
    def setLayoutParams(s, lp): s.lp = lp; s.relayouts = getattr(s, "relayouts", 0) + 1
    def getWidth(s): return s.w
    def getHeight(s): return s.h
    def getLeft(s): return s.left
    def getRight(s): return s.left + s.w
    def getMeasuredHeight(s): return s.h
    def setOnClickListener(s, l): s.click = l
    def setOnTouchListener(s, l): s.touch = l
    def getContext(s): return "ctx"
    def setBackground(s, b): s.bg = b
    def getBackground(s): return s.bg
    def setPadding(s, *p): s.pad = p
    def getPaddingLeft(s): return s.pad[0]
    def getPaddingTop(s): return s.pad[1]
    def getPaddingRight(s): return s.pad[2]
    def getPaddingBottom(s): return s.pad[3]
    def requestDisallowInterceptTouchEvent(s, v):
        s.disallow = v
        if s.parent is not None: s.parent.requestDisallowInterceptTouchEvent(v)
class Group(View):
    def __init__(s, *a):
        super().__init__(); s.kids = []
    def getChildCount(s): return len(s.kids)
    def getChildAt(s, i): return s.kids[i]
    def addView(s, v, lp=None):
        s.kids.append(v); v.parent = s
        if lp is not None: v.lp = lp
    def removeView(s, v):
        if v in s.kids: s.kids.remove(v); v.parent = None
class TextView(View):
    def __init__(s, ctx=None):
        super().__init__(); s.text = ""; s.h = 40; s.w = 0
    def setText(s, t): s.text = t; s.w = 10 * len(str(t))
    def getText(s): return s.text
    def setTextSize(s, u, v): s.size = (u, v)
    def getTextSize(s): return 36.0
    def setTypeface(s, t): pass
    def getTypeface(s): return "tf"
    def setTextColor(s, c): s.color = c
    def getTextColors(s): return "csl"
    def getCurrentTextColor(s): return -7829368
    def setSingleLine(s, v): pass
    def setIncludeFontPadding(s, v): pass
    def getIncludeFontPadding(s): return True
    def setGravity(s, g): pass
class ImageView(View):
    def __init__(s, ctx=None):
        super().__init__(); s.h = 144; s.w = 144; s.desc = None; s.alpha = 1.0; s.img = "unset"
    def setScaleType(s, t): pass
    def setImageDrawable(s, d): s.img = d
    def setContentDescription(s, d): s.desc = d
    def getContentDescription(s): return s.desc
    def setAlpha(s, a): s.alpha = a
class FLP:
    def __init__(s, w, h, g=-1): s.gravity = g; s.leftMargin = s.rightMargin = s.bottomMargin = s.topMargin = 0
class GD:
    def setCornerRadius(s, r): pass
    def setColor(s, c): s.c = c
class AboutLinkCell(Group):
    """AboutLinkCell 的公开 / 私有行为：setTextAndValue 文字相同就 return；oldText、valueTextView、container。"""
    def __init__(s):
        super().__init__()
        s.container = Group(); s.addView(s.container)
        s.valueTextView = TextView(); s.valueTextView.vis = 8
        lp = FLP(-2, -2, 83); lp.leftMargin = 54; lp.bottomMargin = 30
        s.container.addView(s.valueTextView, lp)
        s.oldText = None; s.calls = []; s.parse = None; s.expanded = False
    def setTextAndValue(s, text, value, parse):
        if not text or text == s.oldText: return
        s.oldText = text; s.parse = parse; s.calls.append(text)
        s.shouldExpand = text.count("\n") >= 3
        if value: s.valueTextView.setText(value); s.valueTextView.vis = 0; s.valueTextView.left = 54
        else: s.valueTextView.vis = 8
class Listy(Group):   # RecyclerListView
    def __init__(s):
        super().__init__(); s.lay = []; s.chi = []; s.att = []; s.disallowed = 0
    def addOnLayoutChangeListener(s, l): s.lay.append(l)
    def removeOnLayoutChangeListener(s, l): s.lay.remove(l)
    def addOnChildAttachStateChangeListener(s, l): s.chi.append(l)
    def removeOnChildAttachStateChangeListener(s, l): s.chi.remove(l)
    def addOnAttachStateChangeListener(s, l): s.att.append(l)
    def removeOnAttachStateChangeListener(s, l): s.att.remove(l)
    def requestDisallowInterceptTouchEvent(s, v): s.disallowed += 1   # → cancelClickRunnables
    def layout(s):
        for l in list(s.lay): l.onLayoutChange(s, 0, 0, 0, 0, 0, 0, 0, 0)
    def attach_child(s, v):
        s.addView(v)
        for l in list(s.chi): l.onChildViewAttachedToWindow(v)
    def detach(s):
        for l in list(s.att): l.onViewDetachedFromWindow(s)
    def bind(s, cell, text, label="个人简介", parse=True):
        cell.setTextAndValue(text, label, parse); cell.valueTextView.w = 80; s.layout()
class Stack:
    def __init__(s, l): s.l = l
    def size(s): return len(s.l)
    def get(s, i): return s.l[i]
    def contains(s, f): return f in s.l
STACK = []
class Layout:
    def getFragmentStack(s): return Stack(STACK)
class Profile:
    def __init__(s, did, about, list_field=True):
        s.did = did; s.about = about; s.isFinished = False
        s.rv = Listy(); s.cell = AboutLinkCell(); s.root = Group(); s.root.addView(s.rv)
        if list_field: s.listView = s.rv
    def getClass(s): return Item(getName=lambda: "org.telegram.ui.ProfileActivity")
    def getCurrentAccount(s): return 0
    def hashCode(s): return id(s) & 0x7fffffff
    def getDialogId(s): return s.did
    def getUserInfo(s): return Item(about=s.about)
    def getChatInfo(s): return Item(about=s.about)
    def getParentLayout(s): return None if s.isFinished else Layout()
    def getFragmentView(s): return s.root
    def open_bound(s):
        s.rv.addView(s.cell); s.rv.bind(s.cell, s.about, parse=s.did > 0 or True)
class ChatPage:
    """ChatActivity：只读公开的 getCurrentUser / getCurrentChat / getCurrentChatInfo。"""
    def __init__(s, did, user=None, chat=None, full=None):
        s.did = did; s.u = user; s.c = chat; s.f = full; s.isComments = False
    def getDialogId(s): return s.did
    def getCurrentUser(s): return s.u
    def getCurrentChat(s): return s.c
    def getCurrentChatInfo(s): return s.f
    def getParentLayout(s): return Layout()
    def getClass(s): return Item(getName=lambda: "org.telegram.ui.ChatActivity")
    def hashCode(s): return id(s) & 0x7fffffff
def top(): return STACK[-1] if STACK else None

# ------------------------------------------------------------------ Telegram 层
class TC:
    def __init__(s): s.tr = {}; s.translatable = set()
    def isTranslatingDialog(s, d): return s.tr.get(d, False)
    def isDialogTranslatable(s, d): return d in s.translatable
    def isFeatureAvailable(s, *d): return True
    def isTranslateDialogHidden(s, d): return False
    def getDialogDetectedLanguage(s, d): return "en"
    def getDialogTranslateTo(s, d): return "zh"
    def toggleTranslatingDialog(s, d, v):
        if s.tr.get(d, False) == v: return False
        s.tr[d] = v; P._on_translate_changed(0, d, v); return True
tc = TC()
USERS, CHATS, FULLS, DIALOGS = {}, {}, {}, set()
class SA:
    def __init__(s, keys): s.k = keys
    def get(s, k): return True if k in s.k else None
class MC:
    def getTranslateController(s): return tc
    def getUser(s, i): return USERS.get(int(i))
    def getChat(s, i): return CHATS.get(int(i))
    def getChatFull(s, i): return FULLS.get(int(i))
    def getEncryptedChat(s, i): return None
    def getAllDialogs(s):
        ids = sorted(DIALOGS)
        return Item(size=lambda: len(ids), get=lambda i: Item(id=ids[i]))
    @property
    def dialogs_dict(s): return SA(DIALOGS)
mod("client_utils", get_messages_controller=lambda a: MC(), get_notification_center=lambda a: Any(), get_last_fragment=top)
mod("hook_utils", get_private_field=lambda o, n: getattr(o, n, None))
mod("ui"); mod("ui.settings", Header=Item, Switch=Item, Divider=Item, Text=Item, Selector=Item, Input=Item)
mod("ui.alert", AlertDialogBuilder=Any)
BUL = []
class BH:
    @staticmethod
    def show_with_button(text, icon, btn, cb, fragment=None, duration=None): BUL.append(text)
    @staticmethod
    def show_info(t, *a): pass
mod("ui.bulletin", BulletinHelper=BH)
DET = {"Видео и тренды каждый день": "ru", "Привет\nмир\nэто\nдлинное\nописание": "ru", "Merhaba dünya": "tr",
       "Новое описание": "ru"}
TR = []
class Restricted:
    def contains(s, l): return l in ("zh", "tr")
    def toArray(s): return ["zh", "tr"]
class Cls:
    def __init__(s, py): s.py = py
    def isInstance(s, o): return isinstance(o, s.py)
    def __call__(s, *a): return s.py(*a)
class J:
    def __init__(s, n): s.n = n
    def __call__(s, *a): return J(s.n + "()")
    def __int__(s): return 1
    def __getattr__(s, a):
        if a == "hasSupport": return lambda: True
        if a == "detectLanguage": return lambda t, ok, fail: ok.run(DET.get(t, "und"))
        if a == "getRestrictedLanguages": return lambda: Restricted()
        if a == "getCode2Locale": return lambda c: "Locale(" + c + ")"
        if a == "translate":
            def tr(loc, text, prov, cb): TR.append(text); cb.onSuccess("【译】" + text.replace("\n", " "))
            return tr
        if a == "getInstance": return lambda acc: Item(getClientUserId=lambda: 999, isClientActivated=lambda: False)
        if a == "isEncryptedDialog": return lambda d: False
        if a == "isChannelAndNotMegaGroup": return lambda c: not c.megagroup
        if a == "isChannel": return lambda c: c is not None and getattr(c, "channel", True)
        if a == "dp": return lambda v: int(v * 3)
        if a == "forLanguageTag": return lambda t: Item(getDisplayLanguage=lambda l: {"ru": "俄语", "en": "英语", "zh": "中文"}.get(t, t))
        if a == "MAX_ACCOUNT_COUNT": return 0
        return J(s.n + "." + a)
CLASSES = {"org.telegram.ui.Cells.AboutLinkCell": Cls(AboutLinkCell),
           "androidx.recyclerview.widget.RecyclerView": Cls(Listy),
           "android.widget.TextView": Cls(TextView), "android.widget.ImageView": Cls(ImageView), "android.widget.FrameLayout$LayoutParams": Cls(FLP),
           "android.graphics.drawable.GradientDrawable": Cls(GD)}
NO_IFACE = [False]
def jclass(n):
    if n in CLASSES: return CLASSES[n]
    if NO_IFACE[0] and n.startswith("android.view.View$"): raise Exception("ClassNotFound " + n)
    return J(n)
mod("java", jclass=jclass, dynamic_proxy=lambda *c: object)

path = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "auto_chat_translate.plugin")
ns = {"__name__": "plug"}; exec(compile(open(path, encoding="utf-8").read(), "plug", "exec"), ns)
C = ns["AutoChatTranslatePlugin"]
fails = []; n_pass = [0]
def chk(name, cond):
    print(("PASS " if cond else "FAIL ") + name)
    if cond: n_pass[0] += 1
    else: fails.append(name)
ALERTS = []
def fresh(st=None):
    global P
    STACK.clear(); LATER.clear(); BUL.clear(); TR.clear(); ALERTS.clear()
    tc.tr.clear(); tc.translatable.clear()
    USERS.clear(); CHATS.clear(); FULLS.clear(); DIALOGS.clear()
    P = C(); P._bulletin = lambda t: None
    P._show_alert = lambda *a, **k: ALERTS.append(a)
    if st: P._st.update(st)
    P.on_plugin_load(); P._accounts = [(0,)]
    LATER.clear()   # 注册时排的 8 秒后预热对话索引，和这里的测试无关
    return P
def open_profile(f, hint=True):
    STACK.append(f)
    if hint:
        P._on_profile_hint(0, "userInfoDidLoad"); flush_later()
def pill_of(cell):
    for v in cell.container.kids:
        if v.tag == ns["_PILL_TAG"]: return v
    return None
RU = "Видео и тренды каждый день"; RU_TR = "【译】" + RU

# ================================================================== A. 简介原位显示
# A1 原位替换：格子里的文字变成译文，「个人简介」标签保留，链接解析标志照客户端（用户 = True）
fresh()
USERS[5] = Item(first_name="Ivan", last_name=None, bot=False, username=None, photo=None)
f = Profile(5, RU); f.open_bound(); open_profile(f)
cell = f.cell
chk("in-place: cell text replaced by translation", cell.oldText == RU_TR)
chk("in-place: bio label kept (value passed back)", cell.valueTextView.text == "个人简介" and cell.valueTextView.vis == 0)
chk("in-place: parseLinks=True for a user bio (same as client)", cell.parse is True)
chk("in-place: client fields untouched (about not modified)", f.about == RU)
chk("in-place: record still written (kind=bio)", [r.get("kind") for r in P._recs] == ["bio"] and P._recs[0]["src"] == "ru")
chk("in-place: listeners registered once on the list", len(f.rv.lay) == 1 and len(f.rv.chi) == 1 and len(f.rv.att) == 1)
pill = pill_of(cell)
chk("pill: added into the same container as the bio label", pill is not None and pill.parent is cell.container)
chk("pill: icon button (ImageView like the QR icon), says '原文' while translation is shown", isinstance(pill, ImageView) and pill.desc == "原文" and pill.alpha == 1.0)
chk("pill: right edge, 12dp margin, centred on the label row (RIGHT|BOTTOM)",
    pill.lp.rightMargin == 36 and pill.lp.leftMargin == 0 and pill.lp.gravity == 85 and pill.lp.bottomMargin == 30 + (40 - 144) // 2)
chk("pill: has a selector background", pill.bg is not None)
chk("pill: clickable via a Python listener", pill.click is not None and pill.touch is not None)
# A2 无弹窗
chk("no popup: no bulletin, no alert on the supported path", BUL == [] and ALERTS == [])
logs = "\n".join(P._logs)
chk("log: English INPLACE line with version header", "INPLACE acc=0" in logs and f"v{ns['__version__']} [BIO]" in logs)

# A3 切换
pill.touch.onTouch(pill, Item(getActionMasked=lambda: 0))
chk("toggle: touch down asks the list not to treat it as a row tap", f.rv.disallowed == 1)
pill.click.onClick(pill)
chk("toggle: tap → original shown", cell.oldText == RU and pill.desc == "译文" and pill.alpha == 0.5)
pill.click.onClick(pill)
chk("toggle: tap again → translation shown", cell.oldText == RU_TR and pill.desc == "原文" and pill.alpha == 1.0)
chk("toggle: translator not called again (memory)", TR == [RU])

# A4 重绑后再写一次（notifyItemChanged / 数据刷新：客户端把原文写回，接着列表布局）
n_calls = len(cell.calls); n_lp = getattr(pill, "relayouts", 0)
f.rv.bind(cell, RU)
chk("rebind: translation re-applied after client rebinds original", cell.oldText == RU_TR)
chk("rebind: exactly one write per rebind (no loop)", len(cell.calls) == n_calls + 2)
f.rv.layout(); f.rv.layout()
chk("rebind: idle layouts do not rewrite text", len(cell.calls) == n_calls + 2)
chk("rebind: pill position not re-set on idle layouts", getattr(pill, "relayouts", 0) == n_lp)
pill.click.onClick(pill)
f.rv.bind(cell, RU)
chk("rebind while original chosen: stays original", cell.oldText == RU and pill.desc == "译文" and pill.alpha == 0.5)
pill.click.onClick(pill)
# A5 回收：滚出屏幕后客户端新建 / 复用另一个格子 → 挂上时写译文、加按钮
f.rv.removeView(cell)
cell2 = AboutLinkCell(); cell2.setTextAndValue(RU, "个人简介", True); cell2.valueTextView.w = 80
f.rv.attach_child(cell2)
chk("recycle: new cell instance gets the translation on attach", cell2.oldText == RU_TR and pill_of(cell2) is not None)
f.rv.attach_child(cell)   # 旧格子被复用回来，按钮不重复加
cell.setTextAndValue(RU, "个人简介", True); f.rv.layout()
chk("recycle: reused old cell not given a second pill",
    sum(1 for v in cell.container.kids if v.tag == ns["_PILL_TAG"]) == 1)
# A6 简介在资料页开着时换了 → 旧译文作废，按钮藏起，新简介走同一套语言规则重新翻译
fresh()
USERS[6] = Item(first_name="Olga", last_name=None, bot=False, username=None, photo=None)
f = Profile(6, RU); f.open_bound(); open_profile(f)
f.about = "Новое описание"; f.rv.bind(f.cell, f.about)
chk("about changed: old translation dropped, pill hidden", f.cell.oldText == "Новое описание" and pill_of(f.cell).vis == 8)
P._on_profile_hint(0, "userInfoDidLoad"); flush_later()
chk("about changed: new bio translated in place", f.cell.oldText == "【译】Новое описание" and pill_of(f.cell).vis == 0)

# A7 长简介（「更多」折叠）：整段译文交给 setTextAndValue，折叠 / 高度由客户端自己算
fresh()
USERS[7] = Item(first_name="L", last_name=None, bot=False, username=None, photo=None)
LONG = "Привет\nмир\nэто\nдлинное\nописание"
f = Profile(7, LONG); f.open_bound(); open_profile(f)
chk("long bio: full translation passed (client handles 'more')", f.cell.oldText == "【译】" + LONG.replace("\n", " "))
# A8 格子还不在屏幕上（简介行在下面）：先挂监听，格子滚进来再写
fresh()
USERS[8] = Item(first_name="M", last_name=None, bot=False, username=None, photo=None)
f = Profile(8, RU); open_profile(f)
chk("off-screen: nothing written yet, listeners waiting", f.cell.oldText is None and len(f.rv.chi) == 1 and BUL == [])
f.cell.setTextAndValue(RU, "个人简介", True); f.cell.valueTextView.w = 80; f.rv.attach_child(f.cell)
chk("off-screen: applied when the cell is attached", f.cell.oldText == RU_TR)
# A9 频道 / 群组的链接标志照客户端：频道 True，超级群 False
fresh()
CHATS[100] = Item(title="Ch", megagroup=False, forum=False, channel=True, photo=None)
f = Profile(-100, RU); f.open_bound(); open_profile(f)
chk("channel: parseLinks=True", f.cell.parse is True and f.cell.oldText == RU_TR)
fresh()
CHATS[200] = Item(title="Gr", megagroup=True, forum=False, channel=True, photo=None)
f = Profile(-200, RU); f.rv.addView(f.cell); f.rv.bind(f.cell, RU, parse=False); open_profile(f)
chk("supergroup: parseLinks=False", f.cell.parse is False and f.cell.oldText == RU_TR)
# A10 语言规则不变：在「不翻译的语言」里 → 不翻、不挂监听
fresh()
USERS[9] = Item(first_name="T", last_name=None, bot=False, username=None, photo=None)
f = Profile(9, "Merhaba dünya"); f.open_bound(); open_profile(f)
chk("language rules unchanged: restricted language untouched", f.cell.oldText == "Merhaba dünya" and f.rv.lay == [] and TR == [])

# A11 资料页销毁 → 监听器、按钮、引用全部释放
fresh()
USERS[5] = Item(first_name="Ivan", last_name=None, bot=False, username=None, photo=None)
f = Profile(5, RU); f.open_bound(); open_profile(f)
pill = pill_of(f.cell)
STACK.append(ChatPage(1))          # 盖上另一页：列表卸下，但资料页还在栈里 → 保留
f.rv.detach()
chk("covered: session kept while profile is still in the stack", len(P._bio_ui) == 1 and len(f.rv.lay) == 1)
flush_later()
chk("covered: single delayed re-check keeps it", len(P._bio_ui) == 1)
STACK.pop(); STACK.remove(f); f.isFinished = True
f.rv.detach()
chk("destroyed: session dropped", P._bio_ui == {})
chk("destroyed: all list listeners removed", f.rv.lay == [] and f.rv.chi == [] and f.rv.att == [])
chk("destroyed: pill removed and its listeners cleared", pill.parent is None and pill.click is None and pill.touch is None)
f.rv.layout()
chk("destroyed: later layouts do nothing", f.cell.oldText == RU_TR and P._bio_ui == {})
chk("destroyed: no delayed task left behind", LATER == [])
# 资料页关了但没收到 detach（例如被从栈里直接移除）：下次处理资料页时清理
fresh()
USERS[5] = Item(first_name="Ivan", last_name=None, bot=False, username=None, photo=None)
USERS[11] = Item(first_name="B", last_name=None, bot=False, username=None, photo=None)
f = Profile(5, RU); f.open_bound(); open_profile(f)
STACK.remove(f)
g = Profile(11, RU); g.open_bound(); open_profile(g)
chk("prune: gone profile released when the next one is handled", list(P._bio_ui) == [g.hashCode()] and f.rv.lay == [])
# 上限：同时最多 _BIO_UI_LIMIT 个资料页挂着状态
fresh()
fs = []
for i in range(ns["_BIO_UI_LIMIT"] + 2):
    USERS[20 + i] = Item(first_name="U", last_name=None, bot=False, username=None, photo=None)
    x = Profile(20 + i, RU); x.open_bound(); open_profile(x); fs.append(x)
chk("limit: sessions capped", len(P._bio_ui) == ns["_BIO_UI_LIMIT"] and fs[0].rv.lay == [] and len(fs[-1].rv.lay) == 1)
# 卸载插件：写回原文、摘掉按钮和监听器
fresh()
USERS[5] = Item(first_name="Ivan", last_name=None, bot=False, username=None, photo=None)
f = Profile(5, RU); f.open_bound(); open_profile(f)
P.on_plugin_unload()
chk("unload: original restored, listeners and pill removed",
    f.cell.oldText == RU and f.rv.lay == [] and pill_of(f.cell) is None and P._bio_ui == {})

# A12 客户端不支持（资料页结构认不出）→ 只在这里退回旧提示条
fresh()
USERS[5] = Item(first_name="Ivan", last_name=None, bot=False, username=None, photo=None)
f = Profile(5, RU, list_field=False); f.root = Group()      # 没有 listView 字段，View 树里也没有装着 AboutLinkCell 的列表
open_profile(f)
chk("fallback: no list view → old bulletin shown once", BUL == [RU_TR] and P._bio_ui == {})
chk("fallback: logged as INPLACE_UNSUPPORTED (English)", "INPLACE_UNSUPPORTED" in "\n".join(P._logs) and "profile list view not found" in "\n".join(P._logs))
fresh()
USERS[5] = Item(first_name="Ivan", last_name=None, bot=False, username=None, photo=None)
f = Profile(5, RU, list_field=False); f.open_bound(); open_profile(f)
chk("view-tree search: list found without the private field", f.cell.oldText == RU_TR and BUL == [])
fresh()
USERS[5] = Item(first_name="Ivan", last_name=None, bot=False, username=None, photo=None)
f = Profile(5, RU); f.open_bound(); del f.cell.valueTextView
open_profile(f)
chk("fallback: cell without valueTextView → bulletin, listeners removed", BUL == [RU_TR] and f.rv.lay == [] and P._bio_ui == {})
fresh(); NO_IFACE[0] = True; ns["_BIO_VIEW_CB"].clear()
USERS[5] = Item(first_name="Ivan", last_name=None, bot=False, username=None, photo=None)
f = Profile(5, RU); f.open_bound(); open_profile(f)
chk("fallback: client without the listener interfaces → bulletin", BUL == [RU_TR] and f.cell.oldText == RU)
NO_IFACE[0] = False; ns["_BIO_VIEW_CB"].clear()

# ================================================================== B. 新对话（不在对话列表里）
def ev(did):
    tc.translatable.add(did); P._on_translatable(0, did)
# B1 从链接 / 搜索打开的频道预览：不在对话列表，对象在 MessagesController 里
fresh()
CHATS[500] = Item(title="Preview News", megagroup=False, forum=False, photo=Item(dc_id=4))
STACK.append(ChatPage(-500, chat=CHATS[500]))
ev(-500)
chk("new channel preview: enabled", tc.isTranslatingDialog(-500))
r = P._recs[-1] if P._recs else {}
chk("new channel preview: record shows title/type normally", r.get("title") == "Preview News" and r.get("type") == "channel")
chk("new channel preview: record listed in timeline", "Preview News" in [getattr(i, "text", "") for i in P._rec_items()])
lg = "\n".join(P._logs)
chk("new channel preview: log says in_dialog_list=no", "in_dialog_list=no object_from=controller dc=4" in lg)
# B2 MessagesController 里没有、只在聊天页里：类型从对象读（以前会成 unknown → 算进群组）
fresh({"scope_groups": False, "scope_channels": True})
ch = Item(title="Page Only", megagroup=False, forum=False, photo=None)
STACK.append(ChatPage(-501, chat=ch))
ev(-501)
chk("chat object only on the chat page: typed as channel, enabled", tc.isTranslatingDialog(-501) and P._recs[-1]["type"] == "channel" and P._recs[-1]["title"] == "Page Only")
chk("chat object only on the chat page: log object_from=chat_page", "object_from=chat_page" in "\n".join(P._logs))
fresh({"scope_groups": True, "scope_channels": False})
STACK.append(ChatPage(-501, chat=ch))
ev(-501)
chk("chat page channel with channels scope off: skipped as channel (not group)",
    not tc.isTranslatingDialog(-501) and "out_of_scope(type=channel)" in "\n".join(P._logs))
# B3 第一次打开的机器人
fresh({"scope_bots": True})
USERS[700] = Item(first_name="NewBot", last_name=None, bot=True, username="newbot", photo=None)
STACK.append(ChatPage(700, user=USERS[700]))
ev(700)
chk("new bot within scope (bots on): enabled", tc.isTranslatingDialog(700) and P._recs[-1]["type"] == "bot")
fresh()
USERS[700] = Item(first_name="NewBot", last_name=None, bot=True, username="newbot", photo=None)
ev(700)
chk("new bot, default scope (bots off): skipped", not tc.isTranslatingDialog(700) and "out_of_scope(type=bot)" in "\n".join(P._logs))
fresh({"scope_bots": True})
bot = Item(first_name="PageBot", last_name=None, bot=True, username=None, photo=None)
STACK.append(ChatPage(701, user=bot))
ev(701)
chk("bot only on the chat page: typed as bot", tc.isTranslatingDialog(701) and P._recs[-1]["type"] == "bot")
# B4 例外和范围照常
fresh({"exc_chat": {"0:-502": {"title": "X", "type": "channel", "ts": 1}}})
CHATS[502] = Item(title="X", megagroup=False, forum=False, photo=None)
ev(-502)
chk("new chat with a specific exception: skipped", not tc.isTranslatingDialog(-502))
fresh({"chat_dc4": True})
CHATS[503] = Item(title="Y", megagroup=False, forum=False, photo=Item(dc_id=4))
ev(-503)
chk("new chat on an excluded DC (photo DC): skipped", not tc.isTranslatingDialog(-503) and "exception_dc(DC4)" in "\n".join(P._logs))
fresh({"chat_dc2": True})
CHATS[504] = Item(title="Z", megagroup=False, forum=False, photo=Item(dc_id=4))
STACK.append(ChatPage(-504, chat=CHATS[504], full=Item(stats_dc=2)))
ev(-504)
chk("new chat: ChatFull from the chat page (stats_dc) used like the profile does", not tc.isTranslatingDialog(-504) and "exception_dc(DC2)" in "\n".join(P._logs))
fresh({"scope_groups": False})
CHATS[505] = Item(title="G", megagroup=True, forum=False, photo=None)
ev(-505)
chk("new group with groups scope off: skipped", not tc.isTranslatingDialog(-505))
fresh({"chat_dc4": True, "allow_chat": {"0:-506": {"title": "A", "type": "channel", "ts": 1}}})
CHATS[506] = Item(title="A", megagroup=False, forum=False, photo=Item(dc_id=4))
ev(-506)
chk("new chat: 'still translate' override of a DC exception honoured", tc.isTranslatingDialog(-506))
# B5 DC 未知
fresh({"chat_dc0": True})
CHATS[507] = Item(title="NoPhoto", megagroup=False, forum=False, photo=None)
ev(-507)
chk("new chat with unknown DC and 'DC 未知' excluded: skipped", not tc.isTranslatingDialog(-507) and "exception_dc(unknown)" in "\n".join(P._logs))
fresh({"chat_dc4": True})
CHATS[507] = Item(title="NoPhoto", megagroup=False, forum=False, photo=None)
ev(-507)
chk("new chat with unknown DC, only DC4 excluded: enabled", tc.isTranslatingDialog(-507))
chk("new chat with unknown DC: logged dc=unknown", "dc=unknown" in "\n".join(P._logs))
# B6 对象一时读不到：类型不猜，等一次再查
fresh({"scope_groups": True, "scope_channels": True})
ev(-508)
chk("no object at all: not guessed as group, skipped", not tc.isTranslatingDialog(-508) and "type_unknown" in "\n".join(P._logs))
chk("no object at all: exactly one retry scheduled", len(LATER) == 1)
CHATS[508] = Item(title="Late", megagroup=False, forum=False, photo=None)
flush_later()
chk("retry: object arrived → enabled with the right type", tc.isTranslatingDialog(-508) and P._recs[-1]["type"] == "channel")
fresh()
ev(-509); flush_later(); ev(-509)
chk("retry: only once per dialog (no loop)", LATER == [])
# B7 messagesDidLoad 路径（栏早已弹出）同样适用
fresh()
CHATS[510] = Item(title="Again", megagroup=False, forum=False, photo=None)
tc.translatable.add(-510)
P._on_chat_loaded(0, -510)
chk("messagesDidLoad path: new chat enabled too", tc.isTranslatingDialog(-510))
# B8 对话列表里的老对话照旧
fresh()
CHATS[511] = Item(title="Old", megagroup=False, forum=False, photo=None); DIALOGS.add(-511)
ev(-511)
chk("dialog-list chat unchanged", tc.isTranslatingDialog(-511) and "in_dialog_list=yes" in "\n".join(P._logs))
# B9 例外页候选：新对话出现过（有记录）就能被搜到
fresh()
CHATS[512] = Item(title="Findable", megagroup=False, forum=False, photo=None)
ev(-512); P._dlg_idx = None
chk("new chat appears in exception candidates via records", any(k == "0:-512" for k, *_ in P._exc_candidates("channel")))

# C 1.9.7 位置：「更多」一直 VISIBLE，只在折叠（shouldExpand 且 expandT<1）时让位
fresh()
USERS[5] = Item(first_name="Ivan", last_name=None, bot=False, username=None, photo=None)
f = Profile(5, RU); f.open_bound(); open_profile(f)
more = View(); more.w = 60; f.cell.showMoreTextBackgroundView = more
f.cell.shouldExpand = False; f.cell.expandT = 0.0
sess = list(P._bio_ui.values())[0]; sess["pos"] = None
P._bio_pill(sess, f.cell, f.cell.valueTextView)
chk("1.9.7: 'more' view visible but not collapsed → icon stays at 12dp", pill_of(f.cell).lp.rightMargin == 36)
f.cell.shouldExpand = True
P._bio_pill(sess, f.cell, f.cell.valueTextView)
chk("1.9.7: collapsed long bio → icon moves left of 'more'", pill_of(f.cell).lp.rightMargin == 96)
f.cell.expandT = 1.0
P._bio_pill(sess, f.cell, f.cell.valueTextView)
chk("1.9.7: expanded → back to 12dp", pill_of(f.cell).lp.rightMargin == 36)
chk("1.9.7: icon centred on label even when label is shorter than 48dp (negative margin kept)", pill_of(f.cell).lp.bottomMargin < 0)

print(f"\n{n_pass[0]} passed, {len(fails)} failed")
print("ALL PASS" if not fails else "SOME FAIL: " + "; ".join(fails))
