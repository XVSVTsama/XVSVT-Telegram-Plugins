# Visual Privacy 0.1.x mock 测试（第一步 + 第二步 + 第三步 + 0.1.2 + 0.1.3 + 0.1.4 + 0.1.5）：Java 层全部用假对象。
# 用法：python3 mock_vpp_test.py [插件路径]
import sys, os, types, time as _time

def mod(n, **kw):
    m = types.ModuleType(n); m.__dict__.update(kw); sys.modules[n] = m; return m

class Item:
    def __init__(s, **k): s.__dict__.update(k)
class Any:
    def __init__(s, *a, **k): pass
    def __getattr__(s, n): return Any()
    def __call__(s, *a, **k): return Any()

# ---------------------------------------------------------------- SDK 假模块
HOOKS = {}          # token -> (method, hook)
_tok = [0]
class BasePlugin:
    def __init__(s): s._st = {}; s.menus = {}
    def get_setting(s, k, d=None): return s._st.get(k, d)
    def set_setting(s, k, v, reload_settings=False): s._st[k] = v
    def add_menu_item(s, data): s.menus[data.item_id] = data; return data.item_id
    def remove_menu_item(s, i): s.menus.pop(i, None)
    def log(s, *a): pass
    def hook_method(s, m, h):
        if FAIL_HOOK[0]: return None
        _tok[0] += 1; HOOKS[_tok[0]] = (m, h); return _tok[0]
    def unhook_method(s, t): HOOKS.pop(t, None)
class MethodHook:
    def before_hooked_method(s, p): pass
    def after_hooked_method(s, p): pass
FAIL_HOOK = [False]
mod("base_plugin", BasePlugin=BasePlugin, MenuItemData=Item, MenuItemType=Item(CHAT_ACTION_MENU="CHAT_ACTION_MENU"),
    MethodHook=MethodHook)
UIQ = []; DEFER = [False]
def run_ui(f, *a):
    if DEFER[0]: UIQ.append(f)
    else: f()
def flush():
    while UIQ: UIQ.pop(0)()
mod("android_utils", run_on_ui_thread=run_ui, copy_to_clipboard=lambda *a: None)

# ---------------------------------------------------------------- Java 层假对象
UID = 777000111
ENC = {-(1 << 33) - 5}                     # 私密聊天 dialog id
SECRET = next(iter(ENC))
USERS = {201: Item(bot=False, contact=False, first_name="Alice", last_name=None, username="alice_w"),
         202: Item(bot=False, contact=True, first_name="Bob", last_name="K", username=None),
         203: Item(bot=True, contact=False, first_name="Helper", last_name=None, username="helper_bot"),
         204: Item(bot=False, contact=False, first_name="Carol", last_name=None, username=None)}
CHATS = {500: Item(megagroup=True, title="Team chat", username=None), 600: Item(megagroup=False, title="News channel", username="newsch"),
         700: Item(megagroup=False, title="Photo channel", username=None)}
DIALOGS = []        # getAllDialogs 返回的 dialog id 列表
NDLG = [0]          # getAllDialogs 被调用的次数
GROUP, CHAN = -500, -600
SSD = [False]

class JCls:
    def __init__(s, n): s.n = n
    def getName(s): return s.n
    def getSimpleName(s): return s.n.rsplit(".", 1)[-1]
class Media:
    def __init__(s, cls="TL_messageMediaPhoto", spoiler=False): s.spoiler = spoiler; s._c = JCls(cls)
    def getClass(s): return s._c
_hc = [1000]
class MO:
    def __init__(s, did, mid, kind="photo", out=False, spoiler=False, acc=0, date=None):
        s.currentAccount = acc; s._did = did; s._id = mid; s._kind = kind; s._out = out
        cls = {"webpage": "TL_messageMediaWebPage", "video": "TL_messageMediaDocument", "gif": "TL_messageMediaDocument",
               "sticker": "TL_messageMediaDocument", "round": "TL_messageMediaDocument"}.get(kind, "TL_messageMediaPhoto")
        s.messageOwner = Item(media=Media(cls, spoiler), fwd_from=None, date=int(NOW[0]) if date is None else date)
        s.isMediaSpoilersRevealed = False; s.forceUpdate = False
        s.isRepostPreview = kind == "repost"
        _hc[0] += 1; s._hc = _hc[0]; s.boom = False
    def getId(s): return s._id
    def getDialogId(s): return s._did
    def isOut(s): return s._out
    def needDrawBluredPreview(s):
        if s.boom: raise RuntimeError("boom")
        return s._kind == "blurred"
    def isSticker(s): return s._kind == "sticker"
    def isAnimatedSticker(s): return False
    def isRoundVideo(s): return s._kind == "round"
    def isGif(s): return s._kind == "gif"
    def isVideo(s): return s._kind == "video"
    def isPhoto(s): return s._kind in ("photo", "repost", "blurred")
    def hasMediaSpoilers(s): return bool(s.messageOwner.media.spoiler) and not SSD[0]
    def hashCode(s): return s._hc
    def equals(s, o): return s is o
    def fwd(s, user=0, chat=0, channel=0, saved=None):
        s.messageOwner.fwd_from = Item(from_id=Item(user_id=user, chat_id=chat, channel_id=channel), saved_from_peer=saved)
        return s
    @property
    def sp(s): return s.messageOwner.media.spoiler

class JMethod:
    def __init__(s, name, n, first="org.telegram.messenger.MessageObject"):
        s.name = name; s.n = n; s.first = first
    def getName(s): return s.name
    def getParameterTypes(s): return [JCls(s.first)] + [JCls("x")] * (s.n - 1)
    def setAccessible(s, v): pass
METHODS = {
    "org.telegram.ui.Cells.ChatMessageCell": [JMethod("setMessageObject", 5), JMethod("setMessageObject", 6), JMethod("other", 1),
                                              JMethod("drawBlurredPhoto", 1, first="android.graphics.Canvas")],
    "org.telegram.messenger.SendMessagesHelper": [],
}
SMP = "org.telegram.messenger.SendMessagesHelper$SendMessageParams"
def smh_methods():
    return [JMethod("editMessage", 10), JMethod("editMessage", 11), JMethod("editMessage", 7), JMethod("retrySendMessage", 3),
            JMethod("sendMessage", 1, first=SMP), JMethod("sendMessage", 14, first="java.lang.String")]
METHODS["org.telegram.messenger.SendMessagesHelper"] = smh_methods()
FIELD_OK = [True]; DIRECT = [False]; DIRECT_N = [0]
class JField:
    def setAccessible(s, v): pass
    def getFloat(s, cell): JN[0] += 1; return cell.rev
class JReflClass:
    def __init__(s, n): s.n = n
    def getDeclaredMethods(s): return list(METHODS.get(s.n, []))
    def getDeclaredMethod(s, name, *types):
        if not DIRECT[0]: raise RuntimeError("NoSuchMethodException")
        DIRECT_N[0] += 1
        return next(m for m in METHODS.get(s.n, []) if m.name == name and m.n == len(types))
    def getDeclaredField(s, name):
        if not FIELD_OK[0] or name != "mediaSpoilerRevealProgress": raise RuntimeError("NoSuchFieldException")
        return JField()
class JClass:
    # like Chaquopy's jclass wrapper: no reflection methods, getClass() gives java.lang.Class
    def __init__(s, n): s.n = n
    def getClass(s): return JReflClass(s.n)
    def __getattr__(s, a):
        if a == "getDeclaredMethods": raise AttributeError("type object has no attribute 'getDeclaredMethods'")
        raise AttributeError(a)
class UC:
    MAX_ACCOUNT_COUNT = 1; selectedAccount = 0
    @staticmethod
    def getInstance(a): return Item(getClientUserId=lambda: UID, isClientActivated=lambda: True)
# java.util.Calendar / TimeZone：按 Java 语义（add 月/年时日数夹到月末），时区 = 客户端默认时区 CAL_TZ（不是 python 进程时区）
import datetime as _dt
from zoneinfo import ZoneInfo as _ZI
CAL_TZ = ["Asia/Shanghai"]; CAL_N = [0]; CAL_LOG = []
class _TZ:
    def __init__(s, n): s.n = n
class JCalendar:
    YEAR = 1; MONTH = 2; DAY_OF_MONTH = 5
    def __init__(s, tz):
        s.tz = _ZI(tz.n if isinstance(tz, _TZ) else CAL_TZ[0])
        s.dt = _dt.datetime.fromtimestamp(NOW[0], s.tz).replace(tzinfo=None)
    @staticmethod
    def getInstance(tz=None):
        CAL_N[0] += 1; CAL_LOG.append(("getInstance", tz.n if isinstance(tz, _TZ) else None)); return JCalendar(tz)
    def add(s, f, n):
        CAL_LOG.append(("add", f, n))
        d = s.dt
        if f in (1, 2):
            months = d.year * 12 + d.month - 1 + (n * 12 if f == 1 else n)
            y, m = divmod(months, 12); m += 1
            dim = [31, 29 if (y % 4 == 0 and y % 100 != 0) or y % 400 == 0 else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][m - 1]
            s.dt = d.replace(year=y, month=m, day=min(d.day, dim))
        elif f == 5:
            s.dt = d + _dt.timedelta(days=n)
        else:
            raise ValueError(f)
    def clear(s): s.dt = _dt.datetime(1970, 1, 1)
    def set(s, y, mo, d, h, mi, sec):
        CAL_LOG.append(("set", y, mo, d, h, mi, sec)); s.dt = _dt.datetime(y, mo + 1, d, h, mi, sec)
    def getTimeInMillis(s): return int(s.dt.replace(tzinfo=s.tz).timestamp() * 1000)
class JTimeZone:
    @staticmethod
    def getDefault(): return _TZ(CAL_TZ[0])
def cal_ts(y, mo, d, h=0, mi=0, tz=None):
    return int(_dt.datetime(y, mo, d, h, mi, tzinfo=_ZI(tz or CAL_TZ[0])).timestamp())
# ---- 小锁（0.1.5）：资源、Drawable、cell 假对象；NEW 计 Java 对象创建次数，JN 计热路径 Java 调用次数
NEW = [0]; JN = [0]; DRAWN = []
RES = {"msg_mini_lock2": 11, "ic_lock_white": 12, "msg_secret": 13}
class JDrawable:
    def __init__(s, name=None, iw=36, ih=42): NEW[0] += 1; s.name = name; s.iw = iw; s.ih = ih; s.b = None
    def mutate(s): return s
    def setColorFilter(s, f): s.cf = f
    def setShape(s, v): s.shape = v
    def setColor(s, c): s.color = c
    def getIntrinsicWidth(s): return s.iw
    def getIntrinsicHeight(s): return s.ih
    def setBounds(s, l, t, r, b): JN[0] += 1; s.b = (l, t, r, b)
    def draw(s, cv): JN[0] += 1; DRAWN.append((s.name, s.b, cv))
class JRes:
    def getIdentifier(s, n, typ, pkg): return RES.get(n, 0)
    def getDrawable(s, rid): return JDrawable(name={v: k for k, v in RES.items()}[rid])
class JCtx:
    def getResources(s): return JRes()
    def getPackageName(s): return "org.telegram.messenger"
class JImg:
    def __init__(s): s.x2 = 400.0; s.y = 100.0
    def getImageX2(s): JN[0] += 1; return s.x2
    def getImageY(s): JN[0] += 1; return s.y
class JCell:
    def __init__(s, mo): s.mo = mo; s.rev = 0.0; s.img = JImg(); s.inv = 0
    def getMessageObject(s): JN[0] += 1; return s.mo
    def getPhotoImage(s): JN[0] += 1; return s.img
    def invalidate(s): s.inv += 1
J = {
    "org.telegram.messenger.ApplicationLoader": Item(applicationContext=JCtx()),
    "org.telegram.messenger.AndroidUtilities": Item(dp=lambda v: int(v * 3)),
    "android.graphics.PorterDuffColorFilter": lambda c, m: (NEW.__setitem__(0, NEW[0] + 1), ("cf", c, m))[1],
    "android.graphics.PorterDuff$Mode": Item(SRC_IN="SRC_IN"),
    "android.graphics.drawable.GradientDrawable": lambda: JDrawable("bg"),
    "java.util.Calendar": JCalendar, "java.util.TimeZone": JTimeZone,
    "org.telegram.messenger.UserConfig": UC,
    "org.telegram.messenger.DialogObject": Item(isEncryptedDialog=lambda d: d in ENC, getEncryptedChatId=lambda d: 9),
    "org.telegram.messenger.ChatObject": Item(isChannelAndNotMegaGroup=lambda c: not c.megagroup),
    "org.telegram.messenger.NotificationCenter": Item(messagesDidLoad=1, didReceiveNewMessages=2),
}
def jclass(n):
    if n in J: return J[n]
    if n in METHODS: return JClass(n)
    return Any()
mod("java", jclass=jclass, dynamic_proxy=lambda c: object)

class JList:
    """java.util.ArrayList：只有 size() / get(i)。"""
    def __init__(s, items): s._i = items
    def size(s): return len(s._i)
    def get(s, i): return s._i[i]
class MC:
    def getUser(s, i): return USERS.get(int(i))
    def getChat(s, i): return CHATS.get(int(i))
    def getEncryptedChat(s, i): return Item(user_id=201)
    def getAllDialogs(s):
        NDLG[0] += 1
        return JList([Item(id=d) for d in DIALOGS])
OBS = []
class NC:
    def addObserver(s, o, ev): OBS.append((o, ev))
    def removeObserver(s, o, ev):
        if (o, ev) in OBS: OBS.remove((o, ev))
STACK = []
class FStack(list):
    def contains(s, f): return any(f is x for x in s)
class Layout:
    def getFragmentStack(s): return FStack(STACK)
class ChatFrag:
    def __init__(s, did, msgs=()):
        s.did = did; s.messages = list(msgs); s.updates = 0; s.isFinished = False
    def getClass(s): return JCls("org.telegram.ui.ChatActivity")
    def getDialogId(s): return s.did
    def getParentLayout(s): return Layout()
    def getChatListView(s):
        return Item(getChildCount=lambda: len(s.cells), getChildAt=lambda i: s.cells[i])
    cells = ()
    def updateVisibleRows(s):
        s.updates += 1
        for mo in s.messages: bind(mo)        # 真客户端：对可见 cell 重新 setMessageObject
def top(): return STACK[-1] if STACK else None
mod("client_utils", get_messages_controller=lambda a: MC(), get_notification_center=lambda a: NC(), get_last_fragment=top)
mod("ui"); mod("ui.settings", Header=Item, Switch=Item, Divider=Item, Text=Item, Selector=Item, Input=Item)
mod("ui.alert", AlertDialogBuilder=Any)
BUL = []
mod("ui.bulletin", BulletinHelper=Item(show_info=lambda t: BUL.append(t)))

# ---------------------------------------------------------------- 加载插件
path = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "visual_privacy.plugin")
SRC = open(path, encoding="utf-8").read()
ns = {"__name__": "plug"}; exec(compile(SRC, "plug", "exec"), ns)
C = ns["VisualPrivacyPlugin"]; T = ns["_T"]
NOW = [1_700_000_000.0]
class FT:
    time = staticmethod(lambda: NOW[0])
    strftime = staticmethod(_time.strftime); localtime = staticmethod(_time.localtime)
ns["time"] = FT

class Param:
    def __init__(s, args, this=None): s.args = list(args); s.thisObject = this
def nmain(): return sum(1 for _m, h in HOOKS.values() if h._kind != "badge")
def hooks(kind): return [(t, mh) for t, mh in HOOKS.items() if mh[1]._kind == kind]
def bind(mo):
    for _t, (m, h) in list(HOOKS.items()):
        if h._kind == "bind": h.before_hooked_method(Param([mo, None, False, False, False, False]))
def edit(mo, a9=True, photo=None):
    p = Param([mo, None, photo, None, None, None, None, {}, False, a9, None])
    for _t, (m, h) in list(HOOKS.items()):
        if h._kind == "edit": h.before_hooked_method(p)
    return p
def retry(mo):
    for _t, (m, h) in list(HOOKS.items()):
        if h._kind == "retry": h.before_hooked_method(Param([mo, False, 0]))

fails = []; npass = [0]
def chk(name, cond):
    print(("PASS " if cond else "FAIL ") + name)
    if cond: npass[0] += 1
    else: fails.append(name)
P = None
LATER = []
class Watch(dict):
    """测试里直接改设置（客户端写设置）时，同时清掉插件的热路径缓存。"""
    def __init__(s, p): super().__init__(); s.p = p
    def __setitem__(s, k, v): super().__setitem__(k, v); s.p.__dict__["_cc"] = None
    def update(s, *a, **k): super().update(*a, **k); s.p.__dict__["_cc"] = None
def fresh(st=None):
    global P
    HOOKS.clear(); OBS.clear(); STACK.clear(); UIQ.clear(); BUL.clear(); LATER.clear()
    DEFER[0] = False; SSD[0] = False; FAIL_HOOK[0] = False; FIELD_OK[0] = True
    METHODS["org.telegram.messenger.SendMessagesHelper"] = smh_methods()
    DIALOGS[:] = [201, 202, 203, 204, SECRET, GROUP, CHAN, UID]
    P = C()
    P._st = Watch(P)
    P._later = lambda sec, fn: LATER.append((NOW[0] + sec, fn))
    if st: P._st.update(st)
    P.on_plugin_load()
    return P
def run_later():
    for t, fn in list(LATER):
        if t <= NOW[0]:
            LATER.remove((t, fn)); fn()
def logs(): return "\n".join(P._logs)
def toggle(key, v, cb):     # 模拟客户端：先写键再回调
    P._st[key] = v; cb(v)
def find(items, key=None, text=None):
    for it in items:
        if key is not None and getattr(it, "key", None) == key: return it
        if text is not None and getattr(it, "text", None) == text: return it

# ================================================================ 1. 加载、Hook 安装
fresh()
chk("load: mode=hooks, 4 kinds hooked (bind 6-param, edit 11-param, retry, send(SendMessageParams) only)",
    P._mode == "hooks" and len(hooks("bind")) == 1 and hooks("bind")[0][1][0].n == 6
    and len(hooks("edit")) == 1 and hooks("edit")[0][1][0].n == 11 and len(hooks("retry")) == 1
    and len(hooks("send")) == 1 and hooks("send")[0][1][0].first == SMP and nmain() == 4)
chk("load: no fallback observers in hook mode", not OBS)
chk("load: chat menu item added (single item 视觉隐私状态, id kept)", list(P.menus) == ["visual_privacy_show_all"] and P.menus["visual_privacy_show_all"].text == "视觉隐私状态")
chk("load: fresh install → private type key vs_private written True, no MIGRATE line", P._st.get("vs_private") is True
    and "MIGRATE" not in logs())
chk("_is_exception: no exceptions → None", P._is_exception(0, 201) is None)

# ================================================================ 2. 范围判断
cases = [("saved (did==uid)", MO(UID, 1), True), ("private non-contact", MO(201, 1), True),
         ("private contact (default off)", MO(202, 1), False), ("own in private (default off)", MO(201, 2, out=True), False),
         ("secret chat", MO(SECRET, 1), True), ("group (default off)", MO(GROUP, 1), False),
         ("channel (default off)", MO(CHAN, 1), False), ("bot (default off)", MO(203, 1), False),
         ("unknown chat", MO(-999, 1), False)]
for name, mo, want in cases:
    bind(mo); chk(f"scope default: {name} → {'marked' if want else 'untouched'}", mo.sp is want)
chk("scope item: (type, sender) — private own by isOut, contact/noncontact by dialog, bots peer/own",
    P._scope_item(MO(201, 3, out=True))[:2] == ("private", "own") and P._scope_item(MO(202, 3))[:2] == ("private", "contacts")
    and P._scope_item(MO(201, 3))[:2] == ("private", "noncontacts") and P._scope_item(MO(203, 3, out=True))[:2] == ("bots", "own")
    and P._scope_item(MO(GROUP, 3))[:2] == ("groups", "peer") and P._scope_item(MO(SECRET, 3, out=True))[:2] == ("secret", "own"))
chk("scope item: saved has no sender even when isOut", P._scope_item(MO(UID, 3, out=True))[:2] == ("saved", None))
for k, v in (("vs_contacts", True), ("vs_own", True), ("vs_groups", True), ("vs_channels", True), ("vs_bots", True)):
    P._st[k] = v
P._scope_cache = {}
for name, mo in (("contact", MO(202, 9)), ("own", MO(201, 9, out=True)), ("group", MO(GROUP, 9)),
                 ("channel", MO(CHAN, 9)), ("bot", MO(203, 9))):
    bind(mo); chk(f"scope on: {name} marked", mo.sp is True)
