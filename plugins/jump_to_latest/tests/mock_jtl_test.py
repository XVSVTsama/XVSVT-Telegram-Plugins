"""Jump To Latest 行为测试：用假的 Java 层模拟聊天页，检查到底的判断、置顶栏按钮、模拟置顶栏、列表与卸载清理。
用法：python3 mock_jtl_test.py <插件路径>"""
import sys, types
from unittest import mock

PLUG = sys.argv[1]
calls = []


class Obj:
    """通用假 Java 对象：未知属性返回可调用的 Obj。"""
    def __init__(self, name="obj", **kw):
        self._name = name
        self.__dict__.update(kw)

    def __getattr__(self, a):
        if a.startswith("__"):
            raise AttributeError(a)
        o = Obj(self._name + "." + a)
        setattr(self, a, o)
        return o

    def __call__(self, *a, **k):
        calls.append((self._name, a))
        return Obj(self._name + "()")


# ---- java module ----
class View:
    def __init__(self, *a):
        self.vis = 0; self.parent = None; self.text = ""; self.click = None
    def setVisibility(self, v): self.vis = v
    def getVisibility(self): return self.vis
    def getParent(self): return self.parent
    def setText(self, t): self.text = str(t)
    def setOnClickListener(self, l): self.click = l
    def __getattr__(self, a):
        if a.startswith("__"): raise AttributeError(a)
        return lambda *x, **k: None


class Group(View):
    def __init__(self, *a):
        super().__init__(); self.children = []
    def addView(self, v, *a):
        idx = a[0] if a and isinstance(a[0], int) else len(self.children)
        self.children.insert(idx, v); v.parent = self
    def removeView(self, v):
        self.children.remove(v); v.parent = None
    def indexOfChild(self, v):
        return self.children.index(v) if v in self.children else -1


class TopPanel(Group):
    def __init__(self):
        super().__init__(); self.visible = {}
    def isViewVisible(self, v): return self.visible.get(id(v), False)
    def setViewVisible(self, v, on, anim=True): self.visible[id(v)] = on; calls.append(("setViewVisible", (v, on)))


# ---- fake local database (messages_v2) ----
import re as _re
DB = {}   # did -> {mid: row}
def row(mid, mention=True, read=0, out=0, frm=5, text="hi", date=1700000000, reply=0):
    return dict(mid=mid, mention=1 if mention else 0, read_state=read, out=out, frm=frm, text=text, date=date, reply=reply)
class Cur:
    def __init__(self, rows, cols): self.rows = rows; self.i = -1; self.cols = cols
    def next(self): self.i += 1; return self.i < len(self.rows)
    def intValue(self, c): return self.rows[self.i]["mid"]
    def byteBufferValue(self, c): return types.SimpleNamespace(r=self.rows[self.i], readInt32=lambda e: 0, reuse=lambda: None)
    def dispose(self): pass
def query(sql):
    calls.append(("sql", (sql,)))
    did = int(_re.search(r"uid = (-?\d+)", sql).group(1))
    rows = list(DB.get(did, {}).values())
    if "mention = 1" in sql:
        rows = [r for r in rows if r["mention"] and r["read_state"] in (0, 1) and not r["out"]]
        rows.sort(key=lambda r: -r["mid"])
    m = _re.search(r"mid IN\(([^)]*)\)", sql)
    if m:
        ids = {int(x) for x in m.group(1).split(",")}
        rows = [r for r in rows if r["mid"] in ids]
    if "out = 1" in sql:
        rows = [r for r in rows if r["out"]]
    return Cur(rows, None)
DBobj = types.SimpleNamespace(queryFinalized=query)
SQ = types.SimpleNamespace(postRunnable=lambda r: r.run())
MSi = types.SimpleNamespace(getDatabase=lambda: DBobj, getStorageQueue=lambda: SQ)
def tl_deser(data, c, e):
    r = data.r
    return types.SimpleNamespace(message=r["text"], date=r["date"], from_id=r["frm"], media=None, grouped_id=r.get("gid", 0),
                                 reply_to=types.SimpleNamespace(reply_to_msg_id=r["reply"], reply_to_top_id=r.get("top", 0)) if r["reply"] else None)
APP = types.SimpleNamespace(cb=[])
APP.registerActivityLifecycleCallbacks = lambda c: APP.cb.append(c)
APP.unregisterActivityLifecycleCallbacks = lambda c: APP.cb.remove(c)

NC = types.SimpleNamespace(messagesDidLoad=1, updateMentionsCount=2, didReceiveNewMessages=3, messagesRead=4,
                           messagesReadContent=5, didLoadPinnedMessages=6)
UC_inst = types.SimpleNamespace(isClientActivated=lambda: True,
                                getCurrentUser=lambda: types.SimpleNamespace(username="Me"))
UC = types.SimpleNamespace(MAX_ACCOUNT_COUNT=1, getInstance=lambda i: UC_inst)
Theme = types.SimpleNamespace(getColor=lambda k: 0, key_chats_unreadCounter=1, key_chat_topPanelLine=2,
                              key_chat_topPanelTitle=3, key_chat_topPanelMessage=4, getSelectorDrawable=lambda b: None)
AU = types.SimpleNamespace(dp=lambda x: int(x * 3), bold=lambda: None)
LH = types.SimpleNamespace(createFrame=lambda *a: ("frame", a), createLinear=lambda *a: ("linear", a))
classes = {
    "org.telegram.messenger.NotificationCenter": NC, "org.telegram.messenger.UserConfig": UC,
    "org.telegram.ui.ActionBar.Theme": Theme, "org.telegram.messenger.AndroidUtilities": AU,
    "org.telegram.ui.Components.LayoutHelper": LH,
    "android.widget.TextView": View, "android.widget.LinearLayout": Group, "android.widget.FrameLayout": Group, "android.view.View": View,
    "android.graphics.drawable.GradientDrawable": lambda: Obj("gd"),
    "android.text.TextUtils$TruncateAt": types.SimpleNamespace(END=0),
    "java.lang.Long": int,
    "org.telegram.messenger.DialogObject": types.SimpleNamespace(isEncryptedDialog=lambda d: False, getPeerDialogId=lambda p: p.d),
    "org.telegram.messenger.ChatObject": types.SimpleNamespace(isChannelAndNotMegaGroup=lambda c: c.channel and not getattr(c, "megagroup", False), isChannel=lambda c: c.channel),
    "org.telegram.messenger.UserObject": types.SimpleNamespace(getUserName=lambda u: u.name),
    "org.telegram.messenger.MessagesStorage": types.SimpleNamespace(getInstance=lambda a: MSi),
    "org.telegram.tgnet.TLRPC$Message": types.SimpleNamespace(TLdeserialize=tl_deser),
    "org.telegram.messenger.MessageObject": types.SimpleNamespace(getPeerId=lambda p: p),
    "org.telegram.messenger.ApplicationLoader": types.SimpleNamespace(applicationContext=APP),
    "org.telegram.messenger.R$drawable": types.SimpleNamespace(msg_pinnedlist=123),
    "android.widget.ImageView": View,
    "java.lang.System": types.SimpleNamespace(identityHashCode=lambda o: id(o)),
}
jmod = types.ModuleType("java")
jmod.jclass = lambda n: classes.get(n, Obj(n))
def dynamic_proxy(*i):
    class P:
        def __init__(s, *a, **k): pass
    return P
jmod.dynamic_proxy = dynamic_proxy
jmod.cast = lambda cls, o: o
sys.modules["java"] = jmod

# ---- SDK stubs ----
store = {}
bp = types.ModuleType("base_plugin")
class BasePlugin:
    def get_setting(self, k, d=None): return store.get(k, d)
    def set_setting(self, k, v, reload_settings=False): store[k] = v
    def add_menu_item(self, d): MENU.append(d); return "menu1"
    def remove_menu_item(self, i): MENU.append(("removed", i))
MENU = []
class MenuItemData:
    def __init__(self, **kw): self.__dict__.update(kw)
bp.MenuItemData = MenuItemData
bp.MenuItemType = types.SimpleNamespace(CHAT_ACTION_MENU=1)
bp.BasePlugin = BasePlugin
sys.modules["base_plugin"] = bp
au = types.ModuleType("android_utils")
au.run_on_ui_thread = lambda f, delay=0: f()
au.copy_to_clipboard = lambda s: calls.append(("clip", (s,)))
sys.modules["android_utils"] = au
cu = types.ModuleType("client_utils")
STATE = {"frag": None}
users = {5: types.SimpleNamespace(bot=False, name="Alice"), 9: types.SimpleNamespace(bot=True, name="Bot")}
chats = {100: types.SimpleNamespace(channel=False, title="G"), 200: types.SimpleNamespace(channel=True, title="C")}
DIALOGS_DICT = {}
MC = types.SimpleNamespace(dialogs_dict=types.SimpleNamespace(get=lambda d: DIALOGS_DICT.get(d)), getUser=lambda i: users.get(i), getChat=lambda i: chats.get(i),
                           markMentionsAsRead=lambda d, t: calls.append(("markMentionsAsRead", (d, t))),
                           getAllDialogs=lambda: JList([types.SimpleNamespace(id=x) for x in (5, -100, -200, 9)]))
class JList(list):
    def size(self): return len(self)
    def get(self, i): return self[i]
NCi = types.SimpleNamespace(addObserver=lambda o, e: calls.append(("add", (e,))),
                            removeObserver=lambda o, e: calls.append(("remove", (e,))))
cu.get_messages_controller = lambda a=0: MC
cu.get_notification_center = lambda a=0: NCi
cu.get_last_fragment = lambda: STATE["frag"]
sys.modules["client_utils"] = cu
hu = types.ModuleType("hook_utils")
hu.get_private_field = lambda o, n: getattr(o, n, None)
def _set(o, n, v): setattr(o, n, v); return True
hu.set_private_field = _set
sys.modules["hook_utils"] = hu
ui = types.ModuleType("ui"); ui.__path__ = []; sys.modules["ui"] = ui
st = types.ModuleType("ui.settings")
class Item:
    def __init__(self, *a, **k): self.__dict__.update(k)
for n in ("Header", "Switch", "Divider", "Text", "Selector", "Input"):
    setattr(st, n, type(n, (Item,), {}))
sys.modules["ui.settings"] = st
al = types.ModuleType("ui.alert")
DIALOGS = []
class AlertDialogBuilder:
    def __init__(self, *a): self.items = None; self.msg = None; self.btn = {}; DIALOGS.append(self)
    def set_title(self, t): self.title = t
    def set_message(self, m): self.msg = m
    def set_items(self, items, l): self.items = items; self.item_cb = l
    def set_positive_button(self, t, l): self.btn["pos"] = (t, l)
    def set_neutral_button(self, t, l): self.btn["neu"] = (t, l)
    def set_cancelable(self, b): pass
    def set_canceled_on_touch_outside(self, b): pass
    def show(self): pass
al.AlertDialogBuilder = AlertDialogBuilder
sys.modules["ui.alert"] = al
bu = types.ModuleType("ui.bulletin")
bu.BulletinHelper = types.SimpleNamespace(show_info=lambda t: calls.append(("bulletin", (t,))), show_error=lambda t: calls.append(("bulletin_err", (t,))))
sys.modules["ui.bulletin"] = bu


class MO:
    def __init__(self, mid, mentioned=True, unread=True, frm=5, text="hi", reply_out=False):
        self.mid = mid; self.messageOwner = types.SimpleNamespace(mentioned=mentioned, date=0)
        self._u = unread; self.frm = frm; self.messageText = text
        self.replyMessageObject = types.SimpleNamespace(isOut=lambda: True) if reply_out else None
    def isContentUnread(self): return self._u
    def getId(self): return self.mid
    def getFromChatId(self): return self.frm
    def isOut(self): return False


class JList(list):
    def size(self): return len(self)
    def get(self, i): return self[i]


class Chat:
    def __init__(self, guid=77, did=-100, mode=0, thread=False, mentions=0, pinned=False):
        self.guid = guid; self.did = did; self.mode = mode; self.thread = thread
        self.newMentionsCount = mentions; self.currentAccount = 0; self.hasAllMentionsLocal = False
        self.topPanelLayout = TopPanel(); self.pinnedMessageView = Group()
        self.topPanelLayout.addView(self.pinnedMessageView)
        self.topPanelLayout.visible[id(self.pinnedMessageView)] = pinned
        self.forwardEndReached = [False]; self.first = 20
        self.chatLayoutManager = types.SimpleNamespace(findFirstVisibleItemPosition=lambda: self.first, findViewByPosition=lambda p: None)
        self.chatAdapter = types.SimpleNamespace(messagesStartRow=0)
        self.postponedScrollToLastMessageQueryIndex = 0
        self.messages = JList(); self.scrolled = []; self.listv = types.SimpleNamespace(
            isFastScrollAnimationRunning=lambda: False, getHeight=lambda: 1200, getPaddingBottom=lambda: 0, getChildAdapterPosition=lambda v: -1 if getattr(v, "stale", False) else getattr(v, "pos", 0), getChildCount=lambda: 0, setOnTouchListener=lambda l: setattr(self, "touch", l),
            addOnItemTouchListener=lambda l: setattr(self, "itouch", l),
            removeOnItemTouchListener=lambda l: setattr(self, "itouch_removed", l),
            getViewTreeObserver=lambda: types.SimpleNamespace(addOnScrollChangedListener=lambda l: None,
                                                              removeOnScrollChangedListener=lambda l: calls.append(("rmscroll", ())),
                                                              isAlive=lambda: True))
    def getClass(self):
        return types.SimpleNamespace(getName=lambda: "org.telegram.ui.ChatActivity",
                                     getDeclaredMethods=lambda: [], getSuperclass=lambda: None)
    def getClassGuid(self): return self.guid
    def getChatMode(self): return self.mode
    def isThreadChat(self): return self.thread
    def getParentActivity(self): return "activity"
    def getParentLayout(self): return getattr(self, "_pl", "layout")
    def getFragmentView(self):
        if not hasattr(self, "_fv"): self._fv = Group()
        return self._fv
    def getChatListView(self): return self.listv
    def getDialogId(self): return self.did
    def getTopicId(self): return 0
    def scrollToLastMessage(self, a, b):
        self.scrolled.append(("last", a, b))
        if not getattr(self, "stubborn", False):
            self.forwardEndReached = [True]; self.first = 0
    def scrollToMessageId(self, *a): self.scrolled.append(("msg",) + a)


ns = {"__name__": "plug"}
exec(compile(open(PLUG, encoding="utf-8").read(), "plug", "exec"), ns)
P = ns["JumpToLatestPlugin"]()
VER = ns["__version__"]
ns["_CHATS_MAX"] = 50   # 下面的场景会打开很多聊天；上限另测
store["dev_log"] = True
P.on_plugin_load()
# 日志只保留 _LOG_MAX 行，后面测试会挤掉加载时的迁移日志，先记下
_SC_MIG_LOG = [l for l in P._logs if "migrated: scope switches to sub-types" in l]

ok = True
def check(label, cond):
    global ok
    print(("  OK   " if cond else "  FAIL ") + label)
    ok &= bool(cond)

def args(did=-100, load_type=2, guid=77, unread=3, first=5, mode=0):
    return (did, 30, [], False, first, 9, unread, 0, load_type, False, guid, 0, 0, 0, mode)

def open_chat(**kw):
    c = Chat(**{k: v for k, v in kw.items() if k in ("guid", "did", "mode", "thread", "mentions", "pinned")})
    for k in ("startLoadFromMessageIdSaved", "startLoadFromDate", "highlightMessageId"):
        if k in kw: setattr(c, k, kw[k])
    STATE["frag"] = c
    P._on_loaded(0, args(did=c.did, guid=c.guid, **{k: v for k, v in kw.items() if k in ("load_type", "unread", "first")}))
    return c

