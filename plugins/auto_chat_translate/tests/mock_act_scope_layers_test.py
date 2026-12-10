# 1.9.8 分层生效范围（数据层 + 设置页）：迁移、主项同步、细分类型、评论区补认 / toggle 前放弃
# 复用 mock_act_channel_comments_test 的假对象环境。用法：python3 mock_act_scope_layers_test.py [插件路径]
import runpy, sys, os, io, contextlib
here = os.path.dirname(os.path.abspath(__file__))
sys.argv = [os.path.join(here, "mock_act_channel_comments_test.py")] + sys.argv[1:]
with contextlib.redirect_stdout(io.StringIO()):
    G = runpy.run_path(os.path.join(here, "mock_act_channel_comments_test.py"), run_name="m192")["fresh"].__globals__
fresh, STACK, ChatFrag, tc, Item = G["fresh"], G["STACK"], G["ChatFrag"], G["tc"], G["Item"]
GROUP, CHAN, OTHER, CHATS, MC = G["GROUP"], G["CHAN"], G["OTHER"], G["CHATS"], G["MC"]
UIQ, DEFER, flush = G["UIQ"], G["DEFER"], G["flush"]
fails = []; n = [0]
def chk(name, cond):
    print(("PASS " if cond else "FAIL ") + name)
    if cond: n[0] += 1
    else: fails.append(name)
def logs(): return "\n".join(G["P"]._logs)

# 1. 默认（全新安装）：与 1.9.7 旧默认等价，主项同步写入，scope_v=2
P = fresh()
chk("defaults: chat bots off, everything else on",
    all(P._scope_on("chat", c) == (c != "bots") for c in P._SCOPE_ITEMS["chat"]))
chk("defaults: bio all on", all(P._scope_on("bio", c) for c in P._SCOPE_ITEMS["bio"]))
chk("main keys synced", P._st.get("scope_m_private") is True and P._st.get("scope_m_groups") is True
    and P._st.get("scope_m_channels") is True and P._st.get("bio_scope_m_private") is True
    and P._st.get("bio_scope_m_groups") is True)
chk("scope_v=2 and one migration log line", P._st.get("scope_v") == 2 and logs().count("SCOPE migrated") == 1)
chk("fresh install: no sub keys written", not any(k in P._st for k in ("scope_contacts", "scope_gsuper", "scope_chan", "bio_scope_gbasic")))

# 2. 迁移：只写与默认不同的值
P = fresh({"scope_private": False, "scope_groups": False, "scope_channels": True, "bio_scope_private": False, "bio_scope_groups": True})
chk("migrate private→contacts/noncontacts/secret off", all(P._st.get(k) is False for k in ("scope_contacts", "scope_noncontacts", "scope_secret")))
chk("migrate groups→gbasic/gsuper/gforum/cmt off", all(P._st.get(k) is False for k in ("scope_gbasic", "scope_gsuper", "scope_gforum", "scope_cmt")))
chk("migrate channels=default: scope_chan not written", "scope_chan" not in P._st)
chk("migrate bio private→contacts/noncontacts off; bio groups default not written",
    P._st.get("bio_scope_contacts") is False and P._st.get("bio_scope_noncontacts") is False and "bio_scope_gbasic" not in P._st)
chk("migrate: main keys follow (cmt now under channels: groups off → channels partial → m_channels off)",
    P._st.get("scope_m_private") is False and P._st.get("scope_m_groups") is False
    and P._st.get("scope_m_channels") is False and P._st.get("bio_scope_m_private") is False)
chk("groups: chat channels = chan + cmt, groups = gbasic/gsuper/gforum",
    P._SCOPE_GROUPS["chat"]["channels"] == ("chan", "cmt") and P._SCOPE_GROUPS["chat"]["groups"] == ("gbasic", "gsuper", "gforum"))
# 迁移只做一次：之后旧键再变也不影响
st = dict(P._st); st["scope_channels"] = False
P = fresh(st)
chk("migration runs once (scope_v=2)", "scope_chan" not in P._st and "SCOPE migrated" not in logs())