P._st["vs_saved"] = False; P._st["vs_secret"] = False
for name, mo in (("saved", MO(UID, 9)), ("secret", MO(SECRET, 9))):
    bind(mo); chk(f"scope off: {name} untouched", mo.sp is False)

# ================================================================ 3. 媒体类型
fresh()
for kind, want in (("photo", True), ("video", True), ("gif", True), ("sticker", False), ("round", False),
                   ("webpage", False), ("repost", False), ("blurred", False)):
    mo = MO(201, 10, kind=kind); bind(mo); chk(f"media {kind} → {'marked' if want else 'skip'}", mo.sp is want)
mo = MO(201, -5); bind(mo); chk("local sending message (negative id) not marked", mo.sp is False)
mo = Item(currentAccount=0, messageOwner=Item(media=None)); P._apply(mo); chk("no media → no crash", True)

# ================================================================ 4. 标记记录、forceUpdate、持久化
fresh()
mo = MO(201, 11); bind(mo)
k = "0:201:11"
chk("mark: spoiler True + forceUpdate True on first mark", mo.sp and mo.forceUpdate)
chk("mark: recorded in memory and persisted keys", P._marks.get(k) is mo and k in P._pkeys)
mo.forceUpdate = False; bind(mo)
chk("mark: rebind of already-marked object does not force relayout again", mo.forceUpdate is False)
P._persist_now()
chk("persist: vpp_marks saved as list of keys", P._st.get("vpp_marks") == [k])
chk("persist: storage key differs from every setting key", "vpp_marks" not in [getattr(i, "key", None) for i in P.create_settings()])
P._pkeys = {f"0:201:{i}": 1 for i in range(2100)}
P._pkeys_dirty = False
mo2 = MO(201, 99999); bind(mo2)
chk("persist cap: ≤ 2000 keys, newest kept", len(P._pkeys) == 2000 and "0:201:99999" in P._pkeys)
st = {"vpp_marks": ["0:201:1", "bad", 5, "0:-500:2"]}
fresh(st)
chk("load: bad stored keys dropped and logged", list(P._pkeys) == ["0:201:1", "0:-500:2"] and "stored data repaired" in logs())

# ================================================================ 5. 原本就带剧透
fresh()
mo = MO(201, 20, spoiler=True); mo.isMediaSpoilersRevealed = True; bind(mo)
chk("orig spoiler: untouched, not recorded (recover off)", mo.sp and mo.isMediaSpoilersRevealed and "0:201:20" not in P._marks
    and "0:201:20" not in P._pkeys)
P._st["recover_revealed"] = True
bind(mo)
chk("recover_revealed: revealed → False + forceUpdate", mo.isMediaSpoilersRevealed is False and mo.forceUpdate is True)
chk("recover_revealed: still not counted as plugin mark", "0:201:20" not in P._marks and "0:201:20" not in P._pkeys)
mo.isMediaSpoilersRevealed = True; mo.forceUpdate = False; bind(mo)
chk("recover_revealed: same instance only once (user re-opened stays open)", mo.isMediaSpoilersRevealed is True)
mo_b = MO(201, 20, spoiler=True); mo_b.isMediaSpoilersRevealed = True; bind(mo_b)
chk("recover_revealed: new instance of same message re-covered", mo_b.isMediaSpoilersRevealed is False)
mo_c = MO(202, 21, spoiler=True); mo_c.isMediaSpoilersRevealed = True; bind(mo_c)
chk("recover_revealed: out of scope (contact) not touched", mo_c.isMediaSpoilersRevealed is True)
mo_d = MO(201, 22, spoiler=True); bind(mo_d)
chk("recover_revealed: unrevealed orig spoiler untouched", mo_d.sp and mo_d.forceUpdate is False)

# ================================================================ 6. 撤销：关闭总开关 / 范围 / 卸载
fresh()
a, b, s = MO(201, 30), MO(201, 31), MO(UID, 32)
STACK[:] = [ChatFrag(201, [a, b])]
for m in (a, b, s): bind(m)
items = P.create_settings()
sw = find(items, key="enabled")
for m in (a, b, s): m.forceUpdate = False
toggle("enabled", False, sw.on_change)
chk("disable: all plugin marks undone (spoiler False + forceUpdate)", not any(m.sp for m in (a, b, s)) and all(m.forceUpdate for m in (a, b, s)))
chk("disable: current chat refreshed (updateVisibleRows)", STACK[0].updates >= 1)
chk("disable: memory marks cleared, persisted keys kept", not P._marks and "0:201:30" in P._pkeys)
toggle("enabled", True, sw.on_change)
chk("enable: refresh re-marks visible messages through hook", a.sp and b.sp and not s.sp)
pg = P._type_page("private")
nc = find(pg, key="vs_noncontacts")
toggle("vs_noncontacts", False, nc.on_change)
chk("scope off (non-contacts): those marks undone, chat refreshed", not a.sp and not b.sp)
P._st["vs_noncontacts"] = True; P._scope_changed()
chk("scope back on: re-marked via refresh", a.sp and b.sp)
bind(s)
P.on_plugin_unload()
chk("unload: all marks undone", not a.sp and not b.sp and not s.sp)
chk("unload: hooks removed, menu removed", not HOOKS and not P.menus)
chk("unload: persisted keys kept for DB-written marks", "0:201:30" in P._st.get("vpp_marks", []))
bind(a); chk("after unload: no marking", not a.sp)

# ================================================================ 7. 已落库的插件标记
fresh({"vpp_marks": ["0:201:40", "0:202:41"]})
db1 = MO(201, 40, spoiler=True); bind(db1)
chk("db mark in scope: recognized as ours, adopted (no change)", db1.sp and P._marks.get("0:201:40") is db1)
db2 = MO(202, 41, spoiler=True); bind(db2)
chk("db mark out of scope (contact): undone on bind", db2.sp is False and db2.forceUpdate)
P._st["enabled"] = False; P._reapply("t")
chk("db mark undone on disable", db1.sp is False)

# ================================================================ 8. editMessage / retrySendMessage
fresh()
mo = MO(201, 50); STACK[:] = [ChatFrag(201, [mo])]; bind(mo)
p = edit(mo, a9=True)
chk("edit: plugin mark restored before edit", mo.sp is False and mo.forceUpdate)
chk("edit: args[9] hasMediaSpoilers True → False", p.args[9] is False)
chk("edit: memory mark dropped, hold set", "0:201:50" not in P._marks and "0:201:50" in P._hold)
bind(mo); chk("edit hold: rebind within 3 s does not re-mark", mo.sp is False)
NOW[0] += 3.5; run_later()
chk("edit hold: after 3 s chat refreshed and re-marked", mo.sp is True)
chk("edit log: header with version/module/#id and branch lines",
    any("v0.1.5 [HOOK] #e" in l and "EDIT_RESTORE" in l for l in P._logs) and any("└ hold:" in l for l in P._logs)
    and any("├ arg9:" in l for l in P._logs))
p = edit(mo, a9=True, photo=Item())
chk("edit with replaced media: spoiler restored, args[9] kept (editor's choice)", mo.sp is False and p.args[9] is True)
NOW[0] += 4; run_later()
orig = MO(201, 51, spoiler=True); bind(orig)
p = edit(orig, a9=True)
chk("edit of sender-spoiler message: untouched, args[9] stays True", orig.sp and p.args[9] is True)
other = MO(202, 52); p = edit(other, a9=False)
chk("edit of unmarked message: nothing changes", other.sp is False and p.args[9] is False)
mo3 = MO(201, 53); bind(mo3); retry(mo3)
chk("retry: plugin mark restored, hold set", mo3.sp is False and "0:201:53" in P._hold and "RETRY_RESTORE" in logs())
dbm = MO(201, 54, spoiler=True); P._pkeys["0:201:54"] = 1; retry(dbm)
chk("retry: DB-written plugin mark (not in memory) restored too", dbm.sp is False)

# ================================================================ 9. Hook 出错 → 回退模式
fresh()
mo = MO(201, 60); mo.boom = True
STACK[:] = [ChatFrag(201, [])]
bind(mo)
chk("hook error: ERROR logged with trace", "ERROR" in logs() and "hook_bind failed" in logs() and "RuntimeError: boom" in logs())
chk("hook error: all hooks removed, mode=fallback, observers registered",
    nmain() == 0 and P._mode == "fallback" and P._hook_dead and len(OBS) == 2)
tips = [getattr(i, "text", "") for i in P.create_settings()]
chk("hook error: settings top shows fallback tip", tips[0] == T["zh"]["tip_fb"])
chk("hook error: use_hooks setting itself unchanged", P._st.get("use_hooks", True) is True)
toggle("use_hooks", True, find(P.create_settings(), key="use_hooks").on_change)
chk("use_hooks toggled on again: retries hooks", P._mode == "hooks" and nmain() == 4 and not OBS and not P._hook_dead)
fresh(); mo = MO(201, 61); bind(mo)
bad = Param([mo, None, None, None, None, None, None, {}, False, True, None]); bad.args = None   # 读 args 出错
hooks("edit")[0][1][1].before_hooked_method(bad)
chk("edit hook error: also falls back (unhook all)", nmain() == 0 and P._mode == "fallback" and "hook_edit failed" in logs())
# 安装失败
fresh_methods = METHODS["org.telegram.messenger.SendMessagesHelper"]
HOOKS.clear()
METHODS["org.telegram.messenger.SendMessagesHelper"] = [JMethod("editMessage", 10)]
P = C(); P._later = lambda sec, fn: LATER.append((NOW[0] + sec, fn)); OBS.clear(); P.on_plugin_load()
chk("install failure (editMessage 11-param missing): no hooks left, fallback", nmain() == 0 and P._mode == "fallback" and len(OBS) == 2
    and "hook_install failed" in "\n".join(P._logs))
fresh(); FAIL_HOOK[0] = True
P._hook_dead = False; P._remove_hooks("t"); P._mode = "x"; P._apply_mode("t")
chk("hook_method returns None: fallback", nmain() == 0 and P._mode == "fallback")

# ================================================================ 10. use_hooks 关闭（回退模式）
fresh()
a, b = MO(201, 70), MO(201, 71)
STACK[:] = [ChatFrag(201, [a])]
bind(a)
toggle("use_hooks", False, find(P.create_settings(), key="use_hooks").on_change)
chk("use_hooks off: hooks removed, 2 observers, mode=fallback", nmain() == 0 and len(OBS) == 2 and P._mode == "fallback")
chk("use_hooks off: existing mark kept", a.sp)
obs = OBS[0][0]
STACK[0].updates = 0
obs.didReceivedNotification(2, 0, [201, [b]])
chk("fallback: didReceiveNewMessages marks + refreshes current chat", b.sp and STACK[0].updates == 1)
c = MO(201, 72); obs.didReceivedNotification(1, 0, [201, 0, [c]])
chk("fallback: messagesDidLoad (args[2]) marks", c.sp)
d = MO(202, 73); obs.didReceivedNotification(1, 0, [202, 0, [d]])
chk("fallback: out of scope untouched", not d.sp)
P._st["vs_contacts"] = True; P._scope_cache = {}
STACK[:] = [ChatFrag(202, [d])]
P._reapply("t")
chk("fallback: reapply marks current chat's messages (no hook)", d.sp)
toggle("use_hooks", True, find(P.create_settings(), key="use_hooks").on_change)
chk("use_hooks on: observers removed, hooks back", not OBS and nmain() == 4 and P._mode == "hooks")
chk("mode log lines", "MODE hooks -> fallback" in logs() and "MODE fallback -> hooks" in logs())

# ================================================================ 11. showSpoilersDirectly 检测
fresh(); SSD[0] = True
mo = MO(201, 80); bind(mo)
chk("ssd: detected (marked, not blurred-preview, hasMediaSpoilers False)", P._ssd and "SSD client shows spoilers directly" in logs())
items = P.create_settings()
chk("ssd: tip at top of settings (zh)", items[0].text == T["zh"]["tip_ssd"] and items[0].subtext == T["zh"]["tip_ssd_sub"])
SSD[0] = False; bind(MO(201, 81))
chk("ssd: cleared when spoilers drawn again", not P._ssd)
fresh(); SSD[0] = True
mo = MO(201, 82, kind="blurred"); bind(mo)
chk("ssd: blurred-preview message is not used for detection", not P._ssd)
chk("ssd: no client config class names in source", not any(x in SRC for x in ("NaConfig", "NekoConfig", "ExteraConfig")))

# ================================================================ 12. 本次显示全部
fresh()
a, b = MO(201, 90), MO(201, 91); other = MO(UID, 92)
frag = ChatFrag(201, [a, b]); STACK[:] = [frag]
bind(a); bind(b); bind(other)
menu = Item(on_click=P._on_show_all)   # 0.1.4：菜单点按打开状态弹窗，临时全部显示是弹窗里的按钮（同一函数）
menu.on_click({"account": 0, "dialog_id": 201})
chk("show all: this dialog's marks undone + refreshed", not a.sp and not b.sp and frag.updates >= 1)
chk("show all: other dialog untouched", other.sp)
chk("show all: bulletin", BUL[-1] == T["zh"]["show_all_on"])
c = MO(201, 93); bind(c); chk("show all: new binds in this dialog not marked", not c.sp)
menu.on_click({"account": 0, "dialog_id": 201})
chk("show all: tapping again restores blur", a.sp and b.sp and BUL[-1] == T["zh"]["show_all_off"])
menu.on_click({"account": 0, "dialog_id": 201})
STACK[:] = []                     # 离开对话
bind(a)
chk("show all: ends when chat left (frag gone)", a.sp and "reason=left_chat" in logs())
STACK[:] = [frag]; menu.on_click({"account": 0, "dialog_id": 201})
chk("show all again: off", not a.sp)
NOW[0] += 601; run_later()
chk("show all: 10-minute timeout restores (timer → reapply → rebind)", a.sp and b.sp and "reason=timeout" in logs())
P._st["enabled"] = False; menu.on_click({"account": 0, "dialog_id": 201})
chk("show all while disabled: bulletin only", BUL[-1] == T["zh"]["show_all_disabled"] and not P._show_all)

# ================================================================ 13. 设置页 + 分层生效范围
fresh()
items = P.create_settings()
keys = [getattr(i, "key", None) for i in items if hasattr(i, "on_change")]
chk("settings: enabled/use_hooks/recover_revealed/ui_lang/dev_log present",
    all(k in keys for k in ("enabled", "use_hooks", "recover_revealed", "ui_lang", "dev_log")))
chk("settings: defaults", find(items, key="enabled").default is True and find(items, key="use_hooks").default is True
    and find(items, key="recover_revealed").default is False)
chk("settings: use_hooks subtext explains flash + fallback risk", "闪现" in find(items, key="use_hooks").subtext
    and "发出" in find(items, key="use_hooks").subtext)
chk("settings: only the exception suggestion on top when all fine", items[0].text == T["zh"]["tip_exc"]
    and items[2].text == T["zh"]["h_general"])
allk = set()
def walk(its):
    for i in its:
        if getattr(i, "key", None): allk.add(i.key)
        f = getattr(i, "create_sub_fragment", None)
        if f: walk(f())
walk(items)
chk("settings: no control key collides with storage keys", not (allk & set(ns["_STORAGE_KEYS"])))
scope_row = find(items, text=T["zh"]["scope"])
L = P._scope_lbl
chk("scope summary default: 收藏夹、私聊（非联系人）、私密聊天（对方）",
    scope_row.subtext == "收藏夹、私聊（非联系人）、私密聊天（对方）")
pg = scope_row.create_sub_fragment()
chk("scope page: intro divider first", pg[0].text == T["zh"]["scope_intro"])
part = pg[1]
chk("scope page: partial row 部分开启 8/12 (raw type + sender switch values, 我发出 excluded), tap hint", part.text == "部分开启 8/12"
    and part.subtext == T["zh"]["sc_tap"] and hasattr(part, "on_click") and not getattr(part, "key", None))
rows = [i for i in pg if getattr(i, "create_sub_fragment", None)]
chk("scope page: 6 type rows in order, each a sub-page entry (no switch on the main page)",
    [r.text for r in rows] == [L(x) for x in ("saved", "private", "secret", "groups", "channels", "bots")]
    and not any(hasattr(i, "on_change") for i in pg))
chk("scope page: type row subtitles 关 / 开 · 对方 · 不限", [r.subtext for r in rows] ==
    ["开 · 不限", "开 · 非联系人 · 不限", "开 · 对方 · 不限", "关", "关", "关"])
def tpage(t): return P._type_page(t)
sw = lambda t: [(i.key, i.default) for i in tpage(t) if hasattr(i, "on_change") and not hasattr(i, "items") and i.key.startswith("vs_")]
chk("type page saved: only the type switch (no sender switches)", sw("saved") == [("vs_saved", True)])
chk("type page private: type + 非联系人发来/联系人发来/我发出 (old keys)", sw("private") ==
    [("vs_private", True), ("vs_noncontacts", True), ("vs_contacts", False), ("vs_own", False)]
    and [i.text for i in tpage("private") if getattr(i, "key", "").startswith("vs_") and i.key != "vs_private"] == ["非联系人发来", "联系人发来", "我发出"])
chk("type page groups: type + 对方发出 / 我发出 (new keys, peer on / own off)", sw("groups") ==
    [("vs_groups", False), ("vs_groups_peer", True), ("vs_groups_own", False)]
    and [i.text for i in tpage("groups") if getattr(i, "key", "") in ("vs_groups_peer", "vs_groups_own")] == ["对方发出", "我发出"])
chk("type page: time selector 6 single-choice items, default 不限, no input while 不限",
    [i for i in tpage("groups") if getattr(i, "key", None) == "vt_groups_mode"][0].items ==
    ["不限", "最近几年", "最近几月", "最近几天", "最近几小时", "精确范围"]
    and not any(getattr(i, "key", "").startswith("vt_groups_") and i.key != "vt_groups_mode" for i in tpage("groups")))
pp = P._type_page("private")
chk("type page private: partial row 部分开启 2/3 (我发出 not counted)", pp[0].text == "部分开启 2/3")
pp[0].on_click()
chk("tap partial (private): type + non-contacts + contacts on, 我发出 untouched, time untouched, SET log",
    all(P._st.get(k) is True for k in ("vs_private", "vs_noncontacts", "vs_contacts")) and P._st.get("vs_own") is None
    and "[SET] vs_private*: partial(2/3) -> True (keys=vs_private,vs_noncontacts,vs_contacts)" in logs()
    and P._type_page("private")[0].key == "vs_private")
chk("type page saved: no partial row", P._type_page("saved")[0].key == "vs_saved")
toggle("vs_own", True, find(P._type_page("private"), key="vs_own").on_change)
chk("我发出 on does not change the count (still no partial row at 3/3)", P._type_page("private")[0].key == "vs_private")
toggle("vs_own", False, find(P._type_page("private"), key="vs_own").on_change)
toggle("vs_contacts", False, find(P._type_page("private"), key="vs_contacts").on_change)
chk("sender off → private partial 2/3 again", P._type_page("private")[0].text == "部分开启 2/3")
chk("summary lists senders when partial", P._scope_summary().startswith("收藏夹、私聊（非联系人）"))
P._st["vt_groups_mode"] = 3; P._vt[("groups", "mode")] = 3
P._scope_page()[1].on_click()
OWN = ("vs_own", "vs_secret_own", "vs_groups_own", "vs_channels_own", "vs_bots_own")
chk("tap partial (all): all 12 non-own switches on, time range untouched", P._scope_count() == (12, 12)
    and P._tm_mode("groups") == 3 and "[SET] vs_*: partial(" in logs() and not P._scope_part_row())
chk("tap partial (all): no 我发出 switch turned on, none in the logged keys", all(not P._st.get(k) for k in OWN)
    and not any(k in [l for l in logs().split("\n") if "[SET] vs_*: partial(" in l][-1] for k in OWN))
chk("type pages after 全部开启: no partial row on any type page although 我发出 is off",
    all(P._type_page(t)[0].key == "vs_" + t for t in ("private", "secret", "groups", "channels", "bots")))
chk("all on → no partial row; summary shows time when limited", find(P._scope_page(), text="部分开启 12/12") is None
    and "群组（对方 · 7 天内）" in P._scope_summary())