check("observers registered for 6 events", sum(1 for c in calls if c[0] == "add") == 6)
c = open_chat(guid=1); check("normal open with unread -> scrollToLastMessage(True, False)", c.scrolled == [("last", True, False)])
c = open_chat(guid=2, load_type=3); check("normal open, storage reports load_type 3 (unread) -> still jumps", c.scrolled == [("last", True, False)])
c = open_chat(guid=120, load_type=3, startLoadFromMessageIdSaved=555); check("opened at a message, default -> still jumps", c.scrolled and c.scrolled[0][0] == "last")
c = open_chat(guid=129, load_type=3, startLoadFromMessageIdSaved=555, unread=0, first=0); check("opened at a message with no unread -> still jumps", c.scrolled and c.scrolled[0][0] == "last")
for o in ("notify", "link", "search", "reply", "fwd", "media", "date", "other"): store["from_" + o] = False
c = open_chat(guid=124, load_type=3, startLoadFromMessageIdSaved=555); check("origin option off (other) -> no jump", c.scrolled == [] and any("opened from other, option off" in l for l in P._logs))
c = open_chat(guid=121, load_type=4); check("opened at a date, option off -> no jump", c.scrolled == [] and any("opened from date" in l for l in P._logs))
c = open_chat(guid=122, highlightMessageId=99); check("opened to highlight a message, option off -> no jump", c.scrolled == [])
class Stack(JList):
    def indexOf(self, x): return self.index(x)
class Frag:
    def __init__(self, name, did=0, messages=None): self.n = name; self.did = did; self.messages = JList(messages or [])
    def getClass(self): return types.SimpleNamespace(getSimpleName=lambda: self.n, getName=lambda: "x." + self.n)
    def getDialogId(self): return self.did
def from_page(prev, guid, mid=555):
    c = Chat(guid=guid, did=-100); c.startLoadFromMessageIdSaved = mid
    c.getParentLayout = lambda: types.SimpleNamespace(getFragmentStack=lambda: Stack([prev, c]))
    STATE["frag"] = c; P._on_loaded(0, args(did=-100, guid=guid, load_type=3)); return c
peer = lambda d: types.SimpleNamespace(d=d)
ns["jclass"].__globals__  # noqa
def wrap_msg(**k): return types.SimpleNamespace(messageOwner=types.SimpleNamespace(**{"reply_to": None, "fwd_from": None, **k}))
DO_OLD = None
c = from_page(Frag("DialogsActivity"), 130); check("from DialogsActivity -> search", any("opened from search, option off" in l for l in P._logs) and c.scrolled == [])
c = from_page(Frag("ProfileActivity"), 131); check("from ProfileActivity -> media", any("opened from media, option off" in l for l in P._logs))
rep = wrap_msg(reply_to=types.SimpleNamespace(reply_to_peer_id=peer(-100), reply_to_msg_id=555))
c = from_page(Frag("ChatActivity", did=-200, messages=[wrap_msg(), rep]), 132); check("prev chat has a reply quoting it -> reply", any("opened from reply, option off" in l for l in P._logs))
fw = wrap_msg(fwd_from=types.SimpleNamespace(from_id=peer(-100), channel_post=555, saved_from_peer=None, saved_from_msg_id=0))
c = from_page(Frag("ChatActivity", did=-200, messages=[fw]), 133); check("prev chat has a forward from it -> fwd", any("opened from fwd, option off" in l for l in P._logs))
c = from_page(Frag("ChatActivity", did=-200, messages=[wrap_msg()]), 134); check("prev chat, no reference -> link", any("opened from link, option off" in l for l in P._logs))
c = from_page(Frag("CallLogActivity"), 135); check("from call log -> other", any("opened from other, option off" in l for l in P._logs))
store["from_link"] = True
c = from_page(Frag("ChatActivity", did=-200, messages=[wrap_msg()]), 136); check("link option on -> jumps", c.scrolled and c.scrolled[0][0] == "last")
P._on_resume(False); P._on_resume(True)
c = open_chat(guid=137); check("opened right after app resumed, notify off -> no jump", c.scrolled == [] and any("opened from notify" in l for l in P._logs))
P._res_at = 0
c = open_chat(guid=138); check("normal open later -> jumps", c.scrolled and c.scrolled[0][0] == "last")
for o in ("notify", "link", "search", "reply", "fwd", "media", "date", "other"): store.pop("from_" + o, None)
check("settings summary: all to bottom", P._from_sum() == P._t("from_all"))
store["from_search"] = False
check("settings summary lists off ones", P._t("o_search") in P._from_sum())
check("origin page (default mode 2) has 9 switches + note", len(P._from_page()) == 11)
store.pop("from_search", None)
c = Chat(guid=123); STATE["frag"] = c
P._on_loaded(0, args(guid=123, mode=1)); P._on_loaded(0, args(guid=123, load_type=3))
check("scheduled-messages load first does not use up the page's one decision", c.scrolled == [("last", True, False)])
c = open_chat(guid=3, unread=0, first=0); check("no unread -> no jump", c.scrolled == [])
c = open_chat(guid=4, thread=True); check("thread/comments -> no jump", c.scrolled == [])
c = open_chat(guid=5, mode=1); check("special chat mode -> no jump", c.scrolled == [])
store["sc_channel"] = False   # 0.5.5：范围数据键 sc_<细分类型>
c = open_chat(guid=6, did=-200); check("scope excludes channel -> no jump", c.scrolled == [])
c = open_chat(guid=7, did=-100); check("group still jumps when only channel excluded", len(c.scrolled) == 1)
store["sc_channel"] = True
store["jump"] = False
c = open_chat(guid=8); check("main switch off -> no jump", c.scrolled == [])
store["jump"] = True
c = open_chat(guid=9)
P._on_loaded(0, args(guid=9))
check("second load of the same chat -> no second jump", len(c.scrolled) == 1)

# retries
c = Chat(guid=10); c.stubborn = True; STATE["frag"] = c
P._on_loaded(0, args(guid=10))
check("client ignores the scroll -> plugin retries (5 tries total)", len(c.scrolled) == 5)
check("gives up with a WARN", any("still not at bottom" in l for l in P._logs))
c = Chat(guid=11); c.stubborn = True; c.postponedScrollToLastMessageQueryIndex = 3; STATE["frag"] = c
P._on_loaded(0, args(guid=11))
check("client still loading latest -> no extra requests", c.scrolled == [])
c = Chat(guid=12); c.stubborn = True; STATE["frag"] = c
real = c.scrollToLastMessage
def once(a, b):
    real(a, b); P._chats[12]["user_scrolled"] = True
c.scrollToLastMessage = once
P._on_loaded(0, args(guid=12))
check("user touches the list -> retries stop", len(c.scrolled) == 1)
c = Chat(guid=13); STATE["frag"] = None
P._on_loaded(0, args(guid=13))
check("chat page not on top yet -> gives up after retries without error", c.scrolled == [] and any("not found" in l for l in P._logs))
c = Chat(guid=14)
seq = iter([None, None, c])
orig = cu.get_last_fragment
cu.get_last_fragment = lambda: next(seq, c)
ns["get_last_fragment"] = cu.get_last_fragment
P._on_loaded(0, args(guid=14))
ns["get_last_fragment"] = orig; cu.get_last_fragment = orig
check("chat page appears on the 3rd look -> still jumps", c.scrolled == [("last", True, False)])

# ---- pending list: snapshot before jump
check("lifecycle callbacks registered", len(APP.cb) == 1)
DB[-300] = {50: row(50, text="hello @me", frm=5), 51: row(51, text="answer", reply=49, frm=5),
            49: row(49, mention=False, out=1, text="my question"), 52: row(52, mention=False, text="noise"),
            53: row(53, read=2, text="already seen")}
order = []
orig_q = DBobj.queryFinalized
c = Chat(guid=30, did=-300, mentions=3)
real_scroll = c.scrollToLastMessage
c.scrollToLastMessage = lambda a, b: (order.append("scroll"), real_scroll(a, b))
DBobj.queryFinalized = lambda q: (order.append("db"), orig_q(q))[1]
STATE["frag"] = c
P._on_loaded(0, args(did=-300, guid=30, load_type=3))
DBobj.queryFinalized = orig_q
check("database is read BEFORE jumping", order and order[0] == "db" and "scroll" in order)
st30 = P._chats[30]
pend = P._pend.get("0:-300")
check("pending holds the 2 unread mention rows, oldest first", pend and [r[0] for r in pend["m"]] == [50, 51])
check("reply to my message labelled reply, @ labelled mention", pend["m"][0][1] == "m" and pend["m"][1][1] == "r")
check("0.5.3 uncached count no longer shown (only crossed, listed items)", P._count(st30) == 2)
# client now marks everything read (what really happens at the bottom)
for r in DB[-300].values(): r["read_state"] = 3
c.newMentionsCount = 0
P._sync(st30, force=True)
check("after client bulk-read, pending list is kept", [r[0] for r in P._pend["0:-300"]["m"]] == [50, 51])
st30["last"] = None; P._refresh(st30)
bar = st30.get("bar")
check("bar still shown after jump (count 2)", bar is not None and c.topPanelLayout.isViewVisible(bar) and st30["bar_title"].text.endswith("#2"))
check("bar preview = newest pending with sender", "Alice" in st30["bar_text"].text and "answer" in st30["bar_text"].text)
n_calls = len(calls); P._refresh(st30)
check("unchanged state -> refresh touches nothing", len(calls) == n_calls)

# chip when pinned
c.topPanelLayout.visible[id(c.pinnedMessageView)] = True
P._refresh(st30)
chip = st30.get("chip")
check("pinned visible -> chip inside pinned bar", chip is not None and chip.parent is c.pinnedMessageView and chip.vis == 0)
check("pinned visible -> local bar hidden", not c.topPanelLayout.isViewVisible(bar))
check("chip text", chip.text == "@ 2")
c.topPanelLayout.visible[id(c.pinnedMessageView)] = False; P._refresh(st30)

# window: choose which one
DIALOGS.clear(); P._open_window(st30); d = DIALOGS[-1]
check("window lists both, oldest first", d.items and "hello" in d.items[0] and d.items[1].startswith("回复"))
check("0.5.3 window has no uncached note", d.msg is None)
d.item_cb(d, 1)
check("tap 2nd -> scrollToMessageId(51, ...)", c.scrolled[-1][:2] == ("msg", 51))
check("tapped item removed from pending", [r[0] for r in P._pend["0:-300"]["m"]] == [50])
DIALOGS.clear(); P._open_window(st30); DIALOGS[-1].btn["pos"][1]()
check("next -> oldest remaining (50)", c.scrolled[-1][:2] == ("msg", 50))
check("nothing left after next", "0:-300" not in P._pend and P._count(st30) == 0)
DIALOGS.clear(); P._open_window(st30)
check("nothing listable -> message, no list, no Next", DIALOGS[-1].items is None and "pos" not in DIALOGS[-1].btn)
DIALOGS[-1].btn["neu"][1]()
check("mark all read -> markMentionsAsRead and pending cleared", ("markMentionsAsRead", (-300, 0)) in calls and "0:-300" not in P._pend)
check("bar hidden after mark all read", not c.topPanelLayout.isViewVisible(bar))

# 0.5.3：聊天开着时后来的 @ 不是插件越过的，不加入
DB[-300][60] = row(60, text="new @me"); DB[-300][61] = row(61, text="another @me")
c.newMentionsCount = 2
P._sync_open(0, "new"); P._on_new_messages(0, (-300, JList([types.SimpleNamespace(messageOwner=types.SimpleNamespace(mentioned=True))])))
st30["last"] = None; P._refresh(st30)
check("0.5.3 later-arriving mentions while the chat stays open are NOT added", "0:-300" not in P._pend and P._count(st30) == 0
      and not c.topPanelLayout.isViewVisible(bar))
# seen by scrolling (messagesReadContent) removes it; deleted message removed — 用一次真正的插件到底建立列表
c30b = Chat(guid=31, did=-300, mentions=2); STATE["frag"] = c30b
P._on_loaded(0, args(did=-300, guid=31, load_type=3, first=55))
st31 = P._chats[31]
check("0.5.3 plugin jump crosses 60, 61 (>= first unread 55)", [r[0] for r in P._items(st31)] == [60, 61])
P._on_read_content(0, (-300, JList([60])))
check("messagesReadContent(60) -> removed", [r[0] for r in P._pend["0:-300"]["m"]] == [61])
P._sync(st31, force=True)
check("seen item not merged back while the database still says unread", [r[0] for r in P._pend["0:-300"]["m"]] == [61])
del DB[-300][61]; c30b.newMentionsCount = 0; P._sync(st31, force=True)
check("deleted message dropped from pending", "0:-300" not in P._pend or P._pend["0:-300"]["m"] == [])
check("pending persisted", "pending" in store or P._pend_dirty)

# media-only mention
DB[-300][70] = row(70, text="")
c30c = Chat(guid=32, did=-300, mentions=1); STATE["frag"] = c30c
real_deser = classes["org.telegram.tgnet.TLRPC$Message"].TLdeserialize
classes["org.telegram.tgnet.TLRPC$Message"].TLdeserialize = lambda d, a, b: (lambda m: (setattr(m, "media", types.SimpleNamespace(getClass=lambda: types.SimpleNamespace(getSimpleName=lambda: "TL_messageMediaPhoto"))), m)[1])(real_deser(d, a, b))
P._on_loaded(0, args(did=-300, guid=32, load_type=3, first=65))
classes["org.telegram.tgnet.TLRPC$Message"].TLdeserialize = real_deser
check("media-only mention shows [媒体]", P._pend["0:-300"]["m"][-1][3] == "[媒体]")

# ---- client scrolls back to first unread after we reached the bottom
c3 = Chat(guid=50, did=-500)
state3 = {"n": 0}
real3 = c3.scrollToLastMessage
def sl3(a, b):
    real3(a, b); state3["n"] += 1
c3.scrollToLastMessage = sl3
orig_bottom = P._at_bottom
seq3 = iter([(False, "start"), (True, "b"), (False, "moved"), (True, "b"), (True, "b"), (True, "b")])
P._at_bottom = lambda ch: next(seq3, (True, "b")) if ch is c3 else orig_bottom(ch)
orig_screen = P._screen
P._screen = lambda ch: {7: 300} if ch is c3 else orig_screen(ch)   # 客户端滚回了第一条未读
STATE["frag"] = c3
P._on_loaded(0, args(did=-500, guid=50, unread=21, first=7, load_type=3))
P._at_bottom = orig_bottom
check("client moved back to its first unread after bottom -> jumped again", state3["n"] == 2)
check("logged the move-away", any("moved away from bottom" in l for l in P._logs))
# 0.5.2：离开底部但不是客户端滚回原位（回应动画、布局变化）-> 不再跳，并结束观察
c3b = Chat(guid=51, did=-500); state3b = {"n": 0}; real3b = c3b.scrollToLastMessage
c3b.scrollToLastMessage = lambda a, b: (real3b(a, b), state3b.__setitem__("n", state3b["n"] + 1))
seq3b = iter([(False, "start"), (True, "b"), (False, "moved"), (False, "moved"), (False, "moved"), (False, "moved")])
P._at_bottom = lambda ch: next(seq3b, (False, "x")) if ch is c3b else orig_bottom(ch)
P._screen = lambda ch: {} if ch is c3b else orig_screen(ch)
STATE["frag"] = c3b
P._on_loaded(0, args(did=-500, guid=51, unread=21, first=7, load_type=3))
P._at_bottom = orig_bottom; P._screen = orig_screen
check("0.5.2 left bottom by a layout change (not client scroll back) -> no second jump", state3b["n"] == 1
      and any("not by the client's own scroll back: no jump" in l for l in P._logs))

# ---- pinned-bar style: tap bar = go to shown (newest), then next; list button; chip tap / long press
DB[-600] = {80: row(80, text="first @me"), 81: row(81, text="second @me"), 82: row(82, text="third @me")}
c6 = Chat(guid=60, did=-600, mentions=3)
STATE["frag"] = c6
P._on_loaded(0, args(did=-600, guid=60, unread=3, first=79, load_type=3))
st6 = P._chats[60]
check("bar title uses #N like pinned", st6["bar_title"].text.endswith("#3"))
check("bar shows newest", "third" in st6["bar_text"].text)
check("bar has list button", st6.get("bar_list") is not None and st6["bar_list"].parent is st6["bar"])
st6["bar_click"].onClick(None)
check("tap bar -> jump to shown (82)", c6.scrolled[-1][:2] == ("msg", 82))
check("then bar shows next (81) and #2", "second" in st6["bar_text"].text and st6["bar_title"].text.endswith("#2"))
DIALOGS.clear(); st6["list_click"].onClick(None)
check("list button opens the window", DIALOGS and DIALOGS[-1].items and len(DIALOGS[-1].items) == 2)
c6.topPanelLayout.visible[id(c6.pinnedMessageView)] = True; st6["last"] = None; P._refresh(st6)
st6["chip_click"].onClick(None)
check("chip tap -> newest remaining (81)", c6.scrolled[-1][:2] == ("msg", 81))
DIALOGS.clear(); st6["chip_long"].onLongClick(None)
check("chip long press -> window", len(DIALOGS) == 1)

