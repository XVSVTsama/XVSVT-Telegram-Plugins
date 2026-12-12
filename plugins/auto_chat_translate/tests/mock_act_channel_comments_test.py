# 1.9.2：频道评论区（ChatActivity 评论模式，dialog_id = 讨论组）
# 用法：python3 mock_act_channel_comments_test.py [插件路径]
import sys, os, types
def mod(n, **kw):
    m = types.ModuleType(n); m.__dict__.update(kw); sys.modules[n] = m; return m
class Any:
    def __init__(s, *a, **k): s.__dict__.update(k)
    def __getattr__(s, n): return Any()
    def __call__(s, *a, **k): return Any()
    def __int__(s): return 1
    def __str__(s): return "x"
class Item:
    def __init__(s, **k): s.__dict__.update(k)
class BasePlugin:
    def __init__(s): s._st = {}
    def get_setting(s, k, d=None): return s._st.get(k, d)
    def set_setting(s, k, v, reload_settings=False): s._st[k] = v
    def add_menu_item(s, *a, **k): return "m"
    def remove_menu_item(s, *a, **k): pass
    def log(s, *a): pass
mod("base_plugin", BasePlugin=BasePlugin, MenuItemData=Item, MenuItemType=Any())
UIQ = []          # 延后执行的 UI 任务（模拟“下一帧”）
DEFER = [False]
def run_ui(f, *a):
    if DEFER[0]: UIQ.append(f)
    else: f()
def flush():
    while UIQ: UIQ.pop(0)()
mod("android_utils", run_on_ui_thread=run_ui, copy_to_clipboard=lambda *a: None)

# ---- Java 层假对象
GROUP, CHAN, OTHER = -300, -100, -400      # 讨论组、频道、普通群
class TC:
    def __init__(s): s.tr = {}; s.translatable = {GROUP, OTHER}; s.hid = set()
    def isTranslatingDialog(s, d): return s.tr.get(d, False)
    def isDialogTranslatable(s, d): return d in s.translatable
    def isFeatureAvailable(s, *d): return True
    def isTranslateDialogHidden(s, d): return d in s.hid
    def getDialogDetectedLanguage(s, d): return "en"
    def getDialogTranslateTo(s, d): return "zh"
    def toggleTranslatingDialog(s, d, v):
        if s.tr.get(d, False) == v: return False
        s.tr[d] = v; P._on_translate_changed(0, d, v); return True
tc = TC()
CHATS = {300: Item(id=300, title="Throne Chat", megagroup=True, forum=False),
         100: Item(id=100, title="Throne News", megagroup=False, forum=False),
         400: Item(id=400, title="Plain Group", megagroup=True, forum=False)}
FULL = {300: Item(linked_chat_id=100, stats_dc=0), 400: Item(linked_chat_id=0, stats_dc=0)}
class MC:
    def getTranslateController(s): return tc
    def getChat(s, i): return CHATS.get(int(i))
    def getChatFull(s, i): return FULL.get(int(i))
    def getUser(s, i): return None
    def getAllDialogs(s):  # 没加入讨论组：对话列表里只有频道和普通群
        ids = [CHAN, OTHER]
        return Item(size=lambda: len(ids), get=lambda i: Item(id=ids[i]))
class Stack:
    def __init__(s, l): s.l = l
    def size(s): return len(s.l)
    def get(s, i): return s.l[i]
    def contains(s, f): return any(f is x for x in s.l)
STACK = []
class Layout:
    def getFragmentStack(s): return Stack(STACK)
class ChatFrag:
    """ChatActivity：只有评论区 isComments=True；getThreadMessage 是讨论组里那条转发帖。"""
    def __init__(s, did, comments=False, topic=False, thread=False, chid=100, post=55, orig=None):
        s.did = did; s.isComments = comments; s.isTopic = topic; s._thread = thread or comments
        s.replyOriginalChat = orig if orig is not None else (CHATS.get(chid) if comments else None)
        fwd = Item(from_id=Item(channel_id=chid), channel_post=post) if comments else None
        s._msg = Item(messageOwner=Item(fwd_from=fwd)) if s._thread else None
    def getDialogId(s): return s.did
    def getThreadMessage(s): return s._msg
    def getParentLayout(s): return Layout()
class ProfileFrag:  # 没有 isComments 字段
    def __init__(s, did): s.did = did
    def getDialogId(s): return s.did
    def getParentLayout(s): return Layout()