P._st["vs_groups_own"] = True
chk("我发出 on → summary 全部发送者, count unchanged", "群组（7 天内）" in P._scope_summary() and P._scope_count() == (12, 12))
for k, _d in P._scope_switch_keys(): P._st[k] = False
chk("nothing on → scope_none, partial row says 全部关闭 0/12", P._scope_summary() == T["zh"]["scope_none"]
    and P._scope_page()[1].text == "全部关闭 0/12")
fx = P._fix_rows([ns["Text"](text="a", subtext="b")])[0]
chk("_fix_rows: link_alias r%08x", getattr(fx, "link_alias", "").startswith("r") and len(fx.link_alias) == 9)

# ================================================================ 14. 四语言
need = set(T["zh"])
chk("i18n: every zh key exists in ru/en/fa", all(need <= set(T[l]) for l in ("ru", "en", "fa")))
chk("i18n: sc_part / sc_alloff format in 4 languages", all("1" in T[l]["sc_part"].format(n=1, m=3) and "3" in T[l]["sc_part"].format(n=1, m=3)
    and "12" in T[l]["sc_alloff"].format(m=12) for l in T))
outs = []
for i in range(4):
    P._ui_lang = None; P._st["ui_lang"] = i
    P._st.update({"vs_saved": True, "vs_noncontacts": True})
    outs.append((P._scope_summary(), P.create_settings()[0].text))
chk("i18n: summary and header differ per language", len({o[0] for o in outs}) == 4 and len({o[1] for o in outs}) == 4)
P._on_lang_change(2)
chk("lang change: menu text re-added in English", P.menus["visual_privacy_show_all"].text == "Visual privacy status")

# ================================================================ 15. 日志、报告
fresh()
bind(MO(201, 100)); bind(MO(201, 101))
chk("log: MARK logged once per dialog", logs().count("MARK first media in dialog") == 1)
chk("log: ids anonymized (no raw uid in log)", str(UID) not in logs())
r = P._report()
chk("report: header has mode/hooks/stats", "Visual Privacy - developer report" in r and "mode=hooks" in r and "'marked': 2" in r)
P._st["dev_log"] = False; n0 = len(P._logs); bind(MO(UID, 102))
chk("dev_log off: nothing written", len(P._logs) == n0)
chk("log viewer page builds", len(P._log_items()) > 3)

# ================================================================ 16. 热路径设置缓存
fresh()
a = MO(201, 110); STACK[:] = [ChatFrag(201, [a])]; bind(a)
P._cfg("enabled", True)
dict.__setitem__(P._st, "enabled", False)          # 客户端写设置（不经插件）
bind(a); chk("cfg cache: stale value until callback (expected)", a.sp)
find(P.create_settings(), key="enabled").on_change(False)
chk("cfg cache: switch callback resets cache → undone", not a.sp)
dict.__setitem__(P._st, "enabled", True); NOW[0] += 6; bind(a)
chk("cfg cache: expires after 5 s", a.sp)

# ================================================================ 17. 第 4 处 Hook：sendMessage(SendMessageParams) 编辑重传
class SP:
    """SendMessageParams 假对象：记下读过哪些字段（检查不命中时只做最轻的检查）。"""
    def __init__(s, reply=None, parent=None, spoil=False, boom=False):
        s.__dict__.update(_reply=reply, _parent=parent, hasMediaSpoilers=spoil, _boom=boom, reads=[])
    @property
    def replyToMsg(s):
        s.reads.append("replyToMsg")
        if s._boom: raise RuntimeError("boom send")
        return s._reply
    @property
    def parentObject(s):
        s.reads.append("parentObject"); return s._parent
def send(sp):
    for _t, (m, h) in list(HOOKS.items()):
        if h._kind == "send": h.before_hooked_method(Param([sp]))
    return sp
fresh()
mo = MO(201, 300); STACK[:] = [ChatFrag(201, [mo])]; bind(mo)
sp = send(SP(reply=mo, parent=mo, spoil=True))
chk("send hook hit (edit-resend of plugin-marked msg): spoiler restored first", mo.sp is False and mo.forceUpdate)
chk("send hook hit: params.hasMediaSpoilers True → False (original value)", sp.hasMediaSpoilers is False)
chk("send hook hit: hold set, memory mark dropped, log SEND_RESTORE", "0:201:300" in P._hold and "0:201:300" not in P._marks
    and "SEND_RESTORE edit-resend" in logs() and any("[HOOK] #s" in l for l in P._logs))
bind(mo); chk("send hook hit: no re-mark within hold", mo.sp is False)
NOW[0] += 3.5; run_later(); chk("send hook hit: re-marked after hold", mo.sp is True)
sp = send(SP(spoil=True))
chk("send hook miss: ordinary send (no replyToMsg) untouched, only replyToMsg read", sp.hasMediaSpoilers is True and sp.reads == ["replyToMsg"])
sp = send(SP(reply=mo, parent=None, spoil=False))
chk("send hook miss: reply to a marked msg (parentObject None) keeps its blur", mo.sp is True and sp.reads == ["replyToMsg", "parentObject"])
sp = send(SP(reply=mo, parent=MO(201, 301), spoil=True))
chk("send hook miss: parentObject is another object", mo.sp is True and sp.hasMediaSpoilers is True)
orig = MO(201, 302, spoiler=True); bind(orig)
sp = send(SP(reply=orig, parent=orig, spoil=True))
chk("send hook miss: edit-resend of sender's own spoiler keeps hasMediaSpoilers True", orig.sp and sp.hasMediaSpoilers is True)
dbm = MO(201, 303, spoiler=True); P._pkeys["0:201:303"] = 1
sp = send(SP(reply=dbm, parent=dbm, spoil=True))
chk("send hook hit: DB-written plugin mark (persisted key only) restored too", dbm.sp is False and sp.hasMediaSpoilers is False)
send(Param([None]).args[0]); hooks("send")[0][1][1].before_hooked_method(Param([None]))
chk("send hook: params None → no error, still hooks mode", P._mode == "hooks" and nmain() == 4)

# ================================================================ 18. 第 4 处 Hook 出错 / 装不上 → 整体回退
fresh(); STACK[:] = [ChatFrag(201, [])]
send(SP(boom=True))
chk("send hook error: ERROR logged, all 4 hooks removed, fallback mode",
    "hook_send failed" in logs() and "RuntimeError: boom send" in logs() and nmain() == 0 and P._mode == "fallback"
    and P._hook_dead and P._hook_fail == "send" and len(OBS) == 2)
chk("send hook error: fallback tip on settings page", find(P.create_settings(), text=T["zh"]["tip_fb"]) is not None)
toggle("use_hooks", True, find(P.create_settings(), key="use_hooks").on_change)
chk("send hook error: re-enabling use_hooks reinstalls all 4", nmain() == 4 and P._mode == "hooks")
HOOKS.clear(); OBS.clear()
METHODS["org.telegram.messenger.SendMessagesHelper"] = [m for m in smh_methods() if m.first != SMP]
P = C(); P._st = Watch(P); P._later = lambda sec, fn: LATER.append((NOW[0] + sec, fn)); P.on_plugin_load()
chk("install failure (sendMessage(SendMessageParams) missing): bind/edit/retry rolled back, fallback",
    nmain() == 0 and P._mode == "fallback" and len(OBS) == 2 and "method for send not found" in logs())
METHODS["org.telegram.messenger.SendMessagesHelper"] = smh_methods()
calls = [0]
def flaky(m, h):
    calls[0] += 1
    if h._kind == "send": return None
    _tok[0] += 1; HOOKS[_tok[0]] = (m, h); return _tok[0]
fresh(); P._remove_hooks("t"); HOOKS.clear(); P.hook_method = flaky; P._hook_dead = False; P._mode = "x"; P._apply_mode("t")
chk("hook_method returns None for send: first 3 unhooked again, fallback", nmain() == 0 and P._mode == "fallback" and calls[0] == 4)

# ================================================================ 19. 例外：指定对话
import threading as _th
class FakeThread:
    made = []
    def __init__(s, target=None, name=None, daemon=None): s.target = target; FakeThread.made.append(s)
    def start(s): pass
real_threading = ns["threading"]
ns["threading"] = types.SimpleNamespace(Thread=FakeThread, Timer=_th.Timer, RLock=_th.RLock, Lock=_th.Lock,
                                        current_thread=_th.current_thread)
fresh()
NDLG[0] = 0
items = P.create_settings()
def walk_all(its, out):
    for i in its:
        out.append(i)
        f = getattr(i, "create_sub_fragment", None)
        if f: walk_all(f(), out)
    return out
allit = walk_all(items, [])
chk("index: building settings + all sub pages does not scan dialogs on the calling thread", NDLG[0] == 0 and P._dlg_idx is None)
chk("index: loading note shown, background build queued", any(getattr(i, "text", "") == T["zh"]["idx_loading"] for i in allit)
    and any(ft.target for ft in FakeThread.made))
rev0 = P._st.get("ui_rev", 0)
FakeThread.made[-1].target()
chk("index: built in background (1 scan), settings page refreshed once", NDLG[0] == 1 and P._dlg_idx is not None
    and P._st.get("ui_rev", 0) == rev0 + 1)
P._exc_cat_page("private"); P._exc_cat_page("groups")
chk("index: cached (no rescan within 30 s)", NDLG[0] == 1)
NOW[0] += 31; FakeThread.made.clear(); P._exc_cat_page("private")
chk("index: stale after 30 s → background rebuild, old one served", NDLG[0] == 1 and FakeThread.made)
FakeThread.made[-1].target(); chk("index: rebuilt", NDLG[0] == 2)
ns["threading"] = real_threading
P._dialog_index_async(); t_end = _time.time() + 2
while P._dlg_building and _time.time() < t_end: _time.sleep(0.01)
chk("index: real background thread works", not P._dlg_building and NDLG[0] == 3)
def names(pg): return [i.text for i in pg if getattr(i, "key", "") and i.key.startswith(("vx_", "vf_"))]
pp = P._exc_cat_page("private")
chk("exc page private: users + secret chat (own Saved Messages excluded)", names(pp) == ["Alice", "Bob K", "Carol", "Alice"]
    and find(pp, key=f"vx_0:{SECRET}").subtext == T["zh"]["t_secret"])
chk("exc page bots/groups/channels", names(P._exc_cat_page("bots")) == ["Helper"] and names(P._exc_cat_page("groups")) == ["Team chat"]
    and names(P._exc_cat_page("channels")) == ["News channel"])
chk("exc page: Input search first, control keys vx_<acc:did>", pp[0].key == "vq_private" and find(pp, key="vx_0:201") is not None)
def search(cat, q):
    pg = P._exc_cat_page(cat); pg[0].on_change(q); return P._exc_cat_page(cat)
chk("search by name", names(search("private", "car")) == ["Carol"])
r = search("private", "@alice_w")
chk("search by @username (secret chat titled by its peer)", names(r) == ["Alice", "Alice"] and r[1].text == "清除搜索（2 个结果）")
chk("search by id", names(search("private", "204")) == ["Carol"] and names(search("channels", "600")) == ["News channel"])
r[1].on_click(); chk("clear search row → full list", len(names(P._exc_cat_page("private"))) == 4 and P._st.get("vq_private") == "")
a, sec, bob = MO(201, 310), MO(SECRET, 311), MO(202, 312)
chat = ChatFrag(201, [a]); STACK[:] = [chat]; bind(a); bind(sec)
sw = find(P._exc_cat_page("private"), key="vx_0:201")
toggle("vx_0:201", True, sw.on_change)
chk("exception on: stored in vex (key acc:did), control key differs", P._st.get("vex", {}).get("0:201", {}).get("cat") == "private"
    and "vx_0:201" != "vex" and P._vex.get("0:201", {}).get("title") == "Alice")
chk("exception on: existing mark in that dialog undone via reapply, chat refreshed", a.sp is False and chat.updates >= 1)
bind(a); chk("exception on: new binds not marked (reason exception_dialog)", a.sp is False and P._should(a) == (False, "exception_dialog"))
bind(sec); chk("exception on: other dialog (secret chat with same user) still marked", sec.sp is True)
pp = P._exc_cat_page("private")
chk("exc page: chosen listed under 已设为例外 and not repeated", find(pp, text="已设为例外（1）") is not None and names(pp).count("Alice") == 2
    and find(pp, key="vx_0:201").default is True)
chk("exc root page: private row counts 1", find(P._exc_page(), text=T["zh"]["private"]).subtext == "含私密聊天 · 已设 1 个")
toggle("vx_0:201", False, find(pp, key="vx_0:201").on_change)
chk("exception off: removed and re-marked through refresh", "0:201" not in P._vex and a.sp is True and P._st.get("vex") == {})
for i in range(150):
    USERS[1000 + i] = Item(bot=False, contact=False, first_name=f"U{i}", last_name=None, username=None)
DIALOGS[:] = DIALOGS + [1000 + i for i in range(150)]
P._build_dialog_index()
pp = P._exc_cat_page("private")
chk("exc page: at most 100 switches + 'more' note", len(names(pp)) == 100 and pp[-1].text == T["zh"]["list_more"].format(n=100))
chk("exc page: search reaches beyond the first 100", names(search("private", "U149")) == ["U149"])
search("private", "")
for i in range(150): USERS.pop(1000 + i)

# ================================================================ 20. 例外：收藏夹按转发来源
fresh()
f1 = MO(UID, 400).fwd(channel=700)
f2 = MO(UID, 401).fwd(user=204)
f3 = MO(UID, 402).fwd(user=201, saved=Item(user_id=0, chat_id=0, channel_id=700))
plain = MO(UID, 403)
saved = ChatFrag(UID, [f1, f2, f3, plain]); STACK[:] = [saved]
for m in (f1, f2, f3, plain): bind(m)
chk("saved: all marked before exceptions", all(m.sp for m in (f1, f2, f3, plain)))
chk("saved: forward sources noted from fwd_from.from_id and saved_from_peer", list(P._fsrc) == ["0:-700", "0:204", "0:201"])
P._persist_now(); chk("saved: sources persisted (vpp_fsrc)", P._st.get("vpp_fsrc") == ["0:-700", "0:204", "0:201"])
sp_ = P._exc_cat_page("saved")
chk("saved page before index: sources listed with id fallback", names(sp_) == ["未知来源（201）", "未知来源（204）", "未知来源（-700）"])
P._build_dialog_index()
sp_ = P._exc_cat_page("saved")
chk("saved page after index: titles, newest first, keys vf_<acc:peer>", names(sp_) == ["Alice", "Carol", "Photo channel"]
    and find(sp_, key="vf_0:-700") is not None and sp_[1].text == T["zh"]["src_intro"])
toggle("vf_0:-700", True, find(sp_, key="vf_0:-700").on_change)
chk("forward exception on: stored in vfw", P._st.get("vfw", {}).get("0:-700", {}).get("cat") == "saved" and not P._vex)
chk("forward exception: from channel 700 (from_id) undone", f1.sp is False and P._should(f1) == (False, "exception_forward"))
chk("forward exception: via saved_from_peer also undone", f3.sp is False)
chk("forward exception: other source and non-forwarded saved still marked", f2.sp and plain.sp)
nf = MO(UID, 404).fwd(channel=700); bind(nf); chk("forward exception: new bind from that source not marked", nf.sp is False)
ch = MO(CHAN + 0, 405); P._st["vs_channels"] = True; P._scope_cache = {}
c700 = MO(-700, 406); bind(c700)
chk("forward exception applies only inside Saved Messages (channel itself still marked)", c700.sp is True)
fresh0 = len(P._fsrc); MO(UID, 407).fwd(channel=700); bind(MO(UID, 407).fwd(channel=700))
chk("forward source: exempted source keeps being listed (not duplicated)", len(P._fsrc) == fresh0)
chk("saved page: chosen source under 已设为例外", find(P._exc_cat_page("saved"), text="已设为例外（1）") is not None)
chk("exc root: saved row counts", find(P._exc_page(), text=T["zh"]["exc_src"]).subtext == "已设 1 个 · 收藏夹里出现过 3 个来源")
P.on_plugin_unload()
P._st["vpp_fsrc"] = ["0:-700", "bad", "0:5"]; P._st["vfw"] = {"0:-700": {"title": "x", "cat": "saved", "ts": 1}, "zz": {}}
STACK[:] = []
P2 = C(); P2._st = P._st; P2._later = lambda *a: None; P2.on_plugin_load()
chk("load: vfw / vpp_fsrc validated (bad entries dropped)", list(P2._vfw) == ["0:-700"] and list(P2._fsrc) == ["0:-700", "0:5"])
P2.on_plugin_unload()

# ================================================================ 21. 清除全部例外
fresh(); P._build_dialog_index()
a = MO(201, 500); s1 = MO(UID, 501).fwd(channel=700)
STACK[:] = [ChatFrag(201, [a, s1])]; bind(a); bind(s1)
ep = P._exc_page()
chk("clear button hidden without exceptions", not any(getattr(i, "red", False) for i in ep))
toggle("vx_0:201", True, find(P._exc_cat_page("private"), key="vx_0:201").on_change)
toggle("vx_0:202", True, find(P._exc_cat_page("private"), key="vx_0:202").on_change)
toggle("vf_0:-700", True, find(P._exc_cat_page("saved"), key="vf_0:-700").on_change)
chk("exceptions set: both undone", not a.sp and not s1.sp)
btn = [i for i in P._exc_page() if getattr(i, "red", False)]
chk("clear button at bottom of exception page with count", len(btn) == 1 and btn[0].text == "清除全部例外（3）" and P._exc_page()[-1] is not None
    and getattr(P._exc_page()[-1], "red", False))
btn[0].on_click()
chk("clear: vex/vfw emptied and stored", not P._vex and not P._vfw and P._st.get("vex") == {} and P._st.get("vfw") == {})
chk("clear: control keys written back to False", P._st.get("vx_0:201") is False and P._st.get("vx_0:202") is False and P._st.get("vf_0:-700") is False)
chk("clear: marks back (reapply + refresh), bulletin, log", a.sp and s1.sp and BUL[-1] == T["zh"]["clr_exc_done"] and "[SET] vex+vfw: 3 -> 0 (clear all exceptions)" in logs())
chk("clear: button hidden again, summary 未设置", not any(getattr(i, "red", False) for i in P._exc_page())
    and find(P.create_settings(), text=T["zh"]["exc"]).subtext == T["zh"]["exc_none"])

# ================================================================ 22. 例外建议
class SetFrag:
    def __init__(s): s.isFinished = False
    def getClass(s): return JCls("app.exteraless.plugins.ui.PluginSettingsActivity")
    def getParentLayout(s): return Layout()
fresh()
items = P.create_settings()
tips = [i for i in items if getattr(i, "accent", False) and getattr(i, "icon", "") == "msg_info"]
chk("suggestion: shown on top when no exception, the only suggestion", items[0].text == T["zh"]["tip_exc"] and len(tips) == 1)
chk("suggestion: tapping opens the exception page", items[0].create_sub_fragment()[0].text == T["zh"]["exc_intro"])
root, sub1 = SetFrag(), SetFrag(); STACK[:] = [ChatFrag(201, []), root, sub1]
P._build_dialog_index()
toggle("vx_0:201", True, find(P._exc_cat_page("private"), key="vx_0:201").on_change)
chk("suggestion: kept while the settings pages it was opened from are still open", P.create_settings()[0].text == T["zh"]["tip_exc"])
sub1.isFinished = True; STACK[:] = [STACK[0], root]
chk("suggestion: still kept while root settings page open", P.create_settings()[0].text == T["zh"]["tip_exc"])
STACK[:] = [STACK[0]]
chk("suggestion: hidden once settings closed (exception exists)", P.create_settings()[0].text == T["zh"]["h_general"])
STACK[:] = []
fresh(); P._st.update({"vex": {}, "vfw": {}})
P._vfw = {"0:-700": {"title": "x", "cat": "saved", "ts": 1}}
chk("suggestion: hidden on a fresh page when only a forward exception exists", P.create_settings()[0].text == T["zh"]["h_general"])
P._exc_clear()
chk("suggestion: back after clearing all exceptions", P.create_settings()[0].text == T["zh"]["tip_exc"])

# ================================================================ 23. 设置页顺序
fresh(); P._vex = {"0:201": {"title": "A", "cat": "private", "ts": 1}}
items = P.create_settings()
def tag(i):
    k = getattr(i, "key", None)
    if k and not k.startswith("vpp_sub_"): return k
    tx = getattr(i, "text", None)
    rev = {}
    for k2, v in T["zh"].items(): rev.setdefault(v, k2)   # 同文字多个键（0.1.4 st_exc = exc）：取最早的
    return rev.get(tx, "Divider" if tx is None or tx == T["zh"]["footer"] else tx)