# ---- @ already on screen after reaching bottom is not kept
DB[-800] = {90: row(90, text="old @"), 91: row(91, text="on screen @")}
class Cell:
    def __init__(self, mid, top, bottom): self.mo = MO(mid); self.t = top; self.b = bottom
    def getMessageObject(self): return self.mo
    def getTop(self): return self.t
    def getBottom(self): return self.b
    def getHeight(self): return self.b - self.t
    def getTranslationY(self): return getattr(self, "ty", 0.0)
c10 = Chat(guid=80, did=-800, mentions=2)
cells = [Cell(91, 900, 1000), Cell(92, 1000, 1100)]
c10.listv.getHeight = lambda: 1200; c10.listv.getPaddingBottom = lambda: 0
c10.listv.getChildCount = lambda: len(cells); c10.listv.getChildAt = lambda k: cells[k]
c10.chatListViewPaddingTop = 100.0
pre10 = list(cells); cells[:] = [Cell(50, 300, 400)]   # 到底前：客户端停在首条未读
_r10 = c10.scrollToLastMessage
c10.scrollToLastMessage = lambda a, b: (_r10(a, b), cells.__setitem__(slice(None), pre10))
STATE["frag"] = c10
P._on_loaded(0, args(did=-800, guid=80, unread=5, first=50, load_type=3))
for k in range(6):
    if 80 in P._chats: P._jump(P._chats[80], "j0050", k)
pm = [r[0] for r in P._pend.get(P._key(P._chats[80]), {"m": []})["m"]]
check("@ visible after reaching bottom is removed, off-screen one kept", pm == [90])
cells[0].b = 90; cells[0].t = 0
# ---- undo ("back") buttons: stack, independent countdown, tap returns
Q = []
ns["run_on_ui_thread"] = lambda f, delay=0: f() if delay == 0 else Q.append((delay, f))
def drain(max_delay=999999, rounds=30):
    for _ in range(rounds):
        todo = [x for x in Q if x[0] <= max_delay]
        if not todo: return
        for x in todo: Q.remove(x); x[1]()
DB[-900] = {}
c11 = Chat(guid=90, did=-900); fv = Group(); c11.getFragmentView = lambda: fv
cells11 = [Cell(50, 200, 300)]
def _scroll11(a, b):
    c11.scrolled.append(("last", a, b)); c11.forwardEndReached = [True]; c11.first = 0
    cells11[:] = [Cell(60, 200, 300)]
c11.scrollToLastMessage = _scroll11
c11.listv.getHeight = lambda: 1200; c11.listv.getPaddingBottom = lambda: 0
c11.listv.getChildCount = lambda: len(cells11); c11.listv.getChildAt = lambda k: cells11[k]
STATE["frag"] = c11
store["undo_sec"] = "3"
P._on_loaded(0, args(did=-900, guid=90, unread=5, first=50, load_type=3))
drain(max_delay=800, rounds=3)
st11 = P._chats[90]
btns = st11.get("undo_btns") or []
check("undo button added after reaching bottom", len(btns) == 1 and btns[0]["u"] == {"kind": "unread", "mid": 50})
check("undo box sits in the chat view", st11.get("undo_box") is not None and st11["undo_box"].parent is fv)
check("button text has countdown", "3s" in btns[0]["view"].text and P._t("u_unread") in btns[0]["view"].text)
# second jump (back from background) stacks a new button on top
cells11[:] = [Cell(50, 200, 300)]
st11["undo_next"] = {"kind": "resume", "mid": 0}; st11["ok_at"] = 0; st11["user_scrolled"] = False
c11.forwardEndReached = [False]; c11.first = 20
P._jump(st11, "j005a", 0); drain(max_delay=800, rounds=3)
btns = st11["undo_btns"]
check("second jump stacks a second button", len(btns) == 2 and st11["undo_box"].children[0] is btns[1]["view"])
check("resume button returns to top message on screen", btns[1]["u"] == {"kind": "resume", "mid": 50})
first_left = btns[0]["left"]
c11.scrolled.clear(); btns[1]["click"].onClick(None)
check("tap -> scrollToMessageId to saved position with native highlight", c11.scrolled and c11.scrolled[-1][:4] == ("msg", 50, 0, True))
check("tapped button removed, other stays with its own countdown", len(st11["undo_btns"]) == 1 and st11["undo_btns"][0]["left"] == first_left)
check("undo stops retries", st11.get("user_scrolled") is True)
drain()
check("countdown ends -> button and box removed", not st11.get("undo_btns") and st11.get("undo_box") is None and fv.children == [])
store["undo"] = False
c12 = Chat(guid=91, did=-900); fv2 = Group(); c12.getFragmentView = lambda: fv2
c12.listv.getHeight = lambda: 1200; c12.listv.getPaddingBottom = lambda: 0
c12.listv.getChildCount = lambda: len(cells11); c12.listv.getChildAt = lambda k: cells11[k]
STATE["frag"] = c12
P._on_loaded(0, args(did=-900, guid=91, unread=5, first=50, load_type=3)); drain()
store["undo"] = True
c13 = Chat(guid=92, did=-900); c13.forwardEndReached = [True]; c13.first = 0
c13.listv.getHeight = lambda: 1200; c13.listv.getPaddingBottom = lambda: 0
c13.listv.getChildCount = lambda: 1; c13.listv.getChildAt = lambda k: Cell(70, 200, 300)
STATE["frag"] = c13
P._on_loaded(0, args(did=-900, guid=93 - 1, unread=2, first=70, load_type=3)); drain()
check("already at bottom (plugin moved nothing) -> no undo button", not P._chats[92].get("undo_btns"))
c14 = Chat(guid=94, did=-900)
c14.listv.getHeight = lambda: 1200; c14.listv.getPaddingBottom = lambda: 0
c14.listv.getChildCount = lambda: 1; c14.listv.getChildAt = lambda k: Cell(71, 200, 300)
STATE["frag"] = c14
P._on_loaded(0, args(did=-900, guid=94, unread=2, first=71, load_type=3)); drain()
check("original message still on screen at bottom -> no undo button", not P._chats[94].get("undo_btns"))
# client already scrolling to bottom by itself (postponed queue) -> plugin sends nothing -> no button
c15 = Chat(guid=95, did=-900); c15.postponedScrollToLastMessageQueryIndex = 3
cells15 = [Cell(80, 200, 300)]
c15.listv.getHeight = lambda: 1200; c15.listv.getPaddingBottom = lambda: 0
c15.listv.getChildCount = lambda: len(cells15); c15.listv.getChildAt = lambda k: cells15[k]
def _arrive15():
    c15.postponedScrollToLastMessageQueryIndex = 0; c15.forwardEndReached = [True]; c15.first = 0; cells15[:] = [Cell(81, 200, 300)]
STATE["frag"] = c15
P._on_loaded(0, args(did=-900, guid=95, unread=2, first=80, load_type=3))
Q.append((400, _arrive15)); drain()
check("client scrolled to bottom by itself -> no undo button", not P._chats[95].get("undo_btns") and not any(x[0] == "last" for x in c15.scrolled))
check("log says client reached bottom by itself", any("client reached bottom by itself" in l for l in P._logs))
# user touches the list between plugin request and bottom -> no button
c16 = Chat(guid=96, did=-900)
cells16 = [Cell(85, 200, 300)]
c16.listv.getHeight = lambda: 1200; c16.listv.getPaddingBottom = lambda: 0
c16.listv.getChildCount = lambda: len(cells16); c16.listv.getChildAt = lambda k: cells16[k]
def _scroll16(a, b):
    c16.scrolled.append(("last", a, b)); P._chats[96]["user_scrolled"] = True
    c16.forwardEndReached = [True]; c16.first = 0; cells16[:] = [Cell(86, 200, 300)]
c16.scrollToLastMessage = _scroll16
STATE["frag"] = c16
P._on_loaded(0, args(did=-900, guid=96, unread=2, first=85, load_type=3)); drain()
check("touched list before jump finished -> no undo button", not P._chats[96].get("undo_btns"))
check("log says you touched the list", any("you touched the list" in l for l in P._logs))
# plugin moved it, first unread was not on the old screen -> button goes back to old top as 'pos'
c17 = Chat(guid=97, did=-900)
cells17 = [Cell(40, 200, 300), Cell(41, 300, 400)]
c17.listv.getHeight = lambda: 1200; c17.listv.getPaddingBottom = lambda: 0
c17.listv.getChildCount = lambda: len(cells17); c17.listv.getChildAt = lambda k: cells17[k]
def _scroll17(a, b):
    c17.scrolled.append(("last", a, b)); c17.forwardEndReached = [True]; c17.first = 0; cells17[:] = [Cell(99, 200, 300)]
c17.scrollToLastMessage = _scroll17
STATE["frag"] = c17
store["undo"] = True
P._on_loaded(0, args(did=-900, guid=97, unread=9, first=90, load_type=3)); drain(max_delay=800, rounds=3)
b17 = P._chats[97].get("undo_btns") or []
check("first unread off screen at bottom -> button back to first unread", len(b17) == 1 and b17[0]["u"] == {"kind": "unread", "mid": 90})
check("undo log lists the reasons", any("plugin sent scroll request" in l for l in P._logs))
# stale (fading-out) views from the old position must not count as on screen
c18 = Chat(guid=98, did=-900)
cells18 = [Cell(300, 200, 300)]
c18.listv.getHeight = lambda: 1200; c18.listv.getPaddingBottom = lambda: 0
c18.listv.getChildCount = lambda: len(cells18); c18.listv.getChildAt = lambda k: cells18[k]
def _scroll18(a, b):
    c18.scrolled.append(("last", a, b)); c18.forwardEndReached = [True]; c18.first = 0
    old = Cell(300, 250, 350); old.stale = True
    cells18[:] = [old, Cell(399, 500, 600)]
c18.scrollToLastMessage = _scroll18
STATE["frag"] = c18
P._on_loaded(0, args(did=-900, guid=98, unread=99, first=300, load_type=3)); drain(max_delay=1000, rounds=2)
check("decision waits while scroll animation runs", not P._chats[98].get("undo_btns") and P._chats[98].get("undo_snap"))
cells18[:] = [Cell(399, 500, 600)]; drain(max_delay=800, rounds=3)
b18 = P._chats[98].get("undo_btns") or []
check("stale fading view of first unread ignored -> button back to unread", len(b18) == 1 and b18[0]["u"] == {"kind": "unread", "mid": 300})
# few unread: first unread still visible at bottom -> no button
c19 = Chat(guid=99, did=-900)
cells19 = [Cell(500, 200, 300), Cell(501, 300, 400)]
c19.listv.getHeight = lambda: 1200; c19.listv.getPaddingBottom = lambda: 0
c19.listv.getChildCount = lambda: len(cells19); c19.listv.getChildAt = lambda k: cells19[k]
def _scroll19(a, b):
    c19.scrolled.append(("last", a, b)); c19.forwardEndReached = [True]; c19.first = 0
    cells19[:] = [Cell(500, 100, 200), Cell(501, 200, 300), Cell(502, 300, 400)]
c19.scrollToLastMessage = _scroll19
STATE["frag"] = c19
P._on_loaded(0, args(did=-900, guid=99, unread=3, first=501, load_type=3)); drain(max_delay=800, rounds=3)
check("first unread still visible at bottom -> no button", not P._chats[99].get("undo_btns"))
check("every log title line carries the version", all((" v" + ns["__version__"] + " ") in l for l in P._logs[-20:] if "├" not in l and "└" not in l))
store["undo"] = False
check("undo switch off -> no button", not P._chats[91].get("undo_btns") and fv2.children == [])
store.pop("undo"); store.pop("undo_sec")
ns["run_on_ui_thread"] = lambda f, delay=0: f()
# ---- topics
DB[-700] = {}
c7 = Chat(guid=70, did=-700, thread=True); c7.isTopic = True; c7.getTopicId = lambda: 5
c7.startLoadFromMessageIdSaved = 5
STATE["frag"] = c7
P._on_loaded(0, args(did=-700, guid=70, unread=4, first=9, load_type=3))
check("topic opened at its first message (id = topic id) -> still jumps", c7.scrolled and c7.scrolled[0][0] == "last")
c8 = Chat(guid=71, did=-700, thread=True); c8.isTopic = True; c8.getTopicId = lambda: 5
c8.startLoadFromMessageIdSaved = 77
STATE["frag"] = c8
P._on_loaded(0, args(did=-700, guid=71, unread=4, first=9, load_type=3))
check("topic opened at another message, default -> jumps", c8.scrolled and c8.scrolled[0][0] == "last")
c9 = Chat(guid=72, did=-700, thread=True); c9.isTopic = False
STATE["frag"] = c9
P._on_loaded(0, args(did=-700, guid=72, unread=4, first=9, load_type=3))
check("group reply thread (not channel comments) -> skip", c9.scrolled == [] and any("skip jump: reply thread" in l for l in P._logs))
calls.clear(); c7.newMentionsCount = 1; P._sync(P._chats[70], force=True, cross=True)
sqls = [a[0] for n, a in calls if n == "sql"]
check("topic reads messages_topics with topic_id", sqls and "messages_topics" in sqls[0] and "topic_id = 5" in sqls[0])
check("topic pending key has topic id", P._key(P._chats[70]) == "0:-700:5")
calls.clear()
P._on_new_messages(0, (-700, JList([types.SimpleNamespace(messageOwner=types.SimpleNamespace(mentioned=False))])))
check("new messages without @ -> no database read", not any(n == "sql" for n, a in calls))

# ---- background -> foreground
c2 = Chat(guid=40, did=-400); c2.forwardEndReached = [True]; c2.first = 0
STATE["frag"] = c2
P._on_loaded(0, args(did=-400, guid=40, unread=0, first=0))
check("no unread -> no jump on open", c2.scrolled == [])
DIALOGS_DICT[-400] = types.SimpleNamespace(unread_count=0)
life = APP.cb[0]
store["resume"] = False
life.onActivityStopped(None); DIALOGS_DICT[-400].unread_count = 7; c2.forwardEndReached = [False]; c2.first = 9
life.onActivityStarted(None)
check("resume switch off -> no jump", c2.scrolled == [])
store["resume"] = True; store["resume_min"] = "10"
life.onActivityStopped(None); DIALOGS_DICT[-400].unread_count = 12
life.onActivityStarted(None)
check("5 new < 10 -> stay", c2.scrolled == [])
store["resume_min"] = "3"
life.onActivityStopped(None); DIALOGS_DICT[-400].unread_count = 16
life.onActivityStarted(None)
check("4 new >= 3 -> jump to bottom", c2.scrolled and c2.scrolled[0] == ("last", True, False))
c2.scrolled.clear(); c2.forwardEndReached = [False]; c2.first = 9
P._chats[40]["jump_at"] = 0   # 冷却另测（0.5.2）
store["resume_min"] = "abc"
life.onActivityStopped(None); c2.messages[:] = [MO(900)]; DIALOGS_DICT[-400].unread_count = 16
c2.messages.insert(0, MO(901)); c2.messages.insert(0, MO(902))
life.onActivityStarted(None)
check("bad number -> treated as 1; loaded new messages counted", c2.scrolled and c2.scrolled[0][0] == "last")
c2.scrolled.clear()
STATE["frag"] = None
life.onActivityStopped(None); life.onActivityStarted(None)
check("not in a chat -> nothing", c2.scrolled == [])
STATE["frag"] = c2
life.onActivityStopped(None); DIALOGS_DICT[-400].unread_count = 30
life.onActivityStarted(None)
check("activity counter balanced", life._n == 1)
store["resume"] = False