def top(): return STACK[-1] if STACK else None
mod("client_utils", get_messages_controller=lambda a: MC(), get_notification_center=lambda a: Any(),
    get_last_fragment=top)
mod("hook_utils", get_private_field=lambda o, n: None)
mod("ui"); mod("ui.settings", Header=Item, Switch=Item, Divider=Item, Text=Item, Selector=Item, Input=Item)
mod("ui.alert", AlertDialogBuilder=Any)
OPENED = []
class Bundle:
    def __init__(s): s.d = {}
    def putLong(s, k, v): s.d[k] = v
    def putInt(s, k, v): s.d[k] = v
class Presented:
    def __init__(s, args): OPENED.append(args.d)
class J:
    def __init__(s, n): s.n = n
    def __call__(s, *a): return {"android.os.Bundle": Bundle}.get(s.n, Presented)(*a)
    def __getattr__(s, a):
        if a == "isChannelAndNotMegaGroup": return lambda c: not c.megagroup
        if a == "isEncryptedDialog": return lambda d: False
        if a == "forLanguageTag": return lambda t: Item(getDisplayLanguage=lambda l: {"en": "英语", "zh": "中文"}.get(t, t))
        return Any()
mod("java", jclass=lambda n: J(n), dynamic_proxy=lambda c: object)

path = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "auto_chat_translate.plugin")
ns = {"__name__": "plug"}; exec(compile(open(path, encoding="utf-8").read(), "plug", "exec"), ns)
C = ns["AutoChatTranslatePlugin"]
fails = []; n_pass = [0]
def chk(name, cond):
    print(("PASS " if cond else "FAIL ") + name)
    if cond: n_pass[0] += 1
    else: fails.append(name)
def fresh(st=None):
    global P
    tc.tr.clear(); tc.hid.clear(); STACK.clear(); OPENED.clear(); UIQ.clear(); DEFER[0] = False
    P = C(); P._bulletin = lambda t: None
    if st: P._st.update(st)
    P.on_plugin_load(); P._accounts = [(0,)]
    return P
def last_rec(): return P._recs[-1] if P._recs else {}

# 1. 频道 → 评论区：messagesDidLoad 带的是讨论组 id；插件开启讨论组的翻译，记录标成「频道名 · 评论」
fresh()
STACK[:] = [ChatFrag(CHAN), ChatFrag(GROUP, comments=True)]
P._on_chat_loaded(0, GROUP)
r = last_rec()
chk("comments: plugin turns on the discussion group (same dialog the client bar uses)", tc.isTranslatingDialog(GROUP))
chk("comments: channel itself untouched", not tc.isTranslatingDialog(CHAN))
chk("comments: record ctx/ch/chid/post", r.get("ctx") == "cmt" and r.get("ch") == "Throne News" and r.get("chid") == 100 and r.get("post") == 55 and r.get("did") == GROUP)
chk("comments: record title '频道名 · 评论'", P._rec_title(r) == "Throne News · 评论")
chk("comments: record subtitle starts with 评论区", P._fmt_sub(r).startswith("评论区 · "))
chk("comments: record detail names the discussion group", "Throne Chat" in P._opt_msg(r))
texts = [getattr(i, "text", "") for i in P._rec_items()]
chk("comments: timeline row shows '频道名 · 评论'", "Throne News · 评论" in texts)
logs = "\n".join(P._logs)
chk("comments: dev log has English context line + version header",
    "channel comments thread" in logs and f"v{ns['__version__']} [CHAT]" in logs and "评论" not in logs)
chk("comments: source = plugin", P._src.get(f"0:{GROUP}") == "p")

# 2. 预加载历史时客户端先发 messagesDidLoad、再 presentFragment：开启在下一帧，记录时已能认出评论区
fresh(); DEFER[0] = True
STACK[:] = [ChatFrag(CHAN)]
P._on_chat_loaded(0, GROUP)
STACK.append(ChatFrag(GROUP, comments=True))   # 同一次广播里客户端压栈
flush()
chk("race: record still tagged as comments", last_rec().get("ctx") == "cmt" and tc.isTranslatingDialog(GROUP))