order = [tag(i) for i in items]
chk("settings order: 通用 → 打码(总开关, 记录打码, 范围, 例外, 记录, 重新遮住) → 高级(Hook) → 开发者日志", order ==
    ["h_general", "ui_lang", "Divider", "h_blur", "enabled", "rec_on", "scope", "exc", "rec", "recover_revealed", "badge_on", "Divider",
     "h_adv", "use_hooks", "Divider", "h_log", "dev_log", "log_view", "footer"])
P._ssd = True; P._vex = {}
order = [tag(i) for i in P.create_settings()]
chk("settings order: top tips first (warning, then the suggestion)", order[:4] == ["tip_ssd", "tip_exc", "Divider", "h_general"])
_its = P.create_settings(); _tags = [tag(i) for i in _its]
chk("records: entry in 打码 block after 例外, before 重新遮住, opens the records page",
    _tags.index("exc") + 1 == _tags.index("rec") == _tags.index("recover_revealed") - 1
    and _its[_tags.index("rec")].create_sub_fragment()[0].text == T["zh"]["rec_intro"])
allk = {getattr(i, "key", None) for i in walk_all(P.create_settings(), [])} - {None}
P._vex = {"0:201": {"title": "A", "cat": "private", "ts": 1}}; P._vfw = {"0:-700": {"title": "B", "cat": "saved", "ts": 1}}
P._build_dialog_index()
allk |= {getattr(i, "key", None) for i in walk_all(P.create_settings(), [])} - {None}
chk("keys: no control key equals a storage key (vex/vfw/vpp_fsrc...)", not (allk & set(ns["_STORAGE_KEYS"]))
    and "vx_0:201" in allk and "vf_0:-700" in allk and "vq_private" in allk)

# ================================================================ 24. 新增文字四语言
newk = ("h_blur", "h_adv", "exc", "exc_none", "exc_sum", "exc_intro", "h_exc_dlg", "h_exc_saved", "cat_sub", "cat_sub_private",
        "exc_src", "exc_src_sub", "src_intro", "src_none", "src_unknown", "search", "search_sub", "search_cur", "search_clr",
        "h_sel", "h_all", "h_found", "list_more", "list_none", "idx_loading", "t_secret", "clr_exc", "clr_exc_done", "tip_exc")
chk("i18n: new keys in zh/ru/en/fa, distinct per language", all(all(k in T[l] for l in T) for k in newk)
    and all(len({T[l][k] for l in T}) == 4 for k in newk if k not in ("search_cur",)))
kw = dict(n=1, m=2, id=3, q="x")
chk("i18n: placeholders format in 4 languages", all(T[l][k].format(**kw) for l in T for k in newk))
new_logs = [l for l in logs().split("\n") if any(x in l for x in ("[SET]", "SEND_RESTORE", "dialog index", "forward source"))]
chk("new log lines are English (ASCII only)", all(l.isascii() for l in new_logs))

# ================================================================ 25. 记录（第三步）：按对话汇总打码条数，不记内容
ALERTS = []
def setlang(i):   # 测试里时间冻结，设置页的 1 秒读缓存不会过期：换语言时一并清掉
    P._st["ui_lang"] = i; P._ui_lang = None; P._memo = None
class OpenFrag:
    def __init__(s): s.isFinished = False; s.presented = []
    def getClass(s): return JCls("app.exteraless.plugins.ui.PluginSettingsActivity")
    def getParentLayout(s): return Layout()
    def presentFragment(s, f): s.presented.append(f)
def rec_fresh(st=None):
    fresh(st); P._show_alert = lambda title, msg, buttons=None: ALERTS.append((title, msg, buttons)); ALERTS.clear()
    return P
rec_fresh()
chk("rec: constants (key vpp_rec, ≤300 dialogs, 10 s coalesced write)", ns["_REC_KEY"] == "vpp_rec" and ns["_REC_LIMIT"] == 300
    and ns["_REC_DELAY"] == 10.0 and "vpp_rec" in ns["_STORAGE_KEYS"])
t0 = NOW[0]
a = MO(201, 600); bind(a)
r = P._rec.get("0:201")
chk("rec: first mark counted once, keyed acc:did, fields name/type/count/first_ts/last_ts only", r is not None
    and set(r) == {"name", "type", "count", "first_ts", "last_ts", "msgs"} and r["count"] == 1 and len(r["msgs"]) == 1 and r["name"] == "Alice"
    and r["type"] == "private" and r["first_ts"] == r["last_ts"] == int(t0))
bind(a); bind(a)
chk("rec: rebind of the same object not counted", P._rec["0:201"]["count"] == 1)
bind(MO(201, 600))
chk("rec: new MessageObject for the same message (rebind) not counted", P._rec["0:201"]["count"] == 1)
STACK[:] = [ChatFrag(201, [a])]
sw = find(P.create_settings(), key="enabled")
toggle("enabled", False, sw.on_change); toggle("enabled", True, sw.on_change)
chk("rec: undo + re-mark (restore) not counted", a.sp and P._rec["0:201"]["count"] == 1)
edit(a, a9=False); NOW[0] += 4; run_later(); bind(a)
chk("rec: edit release then re-mark after hold not counted", a.sp and P._rec["0:201"]["count"] == 1)
P._show_all["0:201"] = (NOW[0] + 600, None); P._reapply("t"); P._show_all.clear(); P._reapply("t")
chk("rec: show-all off/on not counted", a.sp and P._rec["0:201"]["count"] == 1)
STACK[:] = []
NOW[0] += 60; b = MO(201, 601); bind(b)
chk("rec: another message in the same dialog counted, last_ts updated, first_ts kept",
    P._rec["0:201"]["count"] == 2 and P._rec["0:201"]["last_ts"] == int(NOW[0]) and P._rec["0:201"]["first_ts"] == int(t0))
o = MO(201, 602, spoiler=True); o.isMediaSpoilersRevealed = True; P._st["recover_revealed"] = True; bind(o); P._st["recover_revealed"] = False
bind(MO(202, 603)); bind(MO(201, 604, kind="sticker"))
chk("rec: sender spoiler / recover, out of scope, sticker not counted", P._rec["0:201"]["count"] == 2 and "0:202" not in P._rec)
bind(MO(UID, 605)); bind(MO(SECRET, 606))
chk("rec: saved / secret typed, saved shown as 收藏夹", P._rec[f"0:{UID}"]["type"] == "saved" and P._rec[f"0:{SECRET}"]["type"] == "secret"
    and P._rec_name(f"0:{UID}", P._rec[f"0:{UID}"]) == "收藏夹" and P._rec[f"0:{SECRET}"]["name"] == "Alice")
chk("rec: write coalesced (one pending timer, nothing written yet)", P._rec_pending and P._rec_timer is not None and "vpp_rec" not in P._st)
P._rec_flush()
saved = P._st.get("vpp_rec")
chk("rec: flush writes dict of dialogs; details only mid/kind/from/date/ts (no content)", isinstance(saved, dict) and set(saved) == {"0:201", f"0:{UID}", f"0:{SECRET}"}
    and all(set(v) == {"name", "type", "count", "first_ts", "last_ts", "msgs"} for v in saved.values())
    and all(set(m) == {"mid", "kind", "from", "date", "ts"} for v in saved.values() for m in v["msgs"])
    and [m["mid"] for m in saved["0:201"]["msgs"]] == [600, 601] and not P._rec_pending
    and saved["0:201"]["msgs"] is not P._rec["0:201"]["msgs"])
P.on_plugin_unload(); st = dict(P._st)
rec_fresh(st)
bind(MO(201, 600)); bind(MO(201, 601))
chk("rec: after reload, already-counted messages not counted again", P._rec["0:201"]["count"] == 2)
ln = [l for l in logs().split("\n") if "[REC]" in l]
chk("rec: log lines English", ln and all(l.isascii() for l in ln) or not ln)

# ---- rec_on 关闭
rec_fresh()
items = P.create_settings()
sw = find(items, key="rec_on")
chk("rec_on: switch right under the master switch, default on", sw is not None and sw.default is True
    and items.index(sw) == items.index(find(items, key="enabled")) + 1 and sw.text == "记录打码")
bind(MO(201, 700))
toggle("rec_on", False, sw.on_change)
c = MO(201, 701); bind(c)
chk("rec_on off: media still blurred, nothing counted, existing record kept", c.sp and P._rec["0:201"]["count"] == 1)
chk("rec_on off: records page shows the off note, records still listed",
    any(getattr(i, "text", "") == T["zh"]["rec_off_note"] for i in P._records_page())
    and any(getattr(i, "text", "") == "Alice" for i in P._records_page()))
toggle("rec_on", True, sw.on_change)
bind(MO(201, 701)); bind(MO(201, 702))
chk("rec_on back on: new message counted; one blurred while off stays uncounted", P._rec["0:201"]["count"] == 2)
chk("rec_on: switch change logged (English)", "[SET] rec_on: True -> False" in logs())

# ---- 上限淘汰
rec_fresh()
bind(MO(201, 800))
P._rec["0:201"]["last_ts"] = 1
for i in range(299):
    P._rec[f"0:{9000 + i}"] = {"name": f"D{i}", "type": "group", "count": 1, "first_ts": 10 + i, "last_ts": 10 + i}
P._rec.pop("0:201"); P._rec = {"0:201": {"name": "Alice", "type": "private", "count": 1, "first_ts": 1, "last_ts": 1}, **P._rec}
chk("rec cap: 300 dialogs before", len(P._rec) == 300 and list(P._rec)[0] == "0:201")
bind(MO(201, 801))
chk("rec cap: activity moves a dialog to newest (not evicted later)", list(P._rec)[-1] == "0:201" and P._rec["0:201"]["count"] == 2)
bind(MO(204, 802))
chk("rec cap: new dialog evicts the least recently active one, stays at 300", len(P._rec) == 300 and "0:204" in P._rec
    and "0:9000" not in P._rec and "0:201" in P._rec and "0:9001" in P._rec)
chk("rec cap: eviction logged once", "REC limit 300 reached" in logs())
raw = {f"0:{100 + i}": {"name": "x", "type": "group", "count": 2, "first_ts": i, "last_ts": 1000 + i} for i in range(350)}
raw.update({"bad": {"count": 1}, "0:5": "x", "0:6": {"count": 0, "last_ts": 1}, "0:7": {"count": "z"}, "0:8": {"count": 3, "type": "weird", "last_ts": 5}})
d, bad = ns["_ld_rec"](raw)
chk("rec load: validated, sorted by last_ts, newest 300 kept, bad dropped", len(d) == 300 and "0:449" in d and "0:149" not in d
    and "0:150" in d and list(d)[-1] == "0:449" and bad >= 5 + 50 and "0:8" not in d)
d2, _b = ns["_ld_rec"]({"0:8": {"count": 3, "type": "weird", "last_ts": 5}})
chk("rec load: unknown type falls back to private", d2["0:8"]["type"] == "private" and d2["0:8"]["first_ts"] == 5)
rec_fresh({"vpp_rec": {"0:201": {"name": "A", "type": "private", "count": 1, "first_ts": 1, "last_ts": 1}, "zz": 1}})
chk("rec load: bad stored entries repaired and rewrite scheduled", list(P._rec) == ["0:201"] and P._rec_dirty and "vpp_rec=1" in logs())

# ---- 子页：排序、副标题、点按打开、长按删除单条、删除全部
rec_fresh()
NOW[0] = 1_700_000_000.0
bind(MO(201, 900)); bind(MO(201, 901))
P._st["vs_groups"] = True; P._scope_cache = {}
NOW[0] += 30; bind(MO(GROUP, 903))
P._rec["0:201"]["last_ts"] = int(NOW[0]) - 400 * 86400   # 去年以前
pg = P._records_page()
rows = [i for i in pg if getattr(i, "on_long_click", None)]
chk("rec page: sorted by last_ts desc", [r.text for r in rows] == ["Team chat", "Alice"])
lt = _time.localtime(NOW[0]); lo = _time.localtime(NOW[0] - 400 * 86400)
chk("rec page: row subtitle 类型 · 条数 · 最近时间 (today → 今天 HH:MM)",
    rows[0].subtext == f"群组 · 1 条 · 今天 {_time.strftime('%H:%M', lt)}")
chk("rec page: older year shows full date (zh)", rows[1].subtext == f"私聊 · 2 条 · {lo.tm_year}年{lo.tm_mon}月{lo.tm_mday}日")
setlang(2)
pg_en = [i for i in P._records_page() if getattr(i, "on_long_click", None)]
mon = ns["_MONTHS"]["en"][lo.tm_mon]
chk("rec page: time formatted by interface language (en)", pg_en[0].subtext == f"Group · 1 blurred · Today {_time.strftime('%H:%M', lt)}"
    and pg_en[1].subtext == f"Private chat · 2 blurred · {mon} {lo.tm_mday}, {lo.tm_year}")
P._rec["0:201"]["last_ts"] = int(NOW[0]) - 86400 * 2 if lt.tm_yday > 2 else int(NOW[0])
mid = _time.localtime(P._rec["0:201"]["last_ts"])
if lt.tm_yday > 2:
    setlang(1)
    sub_ru = [i for i in P._records_page() if getattr(i, "on_long_click", None)][1].subtext
    chk("rec page: same year shows month + day (ru)",
        sub_ru == f"Личный чат · 2 шт. · {mid.tm_mday} {ns['_MONTHS']['ru'][mid.tm_mon]} {_time.strftime('%H:%M', mid)}")
setlang(0)
items = P.create_settings()
rr = find(items, text="记录")
chk("rec main row subtitle: n 个对话 · 共 m 条", rr.subtext == "2 个对话 · 共 3 条")
setlang(2)
chk("rec main row subtitle (en)", find(P.create_settings(), text="Records").subtext == "2 chats · 3 in total")
setlang(0)
pg = P._records_page()
rows = [i for i in pg if getattr(i, "on_long_click", None)]
chk("rec page: intro first, header with count, tip, delete-all button last", pg[0].text == T["zh"]["rec_intro"]
    and find(pg, text="对话（2）") is not None and pg[-1].text == "删除全部记录（2）" and pg[-1].red
    and pg[-2].text == T["zh"]["rec_tip"])
of = OpenFrag(); STACK[:] = [of]
P._rec_open(rows[1]._dk if hasattr(rows[1], "_dk") else "0:201")
chk("rec open: opens the chat via presentFragment (ChatActivity)", len(of.presented) == 1 and "REC opened" in logs())
chk("rec tap: main row opens the detail sub page (no direct open)", not getattr(rows[1], "on_click", None)
    and callable(getattr(rows[1], "create_sub_fragment", None)))
rows[0].on_long_click(None)
chk("rec long-press: dialog with open / delete", ALERTS and ALERTS[-1][0] == "Team chat"
    and [b[1] for b in ALERTS[-1][2]] == ["打开对话", "删除这条记录"] and "共 1 条" in ALERTS[-1][1])
ALERTS[-1][2][1][2]()
chk("rec delete one: removed from memory and storage, others kept, bulletin, log",
    "0:-500" not in P._rec and "0:201" in P._rec and set(P._st.get("vpp_rec", {})) == {"0:201"}
    and BUL[-1] == T["zh"]["rec_deleted"] and "[SET] vpp_rec[0:-500]: 1 -> deleted" in logs())
bind(MO(GROUP, 903))
chk("rec delete one: already-counted message not re-counted after delete", "0:-500" not in P._rec)
bind(MO(GROUP, 904))
chk("rec delete one: a new message starts the dialog again from 1", P._rec["0:-500"]["count"] == 1)
P._rec_options("0:999")
chk("rec long-press on a vanished record does nothing", ALERTS[-1][0] == "Team chat" and len(ALERTS) == 1)
pg = P._records_page()
pg[-1].on_click()
chk("rec delete all: memory + storage emptied, bulletin, log", not P._rec and P._st.get("vpp_rec") == {}
    and BUL[-1] == T["zh"]["rec_cleared"] and "[SET] vpp_rec: dialogs=2 total=3 -> 0" in logs())
pg = P._records_page()
chk("rec delete all: page shows empty note, no delete button", find(pg, text=T["zh"]["rec_empty"]) is not None
    and not any(getattr(i, "red", False) for i in pg)
    and find(P.create_settings(), text="记录").subtext == "0 个对话 · 共 0 条")
STACK[:] = []

# ---- Nagram XF：带长按的行不加 link_alias（否则长按只弹复制链接）；exteraless 照常加
rec_fresh(); bind(MO(201, 950))
P._exteraless = False
r1 = [i for i in P._fix_rows(P._records_page()) if getattr(i, "on_long_click", None)][0]
P._exteraless = True
r2 = [i for i in P._fix_rows(P._records_page()) if getattr(i, "on_long_click", None)][0]
chk("rec rows: no link_alias on Nagram XF (long-press reaches callback), kept on exteraless",
    not getattr(r1, "link_alias", None) and getattr(r2, "link_alias", None))
chk("rec: report / snapshot mention records count", "records=1" in P._report())

# ---- 新增文字四语言
newk3 = ("rec_on", "rec_on_sub", "rec", "rec_sum", "rec_intro", "rec_head", "rec_empty", "rec_off_note", "rec_row", "rec_more",
         "rec_tip", "rec_clear", "rec_cleared", "rec_deleted", "rec_unknown", "rec_open", "rec_del", "rec_detail",
         "rt_saved", "rt_private", "rt_secret", "rt_group", "rt_channel", "rt_bot", "d_today", "d_md", "d_ymd")
chk("i18n (records): new keys in zh/ru/en/fa, distinct per language", all(all(k in T[l] for l in T) for k in newk3)
    and all(len({T[l][k] for l in T}) == 4 for k in newk3 if k != "d_ymd"))   # d_ymd 俄语、波斯语同为「日 月 年」
kw3 = dict(n=1, m=2, id=3, type="t", time="x", first="f", last="l", hm="12:00", y=2026, d=7, mon="Dec")
chk("i18n (records): placeholders format in 4 languages", all(T[l][k].format(**kw3) for l in T for k in newk3))
chk("i18n (records): months for ru/en/fa", all(len(ns["_MONTHS"][l]) == 13 for l in ("ru", "en", "fa")))
rl = [l for l in logs().split("\n") if "REC" in l]
chk("records log lines are English (ASCII only)", rl and all(l.isascii() for l in rl))
P.on_plugin_unload()

# ================================================================ 26. 0.1.2：设置操作 [SET] 日志
def setlines(): return [l for l in logs().split("\n") if "[SET]" in l]
rec_fresh()
STACK[:] = [ChatFrag(201, [])]
items = P.create_settings()
toggle("enabled", False, find(items, key="enabled").on_change); toggle("enabled", True, find(items, key="enabled").on_change)
toggle("rec_on", False, find(items, key="rec_on").on_change); toggle("rec_on", True, find(items, key="rec_on").on_change)
toggle("recover_revealed", True, find(items, key="recover_revealed").on_change)
toggle("use_hooks", False, find(items, key="use_hooks").on_change); toggle("use_hooks", True, find(items, key="use_hooks").on_change)
TP = P._type_page
toggle("vs_saved", False, find(TP("saved"), key="vs_saved").on_change)
toggle("vs_noncontacts", False, find(TP("private"), key="vs_noncontacts").on_change)
toggle("vs_private", False, find(TP("private"), key="vs_private").on_change)
toggle("vs_private", True, find(TP("private"), key="vs_private").on_change)
toggle("vs_contacts", True, find(TP("private"), key="vs_contacts").on_change)
toggle("vs_groups_own", True, find(TP("groups"), key="vs_groups_own").on_change)
TP("private")[0].on_click()
L = logs()
for want in ("[SET] enabled: True -> False", "[SET] enabled: False -> True", "[SET] rec_on: True -> False", "[SET] rec_on: False -> True",
             "[SET] recover_revealed: False -> True", "[SET] use_hooks: True -> False", "[SET] use_hooks: False -> True",
             "[SET] vs_saved: True -> False", "[SET] vs_noncontacts: True -> False",
             "[SET] vs_private: True -> False", "[SET] vs_private: False -> True",
             "[SET] vs_contacts: False -> True", "[SET] vs_groups_own: False -> True",
             "[SET] vs_private*: partial(2/3) -> True"):
    chk(f"SET log: {want}", want in L)