# 3. 细分类型
P = fresh()
mc = MC()
CHATS[600] = Item(id=600, title="F", megagroup=True, forum=True)
CHATS[601] = Item(id=601, title="B", megagroup=False, forum=False)
chk("supergroup → gsuper", P._scope_item(mc, OTHER) == "gsuper")
chk("forum → gforum", P._scope_item(mc, -600) == "gforum")
chk("channel → chan / bio channels", P._scope_item(mc, CHAN) == "chan" and P._scope_item(mc, CHAN, "bio") == "channels")
chk("comments → cmt", P._scope_item(mc, GROUP, cmt=True) == "cmt")
U = {7: Item(bot=False, contact=True), 8: Item(bot=False, contact=False), 9: Item(bot=True, contact=False)}
mc.getUser = lambda i: U.get(int(i))
chk("user contact → contacts", P._scope_item(mc, 7) == "contacts")
chk("user non-contact → noncontacts", P._scope_item(mc, 8) == "noncontacts")
chk("user unreadable → noncontacts", P._scope_item(mc, 10) == "noncontacts")
chk("bot → bots", P._scope_item(mc, 9) == "bots")
del CHATS[601]

# 4. 跳过日志格式
P = fresh({"scope_gsuper": False})
DEFER[0] = True
STACK[:] = [ChatFrag(OTHER)]
P._on_translatable(0, OTHER)
chk("skip log: out_of_scope(type=supergroup) item=scope_gsuper",
    "out_of_scope(type=supergroup) item=scope_gsuper" in logs() and not tc.isTranslatingDialog(OTHER))
chk("gsuper off without comments ctx: one recheck queued", len(UIQ) == 1)
flush()
chk("recheck ran once, still skipped (plain group)", not tc.isTranslatingDialog(OTHER) and len(UIQ) == 0)
P._on_translatable(0, OTHER); flush()
chk("recheck only once per dialog", len(UIQ) == 0)
# 评论区：判断时栈里还没有评论区页 → 0.8 秒后补查时认出 → scope_cmt 开 → 开启
P = fresh({"scope_gsuper": False}); DEFER[0] = True   # fresh() 会把 DEFER 复位
STACK[:] = [ChatFrag(CHAN)]
P._on_translatable(0, GROUP)
chk("comments not yet recognized + gsuper off: skipped first", not tc.isTranslatingDialog(GROUP))
STACK[:] = [ChatFrag(CHAN), ChatFrag(GROUP, comments=True)]
flush(); DEFER[0] = False
chk("recheck recognizes comments (scope_cmt on): enabled", tc.isTranslatingDialog(GROUP))
# 评论区开关
P = fresh({"scope_cmt": False})
STACK[:] = [ChatFrag(CHAN), ChatFrag(GROUP, comments=True)]
P._on_chat_loaded(0, GROUP)
chk("scope_cmt off: comments skipped with item=scope_cmt", not tc.isTranslatingDialog(GROUP) and "item=scope_cmt" in logs())
P = fresh({"scope_cmt": False, "scope_gsuper": True})
STACK[:] = [ChatFrag(GROUP)]
P._on_chat_loaded(0, GROUP)
chk("scope_cmt off, group opened directly: translated (gsuper on)", tc.isTranslatingDialog(GROUP))
# toggle 前才认出评论区且 scope_cmt 关 → 放弃
P = fresh({"scope_cmt": False}); DEFER[0] = True
STACK[:] = [ChatFrag(CHAN)]
P._on_translatable(0, GROUP)
STACK[:] = [ChatFrag(CHAN), ChatFrag(GROUP, comments=True)]
flush(); DEFER[0] = False
chk("comments recognized right before toggle + scope_cmt off: aborted", not tc.isTranslatingDialog(GROUP) and "AUTO_ON_ABORT" in logs())
chk("settings snapshot lists new keys", "scope_on=" in logs() and "'gsuper'" in logs())