# settings
for lang in range(4):
    store["ui_lang"] = lang
    items = P.create_settings()
    subs = [it for it in items if getattr(it, "create_sub_fragment", None)]
    pages = [it.create_sub_fragment() for it in subs]
    check(f"settings lang {lang}: {len(items)} rows, {len(subs)} sub pages", len(items) > 8 and all(pages))
    store["resume"] = True
    check(f"settings lang {lang}: threshold row appears when resume on", any(type(it).__name__ == "Input" for it in P.create_settings()))
    store["resume"] = False
    check(f"settings lang {lang}: sub entries have fixed key", all(getattr(it, "key", "").startswith("act_sub_") for it in subs))
store["ui_lang"] = 0
store["sc_contact"] = False
k1 = [getattr(it, "key", None) for it in P.create_settings() if getattr(it, "create_sub_fragment", None)]
store["sc_contact"] = True
k2 = [getattr(it, "key", None) for it in P.create_settings() if getattr(it, "create_sub_fragment", None)]
check("sub entry key stable when its summary changes", k1 == k2)
check("report text", "Jump To Latest" in P._report())

# numeric inputs: only standard whole numbers in range
store["undo_sec"] = "当即决定基督教"; store["resume_min"] = " 007 "
P._num_clean()
check("load cleans junk undo_sec to default", store["undo_sec"] == "5" and P._undo_sec() == 5)
check("load normalizes ' 007 ' to '7'", store["resume_min"] == "7")
for bad in ["当即决定基督教", "1946", "0", "-3", "1.5", "１２", "", "5s", "+5", "1/2", "½", "3.0", "1e2", "٣", "2,5", "0x5", "1 0"]:
    store["undo_sec"] = bad; n0 = len(calls)
    P._num_changed("undo_sec", bad)
    check(f"undo_sec rejects {bad!r}", store["undo_sec"] == "5" and any(c[0] == "bulletin_err" for c in calls[n0:]))
store["undo_sec"] = "030"; P._num_changed("undo_sec", "030")
check("undo_sec accepts 030 as 30", store["undo_sec"] == "30" and P._undo_sec() == 30)
store["undo_sec"] = "x"; P._num_changed("undo_sec", "x")
check("reject reverts to last valid (30)", store["undo_sec"] == "30")
store["resume_min"] = "51"; P._num_changed("resume_min", "51")
check("resume_min rejects 51 (max 50)", store["resume_min"] == "7")
store["undo_sec"] = "5"; P._num_changed("undo_sec", "5")

store["resume_min"] = "50"; P._num_changed("resume_min", "50")
check("resume_min accepts 50", store["resume_min"] == "50" and P._resume_min() == 50)

# ---- long-press preview of the native position (0.4.0) ----
class LV:
    def __init__(s): s.onItemLongClickListenerExtended = None
    def setOnItemLongClickListener(s, l): s.onItemLongClickListenerExtended = l
class Orig:
    def __init__(s): s.n = []
    def onItemClick(s, *a): s.n.append("click"); return True
    def onMove(s, *a): s.n.append("move")
    def onLongClickRelease(s): s.n.append("rel")
class DCell:
    def __init__(s, did=-100, avatar=False): s.did = did; s.av = avatar
    def isPointInsideAvatar(s, x, y): return s.av
    def isDialogFolder(s): return False
    def isFolderCell(s): return False
    def isBlocked(s): return False
    def getDialogId(s): return s.did
    def getMessageId(s): return 0
    def performHapticFeedback(s, i): pass
class Bundle(dict):
    def putLong(s, k, v): s[k] = v
    def putInt(s, k, v): s[k] = v
PRE = []
class PChat(Chat):
    def __init__(s, args):
        super().__init__(guid=900 + len(PRE), did=-args.get("chat_id", 0) or args.get("user_id", 0)); s.args = args; s.ab = View()
    def getActionBar(s): return s.ab
AB = types.SimpleNamespace(mode=False)
class DA:
    onlySelect = False
    filterTabsView = None
    rightSlidingDialogContainer = None
    def __init__(s): s.viewPages = [types.SimpleNamespace(listView=LV()), types.SimpleNamespace(listView=LV())]
    def getClass(s): return types.SimpleNamespace(getName=lambda: "org.telegram.ui.DialogsActivity")
    def getParentActivity(s): return "act"
    def getParentLayout(s): return types.SimpleNamespace(isInPreviewMode=lambda: False)
    def getActionBar(s): return types.SimpleNamespace(isActionModeShowed=lambda: AB.mode)
    def getMessagesController(s): return types.SimpleNamespace(isForum=lambda d: False, getChat=lambda i: None, checkCanOpenChat=lambda a, f: True)
    def presentFragmentAsPreview(s, f): PRE.append(f); return True
    def finishPreviewFragment(s): PRE.append("fin")
    def getCurrentAccount(s): return 0
da = DA()
origs = [Orig(), Orig()]
for vp, o in zip(da.viewPages, origs): vp.listView.onItemLongClickListenerExtended = o
mt = types.SimpleNamespace(getClass=lambda: types.SimpleNamespace(getName=lambda: "org.telegram.ui.MainTabsActivity"), getDialogsActivity=lambda: da)
classes["org.telegram.ui.LaunchActivity"] = types.SimpleNamespace(instance=types.SimpleNamespace(
    getActionBarLayout=lambda: types.SimpleNamespace(getFragmentStack=lambda: JList([mt]))))
classes["org.telegram.ui.Cells.DialogCell"] = DCell
classes["org.telegram.ui.ChatActivity"] = PChat
classes["android.os.Bundle"] = Bundle
AU.isTablet = lambda: False
check("peek: default mode is 2", P._peek_mode() == 2)
store["peek_mode"] = 0
P._peek_install()
lv0 = da.viewPages[0].listView
w0 = lv0.onItemLongClickListenerExtended
check("peek: both chat lists wrapped (found via MainTabsActivity)", len(P._peeks) == 2 and w0 is not origs[0])
P._peek_install()
check("peek: reinstall does not wrap twice", len(P._peeks) == 2 and w0.orig is origs[0])
r = w0.onItemClick(DCell(-100), 0, 300, 20)
pc = PRE[-1] if PRE else None
check("peek: long-press outside avatar opens client preview", r is True and isinstance(pc, PChat) and pc.args.get("chat_id") == 100 and origs[0].n == [])
check("peek: top bar, pinned panel hidden; nothing drawn by plugin", pc.ab.vis == 8 and pc.pinnedMessageView.vis == 8 and pc.topPanelLayout.vis == 8)
STATE["frag"] = pc
P._on_loaded(0, args(did=-100, guid=pc.guid, unread=5, first=40))
check("peek: plugin does not jump or track inside the preview", pc.scrolled == [] and pc.guid not in P._chats)
check("peek: log records native load with version", any(f"v{VER} [PEEK] #p" in l and "peek: client loaded messages" in l for l in P._logs))
w0.onMove(0, -200)
check("peek: dragging does not expand the preview", origs[0].n == [])
w0.onLongClickRelease()
check("peek: release closes preview", PRE[-1] == "fin" and w0.open is None and origs[0].n == [])
r = w0.onItemClick(DCell(-100, avatar=True), 0, 10, 10)
check("peek: avatar long-press goes to native preview handler", origs[0].n == ["click"] and not isinstance(PRE[-1], PChat))
AB.mode = True; n = len(PRE)
w0.onItemClick(DCell(-100), 0, 300, 20)
check("peek: in selection mode long-press behaves natively", origs[0].n == ["click", "click"] and len(PRE) == n)
AB.mode = False
w0.onLongClickRelease()
check("peek: release without our preview passes through", origs[0].n[-1] == "rel")
store["peek"] = False
w0.onItemClick(DCell(-100), 0, 300, 20)
check("peek: switch off -> native long-press", origs[0].n[-1] == "click")
P._peek_install()
check("peek: switch off restores original listeners", lv0.onItemLongClickListenerExtended is origs[0] and not P._peeks)
store["peek"] = True
P._peek_install()
check("peek: switch on again wraps again", len(P._peeks) == 2)
_rot = ns["run_on_ui_thread"]; DEFER = []
ns["run_on_ui_thread"] = lambda f, d=0: DEFER.append(f) if d == 500 else f()
store["peek_mode"] = 1
P._peek_install()
check("mode 2: row wrappers removed, long-press native again", not P._peeks and lv0.onItemLongClickListenerExtended is origs[0])
pv = Chat(guid=950, did=-100); pv.isInPreviewMode = lambda: True; STATE["frag"] = pv
P._on_loaded(0, args(did=-100, guid=950, unread=5, first=40))
check("mode 2: native avatar preview -> no jump, not tracked, watch scheduled", DEFER and pv.scrolled == [] and 950 not in P._chats and any("mode 2" in l for l in P._logs))
P._on_loaded(0, args(did=-100, guid=950, unread=5, first=40))
check("mode 2: later loads of that page (e.g. expanded) still ignored", pv.scrolled == [] and 950 not in P._chats)
check("mode 2: settings list the 'expanded preview' origin", "preview" in P._origins())
pv.getParentLayout = lambda: "layout"
pv.isInPreviewMode = lambda: False
P._pv_watch(pv, (0, -100, 2, 950, 0, 5, 40), 1)
check("mode 2: expanded preview, option on -> jumps", pv.scrolled and pv.scrolled[0][0] == "last" and any("opened from: preview" in l for l in P._logs))
store["from_preview"] = False
pv3 = Chat(guid=952, did=-100); pv3.isInPreviewMode = lambda: True; STATE["frag"] = pv3
P._on_loaded(0, args(did=-100, guid=952, unread=5, first=40))
pv3.isInPreviewMode = lambda: False; pv3.getParentLayout = lambda: "layout"
P._pv_watch(pv3, (0, -100, 2, 952, 0, 5, 40), 1)
check("mode 2: expanded preview, option off -> stays", pv3.scrolled == [] and any("opened from preview, option off" in l for l in P._logs))
store.pop("from_preview")
pv4 = Chat(guid=953, did=-100); pv4.isInPreviewMode = lambda: True; STATE["frag"] = pv4
P._on_loaded(0, args(did=-100, guid=953, unread=5, first=40))
pv4.getParentLayout = lambda: None
P._pv_watch(pv4, (0, -100, 2, 953, 0, 5, 40), 1)
check("mode 2: closed preview stops watching, no jump", pv4.scrolled == [] and 953 not in P._pv_skip)
store["peek_mode"] = 0
pv2 = Chat(guid=951, did=-100); pv2.isInPreviewMode = lambda: True; STATE["frag"] = pv2
P._on_loaded(0, args(did=-100, guid=951, unread=5, first=40))
check("mode 1: native avatar preview keeps old behaviour (jumps)", pv2.scrolled and pv2.scrolled[0][0] == "last")
check("mode 1: no preview origin in settings", "preview" not in P._origins())
ns["run_on_ui_thread"] = _rot
kk = [getattr(i, "key", None) for i in P.create_settings()]
check("settings: mode selector shown under the switch", kk.index("peek_mode") == kk.index("peek") + 1)
store["peek"] = False
check("settings: selector hidden when switch off", "peek_mode" not in [getattr(i, "key", None) for i in P.create_settings()])
store["peek"] = True
P._peek_install()
check("peek: settings has its own switch under developer", any(getattr(i, "key", None) == "peek" for i in P.create_settings()))