chk("SET log: INFO level, English (ASCII), old -> new", setlines() and all(" INFO " in l and l.isascii() and " -> " in l for l in setlines()))
# 开发者日志开关：关掉的那一下也记（force），关着时其它 SET 不记
toggle("dev_log", False, find(P.create_settings(), key="dev_log").on_change)
chk("SET log: dev_log True -> False recorded even though logging is now off", "[SET] dev_log: True -> False" in logs())
n0 = len(P._logs); toggle("enabled", False, find(P.create_settings(), key="enabled").on_change)
chk("SET log: with dev_log off other settings are not logged (user's choice)", len(P._logs) == n0)
toggle("enabled", True, find(P.create_settings(), key="enabled").on_change)
toggle("dev_log", True, find(P.create_settings(), key="dev_log").on_change)
chk("SET log: dev_log False -> True", "[SET] dev_log: False -> True" in logs())
# 界面语言
P._on_lang_change(2); P._on_lang_change(0)
chk("SET log: ui_lang zh -> en -> zh", "[SET] ui_lang: zh -> en" in logs() and "[SET] ui_lang: en -> zh" in logs())
# 例外：加 / 去对话、加 / 去转发来源、搜索（只记长度）、清除全部
LONG = 1234567890
USERS[LONG] = Item(bot=False, contact=False, first_name="Zed", last_name="Secretname", username="zedname")
DIALOGS.append(LONG)
P._build_dialog_index()
pp = P._exc_cat_page("private")
sw = find(pp, key="vx_0:201"); toggle("vx_0:201", True, sw.on_change)
sw = find(P._exc_cat_page("private"), key=f"vx_0:{LONG}"); toggle(f"vx_0:{LONG}", True, sw.on_change)
toggle("vx_0:201", False, find(P._exc_cat_page("private"), key="vx_0:201").on_change)
P._fsrc["0:-700"] = 1
toggle("vf_0:-700", True, find(P._exc_cat_page("saved"), key="vf_0:-700").on_change)
toggle("vf_0:-700", False, find(P._exc_cat_page("saved"), key="vf_0:-700").on_change)
inp = P._exc_cat_page("private")[0]
inp.on_change("Zedqq"); inp.on_change("Zed")
P._exc_search_clear("vq_private")
L = logs()
chk("SET log: exception dialog added / removed (vx_ key, old -> new)", "[SET] vx_0:201: False -> True (dialog exception cat=private total=1)" in L
    and "[SET] vx_0:201: True -> False" in L)
chk("SET log: forward-source exception added / removed (vf_ key)", "[SET] vf_0:-700: False -> True (forward source exception cat=saved" in L
    and "[SET] vf_0:-700: True -> False" in L)
chk("SET log: search change logged as length only", "[SET] vq_private: len=0 -> len=5" in L and "[SET] vq_private: len=5 -> len=3" in L
    and "[SET] vq_private: len=3 -> len=0 (search cleared)" in L)
chk("SET log: long dialog id anonymized by _scrub", str(LONG) not in L and "vx_0:x" in L)
P._exc_clear()
chk("SET log: clear all exceptions (count old -> 0)", "[SET] vex+vfw: 1 -> 0 (clear all exceptions)" in logs())
# 本次显示全部（MENU 模块）
P._on_show_all({"account": 0, "dialog_id": 201}); P._on_show_all({"account": 0, "dialog_id": 201})
chk("SET log: show all on / off from chat menu", "[SET] show_all[0:201]: off -> on (until=+600s" in logs()
    and "[SET] show_all[0:201]: on -> off (cancelled by user)" in logs())
# 记录：删除单条明细 / 这个对话 / 全部
for i in (1, 2): bind(MO(201, 1000 + i))
P._st["vs_groups"] = True; P._scope_cache = {}; bind(MO(GROUP, 1100))
P._rec_del_msg("0:201", 1001); P._rec_delete("0:-500"); P._rec_clear()
L = logs()
chk("SET log: record detail deleted (count old -> new)", "[SET] vpp_rec[0:201].count: 2 -> 1 (detail msg=1001 deleted)" in L)
chk("SET log: one dialog's records deleted", "[SET] vpp_rec[0:-500]: 1 -> deleted" in L)
chk("SET log: all records deleted", "[SET] vpp_rec: dialogs=1 total=1 -> 0 (all records deleted)" in L)
# 清空日志：清完后第一条就是 SET
P._clear_logs()
chk("SET log: clear developer log (lines old -> 0) is the first line afterwards", "[SET] dev_log_lines:" in P._logs[0]
    and "lines -> 0" in P._logs[0])
NAMES = ("Alice", "Bob", "Carol", "Team chat", "News channel", "Photo channel", "Zed", "Secretname", "zedname", "Zedqq")
chk("logs: no dialog names, user names or search text anywhere", not any(n in logs() for n in NAMES))
DIALOGS.remove(LONG); USERS.pop(LONG)
STACK[:] = []

# ================================================================ 27. 0.1.2：记录明细 msgs
class Bundle(dict):
    def putInt(s, k, v): s[k] = ("int", v)
    def putLong(s, k, v): s[k] = ("long", v)
class CA:
    def __init__(s, args): s.args = args
J["android.os.Bundle"] = Bundle; J["org.telegram.ui.ChatActivity"] = CA
def msg(did, mid, kind="photo", frm=None, date=None, chat=False, **kw):
    m = MO(did, mid, kind=kind, **kw)
    if frm is not None:
        m.messageOwner.from_id = Item(user_id=0, chat_id=0, channel_id=frm) if chat else Item(user_id=frm, chat_id=0, channel_id=0)
    m.messageOwner.date = int(NOW[0]) - 100 if date is None else date
    return m
rec_fresh()
NOW[0] = 1_700_000_000.0
P._st["vs_groups"] = True; P._scope_cache = {}
a = msg(201, 10, frm=201, date=1_699_000_000); bind(a)
e = P._rec["0:201"]["msgs"]
chk("msgs: entry {mid, kind, from, date, ts} written with the count", e == [{"mid": 10, "kind": "photo", "from": 201,
    "date": 1_699_000_000, "ts": int(NOW[0])}] and P._rec["0:201"]["count"] == 1)
bind(msg(201, 11, kind="video", frm=201)); bind(msg(201, 12, kind="gif", frm=201))
chk("msgs: kinds photo / video / gif", [m["kind"] for m in P._rec["0:201"]["msgs"]] == ["photo", "video", "gif"])
bind(a); bind(msg(201, 10, frm=201))
chk("msgs: rebind / new instance of same message not written again", len(P._rec["0:201"]["msgs"]) == 3 and P._rec["0:201"]["count"] == 3)
P._pkeys.pop("0:201:10"); bind(msg(201, 10, frm=201))
chk("msgs: same mid seen again after its persisted key was evicted → no second entry, no recount",
    len(P._rec["0:201"]["msgs"]) == 3 and P._rec["0:201"]["count"] == 3)
bind(msg(201, 13, kind="sticker")); bind(msg(202, 14))
chk("msgs: sticker / out-of-scope not written", len(P._rec["0:201"]["msgs"]) == 3 and "0:202" not in P._rec)
g = msg(GROUP, 20, frm=204); bind(g)
chk("msgs: group message from = sender peer id", P._rec["0:-500"]["msgs"][0]["from"] == 204)
c = msg(GROUP, 21, frm=600, chat=True); bind(c)
chk("msgs: sender that is a channel stored as negative peer id", P._rec["0:-500"]["msgs"][1]["from"] == -600)
bind(msg(GROUP, 22))
chk("msgs: unknown sender stored as empty", P._rec["0:-500"]["msgs"][2]["from"] is None)
sv = msg(UID, 30, frm=UID).fwd(user=202); bind(sv)
sv2 = msg(UID, 31, frm=UID); bind(sv2)
chk("msgs: Saved Messages from = forward source (empty when not forwarded)",
    [m["from"] for m in P._rec[f"0:{UID}"]["msgs"]] == [202, None])
chk("msgs: no caption / thumbnail / content fields", all(set(m) == {"mid", "kind", "from", "date", "ts"}
    for r in P._rec.values() for m in r["msgs"]))
# 单对话上限 200
rec_fresh()
for i in range(1, 206):
    NOW[0] += 1; bind(msg(201, i, frm=201))
ms = P._rec["0:201"]["msgs"]
chk("msgs cap: ≤200 per dialog, oldest evicted, count keeps all 205", len(ms) == 200 and ms[0]["mid"] == 6 and ms[-1]["mid"] == 205
    and P._rec["0:201"]["count"] == 205)
# 合计上限 3000
rec_fresh()
for d in range(15):
    P._rec[f"0:{9000 + d}"] = {"name": f"D{d}", "type": "group", "count": 200, "first_ts": 1, "last_ts": 1 + d,
                              "msgs": [{"mid": j + 1, "kind": "photo", "from": None, "date": 5, "ts": 100 + d * 1000 + j} for j in range(200)]}
NOW[0] += 1; bind(msg(201, 1, frm=201))
tot = sum(len(r["msgs"]) for r in P._rec.values())
chk("msgs total cap: 3000 across dialogs, the globally oldest entry evicted", tot == 3000 and P._rec["0:9000"]["msgs"][0]["mid"] == 2
    and len(P._rec["0:9000"]["msgs"]) == 199 and P._rec["0:9000"]["count"] == 200 and len(P._rec["0:201"]["msgs"]) == 1)
chk("msgs total cap: eviction logged once", "REC detail limit 3000 reached" in logs())
# 加载：旧数据兼容 + 校验
d, bad = ns["_ld_rec"]({"0:201": {"name": "A", "type": "private", "count": 4, "first_ts": 1, "last_ts": 2}})
chk("load: old record without msgs → empty msgs, count kept, not counted as bad", d["0:201"]["msgs"] == [] and d["0:201"]["count"] == 4 and bad == 0)
raw_m = [{"mid": 1, "kind": "photo", "from": 5, "date": 1, "ts": 3}, {"mid": 1, "kind": "photo", "from": 5, "date": 1, "ts": 4},
         {"mid": 2, "kind": "doc", "date": 1, "ts": 1}, "x", {"mid": -3, "kind": "gif", "ts": 1}, {"mid": 4, "kind": "gif", "from": "", "ts": 2}]
d, bad = ns["_ld_rec"]({"0:201": {"count": 1, "last_ts": 5, "msgs": raw_m}})
chk("load: bad / duplicate details dropped, sorted by ts, count raised to len(msgs)",
    [m["mid"] for m in d["0:201"]["msgs"]] == [4, 1] and d["0:201"]["msgs"][0]["from"] is None and d["0:201"]["count"] == 2 and bad == 4)
big = {f"0:{100 + k}": {"count": 250, "last_ts": 10 + k, "msgs": [{"mid": j + 1, "kind": "photo", "ts": k * 1000 + j} for j in range(250)]}
       for k in range(16)}
d, bad = ns["_ld_rec"](big)
chk("load: per-dialog 200 and total 3000 enforced", all(len(r["msgs"]) <= 200 for r in d.values())
    and sum(len(r["msgs"]) for r in d.values()) == 3000 and d["0:100"]["msgs"] == [] and len(d["0:115"]["msgs"]) == 200)
rec_fresh({"vpp_rec": {"0:201": {"name": "Alice", "type": "private", "count": 3, "first_ts": 1, "last_ts": 2}}})
bind(msg(201, 50, frm=201))
chk("old data in storage: new detail appended, count continues", P._rec["0:201"]["count"] == 4 and len(P._rec["0:201"]["msgs"]) == 1)

# ================================================================ 28. 0.1.2：明细子页
NGET = [0]
_gu = MC.getUser; _gc = MC.getChat
MC.getUser = lambda s, i: (NGET.__setitem__(0, NGET[0] + 1), _gu(s, i))[1]
MC.getChat = lambda s, i: (NGET.__setitem__(0, NGET[0] + 1), _gc(s, i))[1]
rec_fresh({"vpp_rec": {"0:201": {"name": "Alice", "type": "private", "count": 2, "first_ts": 1, "last_ts": 2}}})
NOW[0] = 1_700_000_000.0
STACK[:] = [ChatFrag(201, [])]
m1 = msg(201, 61, frm=201, date=int(NOW[0]) - 3000); bind(m1)
m2 = msg(201, 62, kind="video", frm=UID, out=True, date=int(NOW[0]) - 1000)
P._st["vs_own"] = True; P._scope_cache = {}; bind(m2); P._st["vs_own"] = False; P._cfg_reset()
m3 = msg(201, 63, kind="gif", date=int(NOW[0]) - 2000); bind(m3)
STACK[:] = []
rows = [i for i in P._records_page() if getattr(i, "on_long_click", None)]
dp = rows[0].create_sub_fragment()
chk("detail: top row is 「打开对话」", dp[0].text == "打开对话" and callable(dp[0].on_click))
mrows = [i for i in dp if getattr(i, "on_long_click", None)]
chk("detail: messages sorted by message date desc", [r.text.split(" · ")[0] for r in mrows] == ["视频", "GIF", "照片"])
chk("detail: title 类型 · 发送者名 (sender looked up), only type when sender unknown",
    mrows[2].text == "照片 · Alice" and mrows[1].text == "GIF" and mrows[0].text == "视频")
f = P._fmt_ts
chk("detail: subtitle 消息时间 · 遮住于 时间 · 状态", mrows[2].subtext == f"{f(m1.messageOwner.date)} · 遮住于 {f(int(NOW[0]))} · 仍遮住")
chk("detail: header with count and early-record note n = count − len(msgs)", find(dp, text="被遮住的消息（3）") is not None
    and find(dp, text="早期记录无明细（2 条）") is not None)
chk("detail: bottom row 删除这个对话的记录 (red)", dp[-1].text == "删除这个对话的记录" and dp[-1].red)
# 状态：内存标记被撤销 / 只在持久化 key 里 / 取不到
P._st["vs_own"] = False; P._scope_cache = {}; P._reapply("t")
dp = rows[0].create_sub_fragment(); mrows = [i for i in dp if getattr(i, "on_long_click", None)]
chk("detail: state 仍遮住 for an active mark, 已撤销 when the scope no longer covers it (own message, vs_own off)",
    mrows[0].subtext.endswith("已撤销") and mrows[2].subtext.endswith("仍遮住"))
P._marks.clear()
dp = rows[0].create_sub_fragment(); mrows = [i for i in dp if getattr(i, "on_long_click", None)]
chk("detail: not in memory → state from persisted key + current settings", mrows[2].subtext.endswith("仍遮住")
    and mrows[0].subtext.endswith("已撤销"))
P._pkeys.pop("0:201:61")
dp = rows[0].create_sub_fragment(); mrows = [i for i in dp if getattr(i, "on_long_click", None)]
chk("detail: neither in memory nor in persisted keys → no state shown", not mrows[2].subtext.endswith(("仍遮住", "已撤销"))
    and mrows[2].subtext.count(" · ") == 1)
P._st["enabled"] = False; P._cfg_reset()
dp = rows[0].create_sub_fragment(); mrows = [i for i in dp if getattr(i, "on_long_click", None)]
chk("detail: master switch off → 已撤销", mrows[1].subtext.endswith("已撤销"))
P._st["enabled"] = True; P._cfg_reset()
setlang(2)
dp_en = rows[0].create_sub_fragment(); mr_en = [i for i in dp_en if getattr(i, "on_long_click", None)]
chk("detail: English labels", dp_en[0].text == "Open chat" and mr_en[2].text == "Photo · Alice" and " · blurred " in mr_en[1].subtext)
setlang(0)
# 名字缓存与每页上限
NGET[0] = 0; P._name_c = {}; P._rec_detail_page("0:201"); n1 = NGET[0]; P._rec_detail_page("0:201")
chk("detail: sender names cached (second build makes no new lookups)", n1 >= 1 and NGET[0] == n1)
P._rec["0:-500"] = {"name": "Team chat", "type": "group", "count": 6, "first_ts": 1, "last_ts": 3,
                    "msgs": [{"mid": i, "kind": "photo", "from": u, "date": i, "ts": i} for i, u in enumerate((201, 202, 203, 204, -600, -700), 1)]}
ns["_DET_LOOKUPS"] = 3; P._name_c = {}; NGET[0] = 0
gp = P._rec_detail_page("0:-500"); ns["_DET_LOOKUPS"] = 200
gr = [i for i in gp if getattr(i, "on_long_click", None)]
chk("detail: at most _DET_LOOKUPS name lookups per page, the rest show the type only", NGET[0] == 3
    and sum(1 for r in gr if " · " in r.text) == 3 and sum(1 for r in gr if r.text == "照片") == 3)
P._name_c = {}
gp = P._rec_detail_page("0:-500"); gr = [i for i in gp if getattr(i, "on_long_click", None)]
chk("detail: channel sender shown by title", any(r.text == "照片 · Photo channel" for r in gr)
    and any(r.text == "照片 · News channel" for r in gr))
chk("detail: no early note when count == len(msgs)", not any("早期记录" in getattr(i, "text", "") for i in gp))
# 收藏夹：显示原转发来源名，取不到只显示类型
P._rec[f"0:{UID}"] = {"name": "", "type": "saved", "count": 2, "first_ts": 1, "last_ts": 4,
                     "msgs": [{"mid": 1, "kind": "photo", "from": 202, "date": 2, "ts": 2}, {"mid": 2, "kind": "video", "from": None, "date": 1, "ts": 1}]}
sp = [i for i in P._rec_detail_page(f"0:{UID}") if getattr(i, "on_long_click", None)]
chk("detail (saved): forward source name shown, none → type only", [r.text for r in sp] == ["照片 · Bob K", "视频"])
# 点按跳转：Bundle 带 message_id
of = OpenFrag(); STACK[:] = [of]
dp = P._rec_detail_page("0:201"); mrows = [i for i in dp if getattr(i, "on_long_click", None)]
mrows[2].on_click()
b = of.presented[-1].args
chk("detail tap: ChatActivity Bundle has message_id=mid and user_id", isinstance(of.presented[-1], CA) and b.get("message_id") == ("int", 61)
    and b.get("user_id") == ("long", 201))
dp[0].on_click()
chk("detail 「打开对话」: opens the chat without message_id", "message_id" not in of.presented[-1].args and of.presented[-1].args.get("user_id") == ("long", 201))
[i for i in P._rec_detail_page("0:-500") if getattr(i, "on_long_click", None)][0].on_click()
chk("detail tap (group): chat_id + message_id", of.presented[-1].args.get("chat_id") == ("long", 500) and of.presented[-1].args.get("message_id") == ("int", 6))
P._rec[f"0:{SECRET}"] = {"name": "Alice", "type": "secret", "count": 1, "first_ts": 1, "last_ts": 1,
                        "msgs": [{"mid": 7, "kind": "photo", "from": 201, "date": 1, "ts": 1}]}
[i for i in P._rec_detail_page(f"0:{SECRET}") if getattr(i, "on_long_click", None)][0].on_click()
chk("detail tap (secret): enc_id + message_id", of.presented[-1].args.get("enc_id") == ("int", 9) and of.presented[-1].args.get("message_id") == ("int", 7))
STACK[:] = []
# 长按删除一条明细
c0 = P._rec["0:201"]["count"]
mrows[0].on_long_click(None)
chk("detail long-press: that entry removed, count −1, stored immediately, bulletin",
    [m["mid"] for m in P._rec["0:201"]["msgs"]] == [61, 63] and P._rec["0:201"]["count"] == c0 - 1
    and [m["mid"] for m in P._st["vpp_rec"]["0:201"]["msgs"]] == [61, 63] and BUL[-1] == T["zh"]["rd_msg_deleted"])
mrows[0].on_long_click(None)
chk("detail long-press: deleting a vanished entry changes nothing", P._rec["0:201"]["count"] == c0 - 1)
one = [i for i in P._rec_detail_page(f"0:{SECRET}") if getattr(i, "on_long_click", None)][0]
one.on_long_click(None)
chk("detail long-press: count reaching 0 removes the dialog's record", f"0:{SECRET}" not in P._rec)
bind(msg(201, 62, kind="video", frm=UID, out=True))
chk("detail long-press: deleted entry is not re-added on rebind", 62 not in [m["mid"] for m in P._rec["0:201"]["msgs"]])
# 删除这个对话的记录
dp = P._rec_detail_page("0:-500")
dp[-1].on_click()
chk("detail 删除这个对话的记录: dialog removed from memory + storage, bulletin", "0:-500" not in P._rec and "0:-500" not in P._st["vpp_rec"]
    and BUL[-1] == T["zh"]["rec_deleted"])