# 3. 评论区里自己点「翻译为…」/「显示原文」→ 人工记录（属于讨论组），标成评论区
fresh()
STACK[:] = [ChatFrag(CHAN), ChatFrag(GROUP, comments=True)]
P._state[f"0:{GROUP}"] = False
tc.tr[GROUP] = True; P._on_translate_changed(0, GROUP, True)
chk("manual in comments: manual source on discussion group", P._src.get(f"0:{GROUP}") == "m")
m = P._man.get(f"0:{GROUP}") or {}
chk("manual in comments: manual record tagged", m.get("ctx") == "cmt" and P._rec_title(m) == "Throne News · 评论")
man_texts = [getattr(i, "text", "") for i in P._rec_items()]
chk("manual list shows '频道名 · 评论'", man_texts.count("Throne News · 评论") >= 2)
# 之后直接打开讨论组：同一个人工记录生效，不代点；也不再标评论区
tc.tr[GROUP] = False; P._state[f"0:{GROUP}"] = False
STACK[:] = [ChatFrag(GROUP)]
P._on_chat_loaded(0, GROUP)
chk("group opened directly after manual in comments: no tap", not tc.isTranslatingDialog(GROUP))
chk("group opened directly: no comments context", P._cmt_ctx(0, GROUP) is None)

# 4. 插件自己的开启不算人工
fresh()
STACK[:] = [ChatFrag(GROUP, comments=True)]
P._on_chat_loaded(0, GROUP)
chk("own toggle in comments not counted as manual", P._src.get(f"0:{GROUP}") == "p" and not any(x.get("kind", "").startswith("manual") for x in P._recs))

# 5. 生效范围按群组（讨论组），不按频道
fresh({"scope_groups": False, "scope_channels": True})
STACK[:] = [ChatFrag(GROUP, comments=True)]
P._on_chat_loaded(0, GROUP)
chk("scope groups=off channels=on: comments skipped (out_of_scope supergroup)",
    not tc.isTranslatingDialog(GROUP) and "out_of_scope(type=supergroup)" in "\n".join(P._logs))
fresh({"scope_groups": True, "scope_channels": False})
STACK[:] = [ChatFrag(GROUP, comments=True)]
P._on_chat_loaded(0, GROUP)
chk("scope groups=on channels=off: comments translated", tc.isTranslatingDialog(GROUP))

# 6. 例外按讨论组；频道的例外不覆盖它的评论区（和客户端一样是两个对话）
fresh({"exc_chat": {f"0:{GROUP}": {"title": "Throne Chat", "type": "supergroup", "ts": 1}}})
STACK[:] = [ChatFrag(GROUP, comments=True)]
P._on_chat_loaded(0, GROUP)
chk("exception on discussion group: comments skipped", not tc.isTranslatingDialog(GROUP))
fresh({"exc_chat": {f"0:{CHAN}": {"title": "Throne News", "type": "channel", "ts": 1}}})
STACK[:] = [ChatFrag(GROUP, comments=True)]
P._on_chat_loaded(0, GROUP)
chk("exception on channel only: comments still follow the group", tc.isTranslatingDialog(GROUP))

# 7. 例外页：没加入的讨论组从记录里补进来，名字带上频道，能按频道名搜到
fresh()
STACK[:] = [ChatFrag(GROUP, comments=True)]
P._on_chat_loaded(0, GROUP)
P._dlg_idx = None
grp = P._exc_candidates("group")
lab = [t for k, t, c, a, d in grp if k == f"0:{GROUP}"]
chk("exception list: discussion group labelled with channel", lab == ["Throne Chat（Throne News · 评论）"])
STACK.append(ProfileFrag(0))   # 1.9.4：搜索词记着输入时所在的子页，这里用一个在栈里的页代替
P._exc_search("chat_q_group", "throne news")
rows = [getattr(i, "text", "") for i in P._exc_cat_page("chat", "group")]
chk("exception search by channel name finds discussion group", "Throne Chat（Throne News · 评论）" in rows
    and P._t("h_found", n=1) in rows)
STACK.pop()
P._exc_toggle("chat", f"0:{GROUP}", lab[0], "supergroup", True)
tc.tr.clear(); P._src.clear()
P._on_chat_loaded(0, GROUP)
chk("exception added from list: comments skipped afterwards", not tc.isTranslatingDialog(GROUP))
scope_tip = getattr(P._scope_page("chat")[0], "text", "")
exc_tip = getattr(P._exc_page("chat")[0], "text", "")
chk("scope/exception pages explain comments rule", P._t("cmt_tip") in scope_tip and P._t("cmt_tip") in exc_tip
    and P._t("cmt_tip") not in getattr(P._scope_page("bio")[0], "text", ""))