# 5. 设置页（分层）
def is_sw(it): return hasattr(it, "on_change") and hasattr(it, "key")
def is_text(it): return hasattr(it, "on_click")
def row(items, text):
    return [it for it in items if getattr(it, "text", None) == text]
def keys(items): return [it.key for it in items if is_sw(it)]
def toggle(P, it, v):   # 模拟客户端：先写开关的键，再回调
    P._st[it.key] = v; it.on_change(v)
P = fresh()
pg = P._scope_page("chat")
L = P._scope_lbl
chk("ui: first row is intro Divider with cmt_tip", hasattr(pg[0], "text") and P._t("cmt_tip") in pg[0].text)
chk("ui: empty Dividers between 4 groups", sum(1 for it in pg[1:] if not hasattr(it, "text")) == 3)
chk("ui: chat default: private all on → main Switch + 3 sub switches",
    keys(pg)[:4] == ["scope_m_private", "scope_contacts", "scope_noncontacts", "scope_secret"])
chk("ui: bots single switch (off by default)", "scope_bots" in keys(pg) and not P._scope_on("chat", "bots"))
chk("ui: channels group has chan + cmt", keys(pg)[-3:] == ["scope_m_channels", "scope_chan", "scope_cmt"])
chk("ui: no legacy keys written by UI", not any(k in keys(pg) for k in ("scope_private", "scope_groups", "scope_channels")))
chk("ui: icons (secret / topics)", next(it for it in pg if getattr(it, "key", "") == "scope_secret").icon == "msg_secret"
    and next(it for it in pg if getattr(it, "key", "") == "scope_gforum").icon == "msg_topics")
chk("ui: no Text key collides with data keys", all(not getattr(it, "key", None) for it in pg if is_text(it)))
m = next(it for it in pg if getattr(it, "key", "") == "scope_m_private")
sub0 = m.subtext
chk("ui: summary all-on groups by name", P._scope_summary("chat") == "、".join([L("private"), L("groups"), L("channels")]))
# 子项关一个 → 部分开：主项换成 Text「部分开启 2/3」
sw = next(it for it in pg if getattr(it, "key", "") == "scope_secret")
toggle(P, sw, False)
chk("ui: sub off → main key synced False", P._st.get("scope_m_private") is False)
pg = P._scope_page("chat")
t = row(pg, L("private"))[0]
chk("ui: partial → main is Text without key, subtext 部分开启 2/3", is_text(t) and not getattr(t, "key", None)
    and t.subtext == P._t("sc_part", n=2, m=3) and t.icon == "msg_contacts")
chk("ui: partial → sub switches still shown", "scope_contacts" in keys(pg) and "scope_secret" in keys(pg))
chk("ui: partial summary lists on sub-items", P._scope_summary("chat").startswith(L("private") + "（" + L("contacts") + "、" + L("noncontacts") + "）"))
chk("ui: _fix_rows gives partial Text a crc32 link_alias", (P._fix_rows([t])[0].link_alias or "").startswith("r"))
# 点按部分开 → 全开
rev0 = P._st.get("ui_rev"); t.on_click()
chk("ui: tap partial → all sub-items on + main synced", all(P._scope_on("chat", c) for c in ("contacts", "noncontacts", "secret"))
    and P._st.get("scope_m_private") is True)
chk("ui: tap partial → settings page rebuilt (ui_rev bumped) + log", P._st.get("ui_rev") != rev0 and "scope partial tap scope_m_private -> on" in logs())
flush()
pg = P._scope_page("chat")
chk("ui: after tap main is Switch again", is_sw(row(pg, L("private"))[0]))
# 子项全关 → 主项关、子项隐藏
for k in ("scope_contacts", "scope_noncontacts", "scope_secret"):
    toggle(P, next(it for it in P._scope_page("chat") if getattr(it, "key", "") == k), False)
pg = P._scope_page("chat")
m = row(pg, L("private"))[0]
chk("ui: all subs off → main Switch off, subs hidden", is_sw(m) and m.default is False and P._st.get("scope_m_private") is False
    and not any(k in keys(pg) for k in ("scope_contacts", "scope_noncontacts", "scope_secret")))