chk("detail: page of a deleted dialog shows 这个对话已没有记录", [i.text for i in P._rec_detail_page("0:-500")] == ["这个对话已没有记录"])
# 记录页主行：长按保留，副标题 / 说明更新
pg = P._records_page()
rw = [i for i in pg if getattr(i, "on_long_click", None)]
rw[0].on_long_click(None)
chk("records main row: long-press dialog still offered", ALERTS and [b[1] for b in ALERTS[-1][2]] == ["打开对话", "删除这条记录"])
chk("records texts: intro / switch subtitle say type, sender and time, no content (zh)",
    "记录被遮住消息的类型、发送者和时间，不记内容" in T["zh"]["rec_intro"] and "记录被遮住消息的类型、发送者和时间，不记内容" in T["zh"]["rec_on_sub"]
    and "只记对话名" not in T["zh"]["rec_intro"] + T["zh"]["rec_on_sub"])
# link_alias / key 规则
P._exteraless = False
nag = P._fix_rows(P._records_page())
nr = [i for i in nag if getattr(i, "on_long_click", None)][0]
nd = [i for i in nr.create_sub_fragment() if getattr(i, "on_long_click", None)]
chk("Nagram XF: record rows and detail rows (long-press) get no link_alias", not getattr(nr, "link_alias", None)
    and nd and not any(getattr(i, "link_alias", None) for i in nd))
P._exteraless = True
P._rec["0:202"] = dict(P._rec["0:201"], name="Alice", msgs=[dict(m) for m in P._rec["0:201"]["msgs"]])
P._rec["0:201"]["msgs"].append(dict(P._rec["0:201"]["msgs"][0], mid=99))
ext = P._fix_rows(P._records_page())
er = [i for i in ext if getattr(i, "on_long_click", None)]
al = [i for i in er if i.text == "Alice"]
chk("exteraless: same-named dialogs get distinct fixed sub-page keys", len(al) == 2 and len({i.key for i in er}) == len(er)
    and all(i.key.startswith("vpp_rd_") for i in er))
ed = [i for i in P._fix_rows(P._rec_detail_page("0:201")) if getattr(i, "on_long_click", None)]
chk("exteraless: detail rows have distinct link_alias even with identical text", len({i.link_alias for i in ed}) == len(ed) >= 2
    and len({(i.text, i.subtext) for i in ed}) < len(ed))
MC.getUser = _gu; MC.getChat = _gc
# 新增文字四语言
newk4 = ("k_photo", "k_video", "k_gif", "rd_head", "rd_sub", "st_on", "st_off", "rd_early", "rd_none", "rd_tip", "rd_del",
         "rd_gone", "rd_msg_deleted", "rec_on_sub", "rec_intro", "rec_tip")
chk("i18n (0.1.2): new / updated keys in zh/ru/en/fa, distinct per language (GIF excepted)",
    all(all(k in T[l] for l in T) for k in newk4) and all(len({T[l][k] for l in T}) == 4 for k in newk4 if k != "k_gif"))
chk("i18n (0.1.2): placeholders format in 4 languages", all(T[l][k].format(n=1, date="a", ts="b") for l in T for k in newk4))
chk("logs (0.1.2): no dialog / sender names in the whole log", not any(n in logs() for n in ("Alice", "Bob", "Team chat", "Photo channel", "News channel")))
chk("version 0.1.5", ns["__version__"] == "0.1.5" and "v0.1.5 [" in logs())
P.on_plugin_unload()

# ================================================================ 29. 0.1.3：按类型细分（类型 / 发送者 / 时间范围）
def setnow(y, mo, d, h=0, mi=0):
    NOW[0] = float(cal_ts(y, mo, d, h, mi)); P._tb = {}
def mode(t, i):
    sel = find(P._type_page(t), key=f"vt_{t}_mode"); P._st[f"vt_{t}_mode"] = i; sel.on_change(i)
def inp(t, u, v):
    it = find(P._type_page(t), key=f"vt_{t}_{u}"); P._st[f"vt_{t}_{u}"] = v; it.on_change(v)
def blurred(did, date=None, out=False, mid=[50000]):
    mid[0] += 1; m = MO(did, mid[0], out=out, date=date); bind(m); return m.sp
T0 = NOW[0]
rec_fresh({"vs_groups": True})
CAL_TZ[0] = "Asia/Shanghai"
chk("0.1.3 time: default 不限 → old message blurred, no Calendar call", (CAL_N.__setitem__(0, 0), blurred(GROUP, date=1))[1]
    and CAL_N[0] == 0 and P._tbounds("groups") is None)
# ---- 最近 N 年（日历回退，闰日夹到 2 月 28 日）
setnow(2026, 12, 7, 5, 16)
mode("groups", 1)
chk("years: mode switch shows the 年数 input (default 1, 1–5) and logs SET", find(P._type_page("groups"), key="vt_groups_y").default == "1"
    and find(P._type_page("groups"), key="vt_groups_y").subtext == "1–5 的半角整数" and "[SET] vt_groups_mode: any -> years" in logs())
lo = cal_ts(2025, 12, 7, 5, 16)
chk("years=1: boundary at the same wall time one calendar year back (inclusive)", P._tbounds("groups") == (lo, None)
    and blurred(GROUP, date=lo) and not blurred(GROUP, date=lo - 1))
chk("years: Calendar.getInstance() + add(YEAR, -1)", ("add", 1, -1) in CAL_LOG and ("getInstance", None) in CAL_LOG)
inp("groups", "y", "5"); P._tb = {}
chk("years=5: 2021-12-07 05:16", P._tbounds("groups")[0] == cal_ts(2021, 12, 7, 5, 16))
setnow(2028, 2, 29, 12, 0); inp("groups", "y", "1"); P._tb = {}
chk("years=1 from leap day 2028-02-29 → 2027-02-28 12:00 (Java clamps day)", P._tbounds("groups")[0] == cal_ts(2027, 2, 28, 12, 0))
# ---- 最近 N 月（月末回退、跨年）
mode("groups", 2)
setnow(2026, 3, 31, 10, 0); inp("groups", "m", "1"); P._tb = {}
chk("months=1 from 2026-03-31 → 2026-02-28 10:00 (month end)", P._tbounds("groups")[0] == cal_ts(2026, 2, 28, 10, 0)
    and ("add", 2, -1) in CAL_LOG)
setnow(2028, 3, 31, 10, 0); P._tb = {}
chk("months=1 from 2028-03-31 → 2028-02-29 (leap)", P._tbounds("groups")[0] == cal_ts(2028, 2, 29, 10, 0))
setnow(2026, 1, 15, 8, 30); inp("groups", "m", "2"); P._tb = {}
chk("months=2 across the year: 2026-01-15 → 2025-11-15", P._tbounds("groups")[0] == cal_ts(2025, 11, 15, 8, 30))
inp("groups", "m", "12"); P._tb = {}
chk("months=12 → 2025-01-15", P._tbounds("groups")[0] == cal_ts(2025, 1, 15, 8, 30))
setnow(2026, 5, 31, 0, 0); inp("groups", "m", "3"); P._tb = {}
chk("months=3 from 05-31 → 02-28", P._tbounds("groups")[0] == cal_ts(2026, 2, 28))
# ---- 最近 N 天（日历日，夏令时保留钟点）
mode("groups", 3)
CAL_TZ[0] = "America/New_York"; setnow(2026, 3, 10, 12, 0); inp("groups", "d", "3"); P._tb = {}
chk("days=3 across DST (New York): wall time kept → 71 h back", P._tbounds("groups")[0] == cal_ts(2026, 3, 7, 12, 0)
    and NOW[0] - P._tbounds("groups")[0] == 71 * 3600)
CAL_TZ[0] = "Asia/Shanghai"; setnow(2026, 1, 2, 9, 0); inp("groups", "d", "30"); P._tb = {}
chk("days=30 across the year: 2026-01-02 → 2025-12-03", P._tbounds("groups")[0] == cal_ts(2025, 12, 3, 9, 0))
# ---- 最近 N 小时（纯算术，不调 Calendar）
mode("groups", 4); inp("groups", "h", "24"); P._tb = {}; CAL_N[0] = 0
chk("hours=24: now - 86400, no Calendar call", P._tbounds("groups") == (int(NOW[0]) - 86400, None) and CAL_N[0] == 0
    and blurred(GROUP, date=int(NOW[0]) - 86400) and not blurred(GROUP, date=int(NOW[0]) - 86401))
# ---- 精确范围（客户端时区，起止可空，结束含那一分钟）
mode("groups", 5)
chk("exact: two inputs (开始时间 / 结束时间), empty default, 12-digit hint", [find(P._type_page("groups"), key=k).default for k in
    ("vt_groups_from", "vt_groups_to")] == ["", ""] and find(P._type_page("groups"), key="vt_groups_from").subtext == T["zh"]["tm_dt_sub"])
P._tb = {}; CAL_N[0] = 0
chk("exact: both empty → 不限, no Calendar call, old message blurred", P._tbounds("groups") is None and CAL_N[0] == 0
    and blurred(GROUP, date=1))
CAL_TZ[0] = "America/New_York"
inp("groups", "from", "202512311200"); P._tb = {}
f0 = cal_ts(2025, 12, 31, 12, 0)
chk("exact: from only (to empty = no upper limit), client time zone via Calendar + TimeZone.getDefault()",
    P._tbounds("groups") == (f0, None) and ("getInstance", "America/New_York") in CAL_LOG
    and ("set", 2025, 11, 31, 12, 0, 0) in CAL_LOG and f0 != int(_time.mktime((2025, 12, 31, 12, 0, 0, 0, 0, -1)))
    and blurred(GROUP, date=f0) and not blurred(GROUP, date=f0 - 1) and blurred(GROUP, date=f0 + 10 ** 8))
inp("groups", "to", "202601011200"); P._tb = {}
t1 = cal_ts(2026, 1, 1, 12, 0)
chk("exact: across the year, to includes its whole minute", P._tbounds("groups") == (f0, t1 + 59)
    and blurred(GROUP, date=t1 + 59) and not blurred(GROUP, date=t1 + 60))
inp("groups", "from", ""); P._tb = {}
chk("exact: from empty, to set → only an upper limit", P._tbounds("groups") == (None, t1 + 59) and blurred(GROUP, date=1))
CAL_TZ[0] = "Asia/Shanghai"
chk("exact: summary shows … for the open end", P._type_summary("groups") == "开 · 对方 · … ~ 2026-01-01 12:00")
# ---- 非法输入：拒绝、旧值保留、四语提示
ALERTS.clear()
mode("groups", 3); inp("groups", "d", "7")
bad = ["0", "31", "-1", "3.5", "abc", "", "\uff16", "1e1", "+3", "7 7"]
for v in bad:
    inp("groups", "d", v)
chk("days: invalid inputs (0, 31, -1, 3.5, abc, empty, full-width ６, 1e1, +3, '7 7') all rejected, old 7 kept in memory and setting",
    P._tm_val("groups", "d") == "7" and P._st["vt_groups_d"] == "7" and len(ALERTS) == len(bad))
chk("rejection alert: title + range + old value (zh)", ALERTS[0][0] == "无法保存" and "1–30" in ALERTS[0][1] and "7" in ALERTS[0][1]
    and ALERTS[0][2][0][1] == "好")
inp("groups", "d", " 05 ")
chk("days: ' 05 ' accepted and normalized to 5 (setting rewritten)", P._tm_val("groups", "d") == "5" and P._st["vt_groups_d"] == "5")
mode("groups", 4)
for v in ("25", "0"): inp("groups", "h", v)
mode("groups", 2); inp("groups", "m", "13")
mode("groups", 1); inp("groups", "y", "6")
chk("hours 25/0, months 13, years 6 rejected", P._tm_val("groups", "h") == "24" and P._tm_val("groups", "m") == "3"
    and P._tm_val("groups", "y") == "1" and len(ALERTS) == len(bad) + 4)
mode("groups", 5); ALERTS.clear()
for v in ("20261301000", "2026130100000", "202602300000", "202602290000", "202612072400", "202612071260", "196912312359",
          "２０２６１２０７１２００", "2026-12-07 12:00"):
    inp("groups", "to", v)
chk("exact: 11/13 digits, 02-30, non-leap 02-29, 24h, 60min, <1970, full-width, separators all rejected; old to kept",
    P._tm_val("groups", "to") == "202601011200" and len(ALERTS) == 9 and all(a[1].startswith("请输入 12 位") for a in ALERTS))
inp("groups", "from", "202602010000")
chk("exact: from later than to rejected (err_order), from stays empty", P._tm_val("groups", "from") == ""
    and ALERTS[-1][1].startswith("开始时间不能晚于结束时间"))
inp("groups", "to", "")
chk("exact: to cleared (empty accepted)", P._tm_val("groups", "to") == "" and P._tbounds("groups") is None)
inp("groups", "from", "202802290000")
chk("exact: leap day 2028-02-29 accepted", P._tm_val("groups", "from") == "202802290000")
for i, l in enumerate(("ru", "en", "fa")):
    P._ui_lang = None; P._st["ui_lang"] = i + 1; ALERTS.clear(); inp("groups", "from", "x")
    chk(f"rejection alert in {l}", ALERTS and ALERTS[0][0] == T[l]["err_title"] and ALERTS[0][1] == T[l]["err_dt"].format(lo=0, hi=0, old="202802290000"))
P._ui_lang = None; P._st["ui_lang"] = 0
L = logs()
chk("SET log: time mode / value / rejected (bad text logged as length only)", "[SET] vt_groups_mode: days -> hours" in L
    and "[SET] vt_groups_d: 7 -> 5" in L and "[SET] vt_groups_d: 7 -> rejected (input=31 reason=int)" in L
    and "[SET] vt_groups_d: 7 -> rejected (input=len=3 reason=int)" in L and "[SET] vt_groups_from: - -> 2025-12-31T12:00" in L
    and "[SET] vt_groups_to: 2026-01-01T12:00 -> -" in L and "[SET] vt_groups_from: - -> rejected (input=2026-02-01T00:00 reason=order)" in L
    and "[SET] vt_groups_to: 2026-01-01T12:00 -> rejected (input=len=11 reason=dt)" in L and "vt_groups_m: 1 -> 1" not in L
    and "abc" not in "\n".join(l for l in L.split("\n") if "[SET]" in l))
# ---- 改设置后：范围外的旧标记撤销，范围放宽后经刷新重新打码
rec_fresh({"vs_groups": True})
setnow(2026, 12, 7, 5, 16)
old = MO(GROUP, 61001, date=int(NOW[0]) - 5 * 86400); new = MO(GROUP, 61002, date=int(NOW[0]) - 3600)
STACK[:] = [ChatFrag(GROUP, [old, new])]
for m in (old, new): bind(m)
chk("narrow: both blurred under 不限", old.sp and new.sp)
mode("groups", 3); inp("groups", "d", "2")
chk("narrow to 2 days: the 5-day-old mark undone (reapply), recent one kept, chat refreshed", not old.sp and new.sp
    and "0:-500:61001" not in P._marks and "0:-500:61002" in P._marks and STACK[0].updates >= 1)
chk("narrow: detail state of the undone message = 已撤销 (policy uses time range)",
    P._rec_state("0:-500", {"mid": 61001, "from": 0, "date": old.messageOwner.date}, P._rec_policy(0, GROUP, "group")) == "off")
mode("groups", 0)
chk("widen back to 不限: re-blurred through refresh", old.sp and new.sp)
# ---- 发送者组合（私密聊天 / 群组 / 频道 / 机器人：对方发出 / 我发出）
rec_fresh({"vs_groups": True, "vs_channels": True, "vs_bots": True})
for did, t in ((SECRET, "secret"), (GROUP, "groups"), (CHAN, "channels"), (203, "bots")):
    res = []
    for peer, own in ((True, False), (True, True), (False, True), (False, False)):
        P._st[f"vs_{t}_peer"] = peer; P._st[f"vs_{t}_own"] = own; P._scope_changed()
        res.append((blurred(did), blurred(did, out=True)))
    chk(f"senders {t}: peer/own combos → (in, out) = (T,F) (T,T) (F,T) (F,F)",
        res == [(True, False), (True, True), (False, True), (False, False)])
P._st["vs_groups_peer"] = True; P._st["vs_groups_own"] = True; P._st["vs_groups"] = False; P._scope_changed()
chk("senders on but type off → nothing blurred", not blurred(GROUP) and not blurred(GROUP, out=True))
P._st["vs_groups"] = True; P._scope_changed()
m_own = MO(GROUP, 62001, out=True); STACK[:] = [ChatFrag(GROUP, [m_own])]; bind(m_own)
toggle("vs_groups_own", False, find(P._type_page("groups"), key="vs_groups_own").on_change)
chk("senders: turning 我发出 off undoes own marks", not m_own.sp and "[SET] vs_groups_own: True -> False" in logs())
chk("type summary: 开 · 对方 · 不限 / 开 · 全部发送者 / 开 · 无发送者", P._type_summary("groups") == "开 · 对方 · 不限"
    and (P._st.__setitem__("vs_groups_own", True), P._type_summary("groups"))[1] == "开 · 全部发送者 · 不限"
    and (P._st.update({"vs_groups_own": False, "vs_groups_peer": False}), P._type_summary("groups"))[1] == "开 · 无发送者 · 不限")
P._st.update({"vs_noncontacts": False, "vs_contacts": True, "vs_own": True}); P._scope_changed()
chk("senders private: contact + own on, non-contact off", not blurred(201) and blurred(202) and blurred(201, out=True))
# ---- 收藏夹不区分发送者
chk("saved: no sender switches / keys, out and forwarded both blurred", P._scope_switch_keys("saved") == [("vs_saved", True)]
    and blurred(UID) and blurred(UID, out=True) and not any(getattr(i, "key", "").startswith("vs_saved_") for i in P._type_page("saved")))
P._st["vs_saved_own"] = False; P._st["vs_saved_peer"] = False; P._scope_changed()
chk("saved: stray vs_saved_* keys are ignored", blurred(UID, out=True) and blurred(UID))
mode("saved", 3); inp("saved", "d", "1")
chk("saved: time range still applies (types without senders)", not blurred(UID, date=int(NOW[0]) - 2 * 86400) and blurred(UID))
# ---- 迁移（0.1.2 设置 → 0.1.3）
OLD = {"vs_saved": True, "vs_noncontacts": False, "vs_contacts": True, "vs_own": False, "vs_m_private": False,
       "vs_secret": False, "vs_groups": True, "vs_channels": False, "vs_bots": True, "anon_salt": "ab" * 16}
rec_fresh(dict(OLD))
chk("migrate: vs_private = any(old private subs) = True, old keys untouched, MIGRATE logged once",
    P._st["vs_private"] is True and all(P._st[k] == v for k, v in OLD.items()) and logs().count("MIGRATE scope 0.1.2 -> 0.1.3") == 1)
chk("migrate: private behaves as 0.1.2 (contact on, non-contact off, own off)",
    blurred(202) and not blurred(201) and not blurred(201, out=True) and not blurred(202, out=True))
chk("migrate: saved / secret / groups / bots type switches carried over; peer media as 0.1.2", blurred(UID) and not blurred(SECRET)
    and blurred(GROUP) and blurred(203) and not blurred(CHAN))
chk("migrate: own media in groups / bots now off (user decision, 0.1.3 default 我发出 off)",
    not blurred(GROUP, out=True) and not blurred(203, out=True))
chk("migrate: time ranges default 不限", all(P._tm_mode(t) == 0 for t in P._SCOPE_ROWS) and blurred(GROUP, date=1))
st2 = dict(P._st); P.on_plugin_unload(); rec_fresh(st2)
chk("migrate: second load does not migrate again", "MIGRATE" not in logs())
rec_fresh({"vs_noncontacts": False, "vs_contacts": False, "vs_own": False, "vs_m_private": False})
chk("migrate: all old private subs off → vs_private False, private not blurred", P._st["vs_private"] is False
    and not blurred(201) and not blurred(202) and P._type_summary("private") == "关")
rec_fresh({"vs_noncontacts": True, "vs_contacts": True, "vs_own": True, "vs_m_private": True})
chk("migrate: all old private subs on → private on, all three senders blurred", P._st["vs_private"] is True
    and blurred(201) and blurred(202) and blurred(201, out=True))
rec_fresh({"vt_groups_mode": 9, "vt_groups_d": "abc", "vt_secret_from": "202612010000", "vt_secret_to": "202601010000"})
chk("load: bad stored time values fall back to defaults (mode 9 → 不限, days abc → 7, from > to → both cleared)",
    P._tm_mode("groups") == 0 and P._tm_val("groups", "d") == "7" and P._tm_val("secret", "from") == "" and P._tm_val("secret", "to") == "")