# 8. 不是评论区的情况：普通群、群里的回复串、话题、资料页压在上面
fresh()
STACK[:] = [ChatFrag(OTHER)]
P._on_chat_loaded(0, OTHER)
chk("plain group: record without ctx", "ctx" not in last_rec() and P._rec_title(last_rec()) == "Plain Group")
STACK[:] = [ChatFrag(OTHER, thread=True)]
chk("reply thread in a group: not comments", P._cmt_ctx(0, OTHER) is None)
STACK[:] = [ChatFrag(OTHER, topic=True, thread=True)]
chk("forum topic: not comments", P._cmt_ctx(0, OTHER) is None)
STACK[:] = [ChatFrag(CHAN), ChatFrag(GROUP, comments=True), ProfileFrag(GROUP)]
c = P._cmt_ctx(0, GROUP)
chk("profile opened on top of comments: still found under it", c and c["chid"] == 100)
STACK[:] = [ChatFrag(GROUP, comments=True), ChatFrag(GROUP)]
chk("group chat on top of its comments: top one wins (not comments)", P._cmt_ctx(0, GROUP) is None)
chk("positive id / None never comments", P._cmt_ctx(0, 5) is None and P._cmt_ctx(0, None) is None)
STACK[:] = [ChatFrag(GROUP, comments=True, chid=0, post=0, orig=CHATS[100])]
c = P._cmt_ctx(0, GROUP)
chk("no fwd_from: falls back to replyOriginalChat", c and c["chid"] == 100 and c["ch"] == "Throne News" and c["post"] == 0)

# 9. 打开评论区记录：频道在缓存里 → 打开频道并定位帖子；否则打开讨论组
fresh()
rc = {"acc": 0, "did": GROUP, "ctx": "cmt", "ch": "Throne News", "chid": 100, "post": 55, "kind": "auto"}
STACK[:] = [Item(presentFragment=lambda f: None, getParentLayout=lambda: Layout(), getDialogId=lambda: 0)]
P._open_chat(rc)
chk("open comments record -> channel at post", OPENED and OPENED[-1] == {"chat_id": 100, "message_id": 55})
P._open_chat(dict(rc, chid=999))
chk("channel not cached -> discussion group", OPENED[-1] == {"chat_id": 300})
P._open_chat({"acc": 0, "did": OTHER, "kind": "auto"})
chk("normal record unchanged", OPENED[-1] == {"chat_id": 400})

# 10. 保存和读回：新字段校验
fresh({"plugin_records": [
    {"acc": 0, "did": GROUP, "ts": 5, "title": "Throne Chat", "type": "supergroup", "kind": "auto", "ctx": "cmt", "ch": "N" * 999, "chid": "x", "post": -3},
    {"acc": 0, "did": OTHER, "ts": 6, "title": "Plain Group", "ctx": "weird", "ch": "z"}],
    "manual_meta": {f"0:{GROUP}": {"acc": 0, "did": GROUP, "ctx": "cmt", "ch": "Throne News", "chid": 100, "post": 7, "kind": "manual_on"}}})
a, b = P._recs
chk("load: ctx kept, ch truncated, bad ints -> 0", a["ctx"] == "cmt" and len(a["ch"]) == ns["_TITLE_CHARS"] and a["chid"] == 0 and a["post"] == 0)
chk("load: unknown ctx dropped with its fields", "ctx" not in b and "ch" not in b)
chk("load: manual meta keeps comments", P._man[f"0:{GROUP}"]["ctx"] == "cmt" and P._man[f"0:{GROUP}"]["post"] == 7)

# 11. ⋮ 翻译状态（在讨论组本身打开时）说明它是哪个频道的评论区
fresh()
txt = P._status_text(0, GROUP)
chk("status text in discussion group names the channel", P._t("st_cmt", c="Throne News") in txt)
chk("status text in plain group has no comments line", "Throne News" not in P._status_text(0, OTHER))

# 12. 四种界面语言
r = {"ctx": "cmt", "ch": "Ch", "title": "G"}
outs = []
for i in range(4):
    P._st["ui_lang"] = i
    outs.append((P._rec_title(r), P._fmt_sub(dict(r, type="supergroup")).split(" · ")[0], P._opt_msg(r)))
chk("Chinese only: legacy ui_lang ignored, titles identical and include channel", len({o[0] for o in outs}) == 1 and all("Ch" in o[0] for o in outs))
chk("Chinese only: type label + note with group", len({o[1] for o in outs}) == 1 and all("G" in o[2] for o in outs))
print("   samples:", [o[0] for o in outs])

print(f"{n_pass[0]} checks passed")
print("ALL PASS" if not fails else "SOME FAIL")