chk("ui: Switch subtext fixed across states", m.subtext == sub0)
chk("ui: all-off group omitted from summary", L("private") not in P._scope_summary("chat"))
# 主项开 → 子项全开
toggle(P, m, True)
chk("ui: main on → all subs on", all(P._st.get(k) is True for k in ("scope_contacts", "scope_noncontacts", "scope_secret")))
pg = P._scope_page("chat")
chk("ui: main on → subs shown", all(k in keys(pg) for k in ("scope_contacts", "scope_noncontacts", "scope_secret")))
# 主项关 → 子项全关
toggle(P, row(pg, L("groups"))[0], False)
chk("ui: main off → all group subs off", not any(P._scope_on("chat", c) for c in ("gbasic", "gsuper", "gforum"))
    and P._scope_on("chat", "cmt"))
chk("ui: summary hierarchical", P._scope_summary("chat") == "、".join([L("private"), L("channels")]))
toggle(P, next(it for it in P._scope_page("chat") if getattr(it, "key", "") == "scope_chan"), False)
chk("ui: summary partial channels", P._scope_summary("chat").endswith(L("channels") + "（" + L("cmt") + "）"))
P._st.update({k: False for k in ("scope_contacts", "scope_noncontacts", "scope_secret", "scope_cmt")}); P._scope_sync("chat")
chk("ui: nothing on → scope_none", P._scope_summary("chat") == P._t("scope_none"))
# 简介
P = fresh()
pb = P._scope_page("bio")
chk("ui bio: no secret, no cmt, no cmt_tip", not any(k in keys(pb) for k in ("bio_scope_secret", "bio_scope_cmt"))
    and P._t("cmt_tip") not in pb[0].text)
chk("ui bio: private=[contacts,noncontacts], groups=[gbasic,gsuper,gforum], channels single",
    keys(pb) == ["bio_scope_m_private", "bio_scope_contacts", "bio_scope_noncontacts", "bio_scope_bots", "bio_scope_m_groups",
                 "bio_scope_gbasic", "bio_scope_gsuper", "bio_scope_gforum", "bio_scope_channels"])
chk("ui bio: all-on summary", P._scope_summary("bio") == "、".join(L(r) for r in ("private", "bots", "groups", "channels")))
# 四语言
need = ("sc_contacts", "sc_noncontacts", "sc_gbasic", "sc_cmt", "sc_part", "cmt_tip", "groups", "private", "bots", "channels",
        "t_secret", "t_supergroup", "t_forum", "t_channel", "scope_none", "scope_sep")
T = P._t.__globals__["_T"]
chk("i18n: all scope strings in zh/ru/en/fa", all(k in T[l] for l in ("zh", "ru", "en", "fa") for k in need))
chk("i18n: sc_part formats in 4 languages", all("2" in T[l]["sc_part"].format(n=2, m=3) and "3" in T[l]["sc_part"].format(n=2, m=3) for l in T))
chk("i18n: cmt_tip no longer says comments count as groups", "算作群组" not in T["zh"]["cmt_tip"] and "share" in T["en"]["cmt_tip"])
chk("i18n: cmt_note points to channel-comments item", "频道评论区" in T["zh"]["cmt_note"] and "Channel comments" in T["en"]["cmt_note"])
outs = []
for i in range(4):
    P._ui_lang = None; P._st["ui_lang"] = i
    P._st["scope_secret"] = False; P._scope_sync("chat")
    outs.append((P._scope_summary("chat"), [getattr(it, "subtext", "") for it in P._scope_page("chat") if is_text(it)]))
chk("i18n: summaries differ per language and partial row present", len({o[0] for o in outs}) == 4 and all(o[1] for o in outs))
print("   samples:", [o[0] for o in outs])

print(f"{n[0]} checks passed")
print("ALL PASS" if not fails else "SOME FAIL")