# ---- 部分开启：只算类型 + 发送者，不算时间
rec_fresh()
n0 = P._scope_count()
mode("groups", 3)
chk("partial count ignores time range", P._scope_count() == n0 == (8, 12))
# ---- 热路径不调 Calendar：同一分钟内最多一次
rec_fresh({"vs_groups": True})
setnow(2026, 12, 7, 5, 16); mode("groups", 3)
P._tb = {}; CAL_N[0] = 0
for i in range(300): blurred(GROUP, date=int(NOW[0]) - 3600)
chk("hot path: 300 binds in one minute → Calendar.getInstance at most once", CAL_N[0] == 1)
NOW[0] += 30
for i in range(50): blurred(GROUP)
chk("hot path: still cached 30 s later", CAL_N[0] == 1)
NOW[0] += 31
for i in range(50): blurred(GROUP)
chk("hot path: recomputed once after 60 s", CAL_N[0] == 2)
CAL_N[0] = 0; mode("secret", 2)   # 改设置清缓存：重判已有标记时算一次群组，之后私密聊天算一次
for i in range(100): blurred(SECRET); blurred(GROUP)
chk("hot path: one computation per limited type after a settings change", CAL_N[0] == 2)
CAL_N[0] = 0
for i in range(100): blurred(201); blurred(UID)
chk("hot path: types with 不限 never touch Calendar", CAL_N[0] == 0)
_orig = JCalendar.getInstance
JCalendar.getInstance = staticmethod(lambda tz=None: (_ for _ in ()).throw(RuntimeError("cal boom")))
P._tb = {}
chk("Calendar error → logged once per minute, no time limit (still blurred)", blurred(GROUP, date=1) and "time_bounds(groups) failed" in logs())
JCalendar.getInstance = _orig
# ---- 设置快照 / 报告
rec_fresh({"vs_groups": True})
mode("groups", 3); inp("groups", "d", "3"); mode("secret", 5); inp("secret", "from", "202601010000")
r = P._report()
chk("report settings snapshot includes per-type switches, senders and time ranges",
    "scope=saved:on/any private:on[noncontacts]/any secret:on[peer]/exact(202601010000-) groups:on[peer]/d3 "
    "channels:off[peer]/any bots:off[peer]/any" in r and "v0.1.5" in r)
chk("load log line has the new snapshot", "scope=saved:on/any" in logs())
# ---- 界面：主设置页摘要、_fix_rows（两端）
chk("main scope row summary shows time limits", P._scope_summary() == "收藏夹、私聊（非联系人）、私密聊天（对方 · … ~ …）、群组（对方 · 3 天内）"
    .replace("… ~ …", "2026-01-01 00:00 ~ …"))
P._exteraless = True
r1 = [i for i in P._fix_rows(P._scope_page()) if getattr(i, "create_sub_fragment", None)]
mode("groups", 0)
r2 = [i for i in P._fix_rows(P._scope_page()) if getattr(i, "create_sub_fragment", None)]
chk("exteraless: type rows keep a fixed sub-page key, link_alias follows the dynamic subtitle",
    [i.key for i in r1] == [i.key for i in r2] and all(k.startswith("vpp_sub_") for k in (i.key for i in r1))
    and r1[3].link_alias != r2[3].link_alias and r1[0].link_alias == r2[0].link_alias)
tp = P._fix_rows(r2[3].create_sub_fragment())
chk("exteraless: type sub page builds through _fix_rows (switches + selector)", find(tp, key="vs_groups") is not None
    and find(tp, key="vt_groups_mode") is not None)
P._exteraless = False
r3 = [i for i in P._fix_rows(P._scope_page()) if getattr(i, "create_sub_fragment", None)]
chk("Nagram XF: type rows get link_alias, no generated key", all(getattr(i, "link_alias", None) and not getattr(i, "key", None) for i in r3))
P._exteraless = True
allk = {getattr(i, "key", None) for i in walk_all(P.create_settings(), [])} - {None}
chk("keys: new vs_*/vt_* control keys do not collide with storage keys", not (allk & set(ns["_STORAGE_KEYS"]))
    and {"vs_private", "vs_groups_peer", "vs_bots_own", "vt_saved_mode"} <= allk)
# ---- 四语
new13 = [k for k in ns["_T13"]["zh"]]
chk("i18n (0.1.3): every new key in zh/ru/en/fa", all(all(k in T[l] for l in T) for k in new13))
chk("i18n (0.1.3): distinct per language (symbols excepted)", all(len({T[l][k] for l in T}) == 4 for k in new13
    if k not in ("sm_sep", "tz_ex", "ok")))
chk("i18n (0.1.3): placeholders format", all(T[l][k].format(n=1, m=2, lo=1, hi=5, old="x", a="a", b="b") for l in T for k in new13))
outs = []
for i in range(4):
    P._ui_lang = None; P._st["ui_lang"] = i; outs.append((P._type_summary("groups"), find(P._type_page("groups"), key="vs_groups").text))
chk("i18n (0.1.3): type summary and sub page differ per language", len({o[0] for o in outs}) == 4 and len({o[1] for o in outs}) == 4)
P._ui_lang = None; P._st["ui_lang"] = 0
chk("logs (0.1.3): new SET / MIGRATE lines are ASCII", all(l.isascii() for l in logs().split("\n") if "[SET]" in l))
P.on_plugin_unload()
NOW[0] = T0; CAL_TZ[0] = "Asia/Shanghai"

# ================================================================ 30. 0.1.4：全部开启不含「我发出」/ 对话索引按需重建 / REC 日志 / 状态弹窗
OWN = ("vs_own", "vs_secret_own", "vs_groups_own", "vs_channels_own", "vs_bots_own")
# ---- 1. 全部开启 / 部分开启
rec_fresh()
chk("0.1.4 scope keys: 12 counted switches, none of them 我发出", len(P._scope_switch_keys(own=False)) == 12
    and not any(k in OWN for k, _d in P._scope_switch_keys(own=False)) and len(P._scope_switch_keys()) == 17)
chk("0.1.4 per-type counts: private 2/3, secret 2/2 (no row), groups 1/2", P._scope_count("private") == (2, 3)
    and P._scope_count("secret") == (2, 2) and P._scope_count("groups") == (1, 2) and P._scope_count("saved") == (1, 1))
chk("0.1.4 type pages: partial row only where a non-own switch is off", P._type_page("groups")[0].text == "部分开启 1/2"
    and P._type_page("secret")[0].key == "vs_secret")
P._st["vs_groups_own"] = True
chk("0.1.4 我发出 on does not count (groups still 1/2)", P._scope_count("groups") == (1, 2))
P._type_page("groups")[0].on_click()
chk("0.1.4 groups 全部开启: vs_groups on, 我发出 left as it was (on stays on)", P._st.get("vs_groups") is True
    and P._st.get("vs_groups_own") is True and "[SET] vs_groups*: partial(1/2) -> True (keys=vs_groups,vs_groups_peer)" in logs())
P._st["vs_groups_own"] = False
P._scope_page()[1].on_click()
chk("0.1.4 全部开启 (all): 我发出 switches all still off, main page has no partial row",
    all(not P._st.get(k) for k in OWN) and P._scope_count() == (12, 12) and not P._scope_part_row()
    and "部分开启" not in "".join(str(getattr(i, "text", "")) for i in P._scope_page()))
chk("0.1.4 tap hint mentions 我发出 in 4 languages", all(T[l]["sc_tap"] != ns["_T13"][l]["sc_tap"] for l in T)
    and "我发出" in T["zh"]["sc_tap"] and "Sent by me" in T["en"]["sc_tap"])

# ---- 2. 对话索引：只在例外页开着时重建；缩水保护；让出 GIL
class SFrag:
    def __init__(s, title, via_bar=False): s.t = title; s.bar = via_bar; s.isFinished = False
    def getTitle(s):
        if s.bar: raise AttributeError("no getTitle")
        return s.t
    def getActionBar(s): return Item(getTitle=lambda: s.t)
    def getClass(s): return JCls("app.exteraless.plugins.ui.PluginSettingsActivity")
    def getParentLayout(s): return Layout()
ns["threading"] = types.SimpleNamespace(Thread=FakeThread, Timer=_th.Timer, RLock=_th.RLock, Lock=_th.Lock,
                                        current_thread=_th.current_thread)
fresh(); P._exteraless = True
P._build_dialog_index(); NDLG[0] = 0; FakeThread.made.clear()
STACK[:] = [SFrag("Visual Privacy")]
for i in range(5):           # 0.1.3 的循环：设置页开着，每 31 秒生成一次整棵树（含全部子页）
    NOW[0] += 31; walk_all(P.create_settings(), [])
chk("0.1.4 index (exteraless): main settings page open, tree regenerated 5× over 155 s → no rebuild",
    NDLG[0] == 0 and not FakeThread.made and "dialog index built" not in logs().split("session start")[-1].split("dialog index built", 1)[-1])
STACK[:] = [SFrag("Visual Privacy"), SFrag(T["zh"]["scope"]), SFrag(T["zh"]["groups"])]
walk_all(P.create_settings(), [])
chk("0.1.4 index: scope type page titled 群组 (same text as the exception category) does not count", not FakeThread.made)
STACK[:] = [SFrag("Visual Privacy"), SFrag(T["zh"]["exc"])]
walk_all(P.create_settings(), [])
chk("0.1.4 index: exception page open + stale → one background rebuild queued", len(FakeThread.made) == 1)
walk_all(P.create_settings(), [])
chk("0.1.4 index: while building, no second thread", len(FakeThread.made) == 1)
FakeThread.made[-1].target(); FakeThread.made.clear()
chk("0.1.4 index: rebuilt in background (one scan)", NDLG[0] == 1)
walk_all(P.create_settings(), [])
chk("0.1.4 index: fresh (<30 s) → no rebuild even on the exception page", not FakeThread.made)
NOW[0] += 31; STACK[:] = [SFrag("Visual Privacy", True), SFrag(T["zh"]["tip_exc"], True), SFrag(T["zh"]["private"], True)]
walk_all(P.create_settings(), [])
chk("0.1.4 index: exception page opened from the suggestion row, title read via ActionBar → rebuild", len(FakeThread.made) == 1)
FakeThread.made.clear(); P._dlg_building = False
P._dlg_idx = None; STACK[:] = []
walk_all(P.create_settings(), [])
chk("0.1.4 index: no index yet → built once in background regardless of page (pages are pre-generated)", len(FakeThread.made) == 1)
FakeThread.made.clear(); P._dlg_building = False
P._exteraless = False; P._build_dialog_index(); NOW[0] += 31; STACK[:] = []
P._exc_cat_page("private")
chk("0.1.4 index (Nagram XF): sub page built only when open → stale index rebuilt", len(FakeThread.made) == 1)
FakeThread.made.clear(); P._dlg_building = False
ns["threading"] = real_threading
# 缩水保护
fresh()
BIG = list(range(3000, 3100))
DIALOGS[:] = [201, 202, 203, 204, SECRET, GROUP, CHAN, UID] + BIG
P._build_dialog_index(); full = P._dlg_idx; n_full = P._idx_n
chk("0.1.4 shrink: first index has all dialogs", n_full == 107 and len(full[1]["private"]) == 104)
DIALOGS[:] = [201, 202, GROUP, CHAN] + BIG[:30]      # 34 < 80% of 107：客户端正在重载列表
P._build_dialog_index()
chk("0.1.4 shrink: much smaller scan → previous dialog list kept, logged as kept (1/2)", P._dlg_idx[1] is full[1]
    and P._idx_n == 107 and "dialog index kept previous: scan found dialogs=34 < 80% of previous 107" in logs()
    and "kept=1/2" in logs())
P._build_dialog_index()
chk("0.1.4 shrink: kept again (2/2)", P._dlg_idx[1] is full[1] and "kept=2/2" in logs())
P._build_dialog_index()
chk("0.1.4 shrink: third small scan in a row accepted (real drop is not ignored forever)", P._dlg_idx[1] is not full[1]
    and P._idx_n == 34 and "dialog index built dialogs=34" in logs() and "accepted_after_kept=2" in logs())
DIALOGS[:] = [201, 202, GROUP, CHAN] + BIG[:25]      # 29 ≥ 80% of 34
P._build_dialog_index()
chk("0.1.4 shrink: small drop (≥80%) accepted directly", P._idx_n == 29 and P._idx_rej == 0)
DIALOGS[:] = [201, 202, 203, 204, SECRET, GROUP, CHAN, UID] + BIG
P._build_dialog_index()
chk("0.1.4 shrink: growth always accepted", P._idx_n == 107)
chk("0.1.4 shrink: kept index still answers the exception page (no loading note)",
    not any(getattr(i, "text", "") == T["zh"]["idx_loading"] for i in P._exc_cat_page("private")))
# 让出 GIL
_ys = [0]; _orig_sleep = ns["_sleep"]; ns["_sleep"] = lambda s: _ys.__setitem__(0, _ys[0] + 1)
P._build_dialog_index()
chk("0.1.4 index: yields the GIL every 64 dialogs (108 → 1×)", _ys[0] == 1 and ns["_IDX_YIELD"] == 64)
ns["_sleep"] = _orig_sleep
DIALOGS[:] = [201, 202, 203, 204, SECRET, GROUP, CHAN, UID]
chk("0.1.4 index: threading model unchanged (vpp-dialog-index thread, no client thread helpers)",
    'name="vpp-dialog-index"' in SRC and "run_on_queue" not in SRC and "_persist_lock" in SRC)

# ---- 3. REC new dialog：删除后同一会话再新建也记
rec_fresh({"vs_groups": True})
bind(MO(GROUP, 7001))
chk("0.1.4 rec: first record of a dialog logs REC new dialog", logs().count("REC new dialog acc=0 id=-500 type=group") == 1)
P._rec_clear()
bind(MO(GROUP, 7002))
chk("0.1.4 rec: after 删除全部记录, the re-created record logs again (recreated=yes)",
    logs().count("REC new dialog acc=0 id=-500 type=group") == 2 and "type=group dialogs=1 recreated=yes" in logs()
    and P._rec["0:-500"]["count"] == 1)
P._rec_delete("0:-500"); bind(MO(GROUP, 7003))
chk("0.1.4 rec: after deleting this one record, re-created record logs again", logs().count("REC new dialog acc=0 id=-500") == 3)
P._rec_del_msg("0:-500", 7003); bind(MO(GROUP, 7004))
chk("0.1.4 rec: after the last detail is deleted (record gone), re-created record logs again",
    logs().count("REC new dialog acc=0 id=-500") == 4)
bind(MO(GROUP, 7005))
chk("0.1.4 rec: more media in an existing record → no extra REC new dialog line", logs().count("REC new dialog acc=0 id=-500") == 4)

# ---- 4. 状态弹窗
rec_fresh()
menu = P.menus["visual_privacy_show_all"]
chk("0.1.4 menu: one chat menu item, id kept, opens the status dialog", len(P.menus) == 1 and menu.on_click == P._on_status
    and menu.text == "视觉隐私状态")
a1, a2 = MO(201, 8001), MO(201, 8002); bind(a1); bind(a2); bind(MO(UID, 8003))
NDLG[0] = 0; CAL_N[0] = 0
menu.on_click({"account": 0, "dialog_id": 201})
title, text, btns = ALERTS[-1]
chk("0.1.4 status: title + exact body for a non-contact private chat (defaults)", title == "视觉隐私状态" and text ==
    "对话类型: 私聊（非联系人）\n总开关: 开\n本类型: 开\n发送者: 非联系人\n时间范围: 不限\n例外: 无\n当前: 已遮住本对话 2 条\n"
    "临时全部显示: 未开启\n插件: 会遮住新媒体（只限：非联系人）")
chk("0.1.4 status: nothing to turn on → buttons 暂时全部显示 + 关闭 only", [(k, l) for k, l, _f in btns] ==
    [("neu", "暂时全部显示"), ("neg", "关闭")])
chk("0.1.4 status: cheap (no dialog list scan, no Calendar), English DEBUG log line", NDLG[0] == 0 and CAL_N[0] == 0
    and "[MENU] STATUS view acc=0 id=201 chat=noncontact enabled=True type_on=True senders=[noncontacts]" in logs()
    and "verdict=blur" in logs())
# 临时全部显示（第二个按钮）
btns[0][2]()
chk("0.1.4 status: 暂时全部显示 button → show all on, [SET], marks undone", "[SET] show_all[0:201]: off -> on" in logs()
    and not a1.sp and not a2.sp and BUL[-1] == T["zh"]["show_all_on"])
NOW[0] += 125
menu.on_click({"account": 0, "dialog_id": 201}); title, text, btns = ALERTS[-1]
chk("0.1.4 status: show all running → 剩余 8 分钟, verdict 不会遮住（正在临时全部显示）, button 结束全部显示",
    "临时全部显示: 剩余 8 分钟" in text and text.endswith("插件: 不会遮住（正在临时全部显示）") and "当前: 已遮住本对话 0 条" in text
    and [l for _k, l, _f in btns] == ["结束全部显示", "关闭"])
btns[0][2]()
chk("0.1.4 status: 结束全部显示 → off, [SET], blur back after rebind", "[SET] show_all[0:201]: on -> off" in logs()
    and (bind(a1), a1.sp)[1])
# 联系人：发送者关 → 开启联系人发来（从不自动开「我发出」）
menu.on_click({"account": 0, "dialog_id": 202}); title, text, btns = ALERTS[-1]
chk("0.1.4 status: contact chat, 联系人发来 off → 不会遮住 + primary 开启联系人发来",
    text.startswith("对话类型: 私聊（联系人）") and "发送者: 非联系人" in text
    and text.endswith("插件: 不会遮住（本对话的发送者都没有开启）") and [l for _k, l, _f in btns] == ["开启联系人发来", "关闭"])   # 0.1.5：本对话 0 条遮住 → 不给暂时全部显示
btns[0][2]()
chk("0.1.4 status: 开启联系人发来 → vs_contacts on, 我发出 untouched, [SET] with via, reapply, bulletin",
    P._st.get("vs_contacts") is True and not P._st.get("vs_own") and "[SET] vs_contacts: False -> True (via=status_menu chat=contact)" in logs()
    and "REAPPLY why=scope" in logs() and BUL[-1] == "已开启：联系人发来")
b = MO(202, 8010); bind(b)
menu.on_click({"account": 0, "dialog_id": 202}); title, text, btns = ALERTS[-1]
chk("0.1.4 status: after it, contact media blurred; verdict 会遮住（只限：联系人）, no primary button",
    b.sp and text.endswith("插件: 会遮住新媒体（只限：联系人）") and "发送者: 非联系人、联系人" in text and btns[0][0] == "neu")
P._st["vs_own"] = True
menu.on_click({"account": 0, "dialog_id": 202}); text = ALERTS[-1][1]
chk("0.1.4 status: 我发出 on too → 会遮住新媒体 (no 只限)", text.endswith("插件: 会遮住新媒体") and "发送者: 非联系人、联系人、我" in text)
P._st["vs_own"] = False
# 群组：本类型关 → 开启本类型
menu.on_click({"account": 0, "dialog_id": GROUP}); title, text, btns = ALERTS[-1]
chk("0.1.4 status: group, type off → 本类型: 关, 不会遮住（本类型已关闭）, primary 开启本类型",
    "对话类型: 群组" in text and "本类型: 关" in text and "发送者: 对方" in text and text.endswith("插件: 不会遮住（本类型已关闭）")
    and btns[0][1] == "开启本类型")
btns[0][2]()
g = MO(GROUP, 8020); bind(g); go = MO(GROUP, 8021, out=True); bind(go)
chk("0.1.4 status: 开启本类型 → vs_groups on, [SET], group media blurred, own media not", P._st.get("vs_groups") is True
    and "[SET] vs_groups: False -> True (via=status_menu chat=group)" in logs() and g.sp and not go.sp and BUL[-1] == "已开启：群组")
P._st["vs_groups_peer"] = False
menu.on_click({"account": 0, "dialog_id": GROUP}); btns = ALERTS[-1][2]
chk("0.1.4 status: group 对方发出 off → primary 开启对方发出", btns[0][1] == "开启对方发出" and "发送者: 无" in ALERTS[-1][1])
btns[0][2]()
chk("0.1.4 status: 开启对方发出 → vs_groups_peer on, vs_groups_own untouched", P._st.get("vs_groups_peer") is True
    and not P._st.get("vs_groups_own") and "[SET] vs_groups_peer: False -> True (via=status_menu chat=group)" in logs())
# 例外 → 移除例外
P._vex["0:201"] = {"title": "A", "cat": "private", "ts": 1}; P._st["vx_0:201"] = True; P._reapply("t")
menu.on_click({"account": 0, "dialog_id": 201}); title, text, btns = ALERTS[-1]
chk("0.1.4 status: dialog exception → 例外: 本对话是指定例外, 不会遮住（本对话是例外）, primary 移除例外",
    "例外: 本对话是指定例外，不打码" in text and text.endswith("插件: 不会遮住（本对话是例外）") and btns[0][1] == "移除例外")