# 0.5.0: exceptions, records, status menu, log format, anonymize, switch reload
import re as _re
check("0.5.0: chat menu item added", any(getattr(m, "item_id", "") == "jump_to_latest_status" for m in MENU))
check("0.5.0: log headline has ms, version and module", bool(_re.match(r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d\.\d{3} \w+\s+v" + _re.escape(VER) + r" \[[A-Z]+\] ", P._logs[-1] if not P._is_cont(P._logs[-1]) else P._log_entries()[-1][0])))
P._exc_set("0:-100", True, "G", "group")
c = open_chat(guid=601, did=-100, unread=5, first=40)
check("0.5.0: exception chat does not jump", c.scrolled == [] and P._chats[601]["dec"][0] == "exception" and any("skip jump: exception" in l for l in P._logs))
nrec = len(P._recs)
P._exc_set("0:-100", False)
check("0.5.0: removing exception clears switch value", store.get("xj_0:-100") is False and "0:-100" not in P._exc)
c = open_chat(guid=602, did=-100, unread=5, first=40)
check("0.5.0: jump adds a plugin record", len(P._recs) == nrec + 1 and P._recs[-1][2] == -100 and P._recs[-1][5] == "open" and P._recs[-1][3] == "G")
rp = P._rec_page()
check("0.5.0: record page lists records and a clear button", any(getattr(i, "text", "") == "G" for i in rp) and any(getattr(i, "red", False) for i in rp))
P._idx = None
ep = P._exc_page()
check("0.5.0: exception page has search and candidates", any(type(i).__name__ == "Input" for i in ep) and sum(1 for i in ep if type(i).__name__ == "Switch") == 4)
_pg = object(); STATE["frag"] = _pg
ep = P._exc_page(); _inp = next(i for i in ep if type(i).__name__ == "Input")
P.set_setting("exc_q", "alice"); _inp.on_change("alice")
ep = P._exc_page(); check("0.5.0: search filters candidates", [i.text for i in ep if type(i).__name__ == "Switch"] == ["Alice"])
P._tq_clear("exc_q", "test")
P._exc_set("0:5", True, "Alice", "pm")
ep = P._exc_page(); check("0.5.0: selected section first, candidate removed", [i.text for i in ep if type(i).__name__ == "Switch"][0] == "Alice" and sum(1 for i in ep if type(i).__name__ == "Switch") == 4)
DIALOGS.clear()
STATE["frag"] = c
P._on_status({"dialog_id": -100, "account": 0})
check("0.5.0: status dialog explains last decision", DIALOGS and "G" not in DIALOGS[-1].title and P._t("st_jumped") in DIALOGS[-1].msg and "pos" in DIALOGS[-1].btn)
DIALOGS[-1].btn["pos"][1]()
check("0.5.0: status button adds exception", "0:-100" in P._exc)
P._exc_clear(); check("0.5.0: clear all exceptions", P._exc == {} and store.get("xj_0:5") is False and store.get("exc_jump") == {})
store["exc_jump"] = {"bad": 1, "0:7": ["N", "pm"], "0:8": "x", 5: None}
check("0.5.0: corrupt exception data is cleaned", P._load_exc() == {"0:7": ["N", "pm"], "0:8": ["x", ""]})
store["jump_records"] = [[1, 0, 5, "A", "pm", "open", ""], "junk", [None]]
check("0.5.0: corrupt records are cleaned", len(P._load_recs()) == 1)
a = P._anon_text("did=-1001234567890 user=123456789 mid=12345 @someuser")
check("0.5.0: anonymize ids and usernames, keep message ids", "1001234567890" not in a and "123456789" not in a and "mid=12345" in a and "someuser" not in a and a == P._anon_text("did=-1001234567890 user=123456789 mid=12345 @someuser"))
P._log("INFO", "#j0002 open did=-1001234567890 @someuser")
check("0.5.0: report is anonymized", "1001234567890" not in P._report() and "someuser" not in P._report())
P._log("WARN", "#j0001 test warn", ["a", "b"])
lp = P._log_page()
check("0.5.0: log page grouped with counts", type(lp[0]).__name__ == "Header" and "1" in lp[0].text and any(getattr(i, "subtext", "") == "b" for i in lp))
P._exteraless = True; rv = store.get("ui_rev"); P._reload_sw(); check("0.5.0: switch reload skipped on exteraless", store.get("ui_rev") == rv)
P._exteraless = False; P._reload_sw(); check("0.5.0: switch reload on other clients", store.get("ui_rev") != rv)
# limits
check("limits: chat cap 12, log line cap, pending cap", ns["_CHATS_MAX"] == 50 and len(P._logs[-1]) <= 600)
P._log("DEBUG", "x" * 5000); check("limits: long log line truncated", len(P._logs[-1]) <= 600)
_bk = dict(P._pend); P._pend.clear()
for k in range(20): P._pend["0:%d" % (k + 1)] = {"m": [[i, "m", "n", "b", 0] for i in range(200)], "x": 0}
P._pend_changed(); check("limits: pending total <= 3000", sum(len(p["m"]) for p in P._pend.values()) <= 3000 and "0:20" in P._pend)
P._pend.clear(); P._pend.update(_bk)
# ---- 0.5.1: long message from its start (long_top)
import heapq as _hq
_clk = {"t": 0, "n": 0}; LQ = []
def _sched(f, delay=0):
    _clk["n"] += 1; _hq.heappush(LQ, (_clk["t"] + int(delay or 0), _clk["n"], f))
def lt_q(): return [x for x in LQ if getattr(x[2], "__name__", "") != "_flush_log"]
def ldrain(limit=10 ** 9):
    while LQ and LQ[0][0] <= limit:
        t, _, f = _hq.heappop(LQ); _clk["t"] = max(_clk["t"], t); f()
_old_rut = ns["run_on_ui_thread"]; ns["run_on_ui_thread"] = _sched
class LMO:
    def __init__(s, mid, gid=0, sp=False): s.mid, s.gid, s.sp = mid, gid, sp
    def getId(s): return s.mid
    def getGroupId(s): return s.gid
    def isSponsored(s): return s.sp
class LCell:
    def __init__(s, top, bottom): s.t, s.b = top, bottom
    def getTop(s): return s.t
    def getBottom(s): return s.b
    def getTranslationY(s): return 0.0
FVP = []
def lt_chat(guid, msgs, cells, pad=300, lvh=2000, lvpb=100):
    c = Chat(guid=guid, did=-900)
    c.messages = JList(msgs); c.chatListViewPaddingTop = float(pad)
    c.getChatListViewPadding = lambda: float(pad)
    c.chatAdapter = types.SimpleNamespace(messagesStartRow=1)
    c.forwardEndReached = [True]; c.first = 0
    c.chatLayoutManager = types.SimpleNamespace(findFirstVisibleItemPosition=lambda: c.first,
                                                findViewByPosition=lambda p: (FVP.append(p), cells.get(p))[1])
    c.sc = []
    c.listv.scrollBy = lambda x, y: c.sc.append(y)
    c.listv.getHeight = lambda: lvh; c.listv.getPaddingBottom = lambda: lvpb; c.listv.getPaddingTop = lambda: 0
    def _no_iter(*a): raise AssertionError("must not iterate children")
    c.listv.getChildAt = _no_iter
    return c
def lt_run(c, guid):
    st = {"chat": c}; P._chats[guid] = st
    FVP.clear(); P._lt_plan(st, "j%04x" % guid); ldrain(_clk["t"] + 100)
    return st
M = int(AU.dp(8))   # mock dp(x) = 3x
c = lt_chat(701, [LMO(10), LMO(9)], {1: LCell(1200, 1900)})
lt_run(c, 701); ldrain()
check("0.5.1 long_top: message fits -> no scroll", c.sc == [] and any("long_top check: fits" in l for l in P._logs))
c = lt_chat(702, [LMO(10), LMO(9)], {1: LCell(-500, 1900)})
lt_run(c, 702)
check("0.5.1 long_top: tall message -> one scrollBy with top below bars + dp(8)", c.sc == [-500 - (300 + M)])
check("0.5.1 long_top: O(1) lookup, only the newest position", FVP == [1])
check("0.5.1 long_top: log has heights and offsets in JUMP module with version",
      any(f"v{VER} [JUMP]" in l and "scrollBy dy=%d" % (-500 - 300 - M) in l for l in P._logs)
      and any("height=2400" in l and "visible height=1600" in l for l in P._logs) and any("chatListViewPaddingTop=300" in l for l in P._logs))
ldrain()
check("0.5.1 long_top: re-check at 300 ms, height unchanged -> nothing more", c.sc == [-500 - 300 - M])
c = lt_chat(703, [LMO(10), LMO(9)], {1: LCell(-500, 1900)})
lt_run(c, 703)
c.chatLayoutManager.findViewByPosition(1).t = -900   # media above grew by 400 (cell taller)
ldrain()
check("0.5.1 long_top: re-check, height changed -> scroll again for the new top", c.sc == [-500 - 300 - M, -900 - 300 - M])
c = lt_chat(704, [LMO(12, 7), LMO(11, 7), LMO(10, 7), LMO(9)], {1: LCell(1000, 1900), 2: LCell(-200, 1000), 3: LCell(-1400, -200), 4: LCell(-2000, -1400)})
lt_run(c, 704); ldrain()
check("0.5.1 long_top: album -> whole group, topmost cell", c.sc == [-1400 - 300 - M] and any("cells=3" in l for l in P._logs))
check("0.5.1 long_top: album lookup bounded to its siblings", sorted(set(FVP)) == [1, 2, 3])
c = lt_chat(705, [LMO(12, 7), LMO(11, 7), LMO(9)], {1: LCell(1300, 1900), 2: LCell(700, 1300)})
lt_run(c, 705); ldrain()
check("0.5.1 long_top: short album fits -> no scroll", c.sc == [])
c = lt_chat(706, [LMO(99, sp=True), LMO(10)], {1: LCell(1500, 1900), 2: LCell(-600, 1500)})
lt_run(c, 706); ldrain()
check("0.5.1 long_top: sponsored skipped like scrollToLastMessage(skipSponsored)", c.sc == [-600 - 300 - M])
c = lt_chat(707, [LMO(10)], {1: LCell(400, 3000)}, pad=300, lvh=2000)
lt_run(c, 707); ldrain()
check("0.5.1 long_top: tall but top already visible -> no scroll", c.sc == [])
c = lt_chat(708, [LMO(10)], {})
lt_run(c, 708); ldrain()
check("0.5.1 long_top: cell never laid out -> gives up quietly after the one re-check",
      c.sc == [] and any("long_top: gave up (newest cell not laid out)" in l for l in P._logs) and not lt_q())
cells9 = {}
c = lt_chat(709, [LMO(10)], cells9)
lt_run(c, 709); cells9[1] = LCell(-300, 1900); ldrain()
check("0.5.1 long_top: not laid out first, laid out at re-check -> scrolls once", c.sc == [-300 - 300 - M])
c = lt_chat(710, [LMO(10)], {1: LCell(-500, 1900)})
st = lt_run(c, 710)
check("0.5.1 long_top: exactly one re-check scheduled, no polling", len(lt_q()) == 1)
st["user_scrolled"] = True; ldrain()
check("0.5.1 long_top: user touched before re-check -> re-check does nothing", c.sc == [-500 - 300 - M] and not lt_q())
# ---- 0.5.7: chatAdapter private on exteraGram / AyuGram -> get_private_field fallback, one WARN at most
class PrivAdChat(Chat):
    @property
    def chatAdapter(s): raise AttributeError("private field")
    @chatAdapter.setter
    def chatAdapter(s, v): pass
_g = P._lt_measure.__func__.__globals__; _gpf = _g["get_private_field"]
_g["get_private_field"] = lambda o, n: (o._priv_ad if n == "chatAdapter" and hasattr(o, "_priv_ad") else _gpf(o, n))
def lt_priv(guid, cells, ad):
    c0 = lt_chat(guid, [LMO(10), LMO(9)], cells); c = PrivAdChat(guid=guid, did=-900)
    for k, v in vars(c0).items():
        if k != "chatAdapter": setattr(c, k, v)
    if ad is not None: c._priv_ad = ad
    return c
_cap = []; _olog = P._log
P._log = lambda lv, msg, *a, **k: (_cap.append((lv, msg)), _olog(lv, msg, *a, **k))[1]
c = lt_priv(720, {1: LCell(-500, 1900)}, types.SimpleNamespace(messagesStartRow=1))
lt_run(c, 720); ldrain()
check("0.5.7 long_top: private chatAdapter read via get_private_field -> scrolls", c.sc == [-500 - 300 - M])
check("0.5.7 long_top: private chatAdapter -> no WARN/ERROR", not any(lv in ("WARN", "ERROR") for lv, _ in _cap))
_cap.clear()
for g in (721, 722, 723):
    c = lt_priv(g, {1: LCell(-500, 1900)}, None); lt_run(c, g); ldrain()
check("0.5.7 long_top: adapter unreadable -> no scroll, no ERROR", c.sc == [] and not any(lv == "ERROR" for lv, _ in _cap))
check("0.5.7 long_top: adapter unreadable -> one WARN for three chats", sum("chatAdapter not readable" in m for _, m in _cap) == 1)
P._log = _olog
_g["get_private_field"] = _gpf
store["long_top"] = False
c = lt_chat(711, [LMO(10)], {1: LCell(-500, 1900)})
lt_run(c, 711); ldrain()
check("0.5.1 long_top: setting off -> nothing scheduled, no scroll", c.sc == [] and FVP == [] and not lt_q())
store["long_top"] = True
c = lt_chat(712, [LMO(10)], {1: LCell(-500, 1900)})
def _boom(p): raise RuntimeError("boom")
c.chatLayoutManager.findViewByPosition = _boom
nlog = len(P._logs)
try:
    lt_run(c, 712); ldrain(); raised = False
except Exception:
    raised = True
errl = [l for e in P._log_entries() if "long_top: RuntimeError: boom" in e[0] for l in e]
check("0.5.1 long_top: exception caught and logged under JUMP, no crash", not raised and c.sc == [] and any("[JUMP]" in l and "long_top: RuntimeError: boom" in l for l in errl))
P._logs[:] = [l for l in P._logs if l not in errl]
# integration: plugin's own jump vs skipped jump
c = lt_chat(713, [LMO(10)], {1: LCell(-500, 1900)}); c.forwardEndReached = [False]; c.first = 20
STATE["frag"] = c
P._on_loaded(0, args(did=-900, guid=713, unread=5, first=10, load_type=3)); ldrain()
check("0.5.1 long_top: after the plugin's own scrollToLastMessage -> corrected once", c.scrolled[:1] == [("last", True, False)] and c.sc == [-500 - 300 - M])
P._exc_set("0:-901", True, "X", "group")
c = lt_chat(714, [LMO(10)], {1: LCell(-500, 1900)}); c.did = -901; c.forwardEndReached = [False]; c.first = 20
STATE["frag"] = c
P._on_loaded(0, args(did=-901, guid=714, unread=5, first=10, load_type=3)); ldrain()
check("0.5.1 long_top: skipped jump (exception) -> untouched", c.scrolled == [] and c.sc == [] and "lt_seq" not in P._chats[714])
P._exc_set("0:-901", False)
c = lt_chat(715, [LMO(10)], {1: LCell(-500, 1900)})
STATE["frag"] = c
P._on_loaded(0, args(did=-900, guid=715, unread=0, first=0, load_type=2)); ldrain()
check("0.5.1 long_top: no-unread open (plugin does not jump) -> untouched", c.scrolled == [] and c.sc == [])
items = P.create_settings()
lt = [i for i in items if getattr(i, "key", None) == "long_top"]
hj = [k for k, i in enumerate(items) if getattr(i, "text", None) == P._t("h_jump")]
hb = [k for k, i in enumerate(items) if getattr(i, "text", None) == P._t("h_bar")]
check("0.5.1 long_top: switch under 「到最新消息」, default on", len(lt) == 1 and lt[0].default is True and hj and hb and hj[0] < items.index(lt[0]) < hb[0])
check("0.5.1 long_top: titles and subtitles in zh/en/ru/fa", all(ns["_T"][l].get("long_top") and ns["_T"][l].get("long_top_sub") for l in ("zh", "en", "ru", "fa")) and ns["_T"]["zh"]["long_top"] == "长消息从开头显示")
src = open(PLUG, encoding="utf-8").read()
check("0.5.1: no screenshot / bitmap capture APIs", not any(x in src for x in ("PixelCopy", "drawToBitmap", "getDrawingCache", "createBitmap", "takeScreenshot", "MediaProjection")))
for g in range(701, 716): P._chats.pop(g, None)
ns["run_on_ui_thread"] = _old_rut

# ---- 0.5.2 ----
PREFS = {}
classes["org.telegram.messenger.NotificationsController"] = types.SimpleNamespace(getSharedPrefKey=lambda d, t: f"{d}_{t}" if t else str(d))
classes["org.telegram.messenger.MessagesController"] = types.SimpleNamespace(
    getNotificationsSettings=lambda a: types.SimpleNamespace(getInt=lambda k, d: PREFS.get(k, d)))
ns["run_on_ui_thread"] = lambda f, delay=0: f()
def restored_open(guid, unread=0, first=0, saved=555, pref=555):
    PREFS["diditem-100"] = pref
    c = Chat(guid=guid, did=-100); c.startLoadFromMessageIdSaved = saved
    c.getParentLayout = lambda: types.SimpleNamespace(getFragmentStack=lambda: Stack([Frag("DialogsActivity"), c]))
    STATE["frag"] = c; P._on_loaded(0, args(did=-100, guid=guid, load_type=3, unread=unread, first=first)); return c
n_rec = len(P._recs)
c = restored_open(1201)
check("0.5.2 native off (default): no unread, client restored last reading position -> no jump", c.scrolled == [])
check("0.5.2 native off: logged as native position, not 'search'", any("#j04b1 skip jump: native position, option off" in l for l in P._logs)
      and not any("#j04b1" in l and "opened from search" in l for l in P._logs))
check("0.5.2 native off: status text explains it, no record", P._why_text(P._chats[1201]["dec"]) == P._t("w_native") and len(P._recs) == n_rec)
store["native_bottom"] = True
c = restored_open(1202)
check("0.5.2 native on: restored position, no unread -> jumps (0.5.1 behaviour)", c.scrolled and c.scrolled[0][0] == "last")
check("0.5.2 native on: record says 'where you last were', undo goes back to old position", P._recs[-1][6] == "restore"
      and P._chats[1202]["dec"][1] == "restore" and P._t("o_restore") in P._rec_detail(P._recs[-1]))
store.pop("native_bottom")
c = restored_open(1203, unread=4, first=600)
check("0.5.2 native off: restored position WITH unread -> still jumps (unread is the plugin's trigger), not called 'search'",
      bool(c.scrolled) and c.scrolled[0][0] == "last" and P._chats[1203]["dec"][1] != "search")
c = restored_open(1204, pref=777)
check("0.5.2: explicit message (not the saved position) still classified by origin -> jumps", c.scrolled and P._chats[1204]["dec"][1] == "search")
PREFS.clear()

# reaction tap / in-chat events never jump
c = Chat(guid=1210); c.stubborn = True; STATE["frag"] = c
real = c.scrollToLastMessage
c.scrollToLastMessage = lambda a, b: (real(a, b), c.itouch.onInterceptTouchEvent(None, "DOWN on reaction button"))
P._on_loaded(0, args(guid=1210))
check("0.5.2 item-touch listener attached (sees taps that message cells consume)", getattr(c, "itouch", None) is not None)
check("0.5.2 reaction tap during the jump -> retries stop, one request only", len(c.scrolled) == 1 and P._chats[1210]["user_scrolled"] is True)
c = Chat(guid=1211); STATE["frag"] = c; P._on_loaded(0, args(guid=1211)); n0 = len(c.scrolled)
for lt, li in ((0, 3), (1, 4), (2, 5), (3, 6)):
    P._on_loaded(0, (-100, 30, [], False, 9, 9, 3, 0, lt, False, 1211, li, 0, 0, 0))
check("0.5.2 mid-chat messagesDidLoad (load older/newer, reload after reaction, native down button) -> no jump", len(c.scrolled) == n0)
c = Chat(guid=1212); STATE["frag"] = c
P._on_loaded(0, (-100, 30, [], False, 9, 9, 3, 0, 3, False, 1212, 7, 0, 0, 0))
check("0.5.2 page first seen mid-chat (plugin reloaded, load index 7) -> not an open, no jump",
      c.scrolled == [] and any("#j04bc skip jump: not an open" in l for l in P._logs) and P._chats[1212]["decided"])
check("0.5.2 page first seen mid-chat -> mentions bar still attached", P._chats[1212].get("scroll") is True)
Q2 = []
ns["run_on_ui_thread"] = lambda f, delay=0: f() if delay == 0 else Q2.append((delay, f))
def drain2(n=40):
    for _ in range(n):
        if not Q2: return
        Q2.sort(key=lambda x: x[0]); x = Q2.pop(0); x[1]()
c = Chat(guid=1213, did=-1300); c.forwardEndReached = [True]; c.first = 0; STATE["frag"] = c
DIALOGS_DICT[-1300] = types.SimpleNamespace(unread_count=0)
P._on_loaded(0, args(did=-1300, guid=1213, unread=0, first=0)); drain2()
store["resume"] = True; store["resume_min"] = "1"
life.onActivityStopped(None); DIALOGS_DICT[-1300].unread_count = 5; c.forwardEndReached = [False]; c.first = 9
life.onActivityStarted(None)
c.itouch.onInterceptTouchEvent(None, "tap reaction right after returning")
drain2()
check("0.5.2 reaction tap right after returning to Telegram -> back-to-app jump cancelled", c.scrolled == [])
ns["run_on_ui_thread"] = lambda f, delay=0: f()

# cooldown
c = Chat(guid=1220, did=-1300); STATE["frag"] = c
P._on_loaded(0, args(did=-1300, guid=1220)); n_open = len(c.scrolled)
check("0.5.2 cooldown: open jumps", n_open >= 1 and P._chats[1220].get("jump_at"))
life.onActivityStopped(None); DIALOGS_DICT[-1300].unread_count = 9; c.forwardEndReached = [False]; c.first = 9
life.onActivityStarted(None)
check("0.5.2 cooldown: back-to-app 0 s after the open jump -> blocked", len(c.scrolled) == n_open)
check("0.5.2 cooldown: blocked jump logged in JUMP with version", any(f"v{VER} [JUMP] #j04c4 back-to-app jump blocked by cooldown" in l for l in P._logs))
check("0.5.2 cooldown: status explains it", P._why_text(P._chats[1220]["dec"]) == P._t("w_cool", n=10))
P._chats[1220]["jump_at"] -= 11
life.onActivityStopped(None); DIALOGS_DICT[-1300].unread_count = 14; c.forwardEndReached = [False]; c.first = 9
life.onActivityStarted(None)
check("0.5.2 cooldown: after the window (11 s > 10 s) -> back-to-app jumps", len(c.scrolled) > n_open)
c2b = Chat(guid=1221, did=-1300); STATE["frag"] = c2b
P._on_loaded(0, args(did=-1300, guid=1221))
check("0.5.2 cooldown: reopening the same chat (new open) is not limited", c2b.scrolled and c2b.scrolled[0][0] == "last")
store["cool_sec"] = "60"; P._num_clean()
P._chats[1221]["jump_at"] -= 30
life.onActivityStopped(None); DIALOGS_DICT[-1300].unread_count = 20; c2b.forwardEndReached = [False]; c2b.first = 9
n1 = len(c2b.scrolled); life.onActivityStarted(None)
check("0.5.2 cooldown: window follows the setting (30 s < 60 s -> blocked)", len(c2b.scrolled) == n1)
store["resume"] = False; store.pop("cool_sec")
for bad in ("abc", "0", "601", "１０", "1.5", "", " ", "-1", "1e1"):
    store["cool_sec"] = bad; n0 = len(calls); P._num_changed("cool_sec", bad)
    check(f"0.5.2 cool_sec rejects {bad!r}, keeps last valid", store["cool_sec"] == "60" and any(x[0] == "bulletin_err" for x in calls[n0:]))
store["cool_sec"] = "015"; P._num_changed("cool_sec", "015")
check("0.5.2 cool_sec accepts 015 as 15", store["cool_sec"] == "15" and P._num("cool_sec") == 15)
store.pop("cool_sec"); P._num_clean()

# comment threads
def comments_chat(guid, did=-100, chan=200, post=42, thread=900, mids=None):
    c = Chat(guid=guid, did=did, thread=True); c.isComments = True; c.isTopic = False
    c.getThreadId = lambda: thread; c.replyOriginalChat = types.SimpleNamespace(id=chan); c.replyOriginalMessageId = post
    c.getParentLayout = lambda: types.SimpleNamespace(getFragmentStack=lambda: Stack([Frag("ChatActivity", did=-chan), c]))
    for m in (mids or []): c.messages.append(m)
    return c
def open_c(c, unread=0, first=950):
    STATE["frag"] = c; P._on_loaded(0, args(did=c.did, guid=c.guid, load_type=2, unread=unread, first=first)); return c
class CMO(MO):
    def __init__(self, mid, mentioned=True, unread=True, text="hey @me", reply=900, reply_out=False):
        super().__init__(mid, mentioned, unread, reply_out=reply_out)
        self.messageOwner = types.SimpleNamespace(mentioned=mentioned, date=1700000000, message=text, from_id=5, media=None,
                                                  reply_to=types.SimpleNamespace(reply_to_msg_id=reply))
DB[-100] = {960: row(960, text="other thread @me", reply=800), 961: row(961, text="this thread @me", reply=900),
            962: row(962, text="reply to comment", reply=955), }
DB[-100][962]["top"] = 900
n_rec = len(P._recs)
c = open_c(comments_chat(1230, mids=[CMO(974, mentioned=False), CMO(970), CMO(971, mentioned=False), CMO(972, unread=False), CMO(973, reply=955, reply_out=True, text="ok")]))
st = P._chats[1230]
check("0.5.2 comments: opening a channel post's comments with unread -> jumps", c.scrolled and c.scrolled[0] == ("last", True, False))
check("0.5.2 comments: type is 'comments', thread id kept, key has the thread", st["cat"] == "comments" and st["thread"] == 900 and P._key(st) == "0:-100:c900")
check("0.5.2 comments: undo/long_top use the first unread comment", st["ref_mid"] == 950)
check("0.5.2 comments: record under the parent channel with the post id", P._recs[-1][2] == -200 and P._recs[-1][4] == "comments" and P._recs[-1][6] == "42"
      and len(P._recs) == n_rec + 1 and P._rec_detail(P._recs[-1]) == P._t("rec_comments"))
pm = [r[0] for r in P._pend.get("0:-100:c900", {"m": []})["m"]]
check("0.5.2 comments: @/reply bar lists this thread only (loaded + local db), not other threads", pm == [961, 962, 970, 973])
check("0.5.2 comments: reply to my comment labelled reply", [r[1] for r in P._pend["0:-100:c900"]["m"] if r[0] == 973] == ["r"])
st["last"] = None; P._refresh(st)
check("0.5.2 comments: bar shown in the thread", st.get("bar") is not None and c.topPanelLayout.isViewVisible(st["bar"]))
calls.clear(); P._read_all(st)
check("0.5.2 comments: mark all read clears only the thread list, not the whole group", not any(x[0] == "markMentionsAsRead" for x in calls) and "0:-100:c900" not in P._pend)
c = open_c(comments_chat(1231), first=0)
check("0.5.2 comments: nothing unread -> no jump", c.scrolled == [] and any("#j04cf skip jump: no unread" in l for l in P._logs))
store["sc_comments"] = False
c = open_c(comments_chat(1232))
check("0.5.2 comments: own scope switch off -> no jump", c.scrolled == [] and any("#j04d0 skip jump: scope excludes comments" in l for l in P._logs))
store.pop("sc_comments")
for _k in ("sc_channel", "sc_basic", "sc_super", "sc_forum"): store[_k] = False
c = open_c(comments_chat(1233))
check("0.5.2 comments: independent of channel/group scope", c.scrolled and c.scrolled[0][0] == "last")
for _k in ("sc_channel", "sc_basic", "sc_super", "sc_forum"): store.pop(_k)
P._exc_set("0:-200", True, "C", "channel")
c = open_c(comments_chat(1234))
check("0.5.2 comments: parent channel is an exception -> comments inherit it, no jump", c.scrolled == [] and any("#j04d2 skip jump: exception" in l for l in P._logs))
P._exc_set("0:-200", False); P._exc_set("0:-100", True, "G", "group")
c = open_c(comments_chat(1235))
check("0.5.2 comments: only the discussion group is an exception -> comments still follow the channel and jump", c.scrolled and c.scrolled[0][0] == "last")
P._exc_set("0:-100", False)
c = comments_chat(1236); c.replyOriginalChat = None
c.threadMessageObject = types.SimpleNamespace(messageOwner=types.SimpleNamespace(fwd_from=types.SimpleNamespace(from_id=peer(-200), channel_post=43)))
P._exc_set("0:-200", True, "C", "channel"); open_c(c)
check("0.5.2 comments: parent read from the thread message's fwd_from when replyOriginalChat is missing", c.scrolled == [] and P._chats[1236]["exc_did"] == -200)
P._exc_set("0:-200", False)
c = open_c(comments_chat(1237)); STATE["frag"] = c
DIALOGS.clear(); P._on_status({"dialog_id": -100, "account": 0})
d = DIALOGS[-1] if DIALOGS else None
check("0.5.2 comments: status shows type 'channel comments' and the parent channel", d and P._t("c_comments") in d.msg and P._t("st_parent", x="C") in d.msg)
d.btn["pos"][1]()
check("0.5.2 comments: making it an exception from comments sets the parent channel", "0:-200" in P._exc and P._exc["0:-200"][1] == "channel")
P._exc_set("0:-200", False)
store["resume"] = True; store["resume_min"] = "1"
st = P._chats[1237]; st["jump_at"] -= 60
life.onActivityStopped(None); c.forwardEndReached = [False]; c.first = 9
c.messages.insert(0, CMO(990, mentioned=False)); n1 = len(c.scrolled)
life.onActivityStarted(None)
check("0.5.2 comments: back-to-app jump works in the thread (counts loaded new comments)", len(c.scrolled) > n1 and P._recs[-1][2] == -200 and P._recs[-1][5] == "resume")
store["resume"] = False
check("0.5.2 settings: scope page includes channel comments (0.5.5: under Channels)", any(getattr(i, "key", "") == "ss_comments" for i in P._scope_page()))
items = P.create_settings()
nb = [i for i in items if getattr(i, "key", None) == "native_bottom"]
cs = [i for i in items if getattr(i, "key", None) == "cool_sec"]
check("0.5.2 settings: native_bottom switch, default OFF", len(nb) == 1 and nb[0].default is False)
check("0.5.2 settings: cool_sec input, default 10", len(cs) == 1 and cs[0].default == "10" and "10" in cs[0].subtext)
check("0.5.2 strings in zh/en/ru/fa", all(ns["_T"][l].get(k) for l in ("zh", "en", "ru", "fa") for k in
      ("native_bottom", "native_bottom_sub", "cool_sec", "cool_sec_sub", "c_comments", "o_restore", "w_native", "w_cool", "w_late", "rec_comments", "st_parent")))
check("0.5.2 report shows the new settings", "native_bottom=False" in P._report() and "cooldown=10s" in P._report())
for g in list(P._chats):
    if 1200 <= g < 1300: P._detach(g)

# ---- 0.5.3 严格边界：模拟置顶栏只列插件自己的到底越过、到底后不在可见区的 @/回复 ----
ns["run_on_ui_thread"] = lambda f, delay=0: f()
store["resume"] = False
class GMO(MO):
    def __init__(self, mid, gid=0, **k): super().__init__(mid, **k); self.gid = gid
    def getGroupId(self): return self.gid
class GCell(Cell):
    def __init__(self, mid, top, bottom, gid=0): super().__init__(mid, top, bottom); self.mo = GMO(mid, gid)
def mk(guid, did, pre, post, newest=None, mentions=3, pad=None):
    c = Chat(guid=guid, did=did, mentions=mentions)
    cells = list(pre)
    c.listv.getChildCount = lambda: len(cells); c.listv.getChildAt = lambda k: cells[k]
    c.chatListViewPaddingTop = 100.0
    if pad is not None: c.getChatListViewPadding = lambda: pad
    real = c.scrollToLastMessage
    def sl(a, b):
        real(a, b); cells[:] = post
    c.scrollToLastMessage = sl
    if newest is not None: c.messages.append(newest)
    c.cells = cells
    return c
def shown(c): return [r[0] for r in P._items(P._chats[c.guid])]
def bar_on(c):
    b = P._chats[c.guid].get("bar"); return b is not None and c.topPanelLayout.isViewVisible(b)
def blog(tid):
    return [l for l in P._logs if f"[BAR] #{tid} bar after plugin jump" in l]

# A: 打开时插件到底；首屏以上的不算越过；可见区（getChatListViewPadding 以下）里的、最新一条不列
DB[-1400] = {1401: row(1401, text="above @me"), 1410: row(1410, text="offscreen @me"), 1415: row(1415, text="under bars @me"),
             1420: row(1420, text="mid screen @me"), 1430: row(1430, text="newest @me")}
cA = mk(1400, -1400, [Cell(1405, 200, 400), Cell(1406, 400, 600)],
        [Cell(1415, 40, 140), Cell(1420, 500, 600), Cell(1425, 600, 1100), Cell(1430, 1100, 1200)], newest=MO(1430), pad=150)
STATE["frag"] = cA; P._on_loaded(0, args(did=-1400, guid=1400, load_type=3, unread=5, first=1402))
check("0.5.3 bar shown after the plugin's own open jump", bar_on(cA) and P._chats[1400]["bar_title"].text.endswith("#2"))
check("0.5.3 bar lists only crossed & not visible (1410 offscreen, 1415 under the top bars)", shown(cA) == [1410, 1415])
lg = blog("j0578")
check("0.5.3 BAR log with version lists candidates / not crossed / visible", lg and f"v{VER} [BAR]" in lg[-1]
      and any("candidates=[1401, 1410, 1415, 1420, 1430]" in l for l in P._logs)
      and any("excluded not crossed (mid < 1405, screen top)=[1401]" in l for l in P._logs)
      and any("excluded visible=[1420, 1430]" in l for l in P._logs))
check("0.5.3 mention above the pre-jump screen is not crossed", 1401 not in shown(cA))
check("0.5.3 visible mid-screen mention excluded", 1420 not in shown(cA))
check("0.5.3 visible newest message excluded", 1430 not in shown(cA))
check("0.5.3 effective top = getChatListViewPadding (150), not paddingTop 100", 1415 in shown(cA))
# 聊天开着时后来的 @ 不加入
DB[-1400][1440] = row(1440, text="later @me"); cA.newMentionsCount = 4
P._on_new_messages(0, (-1400, JList([types.SimpleNamespace(messageOwner=types.SimpleNamespace(mentioned=True))])))
P._sync_open(0, "count", -1400)
check("0.5.3 later-arriving mention (new message + count update) not added", shown(cA) == [1410, 1415] and "1440" not in str(P._pend.get("0:-1400")))
# 读到 / 点按仍按原规则移除
P._on_read_content(0, (-1400, JList([1415])))
check("0.5.3 read (messagesReadContent) still removes", shown(cA) == [1410])
P._chats[1400]["bar_click"].onClick(None)
check("0.5.3 tap still removes and hides the bar when empty", shown(cA) == [] and not bar_on(cA))

# B: 约 300ms 复查一次（long_top 滚动后又露出来的）
DQ = []
ns["run_on_ui_thread"] = lambda f, delay=0: DQ.append((delay, f)) if delay == 300 else f()
DB[-1450] = {1451: row(1451, text="a @me"), 1452: row(1452, text="b @me")}
cB = mk(1450, -1450, [Cell(1449, 300, 400)], [Cell(1453, 900, 1200)], newest=MO(1453))
STATE["frag"] = cB; P._on_loaded(0, args(did=-1450, guid=1450, load_type=3, unread=4, first=1449))
check("0.5.3 settle: both crossed and offscreen -> listed", shown(cB) == [1451, 1452])
cB.cells[:] = [Cell(1452, 200, 600), Cell(1453, 600, 1200)]     # long_top / 布局变化后 1452 露出
nrq = len([d for d in DQ if d[0] == 300])
for d, f in list(DQ): f()
check("0.5.3 one ~300ms recheck excludes the now-visible one", shown(cB) == [1451] and nrq >= 1
      and any("[BAR] #j05aa bar recheck: 1 now visible" in l for l in P._logs))
DQ.clear()
cB.cells[:] = [Cell(1451, 200, 600)]
P._soon("load"); P._sync(P._chats[1450], force=True)
check("0.5.3 no polling: nothing re-evaluates visibility after the one recheck", shown(cB) == [1451] and not DQ)
ns["run_on_ui_thread"] = lambda f, delay=0: f()

# C: 全部可见 -> 没有栏
DB[-1500] = {1501: row(1501, text="x @me"), 1502: row(1502, text="y @me")}
cC = mk(1500, -1500, [Cell(1499, 300, 400)], [Cell(1501, 400, 900), Cell(1502, 900, 1200)], newest=MO(1502))
STATE["frag"] = cC; P._on_loaded(0, args(did=-1500, guid=1500, load_type=3, unread=4, first=1499))
check("0.5.3 all crossed mentions visible -> no bar", shown(cC) == [] and not bar_on(cC) and P._chats[1500].get("bar") is None
      and any("#j05dc bar after plugin jump (open): 0 shown, no bar" in l for l in P._logs))

# D: 相册算一组（可见格子同组；最新一条是相册）
DB[-1600] = {1601: dict(row(1601, text="album @me"), gid=77), 1605: row(1605, text="plain @me"),
             1609: dict(row(1609, text="newest album @me"), gid=88)}
cD = mk(1600, -1600, [Cell(1599, 300, 400)], [GCell(1602, 300, 600, gid=77), GCell(1610, 700, 1200, gid=88)], newest=GMO(1610, gid=88))
STATE["frag"] = cD; P._on_loaded(0, args(did=-1600, guid=1600, load_type=3, unread=9, first=1599))
check("0.5.3 album: another cell of the same album visible -> excluded", 1601 not in shown(cD))
check("0.5.3 album: newest message is an album -> whole group excluded", 1609 not in shown(cD))
check("0.5.3 album: unrelated offscreen mention kept", shown(cD) == [1605])

# E: 插件没到底 -> 没有模拟栏
DB[-1700] = {1701: row(1701, text="a @me")}
P._pend["0:-1700"] = {"m": [[1701, "m", "A", "a @me", 0]], "x": 0}     # 以前留下的待看条目
cE = mk(1700, -1700, [Cell(1699, 300, 400)], [], mentions=1); cE.forwardEndReached = [True]; cE.first = 0
STATE["frag"] = cE; P._on_loaded(0, args(did=-1700, guid=1700, unread=0, first=0))
check("0.5.3 jump skipped (no unread) -> no bar, even with old pending items", not cE.scrolled and P._count(P._chats[1700]) == 0 and not bar_on(cE)
      and any("[BAR] #j06a4 no simulated bar: no plugin jump (no unread, already at bottom)" in l for l in P._logs))
P._exc_set("0:-1700", True, "E", "group")
cE2 = mk(1701, -1700, [Cell(1699, 300, 400)], [])
STATE["frag"] = cE2; P._on_loaded(0, args(did=-1700, guid=1701, load_type=3, unread=3, first=1699))
check("0.5.3 exception chat -> no jump, no bar", not cE2.scrolled and P._count(P._chats[1701]) == 0 and not bar_on(cE2))
P._exc_set("0:-1700", False)
PREFS["diditem-1700"] = 1650
cE3 = mk(1702, -1700, [Cell(1699, 300, 400)], []); cE3.startLoadFromMessageIdSaved = 1650
cE3.getParentLayout = lambda: types.SimpleNamespace(getFragmentStack=lambda: Stack([Frag("DialogsActivity"), cE3]))
STATE["frag"] = cE3; P._on_loaded(0, args(did=-1700, guid=1702, load_type=3, unread=0, first=0))
check("0.5.3 native return (restored position, native_bottom off) -> no bar", not cE3.scrolled and P._count(P._chats[1702]) == 0 and not bar_on(cE3))
# 你自己先碰了列表（插件的到底请求还没发出）
cE4 = mk(1703, -1700, [Cell(1699, 300, 400)], [])
_q = DBobj.queryFinalized
DBobj.queryFinalized = lambda q: (P._chats[1703].__setitem__("user_scrolled", True), _q(q))[1]
STATE["frag"] = cE4; P._on_loaded(0, args(did=-1700, guid=1703, load_type=3, unread=3, first=1699))
DBobj.queryFinalized = _q
check("0.5.3 you scrolled yourself before the plugin's request -> no jump, no bar", not cE4.scrolled and P._count(P._chats[1703]) == 0)
# 冷却挡下回到 Telegram 的到底 -> 新 @ 不进栏
DB[-1750] = {1751: row(1751, text="first @me")}
DIALOGS_DICT[-1750] = types.SimpleNamespace(unread_count=0)
cE5 = mk(1750, -1750, [Cell(1749, 300, 400)], [Cell(1752, 300, 1200)], newest=MO(1752), mentions=1)
STATE["frag"] = cE5; P._on_loaded(0, args(did=-1750, guid=1750, load_type=3, unread=2, first=1749))
check("0.5.3 cooldown case: open jump lists 1751", shown(cE5) == [1751])
store["resume"] = True; store["resume_min"] = "1"
life.onActivityStopped(None); DB[-1750][1760] = row(1760, text="while away @me"); DIALOGS_DICT[-1750].unread_count = 3
cE5.forwardEndReached = [False]; cE5.first = 9; n5 = len(cE5.scrolled)
life.onActivityStarted(None)
check("0.5.3 back-to-app blocked by cooldown -> no jump, new mention not added", len(cE5.scrolled) == n5 and shown(cE5) == [1751])
# 冷却过后回到 Telegram 的到底会越过新的 @（mid > 离开时最新一条）
P._chats[1750]["jump_at"] -= 11
life.onActivityStopped(None); P._chats[1750]["bg_top"] = 1755; DB[-1750][1770] = row(1770, text="new @me"); DIALOGS_DICT[-1750].unread_count = 6
P._chats[1750]["bg"] = {"u": 3, "top": 1755}
cE5.cells[:] = []; cE5.forwardEndReached = [False]; cE5.first = 9
life.onActivityStarted(None)
check("0.5.3 back-to-app plugin jump crosses mentions after the old newest (1760, 1770), keeps 1751", shown(cE5) == [1751, 1760, 1770]
      and any("bar after plugin jump (resume)" in l and "#j06d6" in l for l in P._logs))
store["resume"] = False; store.pop("resume_min", None)

# F: 频道评论区
DB[-1900] = {1920: dict(row(1920, text="db @me", reply=1900))}
cF = comments_chat(1900, did=-1900, thread=1900, mids=[CMO(1950, mentioned=False, reply=1900), CMO(1940, reply=1900), CMO(1930, reply=1900)])
cells_f = [Cell(1911, 300, 400)]
cF.listv.getChildCount = lambda: len(cells_f); cF.listv.getChildAt = lambda k: cells_f[k]; cF.chatListViewPaddingTop = 100.0
_rf = cF.scrollToLastMessage
cF.scrollToLastMessage = lambda a, b: (_rf(a, b), cells_f.__setitem__(slice(None), [Cell(1940, 500, 800), Cell(1950, 800, 1200)]))
open_c(cF, first=1911)
check("0.5.3 comments: plugin jump in the thread lists crossed, not-visible ones only", shown(cF) == [1920, 1930] and bar_on(cF))
check("0.5.3 comments: visible comment mention excluded", 1940 not in shown(cF))
check("0.5.3 comments: key is the thread", P._key(P._chats[1900]) == "0:-1900:c1900")
cF2 = comments_chat(1901, did=-1900, thread=1900, mids=[CMO(1960, reply=1900)])
open_c(cF2, first=0)
check("0.5.3 comments: no plugin jump (nothing unread) -> no bar", not cF2.scrolled and P._count(P._chats[1901]) == 0)
check("0.5.3 bar subtitle updated in zh/en/ru/fa", all("bar_sub" in ns["_T"][l] for l in ("zh", "en", "ru", "fa"))
      and "越过" in ns["_T"]["zh"]["bar_sub"] and "scrolled past" in ns["_T"]["en"]["bar_sub"])
src3 = open(PLUG, encoding="utf-8").read()
check("0.5.3 no screenshot / bitmap / polling APIs added", not any(x in src3 for x in ("PixelCopy", "drawToBitmap", "getDrawingCache", "createBitmap", "takeScreenshot", "MediaProjection", "postDelayed(")))
for g in list(P._chats):
    if 1400 <= g < 2000: P._detach(g)


# ---- 0.5.4: search box is transient (memory only), cleared on leave / reopen ----
class FakePS:
    """两种 plugin_settings：exteraless 有 remove_setting/get_settings；Nagram XF 只有 get_all_settings/set_all_settings。"""
    def __init__(self, flavor): self.flavor = flavor; self.ops = []
    def __getattr__(self, a):
        ext = {"remove_setting", "get_settings"}; nx = {"get_all_settings", "set_all_settings"}
        if a in (ext if self.flavor == "ext" else nx):
            return getattr(self, "_" + a)
        raise AttributeError(a)
    def _remove_setting(self, pid, k): self.ops.append(("rm", pid, k)); store.pop(k, None)
    def _get_settings(self, pid): return dict(store)
    def _get_all_settings(self, pid): return dict(store)
    def _set_all_settings(self, pid, d): self.ops.append(("all", pid, sorted(d))); store.clear(); store.update(d)
def _sw(ep): return [i.text for i in ep if type(i).__name__ == "Switch"]
def _inp_of(ep): return next(i for i in ep if type(i).__name__ == "Input")
def _clear_row(ep): return next((i for i in ep if type(i).__name__ == "Text" and getattr(i, "on_click", None) and P._t("q_clear", n=0).split("（")[0] in i.text), None)
P._exc = {}; P._idx = None; store["ui_lang"] = 0
real_ss = ns["BasePlugin"].set_setting
saved_ps = sys.modules.get("plugin_settings")
root_pg, F1, F2 = object(), object(), object()

for flavor in ("ext", "nx"):
    ps = FakePS(flavor); sys.modules["plugin_settings"] = ps
    P._tq_clear("exc_q", "reset"); store.pop("exc_q", None)
    L = f"0.5.4 [{'exteraless' if flavor == 'ext' else 'NagramXF'}]"
    # 打开子页：exteraless 在根页上生成全部子页；Nagram XF 打开前直接调 create_sub_fragment，此时最上面是根页
    STATE["frag"] = root_pg
    if flavor == "ext":
        P.create_settings()
    ep = P._exc_page(); STATE["frag"] = F1
    check(L + " open: empty search, no clear row", _inp_of(ep).default == "" and _clear_row(ep) is None and len(_sw(ep)) == 4)
    # 输入「完成」
    if flavor == "ext":
        P.set_setting("exc_q", "ali")              # loader: instance.set_setting 再 on_change
        check(L + " typing never persisted (set_setting intercepted)", "exc_q" not in store)
        _inp_of(ep).on_change("ali")
        P.create_settings(); ep = P._exc_page()   # reload listeners rebuild root + sub page while F1 on top
    else:
        store["exc_q"] = "ali"                    # Java setPluginSetting 写入模块
        ep = P._exc_page()                        # reloadSubFragmentSettings 可能先于 on_change
        check(L + " client-written value adopted then wiped", "exc_q" not in store and P._tq.get("exc_q") == "ali")
        _inp_of(ep).on_change("ali"); ep = P._exc_page()
    check(L + " text kept while typing, list filtered", _inp_of(ep).default == "ali" and _sw(ep) == ["Alice"] and P.get_setting("exc_q") == "ali")
    cr = _clear_row(ep)
    check(L + " clear row near top with result count", cr is not None and ep.index(cr) <= 3 and "1" in cr.text and "ali" in cr.subtext)
    check(L + " nothing persisted after typing", "exc_q" not in store)
    # 页内拨开关、刷新：仍在 F1，保留
    sw = next(i for i in ep if type(i).__name__ == "Switch")
    sw.on_change(True); ep = P._exc_page(); P.create_settings(); ep = P._exc_page()
    check(L + " kept across in-page toggle + list refresh", P._tq.get("exc_q") == "ali" and _inp_of(ep).default == "ali" and _sw(ep)[0] == "Alice")
    P._exc_set("0:5", False); P._idx = None
    # 继续输入（改字）
    if flavor == "ext": P.set_setting("exc_q", "zzz")
    else: store["exc_q"] = "zzz"
    _inp_of(ep).on_change("zzz"); ep = P._exc_page()
    check(L + " retyped text replaces old, zero results row", _inp_of(ep).default == "zzz" and _sw(ep) == [] and _clear_row(ep) is not None and "0" in _clear_row(ep).text)
    # 点「清除搜索」
    nrev = store.get("ui_rev"); _clear_row(ep).on_click(None); ep = P._exc_page()
    check(L + " one tap clears search and reloads", _inp_of(ep).default == "" and _clear_row(ep) is None and len(_sw(ep)) == 4 and store.get("ui_rev") != nrev)
    # 再输入，然后离开：返回动画期间根页 onResume 时最上面还是 F1（exteraless），之后最上面是根页
    if flavor == "ext": P.set_setting("exc_q", "bot")
    else: store["exc_q"] = "bot"
    _inp_of(ep).on_change("bot"); ep = P._exc_page()
    check(L + " typed again", _sw(ep) == ["Bot"])
    if flavor == "ext":
        P.create_settings()                       # 根页 onResume（F1 仍在栈顶）
    STATE["frag"] = root_pg
    P.create_settings()                           # 离开后任何一次生成设置页
    check(L + " cleared after leaving the page", P._tq.get("exc_q") == "" and "exc_q" not in store)
    # 不经过根页重建，直接重新打开（Nagram XF 根页 onResume 不调 Python）
    P._tq_set("exc_q", "bot", "input"); P._tq_at["exc_q"] = (id(F1), P._tq_at["exc_q"][1])
    ep = P._exc_page(); STATE["frag"] = F2       # 重新打开：生成时最上面是根页
    check(L + " cleared on reopen (new page object)", _inp_of(ep).default == "" and _clear_row(ep) is None and len(_sw(ep)) == 4)
    P._tq_set("exc_q", "bot", "input"); P._tq_at["exc_q"] = (id(F1), P._tq_at["exc_q"][1])
    ep = P._exc_page()                            # exteraless：F2 已在栈顶时 onResume 重建
    check(L + " cleared when reopened page itself rebuilds", _inp_of(ep).default == "")
    check(L + (" nothing to wipe (never written)" if flavor == "ext" else " wipe rewrote settings without the key"), (not ps.ops) if flavor == "ext" else any(o[0] == "all" and "exc_q" not in o[2] for o in ps.ops))

# 认不出当前页：退回时间窗口
STATE["frag"] = None
P._tq_set("exc_q", "ali", "input"); ep = P._exc_page()
check("0.5.4 unknown page: kept right after typing", _inp_of(ep).default == "ali")
P._tq_at["exc_q"] = (None, P._tq_at["exc_q"][1] - 60); ep = P._exc_page()
check("0.5.4 unknown page: cleared after hold window", _inp_of(ep).default == "")
# 迁移：旧版本存下的搜索字在加载时清掉
for flavor in ("ext", "nx"):
    ps = FakePS(flavor); sys.modules["plugin_settings"] = ps
    store["exc_q"] = "old text"; P._logs_bk = list(P._logs)
    P._tq_migrate()
    check(f"0.5.4 migration [{flavor}]: persisted search wiped on load", "exc_q" not in store and any("migrated: cleared persisted search" in l for l in P._logs))
    ep = P._exc_page(); check(f"0.5.4 migration [{flavor}]: page opens empty", _inp_of(ep).default == "")
# remove 失败时覆盖为空
class BadPS:
    def __getattr__(self, a):
        if a == "remove_setting": return lambda *x: (_ for _ in ()).throw(RuntimeError("x"))
        raise AttributeError(a)
sys.modules["plugin_settings"] = BadPS(); store["exc_q"] = "old"
P._tq_migrate(); check("0.5.4 migration fallback: overwritten with empty when remove fails", store.get("exc_q") == "")
store.pop("exc_q", None)
# 没有 plugin_settings 模块（其他客户端）
sys.modules.pop("plugin_settings", None); store["exc_q"] = "old"
sys.modules["plugin_settings"] = None
P._tq_migrate(); check("0.5.4 migration without plugin_settings module: emptied", not store.get("exc_q"))
store.pop("exc_q", None)
if saved_ps is not None: sys.modules["plugin_settings"] = saved_ps
else: sys.modules.pop("plugin_settings", None)
# 每个 Input 只有 exc_q 是搜索框；其余 Input 是数字，不受影响
def _all_inputs(items):
    out = []
    for it in items or []:
        if type(it).__name__ == "Input": out.append(it.key)
        f = getattr(it, "create_sub_fragment", None)
        if f: out += _all_inputs(f())
    return out
store["resume"] = True; store["undo"] = True
keys_in = _all_inputs(P.create_settings())
check("0.5.4 every search input is transient", [k for k in keys_in if "q" in k.split("_")[-1] or "search" in k] == list(ns["_TQ_KEYS"]))
P.set_setting("cool_sec", "12"); check("0.5.4 other inputs still persist normally", store.get("cool_sec") == "12")
store["cool_sec"] = "10"
check("0.5.4 clear-row text in zh/en/ru/fa", all(("q_clear" in ns["_T"][l] and "{n}" in ns["_T"][l]["q_clear"] and "q_now" in ns["_T"][l]) for l in ("zh", "en", "ru", "fa"))
      and ns["_T"]["zh"]["q_clear"].startswith("清除搜索"))
check("0.5.4 search logs are English and never contain the text", all("ali" not in l and "bot" not in l.split("]", 1)[-1].replace("bottom", "") for l in P._logs if "search exc_q" in l))
check("0.5.4 version in log header", any(f" v{VER} [SET] " in l for l in P._logs))


# ==================== 0.5.5 分层生效范围 ====================
def scope055():
    T = P._t
    SC = ["contact", "noncont", "secret", "bot", "basic", "super", "forum", "channel", "comments"]
    def page(): return P._scope_page()
    def keys(items): return [getattr(i, "key", None) for i in items if type(i).__name__ == "Switch"]
    def row(items, key): return next((i for i in items if getattr(i, "key", None) == key), None)
    def toggle(key, v):
        it = row(page(), key)
        store[key] = v            # 客户端先写控件键，再回调
        it.on_change(v)
    def ident(i):
        k = getattr(i, "key", None)
        return (type(i).__name__, "key", k) if k else (type(i).__name__, "alias", getattr(i, "link_alias", None)) if getattr(i, "link_alias", None) else (type(i).__name__, "text", i.text)
    def master_text(items, title):
        return next((i for i in items if type(i).__name__ == "Text" and i.text == T(title)), None)
    # ---- 迁移 ----
    check("0.5.5 migration ran on load, logged in English with version", store.get("sc_mig") == 1
          and any(f" v{VER} [SET] " in l for l in _SC_MIG_LOG))
    check("0.5.5 defaults equal old defaults: every sub-type on", all(P._in_scope(c) for c in SC))
    bak = dict(store)
    for k in list(store):
        if k.startswith(("sc_", "ss_")): store.pop(k)
    store.update({"jump_pm": False, "jump_group": True, "jump_channel": False, "jump_comments": True, "jump_bot": False})
    P._sc_migrate()
    check("0.5.5 migration: old private off -> contact/non-contact/secret off",
          not P._in_scope("contact") and not P._in_scope("noncont") and not P._in_scope("secret"))
    check("0.5.5 migration: groups -> basic/super/forum, channels -> channel, comments -> comments, bots -> bot",
          P._in_scope("basic") and P._in_scope("super") and P._in_scope("forum") and not P._in_scope("channel")
          and P._in_scope("comments") and not P._in_scope("bot"))
    check("0.5.5 migration: switch display keys follow (pm off, channels on because comments on)",
          store.get("ss_pm") is False and store.get("ss_chn", True) is True and store.get("ss_channel") is False and store.get("ss_bot") is False)
    store["jump_pm"] = True
    P._sc_migrate()
    check("0.5.5 migration runs only once", not P._in_scope("contact"))
    for k in list(store):
        if k.startswith(("sc_", "ss_", "jump_")) and k != "jump": store.pop(k)
    store.pop("sc_mig", None); P._sc_migrate()
    check("0.5.5 migration with nothing stored keeps all on", all(P._in_scope(c) for c in SC) and store.get("sc_mig") == 1)
    store.clear(); store.update(bak)
    # ---- 识别 ----
    users[6] = types.SimpleNamespace(bot=False, name="Cara", contact=True)
    users[7] = types.SimpleNamespace(bot=False, name="Dan", contact=False)
    chats[300] = types.SimpleNamespace(channel=True, megagroup=True, forum=False, title="S")
    chats[400] = types.SimpleNamespace(channel=True, megagroup=True, forum=True, title="F")
    DOc = classes["org.telegram.messenger.DialogObject"]
    old_enc = DOc.isEncryptedDialog
    DOc.isEncryptedDialog = lambda d: d == 0x40000000000005
    P._cat_seen.discard(5)   # 前面的测试已对 5 号用户告警过
    n0 = len([l for l in P._logs if "treated as non-contact" in l])
    got = {d: P._cat(0, d) for d in (6, 7, 9, 5, 12345, 0x40000000000005, -100, -300, -400, -200)}
    check("0.5.5 types: contact / non-contact / bot", got[6] == "contact" and got[7] == "noncont" and got[9] == "bot")
    check("0.5.5 types: secret chat by DialogObject.isEncryptedDialog", got[0x40000000000005] == "secret")
    check("0.5.5 types: basic group / supergroup / forum / channel", (got[-100], got[-300], got[-400], got[-200]) == ("basic", "super", "forum", "channel"))
    warns = [l for l in P._logs if "treated as non-contact" in l]
    check("0.5.5 types: contact flag unreadable or user not cached -> non-contact + WARN log (once per user)",
          got[5] == "noncont" and got[12345] == "noncont" and len(warns) - n0 == 2 and all(" WARN " in l for l in warns[n0:]))
    P._cat(0, 12345); check("0.5.5 types: unreadable-contact warning not repeated", len([l for l in P._logs if "treated as non-contact" in l]) == len(warns))
    # ---- 判断按细分类型 ----
    store["sc_noncont"] = False
    c = open_chat(guid=5501, did=7)
    check("0.5.5 scope: non-contact off -> no jump, reason names the sub-type", c.scrolled == [] and any("#j157d skip jump: scope excludes noncont" in l for l in P._logs))
    c = open_chat(guid=5502, did=6); check("0.5.5 scope: contact still jumps", c.scrolled and c.scrolled[0][0] == "last")
    STATE["frag"] = P._chats[5501]["chat"]; DIALOGS.clear(); P._on_status({"dialog_id": 7, "account": 0})
    d = DIALOGS[-1] if DIALOGS else None
    nm = T("c_pm") + " · " + T("c_noncont")
    check("0.5.5 status dialog: sub-type name and w_scope reason", d is not None and T("st_cat", x=nm) in d.msg
          and T("st_scope_out") in d.msg and T("w_scope", x=nm) in d.msg)
    store["sc_noncont"] = True
    store["sc_secret"] = False
    c = open_chat(guid=5503, did=0x40000000000005); check("0.5.5 scope: secret chats off -> no jump", c.scrolled == [] and any("scope excludes secret" in l for l in P._logs))
    store["sc_secret"] = True; store["sc_super"] = False
    c = open_chat(guid=5504, did=-300); check("0.5.5 scope: supergroups off -> supergroup no jump", c.scrolled == [])
    c = open_chat(guid=5505, did=-400); check("0.5.5 scope: forum is separate from supergroup -> jumps", c.scrolled and c.scrolled[0][0] == "last")
    c = open_chat(guid=5506, did=-100); check("0.5.5 scope: basic group is separate -> jumps", c.scrolled and c.scrolled[0][0] == "last")
    store["sc_super"] = True; store["sc_forum"] = False
    c = open_chat(guid=5507, did=-400); check("0.5.5 scope: forum off -> no jump", c.scrolled == [] and any("scope excludes forum" in l for l in P._logs))
    store["sc_forum"] = True
    DOc.isEncryptedDialog = old_enc
    for g in ("5501", "5502", "5503", "5504", "5505", "5506", "5507"): P._chats.pop(int(g), None)
    # ---- 页面结构 ----
    P._sc_sync()
    it = page()
    check("0.5.5 page: top intro line first (like auto-translate)", type(it[0]).__name__ == "Divider" and it[0].text == T("sc_intro"))
    check("0.5.5 page: all on -> 4 main + 8 sub switches in order",
          keys(it) == ["ss_pm", "ss_contact", "ss_noncont", "ss_secret", "ss_bot", "ss_grp", "ss_basic", "ss_super", "ss_forum", "ss_chn", "ss_channel", "ss_comments"])
    ICON_OK = {"msg_folders_private", "msg_contacts", "msg_contact_add", "msg_secret", "msg_bot", "msg_groups",
               "msg_folders_groups", "msg_groups_create", "msg_topics", "msg_channel", "msg_folders_channels", "msg_discussion"}
    check("0.5.5 page: every row has a verified icon", all(getattr(i, "icon", None) in ICON_OK for i in it if type(i).__name__ in ("Switch", "Text")))
    check("0.5.5 page: switches carry no subtitle (keyed switch subtitles never redraw)", all(not getattr(i, "subtext", None) for i in it if type(i).__name__ == "Switch"))
    allkeys = set()
    def walk(items):
        for i in items:
            if getattr(i, "key", None) and type(i).__name__ in ("Switch", "Selector", "Input"): allkeys.add(i.key)
            f = getattr(i, "create_sub_fragment", None)
            if f: walk(f())
    walk(P.create_settings())
    check("0.5.5 control keys never equal data keys", not (allkeys & {"sc_" + x for x in SC} | allkeys & {"sc_mig"}) and "ss_pm" in allkeys)
    # 主项关 -> 子项全关、隐藏
    toggle("ss_grp", False)
    it = page()
    check("0.5.5 main off -> all sub-items off and hidden", not any(P._in_scope(x) for x in ("basic", "super", "forum"))
          and "ss_basic" not in keys(it) and row(it, "ss_grp") is not None and store["ss_grp"] is False)
    c = open_chat(guid=5510, did=-300); check("0.5.5 main off -> groups no longer jump", c.scrolled == [])
    toggle("ss_grp", True)
    it = page()
    check("0.5.5 main on -> all sub-items shown and on", all(P._in_scope(x) for x in ("basic", "super", "forum"))
          and all(store.get("ss_" + x) is True for x in ("basic", "super", "forum")) and "ss_forum" in keys(it))
    # 子项部分关 -> 主项变成无开关的普通行
    toggle("ss_contact", False)
    it = page(); mt = master_text(it, "c_pm")
    check("0.5.5 partial -> main item is a plain row (no switch), same icon, 'partly on 2/3'",
          "ss_pm" not in keys(it) and mt is not None and mt.icon == "msg_folders_private" and mt.subtext == T("sc_part", n=2, m=3)
          and getattr(mt, "key", None) is None and getattr(mt, "on_click", None) is not None)
    check("0.5.5 partial -> sub-items stay visible", all(k in keys(it) for k in ("ss_contact", "ss_noncont", "ss_secret")) and store["ss_contact"] is False)
    a1 = mt.link_alias
    check("0.5.5 partial row identity differs from the main switch (DiffUtil swaps the row)", ident(mt) != ("Switch", "key", "ss_pm") and a1)
    toggle("ss_noncont", False)
    it = page(); mt = master_text(it, "c_pm")
    check("0.5.5 partial row subtitle 1/3 and its link_alias changes with it", mt.subtext == T("sc_part", n=1, m=3) and mt.link_alias and mt.link_alias != a1)
    ids = [ident(i) for i in it if type(i).__name__ != "Divider"]
    check("0.5.5 row identities unique on the page", len(ids) == len(set(ids)))
    # 点按普通行 -> 全部开启，主项变回开着的开关
    rev = store.get("ui_rev", 0)
    mt.on_click()
    it = page()
    check("0.5.5 tap partial row -> whole group on, main back to an ON switch, page reloaded",
          all(P._in_scope(x) for x in ("contact", "noncont", "secret")) and row(it, "ss_pm") is not None and store.get("ss_pm", True) is True
          and master_text(it, "c_pm") is None and store.get("ui_rev", 0) > rev)
    # 子项逐个全关 -> 主项自动关、子项隐藏
    toggle("ss_comments", False)
    check("0.5.5 one of two channel items off -> partial row", master_text(page(), "c_channel") is not None and "ss_chn" not in keys(page()))
    toggle("ss_channel", False)
    it = page()
    check("0.5.5 all sub-items off one by one -> main switch off, sub-items hidden",
          row(it, "ss_chn") is not None and store["ss_chn"] is False and "ss_channel" not in keys(it) and "ss_comments" not in keys(it)
          and master_text(it, "c_channel") is None)
    # 主页副标题
    toggle("ss_secret", False)
    s1 = P._scope_sum()
    exp = T("sep").join([T("sc_grp", g=T("c_pm"), x=T("sep").join([T("c_contact"), T("c_noncont")])), T("c_bot"), T("c_group")])
    check("0.5.5 main-page summary follows the hierarchy", s1 == exp)
    ent = next(i for i in P.create_settings() if getattr(i, "create_sub_fragment", None) and i.text == T("scope"))
    toggle("ss_chn", True)
    ent2 = next(i for i in P.create_settings() if getattr(i, "create_sub_fragment", None) and i.text == T("scope"))
    check("0.5.5 scope entry: stable key, link_alias changes with its summary", ent.key == ent2.key and ent.link_alias != ent2.link_alias
          and ent2.subtext == T("sep").join([T("sc_grp", g=T("c_pm"), x=T("sep").join([T("c_contact"), T("c_noncont")])), T("c_bot"), T("c_group"), T("c_channel")]))
    toggle("ss_secret", True)
    check("0.5.5 summary: all on -> 'All'", P._scope_sum() == T("scope_all"))
    # 机器人（无子项）
    toggle("ss_bot", False)
    check("0.5.5 bots: single switch, off -> excluded", not P._in_scope("bot") and row(page(), "ss_bot") is not None)
    c = open_chat(guid=5511, did=9); check("0.5.5 bots off -> no jump", c.scrolled == [] and any("scope excludes bot" in l for l in P._logs))
    toggle("ss_bot", True)
    for g in (5510, 5511): P._chats.pop(g, None)
    check("0.5.5 everything back on after the tests", all(P._in_scope(c) for c in SC))
    check("0.5.5 scope logs English with version", any(f" v{VER} [SET] scope main: off basic/super/forum" in l for l in P._logs))
    check("0.5.5 texts in zh/en/ru/fa", all(all(k in ns["_T"][l] for k in ("sc_intro", "sc_part", "sep", "sc_grp", "c_contact", "c_noncont", "c_secret", "c_basic", "c_super", "c_forum"))
                                            and "{n}" in ns["_T"][l]["sc_part"] for l in ("zh", "en", "ru", "fa"))
          and ns["_T"]["zh"]["sc_part"].startswith("部分开启 {n}/{m}"))
    for lang in (1, 2, 3):
        store["ui_lang"] = lang
        toggle("ss_contact", False)
        ok_l = master_text(page(), "c_pm") is not None and P._scope_sum()
        toggle("ss_contact", True); store["ui_lang"] = 0
        check(f"0.5.5 partial row works in language {lang}", ok_l)

try:
    scope055()
except Exception as _e:
    import traceback as _tb
    check("0.5.5 hierarchical scope tests ran without exception: " + repr(_e)[:120], False)
    _tb.print_exc()

# unload
bar_click = P._chats[30]["bar_click"]
P.on_plugin_unload()
check("unload removes our views", bar.parent is None and chip.parent is None)
check("unload clears click callbacks", bar_click._fn is None and bar.click is None)
check("unload removes observers", sum(1 for c in calls if c[0] == "remove") == 6)
check("unload clears tracked chats", not P._chats)
check("unload unregisters lifecycle callbacks", APP.cb == [])
check("peek: unload restores original long-press", lv0.onItemLongClickListenerExtended is origs[0] and da.viewPages[1].listView.onItemLongClickListenerExtended is origs[1])
errs = [l for l in P._logs if " ERROR " in l]
check("no ERROR in log", not errs)
if errs: print("\n".join(errs[:6]))
print("ALL PASS" if ok else "SOME FAILED")
sys.exit(0 if ok else 1)