btns[0][2]()
chk("0.1.4 status: 移除例外 → vex empty + saved, control key off, [SET], blur back after rebind",
    "0:201" not in P._vex and P._st.get("vex") == {} and P._st.get("vx_0:201") is False
    and "[SET] vx_0:201: True -> False (dialog exception removed total=0 via=status_menu chat=noncontact)" in logs()
    and "REAPPLY why=exception_off" in logs() and (bind(a1), a1.sp)[1] and BUL[-1] == T["zh"]["done_unexc"])
# 总开关关 → 开启插件（没有临时全部显示按钮）
P._st["enabled"] = False; P._reapply("t")
menu.on_click({"account": 0, "dialog_id": 201}); title, text, btns = ALERTS[-1]
chk("0.1.4 status: plugin off → 总开关: 关, 不会遮住（总开关已关闭）, buttons 开启插件 + 关闭",
    "总开关: 关" in text and text.endswith("插件: 不会遮住（总开关已关闭）") and [l for _k, l, _f in btns] == ["开启插件", "关闭"])
btns[0][2]()
chk("0.1.4 status: 开启插件 → enabled on, [SET], reapply, blur back", P._st.get("enabled") is True
    and "[SET] enabled: False -> True (via=status_menu chat=noncontact)" in logs() and "REAPPLY why=enabled_on" in logs()
    and (bind(a1), a1.sp)[1] and BUL[-1] == T["zh"]["done_enable"])
# 时间范围
setnow(2026, 12, 7, 10, 0)
mode("groups", 3); inp("groups", "d", "3")
menu.on_click({"account": 0, "dialog_id": GROUP}); text = ALERTS[-1][1]
chk("0.1.4 status: 时间范围 最近 3 天", "时间范围: 最近 3 天" in text and text.endswith("插件: 会遮住新媒体（只限：对方）"))
mode("groups", 5); inp("groups", "to", "202601010000")
menu.on_click({"account": 0, "dialog_id": GROUP}); text, btns = ALERTS[-1][1], ALERTS[-1][2]
chk("0.1.4 status: exact range ended → readable 之前 + 不会遮住（时间范围已结束）, no primary",
    "时间范围: 2026-01-01 00:00 之前" in text and text.endswith("插件: 不会遮住（时间范围已结束）") and [k for k, _l, _f in btns] == ["neg"])   # 0.1.5：0 条遮住
inp("groups", "to", ""); inp("groups", "from", "202701010000")
menu.on_click({"account": 0, "dialog_id": GROUP}); text = ALERTS[-1][1]
chk("0.1.4 status: exact range in the future → 之后 + 还没开始", "时间范围: 2027-01-01 00:00 之后" in text
    and text.endswith("插件: 不会遮住（时间范围还没开始）"))
inp("groups", "from", "202601010000"); inp("groups", "to", "202701010000")
menu.on_click({"account": 0, "dialog_id": GROUP}); text = ALERTS[-1][1]
chk("0.1.4 status: exact range both ends → 至", "时间范围: 2026-01-01 00:00 至 2027-01-01 00:00" in text)
# 收藏夹 / 私密聊天 / 未知对话
P._vfw = {"0:-700": {"title": "x", "cat": "saved", "ts": 1}, "0:204": {"title": "y", "cat": "saved", "ts": 1}}
menu.on_click({"account": 0, "dialog_id": UID}); text = ALERTS[-1][1]
chk("0.1.4 status: saved → no sender line, 例外: 按转发来源放行 2 个来源", text.startswith("对话类型: 收藏夹") and "发送者" not in text
    and "例外: 按转发来源放行 2 个来源" in text and text.endswith("插件: 会遮住新媒体"))
menu.on_click({"account": 0, "dialog_id": SECRET}); text = ALERTS[-1][1]
chk("0.1.4 status: secret chat → 私密聊天, 发送者: 对方", text.startswith("对话类型: 私密聊天") and "发送者: 对方" in text)
menu.on_click({"account": 0, "dialog_id": -999}); title, text, btns = ALERTS[-1]
chk("0.1.4 status: unknown dialog → 未知, 不会遮住（认不出这个对话）, only 关闭", text.startswith("对话类型: 未知")
    and text.endswith("插件: 不会遮住（认不出这个对话）") and [l for _k, l, _f in btns] == ["关闭"])
menu.on_click({"account": 0}); chk("0.1.4 status: no dialog_id → WARN, no dialog", "status menu clicked without dialog_id" in logs())
# 四语言
new14 = list(ns["_T14"]["zh"])
chk("0.1.4 i18n: every new key in zh/ru/en/fa", all(all(k in ns["_T14"][l] for k in new14) for l in ("ru", "en", "fa")))
chk("0.1.4 i18n: distinct per language", all(len({T[l][k] for l in T}) == 4 for k in new14))
chk("0.1.4 i18n: placeholders format", all(T[l][k].format(n=1, m=2, a="a", b="b", s="s", r="r", x="x") for l in T for k in new14))
outs = []
for i in range(4):
    P._ui_lang = None; P._st["ui_lang"] = i
    menu.on_click({"account": 0, "dialog_id": 202}); outs.append(ALERTS[-1])
chk("0.1.4 i18n: status title / body / buttons differ per language", len({o[0] for o in outs}) == 4 and len({o[1] for o in outs}) == 4
    and len({o[2][-1][1] for o in outs}) == 4)
P._on_lang_change(1)
chk("0.1.4 i18n: menu text follows the interface language", P.menus["visual_privacy_show_all"].text == T["ru"]["menu_status"])
P._ui_lang = None; P._st["ui_lang"] = 0
chk("0.1.4 logs: all new log lines English (ASCII), [SET] for each status action",
    all(l.isascii() for l in P._logs if any(x in l for x in ("STATUS", "[SET]", "dialog index", "REC new")))
    and logs().count("via=status_menu") >= 5)
chk("0.1.4 logs: no dialog / user names", not any(n in logs() for n in ("Alice", "Bob", "Team chat", "News channel", "Helper")))
P.on_plugin_unload()
chk("0.1.4 unload: menu removed", not P.menus)

# ================================================================ 31. 0.1.5：小锁标记 + 状态弹窗无遮住时不给「暂时全部显示」
def draw(cell, cv="CV"):
    for _t, (m, h) in list(HOOKS.items()):
        if h._kind == "badge": h.after_hooked_method(Param([cv], this=cell))
def badged(mo, cv="CV"):
    DRAWN.clear(); c = JCell(mo); draw(c, cv); return len(DRAWN) == 2
def ready(mo):            # 模拟 cell 布局完成：setMessageContent 把 forceUpdate 清零
    bind(mo); mo.forceUpdate = False; return mo
fresh()
bh = hooks("badge")
chk("0.1.5 badge: hook installed on ChatMessageCell.drawBlurredPhoto(Canvas) only, main hooks still 4",
    len(bh) == 1 and bh[0][1][0].name == "drawBlurredPhoto" and bh[0][1][0].first.endswith("Canvas") and nmain() == 4)
chk("0.1.5 badge: after-hook only (no before callback), state on, icon msg_mini_lock2, reveal field found",
    "before_hooked_method" not in type(bh[0][1][1]).__dict__ and P._bd_state == "on" and P._bd_icon == "msg_mini_lock2"
    and P._bd_rev is not None and "BADGE hook installed" in logs() and "reveal_field=yes" in logs())
chk("0.1.5 main hooks: empty after-hook removed (exteraless no longer calls it)",
    "after_hooked_method" not in ns["_Hook"].__dict__)
a = MO(201, 300); bind(a)
chk("0.1.5 badge: not drawn right after mark while layout pending (forceUpdate)", a.sp and a.forceUpdate and not badged(a))
a.forceUpdate = False
chk("0.1.5 badge: drawn for plugin mark once cover is showing", badged(a, "CANVAS1"))
chk("0.1.5 badge: top-right corner, 20dp circle 6dp inset, icon centred keeping aspect, on the given canvas",
    DRAWN[0][0] == "bg" and DRAWN[0][1] == (322, 118, 382, 178) and DRAWN[1][0] == "msg_mini_lock2"
    and DRAWN[1][1] == (337, 130, 367, 166) and DRAWN[0][2] == "CANVAS1")
nat = MO(201, 301, spoiler=True); bind(nat)
chk("0.1.5 badge: never on sender's own spoiler", nat.sp and not badged(nat))
P._st["recover_revealed"] = True; nat.isMediaSpoilersRevealed = True; bind(nat); nat.forceUpdate = False
chk("0.1.5 badge: not on sender spoiler re-covered by recover_revealed", not nat.isMediaSpoilersRevealed and not badged(nat))
P._st["recover_revealed"] = False
same_mid = MO(202, 300, spoiler=True)
chk("0.1.5 badge: same msg id in another chat (native spoiler) → no badge", not badged(same_mid))
other_acc = MO(201, 300, spoiler=True, acc=1)
chk("0.1.5 badge: same chat/id on another account → no badge", not badged(other_acc))
blur = MO(201, 302, kind="blurred"); bind(blur)
chk("0.1.5 badge: not on view-once / paid blurred preview", not badged(blur))
a.isMediaSpoilersRevealed = True
chk("0.1.5 badge: hidden after user revealed it", not badged(a))
a.isMediaSpoilersRevealed = False
c = JCell(a); c.rev = 0.4; DRAWN.clear(); draw(c)
chk("0.1.5 badge: hidden during reveal animation (mediaSpoilerRevealProgress != 0)", not DRAWN)
# 撤销：总开关关 / 范围关 / 编辑还原 / 临时全部显示
cells = [JCell(a)]
frag = ChatFrag(201, [a]); frag.cells = cells; STACK[:] = [frag]
sw = find(P.create_settings(), key="enabled")
toggle("enabled", False, sw.on_change)
chk("0.1.5 badge: gone after unmark (main switch off), index empty", not a.sp and not P._marks.bd and not badged(a))
toggle("enabled", True, sw.on_change); a.forceUpdate = False
chk("0.1.5 badge: back after re-mark", a.sp and badged(a))
menu = Item(on_click=P._on_show_all)
menu.on_click({"account": 0, "dialog_id": 201})
chk("0.1.5 badge: none during show all for now", not a.sp and not badged(a))
menu.on_click({"account": 0, "dialog_id": 201}); a.forceUpdate = False
chk("0.1.5 badge: back after show all ends", a.sp and badged(a))
inv0 = cells[0].inv
edit(a, a9=True)
chk("0.1.5 badge: gone after edit restore, visible cells invalidated at once", not badged(a) and cells[0].inv > inv0)
NOW[0] += 4; run_later(); a.forceUpdate = False
# 开关
items = P.create_settings(); bsw = find(items, key="badge_on")
chk("0.1.5 settings: 显示小锁标记 switch default on, after 重新遮住已点开的剧透",
    bsw is not None and bsw.default is True and bsw.text == "显示小锁标记"
    and [getattr(i, "key", None) for i in items].index("badge_on") == [getattr(i, "key", None) for i in items].index("recover_revealed") + 1)
inv0 = cells[0].inv
toggle("badge_on", False, bsw.on_change)
chk("0.1.5 switch off: hook removed, [SET] logged, cells invalidated, nothing drawn",
    not hooks("badge") and nmain() == 4 and "[SET] badge_on: True -> False" in logs() and "BADGE hook removed why=badge_off" in logs()
    and cells[0].inv > inv0 and not badged(a) and a.sp)
chk("0.1.5 switch off: snapshot + report", "badge_on=False" in P._settings_snapshot() and "+badge=0" in P._report()
    and "badge=off" in P._report())
toggle("badge_on", True, bsw.on_change)
chk("0.1.5 switch on: hook back, drawn", len(hooks("badge")) == 1 and badged(a) and "[SET] badge_on: False -> True" in logs())
fresh({"badge_on": False})
chk("0.1.5 switch off at load: hook never installed", not hooks("badge") and nmain() == 4 and "BADGE hook installed" not in logs())
# 失败
fresh()
mo = MO(201, 310); ready(mo)
JCell_bad = JCell(mo); JCell_bad.getPhotoImage = lambda: (_ for _ in ()).throw(RuntimeError("boom draw"))
draw(JCell_bad)
chk("0.1.5 badge callback error: ERROR + WARN once, badge hook removed, main hooks intact, mode hooks",
    "hook_badge failed" in logs() and "BADGE draw callback failed" in logs() and not hooks("badge") and nmain() == 4
    and P._mode == "hooks" and P._bd_state == "failed" and not P._hook_dead)
n_err = logs().count("hook_badge failed")
draw(JCell_bad); mo2 = MO(201, 311); bind(mo2)
chk("0.1.5 badge callback error: logged once, blur keeps working", logs().count("hook_badge failed") == n_err and mo2.sp)
bsw = find(P.create_settings(), key="badge_on"); toggle("badge_on", False, bsw.on_change); toggle("badge_on", True, bsw.on_change)
chk("0.1.5 badge: user toggling switch on again retries", len(hooks("badge")) == 1 and P._bd_state == "on")
METHODS["org.telegram.ui.Cells.ChatMessageCell"] = [m for m in METHODS["org.telegram.ui.Cells.ChatMessageCell"] if m.name != "drawBlurredPhoto"]
fresh()
mo = MO(201, 312); bind(mo)
chk("0.1.5 badge: method missing → WARN, feature off, other 4 hooks + blur fine, no ERROR",
    not hooks("badge") and nmain() == 4 and P._mode == "hooks" and mo.sp and "BADGE unavailable" in logs()
    and "drawBlurredPhoto(Canvas) not found" in logs() and "ERROR" not in logs() and "badge=failed" in P._report())
METHODS["org.telegram.ui.Cells.ChatMessageCell"].append(JMethod("drawBlurredPhoto", 1, first="android.graphics.Canvas"))
RES.pop("msg_mini_lock2"); fresh()
chk("0.1.5 badge icon fallback: msg_mini_lock2 missing → ic_lock_white", P._bd_icon == "ic_lock_white" and P._bd_on)
_saved_res = dict(RES); RES.clear(); fresh()
chk("0.1.5 badge icon: no lock icon at all → feature off, WARN", not hooks("badge") and "no lock icon resource" in logs() and nmain() == 4)
RES.update(_saved_res); RES["msg_mini_lock2"] = 11
fresh(); P._bd_rev = None
mo = ready(MO(201, 313))
chk("0.1.5 badge: reveal field unavailable → still drawn (isMediaSpoilersRevealed check only)", badged(mo))
fresh(); FIELD_OK[0] = False; P._bd_remove("t"); P._bd_apply("t")
chk("0.1.5 badge: reveal field missing at install → reveal_field=no, still on", P._bd_on and P._bd_rev is None and "reveal_field=no" in logs())
fresh(); FAIL_HOOK[0] = True; P._bd_remove("t"); P._bd_dead = False; P._bd_apply("t")
chk("0.1.5 badge: hook_method returns None → WARN, off", P._bd_state == "failed" and "hook_method returned None" in logs())
FAIL_HOOK[0] = False
DIRECT[0] = True; fresh()
chk("0.1.5 badge: method taken by exact signature when available (1 reflective call)", DIRECT_N[0] == 1 and len(hooks("badge")) == 1)
DIRECT[0] = False
# 回退模式也能显示
fresh({"use_hooks": False})
mo = MO(201, 320); P._apply(mo, via="fallback"); mo.forceUpdate = False
chk("0.1.5 badge: works in fallback mode too (independent hook)", P._mode == "fallback" and len(hooks("badge")) == 1 and badged(mo))
# 热路径：不分配、不写日志、Java 调用次数
fresh()
marked = ready(MO(201, 330)); natc = JCell(MO(201, 331, spoiler=True)); bc = JCell(marked)
n_log, n_new = len(P._logs), NEW[0]
JN[0] = 0; draw(natc); j_nat = JN[0]
JN[0] = 0; DRAWN.clear(); draw(bc); j_b = JN[0]
for _ in range(2000): draw(natc); draw(bc)
chk("0.1.5 hot path: no Java object created, no log line written over 4000 draws", NEW[0] == n_new and len(P._logs) == n_log)
chk("0.1.5 hot path: unmarked spoiler cell = 1 Java call (getMessageObject; +getId on device), badged = few calls",
    j_nat == 1 and j_b <= 10)
P._marks.clear(); JN[0] = 0; draw(bc)
chk("0.1.5 hot path: empty mark table → returns before any Java call", JN[0] == 0)
# 性能（mock，纯 Python 部分）
for i in range(2000): P._marks[f"0:201:{1000 + i}"] = MO(201, 1000 + i)
ready(marked)
t0 = _time.perf_counter()
for _ in range(20000): draw(natc)
t_nat = (_time.perf_counter() - t0) / 20000 * 1e6
t0 = _time.perf_counter()
for _ in range(20000): draw(bc)
t_b = (_time.perf_counter() - t0) / 20000 * 1e6
print(f"  info: per-draw python cost with 2000 marks: unmarked spoiler {t_nat:.2f} us, badged {t_b:.2f} us")
chk("0.1.5 perf: per-draw cost independent of mark count, < 30 us in mock", t_nat < 30 and t_b < 30)
# 索引一致性（增删、上限淘汰、清空）
fresh()
for i in range(2100): bind(MO(201, 5000 + i))
idx = {(a, d, m) for m, v in P._marks.bd.items() for a, d in v}
keys = {tuple(int(x) for x in k.split(":")) for k in P._marks}
chk("0.1.5 index: follows mark table through cap eviction (2000 entries)", len(P._marks) == 2000 and idx == keys)
P._undo_all("t")
chk("0.1.5 index: cleared with undo_all", not P._marks.bd)
P._marks["bad-key"] = 1; P._marks.pop("bad-key"); P._marks.pop("nokey", None)
chk("0.1.5 index: malformed key ignored, pop of missing key fine", not P._marks.bd and not P._marks)
P._marks["0:1:2"] = 1; P._marks["0:3:2"] = 1; del P._marks["0:1:2"]
chk("0.1.5 index: same mid in two chats kept apart", P._marks.bd == {2: ((0, 3),)})
# 报告 / 四语 / 日志英文 / 卸载
fresh()
r = P._report()
chk("0.1.5 report: hooks line has +badge=1 badge=on icon and index; snapshot has badge_on", "hooks=4+badge=1" in r
    and "badge=on" in r and "badge_icon=msg_mini_lock2" in r and "badge_index=0" in r and "badge_on=True" in r and "v0.1.5" in r)
chk("0.1.5 i18n: badge strings in zh/ru/en/fa, distinct", all(all(k in T[l] for l in T) for k in ("badge_on", "badge_on_sub"))
    and all(len({T[l][k] for l in T}) == 4 for k in ("badge_on", "badge_on_sub")))
outs = []
for i in range(4):
    P._ui_lang = None; P._st["ui_lang"] = i; outs.append(find(P.create_settings(), key="badge_on").text)
chk("0.1.5 i18n: switch label follows interface language", len(set(outs)) == 4)
P._ui_lang = None; P._st["ui_lang"] = 0
chk("0.1.5 logs: BADGE lines English", all(l.isascii() for l in P._logs if "BADGE" in l or "badge_on" in l))
P.on_plugin_unload()
chk("0.1.5 unload: badge hook removed too", not HOOKS and P._bd_hook is None and not P._bd_on)
# 状态弹窗：0 条遮住 → 不给「暂时全部显示」；临时全部显示中仍给「结束全部显示」
fresh()
ALERTS.clear()
st = lambda d: [l for _k, l, _f in P._status_buttons(P._status_info(0, d))]
chk("0.1.5 status: chat with 0 plugin-blurred media → no 暂时全部显示", st(201) == ["关闭"])
x = MO(201, 400); bind(x)
chk("0.1.5 status: chat with blurred media → 暂时全部显示 shown", st(201) == ["暂时全部显示", "关闭"])
STACK[:] = [ChatFrag(201, [x])]; P._on_show_all({"account": 0, "dialog_id": 201})
chk("0.1.5 status: show all active (0 marks now) → 结束全部显示 still shown", not x.sp and st(201) == ["结束全部显示", "关闭"])
P._on_show_all({"account": 0, "dialog_id": 201})
chk("0.1.5 status: other chat with no marks still offers primary fix only", st(202) == ["开启联系人发来", "关闭"])

print(f"{npass[0]} checks passed")
print("ALL PASS" if not fails else "SOME FAIL: " + "; ".join(fails))
