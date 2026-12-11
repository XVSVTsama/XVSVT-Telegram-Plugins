"""
Jump To Latest：打开聊天直接到最新消息；未读 @ 与回复显示在置顶栏

原理（零 Hook）：
  打开聊天时，客户端加载第一批消息（无未读为 load_type 2，有未读时变成 3，围绕首条未读），并发出 NotificationCenter.messagesDidLoad。
  插件收到后调用聊天页的公开方法 scrollToLastMessage，等于替你点到底。
  从链接、通知、搜索、回复跳进来时按「从这些地方跳进来时」决定；群组回复串、定时消息时不动。群组话题按群组处理，照常到底。
  频道评论区（0.5.2）：从「N 评论」打开的评论区按「频道评论区」范围到底，例外跟随所属频道。
  只认真正的触发：打开聊天（该页第一次加载）与回到 Telegram。聊天中途的加载、消息回应、动画、布局变化都不会触发；
  同一聊天一直开着时，到底后冷却期内不再自动到底。没有未读、客户端自己恢复上次阅读位置时，默认不接管（可开）。

  从后台回到聊天（可选）：应用切回前台时，若这段时间的新消息达到设定条数，也自动到底。

  未读 @ 与回复：客户端在到底、整页标为已读时，会把 @ 与回复也一起标为已读（MessagesStorage
    markMessagesAsReadInternal），所以插件在到底前先从本机数据库记下它们（插件自己的待看列表），
    之后置顶栏显示的是这份列表：点过或滚动看到（客户端发出 messagesReadContent）才移除，「全部已读」清空。
    严格边界（0.5.3）：只列这一页里插件自己的到底请求越过的（打开聊天、回到 Telegram、评论区）；
    插件没到底（跳过、例外、冷却、原生位置、你自己滚动）就没有模拟栏；聊天开着时后来的 @ 不加入；
    到底后已在可见区域（最新一条，或格子与可见区相交，相册算一组）的不列，只看已挂在列表上的子视图，不截图。
    有置顶栏时，在置顶栏右侧放一个「@ N」按钮。
    没有置顶栏时，在置顶栏的位置生成一条本地的模拟置顶栏（只在本机显示，不会真的置顶）。
    两者都放在客户端的顶部面板容器（ChatActivityTopPanelLayout）里，客户端会自动让位，不会盖住消息。
    点按打开列表：点一条跳过去；「下一条」跳最早的一条；「全部已读」等于长按 @ 按钮选「全部已读」。
  不联网：列表来自本机缓存；从没加载到本机的 @ 无法列出，只计入数量。

兼容：exteraless、Nagram XF（plugin 版）；AyuGram / exteraGram 能到底，置顶栏按钮取决于客户端布局（找不到就跳过）。
"""

__id__ = "jump_to_latest"
__name__ = "自动到底 Jump To Latest"
__description__ = "打开聊天直接到最新消息；未读 @ 与回复显示在置顶栏，没有置顶时生成本地置顶栏。零 Hook，不联网。"
__author__ = "@XVSVT"
__version__ = "0.5.7"
__min_version__ = "11.12.0"
__permissions__ = ["messages.read"]

import hashlib
import hmac
import os
import re
import time
import traceback
import zlib

from base_plugin import BasePlugin, MenuItemData, MenuItemType
from android_utils import run_on_ui_thread, copy_to_clipboard
from client_utils import get_messages_controller, get_notification_center, get_last_fragment
from hook_utils import get_private_field, set_private_field
from ui.settings import Header, Switch, Divider, Text, Selector, Input
from ui.alert import AlertDialogBuilder
from java import jclass, dynamic_proxy, cast

_LOG_MAX = 400          # 开发者日志最多保留的行数
_LOG_LINE = 600         # 每行最多字符
_CHATS_MAX = 12         # 同时跟踪的聊天页（已关闭的先清掉）
_PEND_ITEMS = 3000      # 所有聊天的待看 @/回复 合计上限（每个聊天另有 200 条上限）
_UNDO_MAX = 5           # 同时显示的「回到原位」按钮
_REC_MAX = 300          # 插件记录最多保留的条数
_REC_SHOW = 100         # 记录页最多显示的条数
_EXC_MAX = 2000         # 例外聊天最多条数
_TQ_KEYS = ("exc_q",)   # 搜索框（0.5.4）：只在内存，不保存；离开或重新打开该页时清空
_TQ_HOLD = 5.0          # 认不出当前页时，最后一次在页内操作后保留搜索的秒数
_IDX_MAX = 1000         # 例外页候选：每个账号最多读取的最近对话数
_IDX_TTL = 60           # 候选对话索引的缓存秒数
_RE_ID = re.compile(r"(?<![\w.])-?\d{9,}(?![\w.])")   # 复制日志时匿名化：9 位以上的数字（对话、用户 id）；消息 id 一般更短，保留原值便于比对
_RE_AT = re.compile(r"@[A-Za-z][A-Za-z0-9_]{3,}")
# 生效范围（0.5.5 分层）：(主项, 标题, 子项, 图标)；子项即细分类型。comments：频道评论区（0.5.2），例外跟随所属频道
# 数据键 sc_<细分类型>（真值）；控件键 ss_<主项/子项>（只给开关显示用，由 _sc_sync 跟数据对齐），两者不重名。
_GROUPS = (("pm", "c_pm", ("contact", "noncont", "secret"), "msg_folders_private"),
           ("bot", "c_bot", (), "msg_bot"),
           ("grp", "c_group", ("basic", "super", "forum"), "msg_groups"),
           ("chn", "c_channel", ("channel", "comments"), "msg_channel"))
_CATS = ("contact", "noncont", "secret", "bot", "basic", "super", "forum", "channel", "comments")
_ICONS = {"contact": "msg_contacts", "noncont": "msg_contact_add", "secret": "msg_secret", "basic": "msg_folders_groups",
          "super": "msg_groups_create", "forum": "msg_topics", "channel": "msg_folders_channels", "comments": "msg_discussion"}
_OLD_SCOPE = (("jump_pm", ("contact", "noncont", "secret")), ("jump_bot", ("bot",)),
              ("jump_group", ("basic", "super", "forum")), ("jump_channel", ("channel",)), ("jump_comments", ("comments",)))

_T = {
    "zh": {
        "exc": "例外", "exc_sum": "{n} 个聊天不自动到底", "exc_none": "无", "exc_intro": "这里的聊天打开或回到 Telegram 时都不自动到底，停在客户端原本的位置。未读 @ 与回复栏照常显示。", "search": "搜索名称、@用户名或 id", "q_clear": "清除搜索（{n} 个结果）", "q_now": "当前搜索：{q}。离开本页或重新打开时自动清除", "h_exc_sel": "已设例外（{n}）", "h_found": "搜索结果（{n}）", "h_all": "最近的对话（{n}）", "exc_clear": "清除全部例外（{n}）", "exc_more": "只显示前 100 个，请用搜索缩小范围", "rec": "插件记录", "rec_sum": "{n} 条", "rec_intro": "插件替你自动到底的记录，最新的在前。点按打开聊天。", "rec_clear": "删除全部记录（{n}）", "rec_empty": "暂无记录", "rec_open": "打开时到底", "rec_open_from": "打开时到底 · 来自{x}", "rec_resume": "回到 Telegram 时到底 · {n} 条新消息", "rec_head": "全部记录（{n}）", "menu": "到底状态", "st_title": "到底状态", "st_cat": "类型：{x}", "st_scope_in": "生效范围：包含", "st_scope_out": "生效范围：不包含", "st_exc_yes": "例外：是，本聊天不自动到底", "st_exc_no": "例外：否", "st_last": "这次打开：{x}", "st_unknown": "这次打开：没有记录（插件加载前打开的聊天）", "st_jumped": "插件已自动到底", "st_jumped_from": "插件已自动到底（来自{x}）", "st_resume": "回到 Telegram 时插件已自动到底", "st_exc_add": "设为例外", "st_exc_del": "取消例外", "st_done_add": "已设为例外", "st_done_del": "已取消例外", "w_switch": "没有到底：主开关已关闭", "w_mode": "没有到底：特殊聊天模式（如定时消息）", "w_thread": "没有到底：群组里的回复串", "w_from": "没有到底：从「{x}」进入，该来源设为停在原处", "w_nounread": "没有到底：没有未读，本来就在底部", "w_scope": "没有到底：生效范围不包含「{x}」", "w_exc": "没有到底：本聊天是例外", "w_preview": "没有到底：原生预览中，插件不工作", "log_head": "共 {n} 条，错误 {e}，警告 {w}", "log_recent": "最近 100 条（点按复制该条）",
        "h_general": "通用", "ui_lang": "界面语言",
        "h_jump": "到最新消息", "jump": "打开聊天直接到底",
        "jump_sub": "有未读时打开聊天直接到底",
        "long_top": "长消息从开头显示", "long_top_sub": "插件替你到底后，最新一条消息（相册算一整组）的开头若被顶部栏挡住，就把它的开头滚到顶部栏下方。放得下时不动。只对插件自己的到底生效",
        "native_bottom": "接管客户端原生的回到底部", "native_bottom_sub": "关（默认）：插件只在有未读时替你到底；没有未读、客户端自己停在你上次看到的位置（右下角有原生的向下按钮）时不动。开：这种情况也到底（0.5.1 及以前的行为）。消息回应、动画、加载更多等聊天中的变化无论开关如何都不会触发到底", "cool_sec": "同一聊天再次到底的冷却（秒）", "cool_sec_sub": "1–600 的整数，当前：{n} 秒。聊天一直开着时，插件到底后这段时间内不再自动到底（打开聊天与回到 Telegram 都算）；重新打开聊天不受限", "c_comments": "频道评论区", "o_restore": "上次看到的位置", "w_native": "没有到底：没有未读，客户端停在上次看到的位置（「接管客户端原生的回到底部」已关）", "w_cool": "回到 Telegram 时没有到底：冷却中，{n} 秒内已到底过", "w_late": "没有到底：插件加载前就打开的聊天，聊天中的加载不算打开", "rec_comments": "打开评论区时到底", "st_parent": "评论区的例外跟随所属频道：{x}",
        "frm": "从这些地方跳进来时", "from_all": "全部到底", "from_stay": "{x}：停在原处", "from_note": "开（默认）：照样到底，跳到的那条不会被高亮。关：停在客户端原本的位置（跳到的那条或第一条未读）。", "o_notify": "通知或其他应用", "s_notify": "通知、桌面小部件、快捷方式、浏览器里的 t.me 链接。依据：切回应用后 2.5 秒内打开的聊天", "o_link": "聊天里的链接", "s_link": "在别的聊天里点消息链接、帖子链接", "o_search": "搜索结果", "s_search": "全局搜索、话题搜索、频道帖子搜索、标签", "o_reply": "回复引用", "s_reply": "在别的聊天里点引用了这条消息的回复", "o_fwd": "转发来源", "s_fwd": "点转发消息顶部的来源", "o_media": "媒体与资料页", "s_media": "共享媒体、文件、链接、音乐，以及照片里的「在聊天中显示」", "o_date": "跳到日期", "s_date": "在日历里选日期", "o_preview": "原生预览展开后", "s_preview": "形态二：长按头像的原生预览里插件不工作；在预览里展开成完整聊天时按这里决定", "o_other": "其他", "s_other": "通话记录、统计、管理员日志、动态等",
        "scope": "生效范围", "scope_all": "全部", "scope_none": "无",
        "c_pm": "私聊", "c_bot": "机器人", "c_group": "群组", "c_channel": "频道", "c_contact": "联系人", "c_noncont": "非联系人", "c_secret": "私密聊天", "c_basic": "普通群组", "c_super": "超级群组", "c_forum": "话题群组（论坛）", "sc_intro": "选择在哪些聊天里自动到底。打开主项会显示并开启全部子项，关闭则全部关闭并隐藏；子项全部关掉时主项也会关闭。", "sc_part": "部分开启 {n}/{m}，点按全部开启", "sep": "、", "sc_grp": "{g}（{x}）",
        "h_bar": "未读 @ 与回复", "bar": "在置顶栏显示",
        "bar_sub": "只列插件自动到底越过、到底后不在屏幕上的；没有置顶时显示本地置顶栏",
        "peek": "长按预览原生位置", "peek_sub": "查看没有插件时客户端原本打开的位置，便于排查", "peek_mode": "形态（二选一）", "pm_items": ["一：长按头像以外弹出插件预览", "二：长按头像的原生预览里插件不工作"], "pm_sub0": "长按头像以外的地方：按住时显示客户端原本打开的位置（插件不跳、不标已读），松手关闭；长按头像仍是原生预览。代价：长按不再进入多选，已在多选时照常。", "pm_sub1": "长按头像打开的原生预览里，插件不到底、不加栏，什么都不做。展开成完整聊天后是否到底，在「从这些地方跳进来时」里设置。长按其他地方照常多选。", "h_dev": "开发者日志", "dev_log": "记录开发者日志", "dev_view": "查看日志",
        "dev_count": "{n} 行", "dev_copy": "复制全部", "dev_clear": "清空日志",
        "dev_empty": "暂无日志", "copied": "已复制",
        "bar_title": "未读 @ 与回复 #{n}", "bar_tap": "点按查看",
        "chip": "@ {n}",
        "win_title": "未读 @ 与回复 · {n}",
        "k_mention": "@", "k_reply": "回复",
        "btn_next": "下一条", "btn_read": "全部已读",
        "read_done": "已全部标为已读",
        "jump_note": "到底时，客户端会把整个聊天标为已读，未读 @ 与回复也会一起被清掉。插件会在到底前把它们记下来，留在置顶栏，点过或滚动看到才消失。",
        "resume": "回到 Telegram 时到底",
        "resume_sub": "停在聊天里时把 Telegram 切到后台，回来时自动到底。离开期间的新消息少于下面的条数时不跳",
        "resume_min": "离开期间至少几条新消息",
        "resume_min_sub": "1–50 的整数，当前：{n} 条", "bad_num": "已丢弃：只能填 {lo}–{hi} 的整数，仍为 {n}",
        "undo": "到底后显示「回到原位」按钮", "undo_sub": "点按撤销这一次到底。多次到底时按钮会叠在一起，各自倒计时", "undo_sec": "按钮显示几秒", "undo_sec_sub": "1–600 的整数，当前：{n} 秒", "u_unread": "回到第一条未读", "u_target": "回到跳到的那条", "u_resume": "回到离开时的位置", "u_pos": "回到原位",
        "bar_note": "列表来自本机缓存。从没加载到本机的 @ 无法列出，只计入数量。", "bar_how": "和置顶栏一样：点栏跳到显示的那条，再换下一条（从最新往前）；点右边的列表按钮看全部。置顶栏上的「@ N」：点按跳最新一条，长按看全部。",
        "win_unlisted": "另有 {k} 条不在本机缓存，无法列出。",
        "win_empty": "这 {n} 条都不在本机缓存，无法列出。",
        "media": "[媒体]",
    },
    "en": {
        "exc": "Exceptions", "exc_sum": "{n} chats never jump", "exc_none": "None", "exc_intro": "These chats never jump to the bottom, neither when opened nor when you return to Telegram; they stay where the client opens them. The mentions bar still works.", "search": "Search name, @username or id", "q_clear": "Clear search ({n} results)", "q_now": "Searching: {q}. Cleared automatically when you leave or reopen this page", "h_exc_sel": "Exceptions ({n})", "h_found": "Results ({n})", "h_all": "Recent chats ({n})", "exc_clear": "Clear all exceptions ({n})", "exc_more": "Only the first 100 are shown; use search to narrow down", "rec": "Plugin records", "rec_sum": "{n}", "rec_intro": "Each time the plugin jumped to the bottom for you, newest first. Tap to open the chat.", "rec_clear": "Delete all records ({n})", "rec_empty": "No records yet", "rec_open": "Jumped on open", "rec_open_from": "Jumped on open · from {x}", "rec_resume": "Jumped on return · {n} new", "rec_head": "All records ({n})", "menu": "Jump status", "st_title": "Jump status", "st_cat": "Type: {x}", "st_scope_in": "Scope: included", "st_scope_out": "Scope: not included", "st_exc_yes": "Exception: yes, this chat never jumps", "st_exc_no": "Exception: no", "st_last": "This time: {x}", "st_unknown": "This time: no record (chat opened before the plugin loaded)", "st_jumped": "the plugin jumped to the bottom", "st_jumped_from": "the plugin jumped to the bottom (from {x})", "st_resume": "the plugin jumped to the bottom when you returned", "st_exc_add": "Make exception", "st_exc_del": "Remove exception", "st_done_add": "Added to exceptions", "st_done_del": "Removed from exceptions", "w_switch": "no jump: main switch is off", "w_mode": "no jump: special chat mode (e.g. scheduled)", "w_thread": "no jump: reply thread in a group", "w_from": "no jump: opened from “{x}”, which is set to stay", "w_nounread": "no jump: nothing unread, already at the bottom", "w_scope": "no jump: scope excludes “{x}”", "w_exc": "no jump: this chat is an exception", "w_preview": "no jump: native preview, plugin stays off", "log_head": "{n} entries, {e} errors, {w} warnings", "log_recent": "Latest 100 (tap to copy one)",
        "h_general": "General", "ui_lang": "Interface language",
        "h_jump": "Jump to latest", "jump": "Open chats at the bottom",
        "jump_sub": "When a chat has unread messages, open it at the bottom",
        "long_top": "Show long messages from the start", "long_top_sub": "After the plugin jumps to the bottom, if the top of the newest message (an album counts as one) is hidden under the top bars, scroll so it starts just below them. Nothing happens if it fits. Only for the plugin's own jumps",
        "native_bottom": "Take over native scroll-to-bottom cases", "native_bottom_sub": "Off (default): the plugin jumps only when there are unread messages; with nothing unread, when the client itself reopens the chat where you last were (native down button shown), it leaves it alone. On: jump in that case too (behaviour up to 0.5.1). Reactions, animations, loading more and other in-chat changes never trigger a jump, whatever this is set to", "cool_sec": "Cooldown before another jump in the same chat (s)", "cool_sec_sub": "Whole number 1–600, current: {n} s. While a chat stays open, the plugin does not jump again within this time after a jump (opening and returning to Telegram both count); reopening the chat is not limited", "c_comments": "Channel comments", "o_restore": "Where you last were", "w_native": "no jump: nothing unread, the client reopened where you last were (native scroll-to-bottom takeover is off)", "w_cool": "no jump on return: cooldown, already jumped within {n} s", "w_late": "no jump: chat was open before the plugin loaded; in-chat loads are not an open", "rec_comments": "Jumped on opening comments", "st_parent": "Comments follow the channel's exception: {x}",
        "frm": "When opened from these", "from_all": "Always to the bottom", "from_stay": "{x}: stay", "from_note": "On (default): still go to the bottom; the target message is not highlighted. Off: stay where the client puts you (the target message or the first unread).", "o_notify": "Notifications & other apps", "s_notify": "Notifications, widgets, shortcuts, t.me links from a browser. Detected as a chat opened within 2.5 s after returning to the app", "o_link": "Links in chats", "s_link": "Message or post links tapped in another chat", "o_search": "Search results", "s_search": "Global, topic and channel post search, hashtags", "o_reply": "Quoted replies", "s_reply": "A reply in another chat that quotes this message", "o_fwd": "Forward source", "s_fwd": "The source header of a forwarded message", "o_media": "Media & profile", "s_media": "Shared media, files, links, music, and “Show in chat” in photos", "o_date": "Jump to date", "s_date": "Picking a date in the calendar", "o_preview": "Expanded native preview", "s_preview": "Mode 2: the plugin stays off inside the native avatar preview; this decides what happens when you expand it into the full chat", "o_other": "Other", "s_other": "Call log, statistics, admin log, stories and more",
        "scope": "Applies to", "scope_all": "All", "scope_none": "None",
        "c_pm": "Private chats", "c_bot": "Bots", "c_group": "Groups", "c_channel": "Channels", "c_contact": "Contacts", "c_noncont": "Non-contacts", "c_secret": "Secret chats", "c_basic": "Basic groups", "c_super": "Supergroups", "c_forum": "Topic groups (forums)", "sc_intro": "Choose where the plugin jumps to the bottom. Turning a main item on shows and enables all of its sub-items; turning it off disables and hides them. When every sub-item is off, the main item turns off too.", "sc_part": "Partly on {n}/{m}, tap to enable all", "sep": ", ", "sc_grp": "{g} ({x})",
        "h_bar": "Unread mentions & replies", "bar": "Show in the pinned bar",
        "bar_sub": "Only those the plugin's own jump scrolled past and not on screen after it; a local pinned bar is shown when the chat has no pinned message",
        "peek": "Long-press preview of native position", "peek_sub": "See where the client itself opens a chat without the plugin, for troubleshooting", "peek_mode": "Mode (pick one)", "pm_items": ["1: Plugin preview when long-pressing outside the avatar", "2: Plugin stays off in the native avatar preview"], "pm_sub0": "Long-press anywhere except the avatar: while held, shows where the client itself opens the chat (no plugin jump, nothing marked read); release to close. The avatar keeps the native preview. Cost: long-press no longer starts selection; selection mode works as usual.", "pm_sub1": "In the native preview opened by long-pressing the avatar, the plugin does nothing (no jump, no bar). Whether to jump after expanding it into the full chat is set under “When opened from these”. Long-press elsewhere selects as usual.", "h_dev": "Developer log", "dev_log": "Record developer log", "dev_view": "View log",
        "dev_count": "{n} lines", "dev_copy": "Copy all", "dev_clear": "Clear log",
        "dev_empty": "No log yet", "copied": "Copied",
        "bar_title": "Unread mentions & replies #{n}", "bar_tap": "Tap to view",
        "chip": "@ {n}",
        "win_title": "Unread mentions & replies · {n}",
        "k_mention": "@", "k_reply": "Reply",
        "btn_next": "Next", "btn_read": "Mark all read",
        "read_done": "All marked as read",
        "jump_note": "At the bottom the client marks the whole chat as read, which also clears unread mentions and replies. The plugin saves them first and keeps them in the pinned bar until you tap or scroll to them.",
        "resume": "Jump when you return to Telegram",
        "resume_sub": "If you left Telegram while in a chat, jump to the bottom when you come back. Skipped if fewer new messages than below arrived while you were away",
        "resume_min": "Minimum new messages while away",
        "resume_min_sub": "Whole number 1–50, current: {n}", "bad_num": "Discarded: enter a whole number {lo}–{hi}. Kept {n}",
        "undo": "Show a “Back” button after jumping", "undo_sub": "Tap to undo that jump. Several jumps stack their buttons, each with its own countdown", "undo_sec": "Button shows for (seconds)", "undo_sec_sub": "1–600 s, current: {n} s", "u_unread": "Back to first unread", "u_target": "Back to the target", "u_resume": "Back to where you left", "u_pos": "Back",
        "bar_note": "The list comes from this device's cache. Mentions never loaded on this device are counted but cannot be listed.", "bar_how": "Works like the pinned bar: tap to go to the shown message, then the next one appears (newest first); the list button on the right shows all. The “@ N” on the pinned bar: tap for the newest, long-press for all.",
        "win_unlisted": "{k} more are not cached on this device and cannot be listed.",
        "win_empty": "These {n} are not cached on this device and cannot be listed.",
        "media": "[Media]",
    },
    "ru": {
        "exc": "Исключения", "exc_sum": "чатов без прыжка: {n}", "exc_none": "Нет", "exc_intro": "Эти чаты не прокручиваются вниз ни при открытии, ни при возврате в Telegram и остаются там, где их открывает клиент. Панель упоминаний работает как обычно.", "search": "Поиск по имени, @username или id", "q_clear": "Очистить поиск (найдено: {n})", "q_now": "Поиск: {q}. Очищается сам, когда вы уходите со страницы или открываете её снова", "h_exc_sel": "Исключения ({n})", "h_found": "Найдено ({n})", "h_all": "Недавние чаты ({n})", "exc_clear": "Очистить все исключения ({n})", "exc_more": "Показаны первые 100, уточните поиск", "rec": "Записи плагина", "rec_sum": "{n}", "rec_intro": "Каждый раз, когда плагин прокрутил вниз за вас, новые сверху. Нажмите, чтобы открыть чат.", "rec_clear": "Удалить все записи ({n})", "rec_empty": "Записей нет", "rec_open": "Вниз при открытии", "rec_open_from": "Вниз при открытии · {x}", "rec_resume": "Вниз при возврате · новых: {n}", "rec_head": "Все записи ({n})", "menu": "Статус прокрутки", "st_title": "Статус прокрутки", "st_cat": "Тип: {x}", "st_scope_in": "Область: входит", "st_scope_out": "Область: не входит", "st_exc_yes": "Исключение: да, этот чат не прокручивается", "st_exc_no": "Исключение: нет", "st_last": "В этот раз: {x}", "st_unknown": "В этот раз: нет записи (чат открыт до загрузки плагина)", "st_jumped": "плагин прокрутил вниз", "st_jumped_from": "плагин прокрутил вниз ({x})", "st_resume": "плагин прокрутил вниз при возврате", "st_exc_add": "В исключения", "st_exc_del": "Убрать из исключений", "st_done_add": "Добавлено в исключения", "st_done_del": "Убрано из исключений", "w_switch": "без прокрутки: главный переключатель выключен", "w_mode": "без прокрутки: особый режим чата (например, отложенные)", "w_thread": "без прокрутки: ветка ответов в группе", "w_from": "без прокрутки: переход из «{x}», где выбрано оставаться", "w_nounread": "без прокрутки: непрочитанных нет, уже внизу", "w_scope": "без прокрутки: область не включает «{x}»", "w_exc": "без прокрутки: чат в исключениях", "w_preview": "без прокрутки: родной предпросмотр, плагин не работает", "log_head": "Записей: {n}, ошибок: {e}, предупреждений: {w}", "log_recent": "Последние 100 (нажмите, чтобы скопировать)",
        "h_general": "Общие", "ui_lang": "Язык интерфейса",
        "h_jump": "К последним сообщениям", "jump": "Открывать чат внизу",
        "jump_sub": "Если есть непрочитанные, открывать чат внизу",
        "long_top": "Длинные сообщения — с начала", "long_top_sub": "После прокрутки плагином вниз: если начало последнего сообщения (альбом — целиком) скрыто под верхними панелями, прокрутить так, чтобы оно начиналось сразу под ними. Если помещается — ничего. Только для прокруток самого плагина",
        "native_bottom": "Перехватывать родную прокрутку вниз", "native_bottom_sub": "Выкл. (по умолчанию): плагин прокручивает вниз только при непрочитанных; если непрочитанных нет и клиент сам открывает чат там, где вы остановились (видна родная кнопка «вниз»), плагин ничего не делает. Вкл.: прокручивать и в этом случае (как до 0.5.1). Реакции, анимации, подгрузка и другие изменения в чате никогда не вызывают прокрутку, независимо от этого", "cool_sec": "Пауза перед повторной прокруткой в том же чате (с)", "cool_sec_sub": "Целое 1–600, сейчас: {n} с. Пока чат открыт, после прокрутки плагин не прокручивает снова в течение этого времени (считаются и открытие, и возврат в Telegram); повторное открытие чата не ограничено", "c_comments": "Комментарии каналов", "o_restore": "Место, где вы остановились", "w_native": "без прокрутки: непрочитанных нет, клиент открыл там, где вы остановились (перехват родной прокрутки выключен)", "w_cool": "без прокрутки при возврате: пауза, прокрутка уже была в пределах {n} с", "w_late": "без прокрутки: чат был открыт до загрузки плагина; подгрузка в чате — не открытие", "rec_comments": "Вниз при открытии комментариев", "st_parent": "Комментарии следуют исключению канала: {x}",
        "frm": "При переходе отсюда", "from_all": "Всегда вниз", "from_stay": "{x}: на месте", "from_note": "Вкл. (по умолчанию): всё равно вниз, нужное сообщение не подсвечивается. Выкл.: остаться там, куда откроет клиент (нужное сообщение или первое непрочитанное).", "o_notify": "Уведомления и другие приложения", "s_notify": "Уведомления, виджеты, ярлыки, ссылки t.me из браузера. Определяется как чат, открытый в течение 2,5 с после возврата в приложение", "o_link": "Ссылки в чатах", "s_link": "Ссылки на сообщения или посты в другом чате", "o_search": "Результаты поиска", "s_search": "Глобальный поиск, поиск по темам и постам канала, хэштеги", "o_reply": "Цитаты в ответах", "s_reply": "Ответ в другом чате, цитирующий это сообщение", "o_fwd": "Источник пересылки", "s_fwd": "Заголовок источника пересланного сообщения", "o_media": "Медиа и профиль", "s_media": "Общие медиа, файлы, ссылки, музыка и «Показать в чате» у фото", "o_date": "Переход к дате", "s_date": "Выбор даты в календаре", "o_preview": "Развёрнутый родной предпросмотр", "s_preview": "Режим 2: в родном предпросмотре аватара плагин не работает; здесь решается, что будет при разворачивании в полный чат", "o_other": "Другое", "s_other": "Звонки, статистика, журнал действий, истории и т. д.",
        "scope": "Где работает", "scope_all": "Везде", "scope_none": "Нигде",
        "c_pm": "Личные чаты", "c_bot": "Боты", "c_group": "Группы", "c_channel": "Каналы", "c_contact": "Контакты", "c_noncont": "Не контакты", "c_secret": "Секретные чаты", "c_basic": "Обычные группы", "c_super": "Супергруппы", "c_forum": "Группы с темами (форумы)", "sc_intro": "Выберите, где плагин прокручивает вниз. Включение пункта показывает и включает все его подпункты, выключение — выключает и скрывает их. Когда все подпункты выключены, пункт тоже выключается.", "sc_part": "Частично {n}/{m}, нажмите, чтобы включить все", "sep": ", ", "sc_grp": "{g} ({x})",
        "h_bar": "Непрочитанные упоминания и ответы", "bar": "Показывать в панели закрепа",
        "bar_sub": "Только те, что плагин пролистал при переходе вниз и которых нет на экране после него; если закрепа нет, показывается локальная панель",
        "peek": "Предпросмотр: где откроет клиент", "peek_sub": "Показывает, где клиент сам открывает чат без плагина, для диагностики", "peek_mode": "Режим (один из двух)", "pm_items": ["1: Предпросмотр плагина при долгом нажатии вне аватара", "2: Плагин не работает в родном предпросмотре аватара"], "pm_sub0": "Долгое нажатие вне аватара: пока держите, видно, где клиент сам открывает чат (без прыжка плагина, ничего не прочитывается); отпустите, чтобы закрыть. Аватар — родной предпросмотр. Цена: долгое нажатие не начинает выбор; в режиме выбора всё как обычно.", "pm_sub1": "В родном предпросмотре по долгому нажатию на аватар плагин ничего не делает (без прыжка и панели). Прыгать ли после разворачивания в полный чат — в «При переходе отсюда». Долгое нажатие в другом месте выбирает как обычно.", "h_dev": "Журнал разработчика", "dev_log": "Вести журнал", "dev_view": "Открыть журнал",
        "dev_count": "строк: {n}", "dev_copy": "Копировать всё", "dev_clear": "Очистить журнал",
        "dev_empty": "Журнал пуст", "copied": "Скопировано",
        "bar_title": "Упоминания и ответы #{n}", "bar_tap": "Нажмите, чтобы открыть",
        "chip": "@ {n}",
        "win_title": "Упоминания и ответы · {n}",
        "k_mention": "@", "k_reply": "Ответ",
        "btn_next": "Далее", "btn_read": "Прочитать все",
        "read_done": "Все отмечены прочитанными",
        "jump_note": "Внизу клиент отмечает весь чат прочитанным, и непрочитанные упоминания и ответы тоже сбрасываются. Плагин сохраняет их заранее и держит в панели закрепа, пока вы их не откроете или не прокрутите до них.",
        "resume": "Вниз при возврате в Telegram",
        "resume_sub": "Если вы свернули Telegram, находясь в чате, при возврате он прокрутится вниз. Не прокручивается, если за это время пришло меньше новых сообщений, чем указано ниже",
        "resume_min": "Минимум новых сообщений за время отсутствия",
        "resume_min_sub": "Целое 1–50, сейчас: {n}", "bad_num": "Отклонено: нужно целое число {lo}–{hi}. Оставлено {n}",
        "undo": "Кнопка «Назад» после перехода вниз", "undo_sub": "Нажмите, чтобы отменить этот переход. При нескольких переходах кнопки складываются, у каждой свой отсчёт", "undo_sec": "Сколько секунд показывать", "undo_sec_sub": "1–600 с, сейчас: {n} с", "u_unread": "К первому непрочитанному", "u_target": "К нужному сообщению", "u_resume": "Туда, где вы были", "u_pos": "Назад",
        "bar_note": "Список берётся из кэша устройства. Упоминания, ни разу не загруженные на устройство, учитываются в числе, но не показываются.", "bar_how": "Как панель закрепа: нажатие ведёт к показанному сообщению, затем появляется следующее (от новых к старым); кнопка списка справа показывает все. «@ N» на панели закрепа: нажатие — к самому новому, долгое нажатие — все.",
        "win_unlisted": "Ещё {k} нет в кэше устройства, их нельзя показать.",
        "win_empty": "Этих {n} нет в кэше устройства, их нельзя показать.",
        "media": "[Медиа]",
    },
    "fa": {
        "exc": "استثناها", "exc_sum": "{n} گفتگو بدون رفتن به پایین", "exc_none": "هیچ", "exc_intro": "این گفتگوها نه هنگام باز شدن و نه هنگام بازگشت به Telegram به پایین نمی\u200cروند و همان جای کلاینت می\u200cمانند. نوار اشاره\u200cها مثل همیشه کار می\u200cکند.", "search": "جستجوی نام، @نام کاربری یا شناسه", "q_clear": "پاک کردن جستجو ({n} نتیجه)", "q_now": "جستجو: {q}. با ترک این صفحه یا باز کردن دوبارهٔ آن خودکار پاک می\u200cشود", "h_exc_sel": "استثناها ({n})", "h_found": "نتیجه\u200cها ({n})", "h_all": "گفتگوهای اخیر ({n})", "exc_clear": "پاک کردن همهٔ استثناها ({n})", "exc_more": "فقط ۱۰۰ مورد اول نمایش داده می\u200cشود؛ جستجو را دقیق\u200cتر کنید", "rec": "سوابق افزونه", "rec_sum": "{n}", "rec_intro": "هر بار که افزونه برای شما به پایین رفت، تازه\u200cترین بالا. برای باز کردن گفتگو لمس کنید.", "rec_clear": "حذف همهٔ سوابق ({n})", "rec_empty": "سابقه\u200cای نیست", "rec_open": "رفتن به پایین هنگام باز شدن", "rec_open_from": "رفتن به پایین هنگام باز شدن · از {x}", "rec_resume": "رفتن به پایین هنگام بازگشت · {n} پیام تازه", "rec_head": "همهٔ سوابق ({n})", "menu": "وضعیت رفتن به پایین", "st_title": "وضعیت رفتن به پایین", "st_cat": "نوع: {x}", "st_scope_in": "محدوده: شامل", "st_scope_out": "محدوده: شامل نیست", "st_exc_yes": "استثنا: بله، این گفتگو به پایین نمی\u200cرود", "st_exc_no": "استثنا: خیر", "st_last": "این بار: {x}", "st_unknown": "این بار: سابقه\u200cای نیست (گفتگو پیش از بارگذاری افزونه باز شده)", "st_jumped": "افزونه به پایین رفت", "st_jumped_from": "افزونه به پایین رفت (از {x})", "st_resume": "افزونه هنگام بازگشت به پایین رفت", "st_exc_add": "افزودن به استثناها", "st_exc_del": "حذف از استثناها", "st_done_add": "به استثناها افزوده شد", "st_done_del": "از استثناها حذف شد", "w_switch": "بدون رفتن به پایین: کلید اصلی خاموش است", "w_mode": "بدون رفتن به پایین: حالت ویژهٔ گفتگو (مثلاً زمان\u200cبندی\u200cشده)", "w_thread": "بدون رفتن به پایین: رشتهٔ پاسخ در گروه", "w_from": "بدون رفتن به پایین: ورود از «{x}» که روی ماندن تنظیم شده", "w_nounread": "بدون رفتن به پایین: خوانده\u200cنشده\u200cای نیست، از قبل پایین است", "w_scope": "بدون رفتن به پایین: محدوده «{x}» را شامل نمی\u200cشود", "w_exc": "بدون رفتن به پایین: این گفتگو استثناست", "w_preview": "بدون رفتن به پایین: پیش\u200cنمایش اصلی، افزونه کاری نمی\u200cکند", "log_head": "{n} مورد، {e} خطا، {w} هشدار", "log_recent": "۱۰۰ مورد آخر (برای کپی لمس کنید)",
        "h_general": "عمومی", "ui_lang": "زبان رابط",
        "h_jump": "رفتن به آخرین پیام", "jump": "باز کردن گفتگو در پایین",
        "jump_sub": "وقتی پیام خوانده‌نشده هست، گفتگو در پایین باز شود",
        "long_top": "نمایش پیام‌های بلند از ابتدا", "long_top_sub": "پس از اینکه افزونه به پایین رفت، اگر ابتدای آخرین پیام (آلبوم یک پیام حساب می‌شود) زیر نوارهای بالا پنهان باشد، طوری جابه‌جا می‌کند که درست زیر آن‌ها شروع شود. اگر جا شود کاری نمی‌کند. فقط برای رفتن‌های خود افزونه",
        "native_bottom": "در دست گرفتن رفتن به پایینِ خود کلاینت", "native_bottom_sub": "خاموش (پیش‌فرض): افزونه فقط وقتی پیام خوانده‌نشده هست به پایین می‌رود؛ اگر پیام خوانده‌نشده‌ای نباشد و کلاینت خودش گفتگو را همان جایی که آخرین بار بودید باز کند (دکمهٔ پایینِ کلاینت دیده می‌شود)، کاری نمی‌کند. روشن: در این حالت هم به پایین می‌رود (رفتار تا ۰٫۵٫۱). واکنش‌ها، انیمیشن‌ها، بارگذاری بیشتر و دیگر تغییرات داخل گفتگو هرگز باعث رفتن به پایین نمی‌شوند", "cool_sec": "فاصلهٔ انتظار پیش از رفتن دوباره در همان گفتگو (ثانیه)", "cool_sec_sub": "عدد صحیح ۱ تا ۶۰۰، اکنون: {n} ثانیه. تا وقتی گفتگو باز است، افزونه پس از رفتن به پایین در این مدت دوباره نمی‌رود (باز کردن و بازگشت به Telegram هر دو حساب می‌شوند)؛ باز کردن دوبارهٔ گفتگو محدود نیست", "c_comments": "نظرهای کانال", "o_restore": "جایی که آخرین بار بودید", "w_native": "بدون رفتن به پایین: پیام خوانده‌نشده‌ای نیست و کلاینت همان جای قبلی را باز کرد (در دست گرفتن رفتن به پایینِ کلاینت خاموش است)", "w_cool": "بدون رفتن به پایین هنگام بازگشت: در فاصلهٔ انتظار، در {n} ثانیهٔ اخیر رفته بود", "w_late": "بدون رفتن به پایین: گفتگو پیش از بارگذاری افزونه باز بود؛ بارگذاری داخل گفتگو باز کردن حساب نمی‌شود", "rec_comments": "رفتن به پایین هنگام باز کردن نظرها", "st_parent": "نظرها از استثنای کانال پیروی می‌کنند: {x}",
        "frm": "هنگام ورود از این‌ها", "from_all": "همیشه به پایین", "from_stay": "{x}: همان‌جا", "from_note": "روشن (پیش‌فرض): باز هم به پایین می‌رود و پیام مقصد برجسته نمی‌شود. خاموش: همان جایی که کلاینت باز می‌کند (پیام مقصد یا اولین خوانده‌نشده).", "o_notify": "اعلان‌ها و برنامه‌های دیگر", "s_notify": "اعلان، ویجت، میان‌بر، پیوند t.me از مرورگر. تشخیص: گفتگویی که تا ۲٫۵ ثانیه پس از بازگشت به برنامه باز شود", "o_link": "پیوند در گفتگوها", "s_link": "پیوند پیام یا پست در گفتگوی دیگر", "o_search": "نتایج جستجو", "s_search": "جستجوی سراسری، موضوع‌ها، پست‌های کانال، هشتگ", "o_reply": "پاسخ نقل‌قول‌شده", "s_reply": "پاسخی در گفتگوی دیگر که این پیام را نقل کرده", "o_fwd": "منبع هدایت", "s_fwd": "سرعنوان منبع پیام هدایت‌شده", "o_media": "رسانه و نمایه", "s_media": "رسانه‌های مشترک، فایل، پیوند، موسیقی و «نمایش در گفتگو» در عکس", "o_date": "رفتن به تاریخ", "s_date": "انتخاب تاریخ در تقویم", "o_preview": "پیش‌نمایش اصلیِ باز‌شده", "s_preview": "حالت ۲: افزونه در پیش‌نمایش اصلی تصویر کاری نمی‌کند؛ این گزینه تعیین می‌کند هنگام باز کردن کامل گفتگو چه شود", "o_other": "سایر", "s_other": "تماس‌ها، آمار، گزارش مدیران، استوری و غیره",
        "scope": "محدوده", "scope_all": "همه", "scope_none": "هیچ",
        "c_pm": "گفتگوی خصوصی", "c_bot": "ربات‌ها", "c_group": "گروه‌ها", "c_channel": "کانال‌ها", "c_contact": "مخاطبان", "c_noncont": "غیرمخاطبان", "c_secret": "گفتگوهای محرمانه", "c_basic": "گروه‌های عادی", "c_super": "ابرگروه‌ها", "c_forum": "گروه‌های موضوعی (انجمن)", "sc_intro": "انتخاب کنید افزونه در کدام گفتگوها به پایین برود. روشن کردن مورد اصلی همهٔ زیرموردها را نشان می\u200cدهد و روشن می\u200cکند و خاموش کردن آن‌ها را خاموش و پنهان می\u200cکند. وقتی همهٔ زیرموردها خاموش شوند، مورد اصلی هم خاموش می\u200cشود.", "sc_part": "بخشی روشن {n}/{m}، برای روشن کردن همه لمس کنید", "sep": "، ", "sc_grp": "{g} ({x})",
        "h_bar": "اشاره‌ها و پاسخ‌های خوانده‌نشده", "bar": "نمایش در نوار سنجاق",
        "bar_sub": "فقط مواردی که پرش خودِ افزونه به پایین از آن‌ها گذشت و پس از آن روی صفحه نیستند؛ اگر پیام سنجاق‌شده نباشد، نوار محلی نمایش داده می‌شود",
        "peek": "پیش‌نمایش جای باز شدن اصلی", "peek_sub": "برای عیب‌یابی: جایی که خود کلاینت بدون افزونه گفتگو را باز می‌کند", "peek_mode": "حالت (یکی از دو)", "pm_items": ["۱: پیش‌نمایش افزونه با لمس طولانی بیرون از تصویر", "۲: افزونه در پیش‌نمایش اصلی تصویر کاری نمی‌کند"], "pm_sub0": "لمس طولانی بیرون از تصویر: تا نگه دارید، جایی که خود کلاینت گفتگو را باز می‌کند نشان داده می‌شود (بدون پرش افزونه و بدون خوانده‌شدن)؛ رها کنید تا بسته شود. تصویر همان پیش‌نمایش اصلی است. هزینه: لمس طولانی انتخاب چندتایی را شروع نمی‌کند؛ در حالت انتخاب مثل همیشه.", "pm_sub1": "در پیش‌نمایش اصلی با لمس طولانی روی تصویر، افزونه هیچ کاری نمی‌کند (بدون پرش و نوار). اینکه پس از باز کردن کامل گفتگو به پایین برود، در «هنگام ورود از این‌ها» تنظیم می‌شود. لمس طولانی جای دیگر مثل همیشه انتخاب می‌کند.", "h_dev": "گزارش توسعه‌دهنده", "dev_log": "ثبت گزارش", "dev_view": "دیدن گزارش",
        "dev_count": "{n} خط", "dev_copy": "کپی همه", "dev_clear": "پاک کردن گزارش",
        "dev_empty": "گزارشی نیست", "copied": "کپی شد",
        "bar_title": "اشاره و پاسخ #{n}", "bar_tap": "برای دیدن لمس کنید",
        "chip": "@ {n}",
        "win_title": "اشاره و پاسخ · {n}",
        "k_mention": "@", "k_reply": "پاسخ",
        "btn_next": "بعدی", "btn_read": "همه خوانده شد",
        "read_done": "همه خوانده‌شده شدند",
        "jump_note": "در پایین، کلاینت کل گفتگو را خوانده‌شده می‌کند و اشاره‌ها و پاسخ‌های خوانده‌نشده هم پاک می‌شوند. افزونه پیش از آن آن‌ها را نگه می‌دارد و در نوار سنجاق نشان می‌دهد تا آن‌ها را باز کنید یا به آن‌ها برسید.",
        "resume": "رفتن به پایین هنگام بازگشت به Telegram",
        "resume_sub": "اگر در یک گفتگو Telegram را به پس‌زمینه بردید، هنگام بازگشت به پایین می‌رود. اگر در این مدت کمتر از تعداد زیر پیام تازه آمده باشد، نمی‌رود",
        "resume_min": "کمترین پیام تازه در مدت غیبت",
        "resume_min_sub": "عدد صحیح ۱ تا ۵۰، اکنون: {n}", "bad_num": "رد شد: فقط عدد صحیح {lo} تا {hi}. همان {n} ماند",
        "undo": "نمایش دکمهٔ «بازگشت» پس از رفتن به پایین", "undo_sub": "برای لغو همین رفتن به پایین لمس کنید. چند بار رفتن، دکمه‌ها را روی هم می‌چیند و هر کدام شمارش خودش را دارد", "undo_sec": "چند ثانیه نمایش داده شود", "undo_sec_sub": "۱ تا ۶۰۰ ثانیه، اکنون: {n}", "u_unread": "بازگشت به اولین خوانده‌نشده", "u_target": "بازگشت به پیام مقصد", "u_resume": "بازگشت به جای قبلی", "u_pos": "بازگشت",
        "bar_note": "فهرست از حافظهٔ این دستگاه است. اشاره‌هایی که هرگز روی دستگاه بارگذاری نشده‌اند شمرده می‌شوند ولی نمایش داده نمی‌شوند.", "bar_how": "مانند نوار سنجاق: با لمس به پیام نمایش‌داده می‌روید و سپس بعدی نمایش داده می‌شود (از جدیدترین)؛ دکمهٔ فهرست در سمت راست همه را نشان می‌دهد. «@ N» روی نوار سنجاق: لمس برای جدیدترین، لمس طولانی برای همه.",
        "win_unlisted": "{k} مورد دیگر در حافظهٔ دستگاه نیست و نمایش داده نمی‌شود.",
        "win_empty": "این {n} مورد در حافظهٔ دستگاه نیست و نمایش داده نمی‌شود.",
        "media": "[رسانه]",
    },
}
_LANGS = ("zh", "ru", "en", "fa")
_LANG_NAMES = ["中文", "Русский", "English", "فارسی"]


# Chaquopy：dynamic_proxy(...) 必须直接作为基类
class _Observer(dynamic_proxy(jclass("org.telegram.messenger.NotificationCenter$NotificationCenterDelegate"))):
    def __init__(self, plugin, handlers):
        super().__init__()
        self._p = plugin
        self._h = handlers

    def didReceivedNotification(self, nid, account, args):
        try:
            fn = self._h.get(int(nid))
            if fn is not None and self._p._alive:
                fn(int(account), args)
        except Exception as e:
            self._p._err("observer", e)


class _Click(dynamic_proxy(jclass("android.view.View$OnClickListener"))):
    def __init__(self, fn):
        super().__init__()
        self._fn = fn

    def onClick(self, v):
        fn = self._fn
        if fn is not None:
            try:
                fn()
            except Exception:
                pass


class _LongClick(dynamic_proxy(jclass("android.view.View$OnLongClickListener"))):
    def __init__(self, fn):
        super().__init__()
        self._fn = fn

    def onLongClick(self, v):
        fn = self._fn
        if fn is not None:
            try:
                fn()
            except Exception:
                pass
        return True


class _Run(dynamic_proxy(jclass("java.lang.Runnable"))):
    def __init__(self, fn):
        super().__init__()
        self._fn = fn

    def run(self):
        fn = self._fn
        if fn is not None:
            fn()


class _Life(dynamic_proxy(jclass("android.app.Application$ActivityLifecycleCallbacks"))):
    """只用 started / stopped 判断应用进入前台、后台；其余方法（含 Android 10 的 pre/post）必须都写出来。"""
    def __init__(self, on_fg, on_bg):
        super().__init__()
        self._fg, self._bg = on_fg, on_bg
        self._res = None
        self._n = 0

    def onActivityStarted(self, a):
        self._n += 1
        if self._n == 1 and self._fg is not None:
            self._fg()

    def onActivityStopped(self, a):
        self._n = max(0, self._n - 1)
        if self._n == 0 and self._bg is not None:
            self._bg()

    def onActivityCreated(self, a, b): pass
    def onActivityResumed(self, a):
        if self._res is not None:
            self._res(True)

    def onActivityPaused(self, a):
        if self._res is not None:
            self._res(False)
    def onActivitySaveInstanceState(self, a, b): pass
    def onActivityDestroyed(self, a): pass
    def onActivityPreCreated(self, a, b): pass
    def onActivityPostCreated(self, a, b): pass
    def onActivityPreStarted(self, a): pass
    def onActivityPostStarted(self, a): pass
    def onActivityPreResumed(self, a): pass
    def onActivityPostResumed(self, a): pass
    def onActivityPrePaused(self, a): pass
    def onActivityPostPaused(self, a): pass
    def onActivityPreStopped(self, a): pass
    def onActivityPostStopped(self, a): pass
    def onActivityPreSaveInstanceState(self, a, b): pass
    def onActivityPostSaveInstanceState(self, a, b): pass
    def onActivityPreDestroyed(self, a): pass
    def onActivityPostDestroyed(self, a): pass


class _Touch(dynamic_proxy(jclass("android.view.View$OnTouchListener"))):
    """只记录“用户摸过列表”，不消费事件（返回 False）。"""
    def __init__(self, fn):
        super().__init__()
        self._fn = fn

    def onTouch(self, v, ev):
        fn = self._fn
        if fn is not None:
            try:
                fn()
            except Exception:
                pass
        return False

_ITC = []


def _item_touch_cls():
    """RecyclerView.OnItemTouchListener：每次按下（含点在消息格子上的回应、按钮）都会先经过它，
    而 View.OnTouchListener 只在子视图不处理时才收到。运行时才建类，找不到这个接口的客户端只是少一层检测。"""
    if not _ITC:
        class _ItemTouch(dynamic_proxy(jclass("androidx.recyclerview.widget.RecyclerView$OnItemTouchListener"))):
            def __init__(self, fn):
                super().__init__()
                self._fn = fn

            def onInterceptTouchEvent(self, rv, ev):
                fn = self._fn
                if fn is not None:
                    try:
                        fn()
                    except Exception:
                        pass
                return False

            def onTouchEvent(self, rv, ev):
                pass

            def onRequestDisallowInterceptTouchEvent(self, b):
                pass
        _ITC.append(_ItemTouch)
    return _ITC[0]


class _PeekLong(dynamic_proxy(jclass("org.telegram.ui.Components.RecyclerListView$OnItemLongClickListenerExtended"))):
    """包住聊天列表原来的长按：头像以外的长按 -> 原生位置预览；其余交回原来的处理。"""
    def __init__(self, plugin, da, lv, orig):
        super().__init__()
        self._p, self.da, self.lv, self.orig = plugin, da, lv, orig
        self.open = None
        self.at = 0.0

    def onItemClick(self, view, pos, x, y):
        p = self._p
        if p is not None:
            try:
                if p._peek_try(self, view, float(x), float(y)):
                    return True
            except Exception as e:
                p._err("peek", e)
        return bool(self.orig.onItemClick(view, pos, x, y)) if self.orig is not None else False

    def onMove(self, dx, dy):
        if self.open is None and self.orig is not None:
            self.orig.onMove(dx, dy)

    def onLongClickRelease(self):
        if self.open is not None:
            if self._p is not None:
                self._p._peek_close(self)
            return
        if self.orig is not None:
            self.orig.onLongClickRelease()


def _invoke(obj, name, *args):
    """调用聊天页的私有方法（反射）。找不到就抛 AttributeError。"""
    cls = obj.getClass()
    while cls is not None:
        for m in cls.getDeclaredMethods():
            if m.getName() == name and len(m.getParameterTypes()) == len(args):
                m.setAccessible(True)
                return m.invoke(obj, *args)
        cls = cls.getSuperclass()
    raise AttributeError(name)


class JumpToLatestPlugin(BasePlugin):

    # ============================================================ lifecycle

    def _load_list(self, key):
        """读回保存的日志；格式不对就丢掉，每行截断。"""
        try:
            v = self.get_setting(key, []) or []
            return [str(x)[:_LOG_LINE] for x in list(v)[-_LOG_MAX:]]
        except Exception:
            return []

    def _load_pend(self):
        """读回保存的待看列表；条目格式不对就丢掉，并套用数量上限。"""
        out = {}
        try:
            raw = self.get_setting("pending", {}) or {}
            for k, p in dict(raw).items():
                try:
                    k = str(k)
                    int(k.split(":")[0]), int(k.split(":")[1])
                    m = [[int(r[0]), str(r[1])[:1], str(r[2])[:40], str(r[3])[:60], int(r[4])]
                         for r in list(p.get("m", []))[-200:]]
                    out[k] = {"m": m, "x": max(0, int(p.get("x", 0) or 0))}
                except Exception:
                    continue
        except Exception:
            return {}
        while len(out) > 300:
            out.pop(next(iter(out)))
        return out

    def on_plugin_load(self):
        self._alive = True
        self._observer = None
        self._accounts = []
        self._chats = {}          # classGuid -> state dict
        self._res_at = self._pause_at = 0.0
        self._logs = self._load_list("dev_log_lines")
        self._num_clean()
        self._log_dirty = False
        # 待看的 @ 与回复："acc:did" -> {"m": [[mid, kind, name, text, date], ...] 旧的在前, "x": 不在本机缓存的条数}
        self._pend = self._load_pend()
        self._pend_dirty = False
        self._sync_at = {}
        self._seen = {}            # 已看过/已点过的 (key, mid)，防止数据库还没更新时又被并回来
        self._life = None
        self._app = None
        self._bg_at = 0.0
        self._peeks = []           # 已包住的聊天列表长按
        self._peek_guids = {}      # 预览聊天页 classGuid -> 编号
        self._peek_wait = False
        self._pv_skip = {}         # 形态二：原生头像预览打开的聊天页 classGuid
        self._recs = self._load_recs()   # 插件记录 [[ts, acc, did, name, cat, kind, detail], ...] 旧的在前
        self._rec_dirty = False
        self._exc = self._load_exc()     # 例外 {"acc:did": [name, cat]}
        self._idx = None                 # 例外页候选对话 (ts, rows)
        self._tq = {}                    # 搜索框的字：只在内存 {key: 文字}
        self._tq_at = {}                 # {key: (输入时所在页的编号, 时间)}
        self._tq_migrate()
        self._cat_seen = set()           # 读不到联系人标记、已写过日志的用户
        self._sc_migrate()
        self._menu_id = None
        self._exteraless = hasattr(self, "_exteraless_bridge_available")
        try:
            salt = str(self.get_setting("anon_salt", "") or "")
            if len(salt) < 16:
                salt = os.urandom(16).hex()
                self.set_setting("anon_salt", salt)
        except Exception:
            salt = "jtl"
        self._salt = salt.encode()
        self._log("INFO", f"plugin loaded v{__version__}")
        self._add_menu()
        run_on_ui_thread(self._register)

    def on_plugin_unload(self):
        self._alive = False
        try:
            self._unregister()
        except Exception as e:
            self._err("unload", e)
        for guid in list(self._chats):
            self._detach(guid)
        try:
            self._peek_remove()
        except Exception as e:
            self._err("peek unload", e)
        self._remove_menu()
        self._log("INFO", "plugin unloaded")
        self._flush_log()
        self._flush_pend()
        self._flush_recs()

    def _register(self):
        try:
            NC = jclass("org.telegram.messenger.NotificationCenter")
            UserConfig = jclass("org.telegram.messenger.UserConfig")
            handlers = {int(NC.messagesDidLoad): self._on_loaded,
                        int(NC.messagesReadContent): self._on_read_content,
                        int(NC.didReceiveNewMessages): self._on_new_messages,
                        int(NC.updateMentionsCount): lambda acc, a: self._sync_open(acc, "count", int(a[0]))}
            for name in ("messagesRead", "didLoadPinnedMessages"):
                try:
                    handlers[int(getattr(NC, name))] = (lambda n: (lambda acc, a: self._soon(n)))(name)
                except Exception:
                    pass
            self._observer = _Observer(self, handlers)
            for account in range(int(UserConfig.MAX_ACCOUNT_COUNT)):
                try:
                    if not UserConfig.getInstance(account).isClientActivated():
                        continue
                    nc = get_notification_center(account)
                    for ev in handlers:
                        nc.addObserver(self._observer, ev)
                    self._accounts.append((account, list(handlers)))
                except Exception as e:
                    self._err("register", e)
            self._log("INFO", f"observers registered accounts={[a[0] for a in self._accounts]}")
        except Exception as e:
            self._err("register", e)
        try:
            ctx = jclass("org.telegram.messenger.ApplicationLoader").applicationContext
            self._app = cast(jclass("android.app.Application"), ctx)
            self._life = _Life(lambda: self._on_foreground(), lambda: self._on_background())
            self._life._n = 1          # 插件加载时应用在前台
            self._life._res = self._on_resume
            self._app.registerActivityLifecycleCallbacks(self._life)
        except Exception as e:
            self._life = None
            self._err("lifecycle", e)
        self._peek_install()

    def _unregister(self):
        for account, evs in self._accounts:
            try:
                nc = get_notification_center(account)
                for ev in evs:
                    nc.removeObserver(self._observer, ev)
            except Exception as e:
                self._err("unregister", e)
        self._accounts = []
        if self._life is not None:
            self._life._fg = self._life._bg = None
            try:
                self._app.unregisterActivityLifecycleCallbacks(self._life)
            except Exception:
                pass
            self._life = None

    # ============================================================ settings helpers

    def _lang(self):
        try:
            return _LANGS[int(self.get_setting("ui_lang", 0))]
        except Exception:
            return "zh"

    def _t(self, key, **kw):
        s = _T.get(self._lang(), _T["zh"]).get(key) or _T["zh"].get(key, key)
        return s.format(**kw) if kw else s

    def _on(self, key):
        return bool(self.get_setting(key, True))

    # ============================================================ chat open -> jump

    def _on_resume(self, resumed):
        if resumed:
            self._res_at = time.time()
        else:
            self._pause_at = time.time()

    def _on_loaded(self, account, a):
        did = int(a[0])
        load_type = int(a[8])
        guid = int(a[10])
        mode = int(a[14]) if len(a) > 14 else 0
        unread = int(a[6])
        first_unread = int(a[4])
        if guid in self._peek_guids:
            self._peek_loaded(guid, did, load_type, mode, unread, first_unread)
            return
        if guid in self._pv_skip:
            return
        self._peek_soon()
        if mode != 0:
            # 定时消息等其他模式的加载：与“打开聊天”无关，不能占用本页唯一一次判断
            return
        st = self._chats.get(guid)
        if st is not None and st.get("decided"):
            # 聊天中途的加载（往上翻、原生向下按钮重载、回应后刷新等）：只刷新栏，绝不到底
            self._soon("load")
            return
        # 聊天页的第一次加载编号是 1（定时消息那次是 2）；插件第一次见到这页时编号更大，
        # 说明聊天早就开着（插件重载、或这页被清出跟踪），这次加载不是“打开聊天”。
        lidx = self._safe(lambda: int(a[11]), 0) if len(a) > 11 else 0
        late = lidx > 2
        run_on_ui_thread(lambda: self._after_load(account, did, load_type, guid, mode, unread, first_unread, 0,
                                                  late=late, lidx=lidx), 120)

    def _find_chat(self, guid):
        f = get_last_fragment()
        try:
            if f is not None and "ChatActivity" in str(f.getClass().getName()) and int(f.getClassGuid()) == guid:
                return f
        except Exception:
            pass
        st = self._chats.get(guid)
        return st.get("chat") if st else None

    def _thread(self, chat):
        """频道评论区（从「N 评论」打开）返回讨论串 id（threadMessageId）；其他返回 0。
        isComments 由客户端按串首消息 fwd_from.channel_post 判定；话题（isTopic）不算。"""
        try:
            if bool(get_private_field(chat, "isComments")) and not bool(get_private_field(chat, "isTopic")) \
                    and bool(chat.isThreadChat()):
                t = self._safe(lambda: int(chat.getThreadId()), 0) or int(get_private_field(chat, "threadMessageId") or 0)
                return t if t > 0 else 0
        except Exception:
            pass
        return 0

    def _parent(self, chat):
        """评论区所属频道：(频道 did, 频道帖子 id)。先读 replyOriginalChat / replyOriginalMessageId，
        再退回串首消息的 fwd_from（from_id、channel_post）。找不到返回 (0, 0)。"""
        did = mid = 0
        try:
            c = get_private_field(chat, "replyOriginalChat")
            if c is not None:
                did = -int(c.id)
            mid = int(get_private_field(chat, "replyOriginalMessageId") or 0)
        except Exception:
            pass
        if not did or not mid:
            try:
                f = get_private_field(chat, "threadMessageObject").messageOwner.fwd_from
                if not did:
                    did = int(jclass("org.telegram.messenger.DialogObject").getPeerDialogId(f.from_id))
                if not mid:
                    mid = int(f.channel_post)
            except Exception:
                pass
        return (did if did < 0 else 0), max(mid, 0)

    def _restored(self, account, chat, did):
        """客户端自己恢复了上次阅读位置（ChatActivity：startLoadFromMessageId 取自 diditem<key>）。
        判断：startLoadFromMessageIdSaved 与通知设置里的 diditem 相同。只读数据，不看画面。"""
        try:
            saved = int(get_private_field(chat, "startLoadFromMessageIdSaved") or 0)
            if not saved:
                return False
            key = "diditem" + str(jclass("org.telegram.messenger.NotificationsController").getSharedPrefKey(did, self._topic(chat)))
            v = int(jclass("org.telegram.messenger.MessagesController").getNotificationsSettings(account).getInt(key, 0))
            return v != 0 and v == saved
        except Exception:
            return False

    def _native_on(self):
        return bool(self.get_setting("native_bottom", False))

    def _cool_blocked(self, st, tid, trigger):
        """同一聊天页（一次打开）里，插件到底后冷却期内不再到底。打开与回到 Telegram 都是合法触发，各算一次。"""
        sec = self._num("cool_sec")
        last = float(st.get("jump_at") or 0)
        now = time.time()
        if last and now - last < sec:
            self._log("INFO", f"#{tid} {trigger} jump blocked by cooldown", [
                f"last plugin jump {now - last:.1f}s ago in this open chat, cooldown {sec}s",
                "same open session: no second jump until the cooldown ends or the chat is reopened"], mod="JUMP")
            return True
        st["jump_at"] = now
        return False

    def _after_load(self, account, did, load_type, guid, mode, unread, first_unread, tries=0, expanded=False,
                    late=False, lidx=0):
        if not self._alive:
            return
        chat = self._find_chat(guid)
        if chat is None:
            # 聊天页可能还没成为最上层页面（打开动画中），稍后再找
            if tries < 6:
                run_on_ui_thread(lambda: self._after_load(account, did, load_type, guid, mode, unread,
                                                          first_unread, tries + 1, late=late, lidx=lidx), 200)
            else:
                self._log("WARN", f"#j{guid & 0xffff:04x} chat page not found, skip")
            return
        if not expanded and self._peek_mode() == 2 and self._safe(lambda: bool(chat.isInPreviewMode()), False):
            self._pv_skip[guid] = True
            while len(self._pv_skip) > 20:
                self._pv_skip.pop(next(iter(self._pv_skip)))
            self._log("INFO", f"#j{guid & 0xffff:04x} native avatar preview: plugin does nothing (mode 2)",
                      [f"load_type={load_type} unread={unread} first_unread={first_unread}"])
            ctx = (account, did, load_type, guid, mode, unread, first_unread)
            run_on_ui_thread(lambda: self._pv_watch(chat, ctx, 0), 500)
            return
        st = self._chats.get(guid)
        if st is None:
            self._prune()
            st = self._chats[guid] = {"chat": chat, "acc": account, "did": did}
        if st.get("decided"):
            return
        st["decided"] = True
        tid = "j%04x" % (guid & 0xffff)
        thr = self._thread(chat)
        st["thread"] = thr
        pdid, pmid = self._parent(chat) if thr else (0, 0)
        # 评论区：例外与记录跟随所属频道（找不到频道时退回讨论组本身）
        st["exc_did"] = (pdid or did) if thr else did
        cat = "comments" if thr else self._cat(account, did)
        st["cat"] = cat
        st["topic"] = self._topic(chat)
        steps = [f"load_type={load_type} mode={mode} unread={unread} first_unread={first_unread} cat={cat}"
                 + (f" topic={st['topic']}" if st["topic"] else "")
                 + (f" thread={thr} channel={pdid} post={pmid}" if thr else "")
                 + (f" load_index={lidx}" if lidx else "")]
        why = None
        at = self._opened_at(chat, load_type)
        restored = bool(at.startswith("message") and self._restored(account, chat, did))
        if restored:
            at = ""   # 客户端恢复的阅读位置不是“指定了消息”（0.5.1 曾误判为「搜索结果」）
            steps.append("client restored the last reading position (diditem)")
        org, odet = self._origin(chat, did, at)
        if restored and unread <= 0:
            org, odet = "restore", "no unread; client reopened where you last were (native down button)"
        if expanded:
            org, odet = "preview", "expanded from native avatar preview"
        if org:
            steps.append(f"opened from: {org} ({odet})" + (f", at {at}" if at else ""))
        if not self._on("jump"):
            why = "switch off"
        elif late:
            why = f"not an open: first seen mid-chat (load index {lidx})"
        elif self._is_exc(account, st["exc_did"]):
            why = "exception"
        elif mode != 0 or self._safe(lambda: int(chat.getChatMode()), 0) != 0:
            why = "special chat mode"
        elif self._safe(lambda: bool(chat.isThreadChat()), False) and not self._topic(chat) and not thr:
            why = "reply thread"
        elif org == "restore" and not self._native_on():
            why = "native position, option off"
        elif org and org != "restore" and not self._on("from_" + org):
            why = f"opened from {org}, option off"
        elif org != "restore" and not at and unread <= 0 and first_unread <= 0:
            why = "no unread, already at bottom"
        elif not self._in_scope(cat):
            why = f"scope excludes {cat}"
        elif self._cool_blocked(st, tid, "open"):
            why = "cooldown"
        st["dec"] = (why or "jump", str(self._num("cool_sec")) if why == "cooldown" else (org or ""), cat)
        if why:
            self._log("INFO", f"#{tid} skip jump: {why}", steps)
            self._log("DEBUG", f"#{tid} no simulated bar: no plugin jump ({why})", mod="BAR")
        else:
            self._rec_add(account, st["exc_did"], cat, "open", str(pmid) if thr and pmid else (org or ""))
            self._attach(st)
            st["ref_mid"] = 0
            if at.startswith("message") or at == "highlight":
                tm = self._safe(lambda: int(get_private_field(chat, "startLoadFromMessageIdSaved") or 0), 0)
                if not tm:
                    tm = self._safe(lambda: int(chat.highlightMessageId), 0)
                st["undo_next"] = {"kind": "target", "mid": tm if 0 < tm < 2147483647 else 0}
                st["ref_mid"] = st["undo_next"]["mid"]
            elif first_unread > 0:
                st["undo_next"] = {"kind": "unread", "mid": first_unread}
                st["ref_mid"] = first_unread
            else:
                st["undo_next"] = {"kind": "pos", "mid": 0}
            self._log("INFO", f"#{tid} jump to bottom", steps)
            # 先记下未读 @ 与回复，再到底（到底会让客户端把它们标为已读）
            st["cross_hint"] = (first_unread if first_unread > 0 else st["ref_mid"], "open")
            self._sync(st, then=lambda: self._jump(st, tid, 0), force=True, cross=True)
            return
        self._attach(st)
        self._sync(st, force=True)
        self._refresh(st)

    # 打开动画、客户端自己滚到未读位置、正在加载时，scrollToLastMessage 可能被忽略或被覆盖。
    # 所以跳完后在这些时间点检查是否真的到底，没到就再跳；用户自己滚动过就停。
    _RETRY_MS = (0, 450, 1000, 2000, 3500)

    def _at_bottom(self, chat):
        try:
            fer = get_private_field(chat, "forwardEndReached")
            lm = get_private_field(chat, "chatLayoutManager")
            first = int(lm.findFirstVisibleItemPosition()) if lm is not None else -1
            return bool(fer[0]) and 0 <= first <= 1, f"forwardEnd={bool(fer[0])} firstVisible={first}"
        except Exception as e:
            return False, f"state unreadable: {type(e).__name__}"

    def _jump(self, st, tid, i):
        if not self._alive or st.get("user_scrolled"):
            if st.pop("undo_snap", None) is not None:
                self._log("DEBUG", f"#{tid} no undo button: you touched the list before the jump finished")
            st.pop("undo_cand", None)
            st.pop("cand", None)
            if self._alive and st.get("cross") is not None:
                self._bar_settle(st, tid, st.get("chat"), True, False)   # 插件已到底、随后你碰了列表：按当前画面结算一次
            return
        chat = st.get("chat")
        try:
            if chat is None or chat.getParentActivity() is None:
                return
        except Exception:
            return
        done, info = self._at_bottom(chat)
        if i == 0 and st.get("undo_next") is not None:
            # 只是候选：要等插件真的发出到底请求，才记下原位
            # 0 ms 时列表常常还没排好位置，不在这里判断“本来就在底部”，到底后再看
            st["undo_cand"] = st.pop("undo_next")
            st.pop("undo_snap", None)
        if i > 0 and done and st.get("undo_snap") is not None:
            self._undo_decide(st, tid, chat, last=(i >= len(self._RETRY_MS) - 1))
        if i > 0 and done and st.pop("undo_cand", None) is not None:
            self._log("DEBUG", f"#{tid} no undo button: client reached bottom by itself, plugin sent no request")
        if i > 0 and done:
            # 到底了也继续看到最后一个时间点：客户端可能稍后又自己滚回首条未读
            if not st.get("ok_at"):
                st["ok_at"] = i
                self._log("INFO", f"#{tid} at bottom after try {i}, keep watching", [info])
            if st.get("cross") is not None:
                self._bar_settle(st, tid, chat, i >= len(self._RETRY_MS) - 1, True)
            if i < len(self._RETRY_MS):
                nxt = i + 1
                delay = (self._RETRY_MS[nxt] - self._RETRY_MS[i]) if nxt < len(self._RETRY_MS) else 0
                if nxt < len(self._RETRY_MS):
                    run_on_ui_thread(lambda: self._jump(st, tid, nxt), delay)
                else:
                    self._log("INFO", f"#{tid} still at bottom at {self._RETRY_MS[-1]} ms, done")
            return
        if i > 0 and st.get("ok_at"):
            # 只有客户端自己滚回它打开时要停的位置（第一条未读或跳到的那条又露出来）才再到底；
            # 其他原因（消息回应、动画、布局变化、加载）离开底部都不是插件的触发，不跳，并结束这次观察。
            ref = int(st.get("ref_mid") or 0)
            back = bool(ref) and ref in self._screen(chat)
            if not back:
                self._log("INFO", f"#{tid} left the bottom after reaching it, not by the client's own scroll back: no jump",
                          [info, f"open position mid={ref or 'none'} on screen={back}",
                           "in-chat changes (reactions, animations, layout, loads) never trigger a jump"], mod="JUMP")
                st["ok_at"] = 0
                return
            self._log("WARN", f"#{tid} moved away from bottom after reaching it (try {st['ok_at']}), jump again",
                      [info, f"client scrolled back to its open position mid={ref}"])
            st["ok_at"] = 0
        if i >= len(self._RETRY_MS):
            self._log("WARN", f"#{tid} still not at bottom after {i} tries", [info])
            if st.get("cross") is not None:
                self._bar_settle(st, tid, chat, True, False)
            return
        def go():
            if not self._alive or st.get("user_scrolled"):
                return
            try:
                lv = chat.getChatListView()
                busy = bool(lv.isFastScrollAnimationRunning()) if lv is not None else False
                pending = int(get_private_field(chat, "postponedScrollToLastMessageQueryIndex") or 0)
                if pending > 0:
                    # 客户端已经在加载最新一批、加载完会自己滚到底，不要重复发请求
                    self._log("DEBUG", f"#{tid} try {i + 1}: client still loading latest, wait", [info])
                    if st.get("undo_cand") is not None and not st.get("undo_snap"):
                        self._log("DEBUG", f"#{tid} client is scrolling to bottom by itself; undo button only if the plugin sends its own request later")
                else:
                    cand = st.pop("undo_cand", None)
                    if cand is not None:
                        fe = self._safe(lambda: bool(get_private_field(chat, "forwardEndReached")[0]), True)
                        st["undo_snap"] = {"u": cand, "pos": self._screen(chat), "try": i + 1, "fe": fe}
                    self._bar_cross(st, tid, chat)
                    chat.scrollToLastMessage(True, False)
                    self._log("DEBUG", f"#{tid} try {i + 1}: scrollToLastMessage", [info, f"fastScrollRunning={busy}"])
                    self._lt_plan(st, tid)
            except Exception as e:
                self._err("jump", e)
            nxt = i + 1
            if nxt < len(self._RETRY_MS):
                run_on_ui_thread(lambda: self._jump(st, tid, nxt), self._RETRY_MS[nxt] - self._RETRY_MS[i])
            else:
                run_on_ui_thread(lambda: self._jump(st, tid, nxt), 800)
        run_on_ui_thread(go, 0)

    # ------------------------------------------------------------ 长消息从开头显示（0.5.1）
    # 只在插件自己调用 scrollToLastMessage 之后运行，O(1)：
    #   1. 约 100 ms 后（列表排好位置）算一次：最新一条 = messages[i]（i 从 0 起跳过广告，最多看 3 条），
    #      它的格子 = chatLayoutManager.findViewByPosition(chatAdapter.messagesStartRow + i)；
    #      相册再按同一 groupId 往上取相邻的格子（messages[i+1..]，最多 10 个），取最靠上的顶边。
    #   2. 高度不超过可见高度（列表高 - 顶部栏下沿 - 底部内边距）就不动；顶边已露出也不动；
    #      否则一次 scrollBy，让顶边落在顶部栏下沿下方 dp(8)。
    #   3. 300 ms 后复查一次：高度没变就结束；变了（媒体加载）按第 2 步再算一次。
    #      第一次没排好（格子不存在、滚动动画中）也只在这次复查里再试，仍不行就安静放弃。
    # 不遍历全部子视图或适配器，不挂监听，不逐帧运行；只读视图几何与 MessageObject 数据，不截图、不读像素。
    _LT_MS = (100, 300)
    _LT_MARGIN_DP = 8
    _LT_ALBUM_MAX = 10

    def _lt_plan(self, st, tid):
        try:
            if not self._on("long_top"):
                return
            st["lt_seq"] = st.get("lt_seq", 0) + 1   # 新的一次到底请求作废旧的检查
            seq = st["lt_seq"]
            run_on_ui_thread(lambda: self._lt_check(st, tid, seq, None), self._LT_MS[0])
        except Exception as e:
            self._lt_err(tid, e)

    def _lt_measure(self, chat, lv):
        """最新一条消息（相册为整组）的几何。没排好返回 (None, 原因)。"""
        if self._safe(lambda: bool(lv.isFastScrollAnimationRunning()), False):
            return None, "scroll animation running"
        if not self._safe(lambda: bool(get_private_field(chat, "forwardEndReached")[0]), False):
            return None, "newest messages not loaded"
        msgs = chat.messages
        n = int(msgs.size())
        i = 0
        while i < n and i < 3 and self._safe(lambda: bool(msgs.get(i).isSponsored()), False):
            i += 1   # scrollToLastMessage(skipSponsored=True) 同样跳过广告
        if i >= n:
            return None, "no message"
        lm = get_private_field(chat, "chatLayoutManager")
        ad = self._lt_adapter(chat)
        if ad is None:
            return None, "chat adapter unavailable"
        start = int(ad.messagesStartRow)
        mo = msgs.get(i)
        v = lm.findViewByPosition(start + i)
        if v is None:
            return None, "newest cell not laid out"
        if abs(float(v.getTranslationY())) > 0.5:
            return None, "cell still animating"
        top, bottom, cells = float(v.getTop()), float(v.getBottom()), 1
        gid = self._safe(lambda: int(mo.getGroupId()), 0)
        if gid:
            k = i + 1
            while k < n and k - i < self._LT_ALBUM_MAX and self._safe(lambda: int(msgs.get(k).getGroupId()), 0) == gid:
                w = lm.findViewByPosition(start + k)
                if w is not None:
                    top = min(top, float(w.getTop()))
                    bottom = max(bottom, float(w.getBottom()))
                    cells += 1
                k += 1
        return {"mid": self._safe(lambda: int(mo.getId()), 0), "pos": start + i, "gid": gid, "cells": cells,
                "top": top, "h": bottom - top}, ""

    def _lt_adapter(self, chat):
        """chatAdapter: public on exteraless / Nagram XF, private on exteraGram / AyuGram.
        Direct read first, then get_private_field; a miss is logged once per plugin load."""
        ad = self._safe(lambda: chat.chatAdapter, None)
        if ad is None:
            ad = self._safe(lambda: get_private_field(chat, "chatAdapter"), None)
        if ad is None and not getattr(self, "_lt_ad_warned", False):
            self._lt_ad_warned = True
            self._log("WARN", "long_top: chatAdapter not readable, long_top skipped (logged once)", mod="JUMP")
        return ad

    def _lt_top(self, chat, lv):
        """列表的有效顶边（顶部栏下沿）：ChatActivity.getChatListViewPadding()（即 chatListViewPaddingTop，
        含操作栏、翻译栏、置顶栏等顶部面板）与 chatListView.getPaddingTop() 取大者。"""
        pad = self._safe(lambda: float(chat.getChatListViewPadding()), None)
        if pad is None:
            pad = self._safe(lambda: float(get_private_field(chat, "chatListViewPaddingTop") or 0), 0.0)
        lvp = self._safe(lambda: float(lv.getPaddingTop()), 0.0)
        return max(pad, lvp), pad, lvp

    def _lt_check(self, st, tid, seq, h0):
        """h0 为 None：第一次检查；否则是 300 ms 复查，h0 为第一次量到的高度（-1 表示第一次没排好）。"""
        try:
            if not self._alive or st.get("lt_seq") != seq or st.get("user_scrolled") or not self._on("long_top"):
                return
            chat = st.get("chat")
            if chat is None or chat.getParentActivity() is None:
                return
            lv = chat.getChatListView()
            if lv is None:
                return
            m, why = self._lt_measure(chat, lv)
            first = h0 is None
            if first:
                hh = m["h"] if m else -1.0
                run_on_ui_thread(lambda: self._lt_check(st, tid, seq, hh), self._LT_MS[1])
                if m is None:
                    return   # 没排好：只等这一次复查
            else:
                if m is None:
                    if h0 < 0:
                        self._log("DEBUG", f"#{tid} long_top: gave up ({why})", mod="JUMP")
                    return
                if h0 >= 0 and abs(m["h"] - h0) < 1:
                    return   # 高度没变：结束
            top, pad, lvp = self._lt_top(chat, lv)
            AU = jclass("org.telegram.messenger.AndroidUtilities")
            margin = float(AU.dp(self._LT_MARGIN_DP))
            vis = float(lv.getHeight()) - top - float(self._safe(lambda: lv.getPaddingBottom(), 0) or 0)
            stage = "check" if first else f"recheck (height {h0:.0f} -> {m['h']:.0f})"
            facts = [f"newest mid={m['mid']} pos={m['pos']} group={m['gid']} cells={m['cells']}",
                     f"msg top={m['top']:.0f} height={m['h']:.0f} visible height={vis:.0f}",
                     f"list top={top:.0f} (chatListViewPaddingTop={pad:.0f} paddingTop={lvp:.0f}) margin={margin:.0f}"]
            if m["h"] + margin <= vis:
                self._log("DEBUG", f"#{tid} long_top {stage}: fits, no scroll", facts, mod="JUMP")
                return
            dy = int(round(m["top"] - (top + margin)))
            if m["top"] >= top or dy >= 0:
                self._log("DEBUG", f"#{tid} long_top {stage}: top already visible, no scroll", facts, mod="JUMP")
                return
            lv.scrollBy(0, dy)
            self._log("INFO", f"#{tid} long_top {stage}: top hidden, scrollBy dy={dy}", facts, mod="JUMP")
        except Exception as e:
            self._lt_err(tid, e)

    def _lt_err(self, tid, e):
        try:
            self._log("ERROR", f"#{tid} long_top: {type(e).__name__}: {e}",
                      [l for l in traceback.format_exc().strip().splitlines()[-4:]], mod="JUMP")
        except Exception:
            pass

    # 有未读时，客户端发出的 load_type 2 会被存储层改成 3（围绕首条未读加载），所以 load_type 不能用来判断
    # “是不是从链接/回复/搜索进来的”。改看聊天页自己的字段：
    #   startLoadFromMessageIdSaved ≠ 0：打开时指定了消息（链接、回复、搜索、通知）
    #   startLoadFromDate ≠ 0 或 load_type 4：按日期跳转
    #   highlightMessageId ≠ Integer.MAX_VALUE：要高亮某条消息
    def _opened_at(self, chat, load_type):
        if load_type == 4:
            return "date"
        saved = self._safe(lambda: int(get_private_field(chat, "startLoadFromMessageIdSaved") or 0), 0)
        if saved != 0:
            # 打开话题时，客户端常把话题首条（id = 话题 id）当作起点（ForumUtilities.openTopic），这不算“指定了消息”
            topic = self._topic(chat)
            if not (topic and saved == topic):
                return f"message id {saved}" + (f" (topic {topic})" if topic else "")
        if self._safe(lambda: int(get_private_field(chat, "startLoadFromDate") or 0), 0) != 0:
            return "date"
        hl = self._safe(lambda: int(chat.highlightMessageId), 2147483647)
        if hl not in (0, 2147483647):
            return "highlight"
        return ""

    _ORIGINS = ("notify", "link", "search", "reply", "fwd", "media", "date", "other")

    def _origins(self):
        """设置页列出的来源；「原生预览展开后」只在形态二时出现。"""
        return self._ORIGINS + (("preview",) if self._peek_mode() == 2 else ())
    _MEDIA_PAGES = ("ProfileActivity", "MediaActivity", "CacheControlActivity", "PhotoViewer")
    _SEARCH_PAGES = ("DialogsActivity", "TopicsFragment", "HashtagActivity")

    def _origin(self, chat, did, at):
        """判断从哪里跳进来。返回 (来源, 依据)；普通打开返回 (None, "")。
        通知、小部件、快捷方式、外部链接都会让主界面先暂停再恢复，所以“恢复后 2.5 秒内打开”算作来自应用外。"""
        r = self._res_at
        if r and time.time() - r < 2.5 and self._pause_at and self._pause_at < r:
            return "notify", f"opened {time.time() - r:.1f}s after app resumed"
        if not at:
            return None, ""
        if at == "date":
            return "date", "start from date"
        prev = None
        try:
            stack = chat.getParentLayout().getFragmentStack()
            i = int(stack.indexOf(chat))
            prev = stack.get(i - 1) if i > 0 else None
        except Exception:
            pass
        name = self._safe(lambda: str(prev.getClass().getSimpleName()), "") if prev is not None else ""
        if not name:
            return "other", "no previous page"
        if name in self._SEARCH_PAGES:
            return "search", "from " + name
        if name in self._MEDIA_PAGES:
            return "media", "from " + name
        if name == "ChatActivity":
            mid = self._safe(lambda: int(get_private_field(chat, "startLoadFromMessageIdSaved") or 0), 0)
            k = self._ref_kind(prev, did, mid)
            if k:
                return k, "message in previous chat points here"
            if self._safe(lambda: int(prev.getDialogId()), 0) == did:
                return "media", "same chat (show in chat)"
            return "link", "from another chat"
        return "other", "from " + name

    def _ref_kind(self, prev, did, mid):
        """上一个聊天里有没有引用（回复）或转发自这条消息的。"""
        DO = jclass("org.telegram.messenger.DialogObject")
        try:
            arr = get_private_field(prev, "messages")
            n = min(int(arr.size()), 400)
        except Exception:
            return None
        for k in range(n):
            try:
                m = arr.get(k).messageOwner
                rt = m.reply_to
                if rt is not None and rt.reply_to_peer_id is not None and int(rt.reply_to_msg_id) == mid \
                        and int(DO.getPeerDialogId(rt.reply_to_peer_id)) == did:
                    return "reply"
                f = m.fwd_from
                if f is not None:
                    if f.from_id is not None and int(f.channel_post) == mid and int(DO.getPeerDialogId(f.from_id)) == did:
                        return "fwd"
                    if f.saved_from_peer is not None and int(f.saved_from_msg_id) == mid \
                            and int(DO.getPeerDialogId(f.saved_from_peer)) == did:
                        return "fwd"
            except Exception:
                continue
        return None

    def _cat(self, account, did):
        """细分类型（0.5.5）：contact/noncont/secret/bot/basic/super/forum/channel；评论区由调用方判断。只读客户端缓存。"""
        try:
            if bool(jclass("org.telegram.messenger.DialogObject").isEncryptedDialog(did)):
                return "secret"
            mc = get_messages_controller(account)
            if did > 0:
                u = mc.getUser(jclass("java.lang.Long")(did))
                if u is not None and bool(getattr(u, "bot", False)):
                    return "bot"
                try:
                    return "contact" if bool(u.contact) else "noncont"
                except Exception:
                    self._cat_warn(did, "user not cached" if u is None else "contact flag unreadable")
                    return "noncont"
            c = mc.getChat(jclass("java.lang.Long")(-did))
            if c is not None and bool(jclass("org.telegram.messenger.ChatObject").isChannel(c)):
                if bool(getattr(c, "megagroup", False)):
                    return "forum" if bool(getattr(c, "forum", False)) else "super"
                return "channel"
            return "basic"
        except Exception:
            return "noncont" if did > 0 else "basic"

    def _cat_warn(self, did, why):
        seen = self._cat_seen
        if did in seen or len(seen) > 50:
            return
        seen.add(did)
        self._log("WARN", f"scope: {why}, treated as non-contact", [f"did={did}"], mod="SET")

    def _cat_name(self, cat):
        """界面上的类型名：私聊的细分写成「私聊 · 联系人」；旧版记录里的 pm/group 用旧名。"""
        t = self._t
        if cat in ("contact", "noncont", "secret"):
            return t("c_pm") + " · " + t("c_" + cat)
        return t("c_" + cat) if cat in _CATS or cat in ("pm", "group") else cat

    def _in_scope(self, cat):
        if cat in _CATS:
            return bool(self.get_setting("sc_" + cat, True))
        for g, _, subs, _i in _GROUPS:   # 旧版类型名（理论上不会再出现）
            if (cat, g) in (("pm", "pm"), ("group", "grp")):
                return any(self._in_scope(x) for x in subs)
        return True

    def _sc_sync(self):
        """把开关的显示值（ss_*）对齐到数据（sc_*）：只写不一致的。主项 = 任一子项开。"""
        n = 0
        for g, _, subs, _i in _GROUPS:
            vals = [(x, self._in_scope(x)) for x in (subs or (g,))]
            want = [("ss_" + x, v) for x, v in vals] if subs else []
            want.append(("ss_" + g, any(v for _, v in vals)))
            for k, v in want:
                if bool(self.get_setting(k, True)) != v:
                    self.set_setting(k, v)
                    n += 1
        return n

    def _sc_migrate(self):
        """0.5.4 → 0.5.5：旧的 5 个范围开关迁移到细分类型，只做一次。"""
        if self.get_setting("sc_mig", None):
            return
        moved = []
        for old, leaves in _OLD_SCOPE:
            v = self.get_setting(old, None)
            if v is None:
                continue
            for x in leaves:
                self.set_setting("sc_" + x, bool(v))
            moved.append(f"{old}={bool(v)}->{'/'.join(leaves)}")
        self.set_setting("sc_mig", 1)
        self._sc_sync()
        self._log("INFO", "migrated: scope switches to sub-types (0.5.5)", moved or ["nothing stored, defaults (all on)"], mod="SET")

    def _sc_set(self, leaves, v, why):
        for x in leaves:
            self.set_setting("sc_" + x, bool(v))
        self._sc_sync()
        self._log("INFO", f"scope {why}: {'on' if v else 'off'} {'/'.join(leaves)}",
                  [f"on={[c for c in _CATS if self._in_scope(c)]}"], mod="SET")

    def _sc_val(self, key, v):
        return bool(self.get_setting(key, True) if v is None else v)

    # ============================================================ mentions bar

    def _attach(self, st):
        """在聊天列表上挂一个触摸监听：用户自己动过列表，就停止重试到底。"""
        if st.get("scroll") is not None:
            return
        try:
            lv = st["chat"].getChatListView()
            if lv is None:
                return
            st["scroll"] = True
            st["touch"] = _Touch(lambda: st.__setitem__("user_scrolled", True))
            try:
                lv.setOnTouchListener(st["touch"])
            except Exception:
                st["touch"] = None
            st["lv"] = lv
            # 点在消息格子上（回应、按钮）时子视图会吃掉事件，上面的监听收不到；OnItemTouchListener 每次按下都会收到
            try:
                st["itouch"] = _item_touch_cls()(lambda: st.__setitem__("user_scrolled", True))
                lv.addOnItemTouchListener(st["itouch"])
            except Exception:
                st["itouch"] = None
        except Exception as e:
            self._err("attach", e)

    def _detach(self, guid):
        st = self._chats.pop(guid, None)
        if not st:
            return
        self._undo_clear(st)
        if st.get("touch") is not None:
            st["touch"]._fn = None
            try:
                st["lv"].setOnTouchListener(None)
            except Exception:
                pass
        if st.get("itouch") is not None:
            st["itouch"]._fn = None
            try:
                st["lv"].removeOnItemTouchListener(st["itouch"])
            except Exception:
                pass
        if st.get("bar_list") is not None:
            try:
                st["bar_list"].setOnClickListener(None)
            except Exception:
                pass
        for k in ("bar", "chip"):
            v = st.get(k)
            if v is None:
                continue
            try:
                v.setOnClickListener(None)
                v.setOnLongClickListener(None)
                p = v.getParent()
                if p is not None:
                    p.removeView(v)
            except Exception:
                pass
        for k in ("bar_click", "chip_click", "chip_long", "list_click"):
            if st.get(k) is not None:
                st[k]._fn = None

    def _prune(self):
        for guid, st in list(self._chats.items()):
            c = st.get("chat")
            dead = True
            try:
                dead = c is None or c.getParentActivity() is None or c.getFragmentView() is None or c.getParentLayout() is None
            except Exception:
                pass
            if dead:
                self._detach(guid)
        while len(self._chats) > _CHATS_MAX:
            self._detach(next(iter(self._chats)))

    def _soon(self, why, st=None):
        """合并 250ms 内的刷新请求。设置变化时清掉缓存的状态，强制重画。"""
        if why == "setting":
            for s in self._chats.values():
                s["last"] = None
        if st is None:
            self._soon_all = True
        else:
            self._soon_set = getattr(self, "_soon_set", [])
            if not any(x is st for x in self._soon_set):
                self._soon_set.append(st)
        if getattr(self, "_pending", False):
            return
        self._pending = True

        def go():
            self._pending = False
            every, picked = getattr(self, "_soon_all", False), getattr(self, "_soon_set", [])
            self._soon_all, self._soon_set = False, []
            if not self._alive:
                return
            self._prune()
            targets = list(self._chats.values()) if every else [x for x in picked if any(x is y for y in self._chats.values())]
            for s in targets:
                self._refresh(s)
        run_on_ui_thread(go, 250)

    def _client_count(self, chat):
        try:
            return max(0, int(get_private_field(chat, "newMentionsCount") or 0))
        except Exception:
            return 0

    def _topic(self, chat):
        """群组话题（论坛）返回话题 id；普通聊天、频道评论区返回 0。"""
        try:
            if bool(get_private_field(chat, "isTopic")):
                return int(chat.getTopicId())
        except Exception:
            pass
        return 0

    @staticmethod
    def _key(st):
        t = int(st.get("topic") or 0)
        c = int(st.get("thread") or 0)
        return f"{st.get('acc', 0)}:{st.get('did', 0)}" + (f":{t}" if t else "") + (f":c{c}" if c else "")

    def _items(self, st):
        """栏上显示的条目：待看列表里、这一页插件自己的到底越过的（st["crossed"]），旧的在前。"""
        p = self._pend.get(self._key(st))
        cr = st.get("crossed")
        return [r for r in p["m"] if r[0] in cr] if p and cr else []

    def _count(self, st):
        return len(self._items(st))

    def _refresh(self, st):
        chat = st.get("chat")
        try:
            if chat is None or chat.getParentActivity() is None or chat.getFragmentView() is None:
                return
        except Exception:
            return
        n = self._count(st) if self._on("bar") else 0
        tpl = get_private_field(chat, "topPanelLayout")
        pin = get_private_field(chat, "pinnedMessageView")
        pinned = False
        try:
            pinned = tpl is not None and pin is not None and bool(tpl.isViewVisible(pin))
        except Exception:
            pinned = False
        state = (n, pinned, tpl is not None)
        if state == st.get("last"):
            return          # 没变化就不碰界面（滚动时会频繁调用）
        st["last"] = state
        self._log("DEBUG", f"#j{int(chat.getClassGuid()) & 0xffff:04x} mentions={n} pinned={pinned} "
                           f"panel={'yes' if tpl is not None else 'missing'}")
        try:
            self._show_chip(st, chat, pin, n if (n > 0 and pinned) else 0)
            self._show_bar(st, chat, tpl, pin, n if (n > 0 and not pinned) else 0)
        except Exception as e:
            self._err("refresh", e)

    def _theme(self, key, fallback):
        try:
            Theme = jclass("org.telegram.ui.ActionBar.Theme")
            return int(Theme.getColor(getattr(Theme, key)))
        except Exception:
            return fallback

    def _show_chip(self, st, chat, pin, n):
        chip = st.get("chip")
        if n <= 0:
            if chip is not None:
                chip.setVisibility(8)
            return
        AU = jclass("org.telegram.messenger.AndroidUtilities")
        LH = jclass("org.telegram.ui.Components.LayoutHelper")
        if chip is None or chip.getParent() is None or chip.getParent() != pin:
            if chip is not None and chip.getParent() is not None:
                chip.getParent().removeView(chip)
            TV = jclass("android.widget.TextView")
            GD = jclass("android.graphics.drawable.GradientDrawable")
            chip = TV(chat.getParentActivity())
            chip.setTextSize(1, 13.0)
            chip.setTypeface(AU.bold())
            chip.setTextColor(-1)
            chip.setGravity(17)
            chip.setPadding(AU.dp(9), 0, AU.dp(9), 0)
            bg = GD()
            bg.setCornerRadius(float(AU.dp(12)))
            bg.setColor(self._theme("key_chats_unreadCounter", -14575885))
            chip.setBackground(bg)
            st["chip_click"] = _Click(lambda: self._bar_tap(st))
            chip.setOnClickListener(st["chip_click"])
            st["chip_long"] = _LongClick(lambda: self._open_window(st))
            chip.setOnLongClickListener(st["chip_long"])
            # 置顶栏右侧：置顶列表按钮（36dp + 右边距 7dp）左边
            pin.addView(chip, LH.createFrame(-2, 24, 5 | 48, 0, 12, 48, 0))
            st["chip"] = chip
        chip.setText(self._t("chip", n=n))
        chip.setVisibility(0)
        chip.bringToFront()

    def _show_bar(self, st, chat, tpl, pin, n):
        bar = st.get("bar")
        if tpl is None:
            return
        if n <= 0:
            if bar is not None and bar.getParent() is not None:
                tpl.setViewVisible(bar, False, True)
            return
        if bar is None or bar.getParent() is None:
            bar = self._make_bar(st, chat)
            idx = 0
            try:
                i = int(tpl.indexOfChild(pin)) if pin is not None else -1
                idx = i if i >= 0 else 0
            except Exception:
                pass
            LH = jclass("org.telegram.ui.Components.LayoutHelper")
            tpl.addView(bar, idx, LH.createLinear(-1, 48))
            try:
                tpl.setPriority(bar, 1)
                tpl.setDebugName(bar, "jump_to_latest mentions bar")
            except Exception:
                pass
            st["bar"] = bar
        st["bar_title"].setText(self._t("bar_title", n=n))
        st["bar_text"].setText(self._preview(st) or self._t("bar_tap"))
        tpl.setViewVisible(bar, True, True)

    def _make_bar(self, st, chat):
        """模仿置顶栏：左侧竖线 + 标题 + 一行内容，高 48dp。"""
        AU = jclass("org.telegram.messenger.AndroidUtilities")
        LH = jclass("org.telegram.ui.Components.LayoutHelper")
        FL = jclass("android.widget.FrameLayout")
        TV = jclass("android.widget.TextView")
        View = jclass("android.view.View")
        GD = jclass("android.graphics.drawable.GradientDrawable")
        TA = jclass("android.text.TextUtils$TruncateAt")
        ctx = chat.getParentActivity()
        bar = FL(ctx)
        try:
            bar.setBackground(jclass("org.telegram.ui.ActionBar.Theme").getSelectorDrawable(False))
        except Exception:
            pass
        line = View(ctx)
        lb = GD()
        lb.setCornerRadius(float(AU.dp(1)))
        lb.setColor(self._theme("key_chat_topPanelLine", -12345089))
        line.setBackground(lb)
        bar.addView(line, LH.createFrame(2, 32, 3 | 16, 14, 0, 0, 0))
        title = TV(ctx)
        title.setTextSize(1, 14.0)
        title.setTypeface(AU.bold())
        title.setTextColor(self._theme("key_chat_topPanelTitle", -12345089))
        title.setSingleLine(True)
        title.setEllipsize(TA.END)
        bar.addView(title, LH.createFrame(-1, 18, 3 | 48, 23, 6, 48, 0))
        text = TV(ctx)
        text.setTextSize(1, 14.0)
        text.setTextColor(self._theme("key_chat_topPanelMessage", -7829368))
        text.setSingleLine(True)
        text.setEllipsize(TA.END)
        bar.addView(text, LH.createFrame(-1, 18, 3 | 48, 23, 25, 48, 0))
        # 右侧列表按钮：与置顶栏的列表按钮同图标、同位置
        try:
            IV = jclass("android.widget.ImageView")
            PD = jclass("android.graphics.PorterDuff$Mode")
            lst = IV(ctx)
            lst.setImageResource(int(jclass("org.telegram.messenger.R$drawable").msg_pinnedlist))
            lst.setColorFilter(self._theme("key_chat_topPanelClose", -7829368), PD.MULTIPLY)
            lst.setScaleType(jclass("android.widget.ImageView$ScaleType").CENTER)
            try:
                lst.setBackground(jclass("org.telegram.ui.ActionBar.Theme").createSelectorDrawable(
                    self._theme("key_inappPlayerClose", 0x22000000) & 0x19ffffff, 1, AU.dp(14)))
            except Exception:
                pass
            st["list_click"] = _Click(lambda: self._open_window(st))
            lst.setOnClickListener(st["list_click"])
            bar.addView(lst, LH.createFrame(36, 48, 5 | 48, 0, 0, 7, 0))
            st["bar_list"] = lst
        except Exception as e:
            self._err("list button", e)
        st["bar_title"], st["bar_text"] = title, text
        st["bar_click"] = _Click(lambda: self._bar_tap(st))
        bar.setOnClickListener(st["bar_click"])
        return bar

    def _bar_tap(self, st):
        """和置顶栏一样：跳到栏上显示的那条（最新的），它从待看列表移除，栏换成下一条。"""
        m = self._items(st)
        if m:
            self._goto(st, int(m[-1][0]))
        else:
            self._open_window(st)

    # ============================================================ pending list（本机数据库）

    _Q_UNREAD = ("SELECT mid, data FROM %s WHERE uid = %d%s AND mention = 1 "
                 "AND read_state IN(0, 1) AND out = 0 ORDER BY mid DESC LIMIT 200")

    def _sync_open(self, account, why, did=None):
        """@ 计数变化或收到新的 @：只同步对应的、已打开的聊天（节流 1 秒）。"""
        for st in list(self._chats.values()):
            if st.get("acc") == account and (did is None or st.get("did") == did):
                self._sync(st)
        self._soon(why)

    def _on_new_messages(self, account, a):
        """新消息里有 @ 我或回复我的才去读数据库，否则只刷新界面（活跃大群每秒都有新消息）。"""
        try:
            did = int(a[0])
            arr = a[1]
            hit = any(bool(arr.get(i).messageOwner.mentioned) for i in range(int(arr.size())))
        except Exception:
            did, hit = None, True
        if hit:
            self._sync_open(account, "new", did)
        else:
            self._soon("new")

    def _sync(self, st, then=None, force=False, cross=False):
        """后台线程读本机数据库，再回主线程刷新。cross=True：插件到底前读一次，结果作为这次到底的候选（st["cand"]），
        到底请求发出时才判断哪些被越过（_bar_cross）。平时只把已删除的从列表去掉，从不加入新条目；
        这一页没有被越过的条目时直接跳过（聊天开着时后来的 @ 不会进栏）。"""
        if cross:
            st["cand"] = None
        elif not st.get("crossed"):
            if then:
                then()
            return
        key = self._key(st)
        now = time.time()
        wait = 1.0 - (now - self._sync_at.get(key, 0))
        if not force and wait > 0 and not cross:
            # 节流：不丢弃，1 秒后补一次
            if not st.get("sync_q"):
                st["sync_q"] = True

                def later():
                    st["sync_q"] = False
                    self._sync(st, force=True)
                run_on_ui_thread(later, int(wait * 1000) + 50)
            if then:
                then()
            return
        self._sync_at[key] = now
        while len(self._sync_at) > 300:
            self._sync_at.pop(next(iter(self._sync_at)))
        chat = st.get("chat")
        acc, did = int(st.get("acc", 0)), int(st.get("did", 0))
        topic = int(st.get("topic") or 0)
        thread = int(st.get("thread") or 0)
        # 评论区：客户端不计 @ 数（threadMessageId ≠ 0 且非话题），改从已加载的消息里取
        n_client = self._client_count(chat) if chat is not None and not thread else 0
        old = [r[0] for r in self._pend.get(key, {}).get("m", [])]
        mem = self._mem_rows(chat, thread) if thread and chat is not None else None
        if n_client <= 0 and not (old and not cross) and not (mem and mem[0]):
            if cross:
                st["cand"] = ([], set())
            if then:
                then()
            return
        t0 = time.time()

        def work():
            res = None
            try:
                res = self._db_read(acc, did, old, topic, thread)
            except Exception as e:
                self._err("db", e)
            run_on_ui_thread(lambda: done(res), 0)

        def done(res):
            try:
                if mem is not None:
                    rows, exist, mine = res or ([], set(), set())
                    have = {r[0] for r in rows}
                    # 串里的消息不进本机数据库：旧条目只在客户端标为已读（messagesReadContent）或点过时移除
                    res = (list(rows) + [r for r in mem[0] if r[0] not in have], set(exist) | set(old), set(mine) | mem[1])
                if res is not None and self._alive:
                    if cross:
                        st["cand"] = (list(res[0]), set(res[2]))
                    self._merge(st, key, res, n_client, int((time.time() - t0) * 1000))
            except Exception as e:
                self._err("merge", e)
            if then:
                then()

        try:
            MS = jclass("org.telegram.messenger.MessagesStorage").getInstance(acc)
            MS.getStorageQueue().postRunnable(_Run(work))
        except Exception as e:
            self._err("sync", e)
            if then:
                then()

    def _mem_rows(self, chat, thread):
        """评论区：从聊天页已加载的消息（chat.messages，最多 600 条）取未读的 @ 与回复（messageOwner.mentioned 且内容未读）。"""
        rows, mine = [], set()
        try:
            msgs = chat.messages
            for i in range(min(int(msgs.size()), 600)):
                mo = msgs.get(i)
                m = mo.messageOwner
                if not bool(m.mentioned) or not bool(mo.isContentUnread()) or bool(mo.isOut()):
                    continue
                rid = self._safe(lambda: int(m.reply_to.reply_to_msg_id) if m.reply_to is not None else 0, 0)
                if rid == thread:
                    rid = 0   # 直接回复帖子本身，不算回复我
                rm = getattr(mo, "replyMessageObject", None)
                if rid and rm is not None and self._safe(lambda: bool(rm.isOut()), False):
                    mine.add(rid)
                peer = self._safe(lambda: int(jclass("org.telegram.messenger.MessageObject").getPeerId(m.from_id)), 0)
                media = self._safe(lambda: m.media is not None and "Empty" not in str(m.media.getClass().getSimpleName()), False)
                gid = self._safe(lambda: int(mo.getGroupId()), 0) or self._safe(lambda: int(m.grouped_id or 0), 0)
                rows.append((int(mo.getId()), peer, str(m.message or ""), int(m.date or 0), rid, bool(media), gid))
        except Exception as e:
            self._err("thread mentions", e)
        return rows, mine

    def _db_read(self, acc, did, old, topic=0, thread=0):
        """在客户端的数据库线程里执行。返回 (未读 @ 列表, 仍存在的旧 mid 集合, 我发出的 mid 集合)。"""
        MS = jclass("org.telegram.messenger.MessagesStorage").getInstance(acc)
        TLM = jclass("org.telegram.tgnet.TLRPC$Message")
        db = MS.getDatabase()
        rows = []
        # 话题里的消息另存在 messages_topics（按 topic_id 区分），@ 计数也按话题算
        table, cond = ("messages_topics", " AND topic_id = %d" % topic) if topic else ("messages_v2", "")
        cur = db.queryFinalized(self._Q_UNREAD % (table, did, cond))
        try:
            while cur.next():
                data = cur.byteBufferValue(1)
                if data is None:
                    continue
                try:
                    m = TLM.TLdeserialize(data, data.readInt32(False), False)
                finally:
                    data.reuse()
                if m is None:
                    continue
                rid = top = 0
                try:
                    r = m.reply_to
                    if r is not None:
                        rid = int(r.reply_to_msg_id)
                        top = int(getattr(r, "reply_to_top_id", 0) or 0) or rid
                        # 话题里的普通消息也带 reply_to（指向话题首条），不算回复
                        if bool(getattr(r, "forum_topic", False)) and int(getattr(r, "reply_to_top_id", 0) or 0) == 0:
                            rid = 0
                except Exception:
                    pass
                if thread:
                    # 评论区：讨论组里只要这个串的（reply_to_top_id，或直接回复帖子时的 reply_to_msg_id）
                    if top != thread:
                        continue
                    if rid == thread:
                        rid = 0
                peer = 0
                try:
                    peer = int(jclass("org.telegram.messenger.MessageObject").getPeerId(m.from_id))
                except Exception:
                    pass
                text = str(m.message or "")
                has_media = False
                try:
                    has_media = m.media is not None and "Empty" not in str(m.media.getClass().getSimpleName())
                except Exception:
                    pass
                gid = 0
                try:
                    gid = int(getattr(m, "grouped_id", 0) or 0)
                except Exception:
                    pass
                rows.append((int(cur.intValue(0)), peer, text, int(m.date), rid, has_media, gid))
        finally:
            cur.dispose()
        exist = set()
        if old:
            cur = db.queryFinalized("SELECT mid FROM %s WHERE uid = %d%s AND mid IN(%s)"
                                    % (table, did, cond, ",".join(str(int(x)) for x in old[:300])))
            try:
                while cur.next():
                    exist.add(int(cur.intValue(0)))
            finally:
                cur.dispose()
        mine = set()
        rids = sorted({r[4] for r in rows if r[4] > 0})
        if rids:
            cur = db.queryFinalized("SELECT mid FROM messages_v2 WHERE uid = %d AND out = 1 AND mid IN(%s)"
                                    % (did, ",".join(str(x) for x in rids[:300])))
            try:
                while cur.next():
                    mine.add(int(cur.intValue(0)))
            finally:
                cur.dispose()
        return rows, exist, mine

    def _name(self, acc, peer):
        try:
            mc = get_messages_controller(acc)
            L = jclass("java.lang.Long")
            if peer > 0:
                u = mc.getUser(L(peer))
                return str(jclass("org.telegram.messenger.UserObject").getUserName(u)) if u is not None else ""
            if peer < 0:
                c = mc.getChat(L(-peer))
                return str(c.title) if c is not None else ""
        except Exception:
            pass
        return ""

    def _merge(self, st, key, res, n_client, ms):
        """只把数据库里已经没有（被删了）的条目去掉；新条目只经 _bar_settle 加入。"""
        rows, exist, mine = res
        p = self._pend.get(key)
        if not p or not p["m"]:
            return
        keep = {x[0] for x in rows} | set(exist)
        before = len(p["m"])
        p["m"] = [r for r in p["m"] if r[0] in keep]
        dropped = before - len(p["m"])
        if not p["m"]:
            self._pend.pop(key, None)
        if dropped:
            self._pend_changed()
            self._log("DEBUG", f"#j{int(st['chat'].getClassGuid()) & 0xffff:04x} pending sync: {dropped} deleted, removed",
                      [f"client_count={n_client} db_unread={len(rows)} pending={len(p['m'])} ({ms} ms)"], mod="BAR")
        st["last"] = None
        self._refresh(st)

    def _row(self, acc, me, mine, r):
        mid, peer, text, date, rid, has_media = r[:6]
        # 一条消息既回复我又 @ 我，只算一条（按 mid 去重）；回复我的消息标「回复」
        kind = "r" if (rid and (rid in mine or not (me and ("@" + me) in text.lower()))) else "m"
        body = " ".join(text.split())[:60] or self._t("media") if (text.strip() or has_media) else ""
        return [mid, kind, self._name(acc, peer)[:40], body, date]

    # ------------------------------------------------------------ 严格边界（0.5.3）
    # 栏上只列：这一页里插件自己发出 scrollToLastMessage 时越过的未读 @/回复，减去到底后已在可见区域的。
    #   候选 = 到底前从本机数据库（评论区另加已加载的消息）读到的未读 @/回复（_sync cross=True）。
    #   越过 = 候选里 mid ≥ 请求发出前屏幕最上方那条（屏幕未排好时退回首条未读 / 回到 Telegram 前的最新一条 + 1）。
    #   可见 = 到底后最新一条（相册整组），或与可见区（有效顶边 getChatListViewPadding 以下、底部内边距以上）相交的格子；
    #          只遍历一次当前挂在列表上的子视图（受屏幕大小限制），只读几何与 MessageObject，不截图。
    #   到底稳定时算一次，约 300ms 后再算一次（long_top 滚动、布局变化），之后不再轮询。

    def _bar_cross(self, st, tid, chat):
        """插件发出到底请求的那一刻：从候选里取出被越过的，留到到底稳定后结算。"""
        cand = st.pop("cand", None)
        if cand is None:
            return
        rows, mine = cand
        key = self._key(st)
        pre = self._screen(chat)
        hint, trig = st.pop("cross_hint", (0, "open"))
        lo = min(pre) if pre else int(hint or 0)
        crossed = [r for r in rows if r[0] >= lo and (key, r[0]) not in self._seen]
        st["cross"] = {"rows": crossed, "mine": mine, "trig": trig, "lo": lo, "basis": "screen top" if pre else "hint",
                       "cand": sorted(r[0] for r in rows), "not": sorted(r[0] for r in rows if r not in crossed)}

    def _bar_visible(self, chat, newest):
        """可见的消息 id 与相册 groupId。只遍历一次当前挂在列表上的子视图。"""
        mids, gids, info = set(), set(), ""
        lv = chat.getChatListView()
        top = self._lt_top(chat, lv)[0]
        bottom = float(lv.getHeight()) - float(self._safe(lambda: lv.getPaddingBottom(), 0) or 0)
        n = int(lv.getChildCount())
        for k in range(n):
            v = lv.getChildAt(k)
            if self._safe(lambda: int(lv.getChildAdapterPosition(v)), 0) < 0:
                continue   # 滚动动画里临时加回的旧视图
            y = float(v.getTop()) + float(self._safe(lambda: v.getTranslationY(), 0.0) or 0.0)
            if y + float(v.getHeight()) <= top or y >= bottom:
                continue
            mo = self._safe(lambda: v.getMessageObject())
            if mo is None:
                continue
            mids.add(int(mo.getId()))
            g = self._safe(lambda: int(mo.getGroupId()), 0)
            if g:
                gids.add(g)
        nm = 0
        if newest:
            msgs = chat.messages
            i = 0
            while i < int(msgs.size()) and i < 3 and self._safe(lambda: bool(msgs.get(i).isSponsored()), False):
                i += 1
            if i < int(msgs.size()):
                mo = msgs.get(i)
                nm = int(mo.getId())
                mids.add(nm)
                g = self._safe(lambda: int(mo.getGroupId()), 0)
                if g:
                    gids.add(g)
        info = f"visible area top={top:.0f} bottom={bottom:.0f} children={n} newest={nm or 'n/a'}"
        return mids, gids, info

    @staticmethod
    def _is_vis(r, mids, gids):
        g = r[6] if len(r) > 6 else 0
        return r[0] in mids or bool(g and g in gids)

    def _bar_settle(self, st, tid, chat, last, newest):
        """到底稳定后结算：越过的减去可见的，剩下的进栏；约 300ms 后再算一次。"""
        try:
            if chat is None or (self._animating(chat) and not last):
                return   # 滚动动画还没结束，下个检查点再结算
            cr = st.pop("cross")
            mids, gids, info = self._bar_visible(chat, newest)
            vis = [r[0] for r in cr["rows"] if self._is_vis(r, mids, gids)]
            show = [r for r in cr["rows"] if r[0] not in vis]
            key, acc = self._key(st), int(st.get("acc", 0))
            me = ""
            try:
                u = jclass("org.telegram.messenger.UserConfig").getInstance(acc).getCurrentUser()
                me = str(u.username or "").lower() if u is not None else ""
            except Exception:
                pass
            if show:
                p = self._pend.get(key) or {"m": [], "x": 0}
                have = {r[0] for r in p["m"]}
                for r in show:
                    if r[0] not in have:
                        p["m"].append(self._row(acc, me, cr["mine"], r))
                p["m"].sort(key=lambda r: r[0])
                del p["m"][:-200]
                self._pend[key] = p
                st.setdefault("crossed", set()).update(r[0] for r in show)
                st.setdefault("cross_gid", {}).update((r[0], r[6] if len(r) > 6 else 0) for r in show)
                self._pend_changed()
            self._log("INFO" if show else "DEBUG",
                      f"#{tid} bar after plugin jump ({cr['trig']}): {len(show)} shown" + ("" if show else ", no bar"), [
                          f"candidates={cr['cand']}",
                          f"excluded not crossed (mid < {cr['lo']}, {cr['basis']})={cr['not']}",
                          f"excluded visible={sorted(vis)}", info,
                          f"shown={sorted(r[0] for r in show)}"], mod="BAR")
            st["last"] = None
            self._refresh(st)
            st["bar_seq"] = seq = st.get("bar_seq", 0) + 1
            run_on_ui_thread(lambda: self._bar_recheck(st, tid, seq), self._LT_MS[1])
        except Exception as e:
            st.pop("cross", None)
            self._err("bar settle (no bar this time)", e, "BAR")

    def _bar_recheck(self, st, tid, seq):
        """结算后约 300ms 再看一次（long_top 滚动、媒体加载改变布局）；只这一次。"""
        try:
            chat = st.get("chat")
            if not self._alive or st.get("bar_seq") != seq or chat is None or chat.getParentActivity() is None:
                return
            items = self._items(st)
            if not items:
                return
            mids, gids, info = self._bar_visible(chat, self._at_bottom(chat)[0])
            gid = st.get("cross_gid") or {}
            vis = [r[0] for r in items if r[0] in mids or bool(gid.get(r[0]) and gid.get(r[0]) in gids)]
            for m in vis:
                self._drop(st, m)
            self._log("DEBUG", f"#{tid} bar recheck: {len(vis)} now visible, {len(items) - len(vis)} left", [
                f"candidates={[r[0] for r in items]}", "excluded not crossed=[] (decided at the jump)",
                f"excluded visible={vis}", info], mod="BAR")
            if vis:
                st["last"] = None
                self._refresh(st)
        except Exception as e:
            self._err("bar recheck", e, "BAR")

    def _on_read_content(self, account, a):
        """客户端把某几条消息标为“内容已读”（滚动看到 @、点开回复），就从待看列表里去掉。"""
        try:
            did = int(a[0])
            arr = a[1]
            mids = {int(arr.get(i)) for i in range(int(arr.size()))}
        except Exception:
            return
        changed = False
        for key, p in list(self._pend.items()):
            acc_s, did_s = key.split(":")[:2]
            if int(acc_s) != account or (did != 0 and int(did_s) != did):
                continue
            for m in mids:
                self._mark_seen(key, m)
            keep = [r for r in p["m"] if r[0] not in mids]
            if len(keep) != len(p["m"]):
                p["m"] = keep
                changed = True
                if not keep and not p.get("x"):
                    self._pend.pop(key, None)
        if changed:
            self._pend_changed()
            self._log("DEBUG", f"seen {len(mids)} message(s), pending updated")
            self._soon("seen")

    # ------------------------------------------------------------ 「回到原位」按钮
    # 每次自动到底生成一个按钮，叠在置顶栏下方右侧，各自倒计时；点按撤销那一次到底。

    def _screen(self, chat):
        """屏幕上露出的消息 id -> 顶边 y（不算被顶部面板挡住的）。"""
        out = {}
        try:
            lv = chat.getChatListView()
            top = self._safe(lambda: float(get_private_field(chat, "chatListViewPaddingTop") or 0), 0.0)
            bottom = float(lv.getHeight() - lv.getPaddingBottom())
            for k in range(int(lv.getChildCount())):
                v = lv.getChildAt(k)
                # 滚动动画期间，旧位置的消息会被临时加回列表做淡出（适配器位置为 -1），不算在屏幕上
                if int(lv.getChildAdapterPosition(v)) < 0:
                    continue
                y = float(v.getTop()) + float(v.getTranslationY())
                if y + float(v.getHeight()) <= top or y >= bottom:
                    continue
                try:
                    mo = v.getMessageObject()
                except Exception:
                    continue
                if mo is not None and int(mo.getId()) > 0:
                    out[int(mo.getId())] = int(y)
        except Exception:
            pass
        return out

    def _animating(self, chat):
        try:
            lv = chat.getChatListView()
            for k in range(int(lv.getChildCount())):
                v = lv.getChildAt(k)
                if int(lv.getChildAdapterPosition(v)) < 0 or abs(float(v.getTranslationY())) > 0.5:
                    return True
        except Exception:
            pass
        return False

    def _undo_decide(self, st, tid, chat, last=False):
        """到底后判断。条件：插件自己发了到底请求；期间你没碰列表；客户端没有自己排队的到底；
        原来要看的那条（第一条未读/跳到的那条/离开时最上方那条）到底后不在屏幕上。"""
        snap = st["undo_snap"]
        if self._animating(chat) and not last:
            return  # 滚动动画还没结束，下个检查点再判断
        st.pop("undo_snap")
        u, before = snap["u"], snap["pos"]
        pend = self._safe(lambda: int(get_private_field(chat, "postponedScrollToLastMessageQueryIndex") or 0), 0)
        if pend > 0:
            self._log("DEBUG", f"#{tid} no undo button: client has its own scroll-to-bottom queued", [f"postponed={pend}"])
            return
        now = self._screen(chat)
        ref = u["mid"]
        if u["kind"] == "resume":
            ref = (st.get("bg_top") or 0) or (min(before, key=lambda m: before[m]) if before else 0)
        elif not ref and before:
            ref = min(before, key=lambda m: before[m])
        basis = [f"plugin sent scroll request at try {snap['try']}, no touch, no client queue",
                 f"newest loaded at request: {snap['fe']}; on screen before={len(before)} after={len(now)}"]
        if not ref:
            self._log("DEBUG", f"#{tid} no undo button: original message unknown", basis)
            return
        if ref in now:
            self._log("DEBUG", f"#{tid} no undo button: {u['kind']} mid={ref} is still on screen at bottom",
                      basis + [f"y={now[ref]}"])
            return
        basis.append(f"{u['kind']} mid={ref} not on screen at bottom")
        self._undo_add(st, tid, {"kind": u["kind"], "mid": ref}, basis)

    def _undo_add(self, st, tid, u, why=()):
        if not self._on("undo"):
            return
        chat = st["chat"]
        try:
            AU = jclass("org.telegram.messenger.AndroidUtilities")
            LH = jclass("org.telegram.ui.Components.LayoutHelper")
            ctx = chat.getParentActivity()
            box = st.get("undo_box")
            if box is None:
                LL = jclass("android.widget.LinearLayout")
                box = LL(ctx)
                box.setOrientation(1)
                box.setGravity(5)
                fv = cast(jclass("android.view.ViewGroup"), chat.getFragmentView())
                fv.addView(box, LH.createFrame(-2, -2, 53, 0, 0, 8, 0))
                st["undo_box"] = box
                st["undo_btns"] = []
            while len(st["undo_btns"]) >= _UNDO_MAX:
                self._undo_remove(st, st["undo_btns"][0])
            TV = jclass("android.widget.TextView")
            GD = jclass("android.graphics.drawable.GradientDrawable")
            b = TV(ctx)
            b.setTextSize(1, 13.0)
            b.setTypeface(AU.bold())
            b.setTextColor(self._theme("key_chat_topPanelTitle", -12345089))
            bg = GD()
            bg.setCornerRadius(float(AU.dp(16)))
            bg.setColor(self._theme("key_chat_topPanelBackground", -1))
            b.setBackground(bg)
            b.setPadding(AU.dp(12), AU.dp(7), AU.dp(12), AU.dp(7))
            b.setElevation(float(AU.dp(2)))
            box.addView(b, 0, LH.createLinear(-2, -2, 5, 0, 0, 0, 6))
            ent = {"view": b, "u": u, "left": self._undo_sec(), "tid": tid}
            ent["click"] = _Click(lambda: self._undo_go(st, ent))
            b.setOnClickListener(ent["click"])
            st["undo_btns"].append(ent)
            self._undo_pos(st)
            self._undo_tick(st, ent)
            self._log("DEBUG", f"#{tid} undo button added", list(why) + [f"back to {u['kind']} mid={u['mid']} for {ent['left']}s",
                                                                         f"buttons={len(st['undo_btns'])}"])
        except Exception as e:
            self._err("undo button", e)

    def _undo_pos(self, st):
        box = st.get("undo_box")
        if box is None:
            return
        try:
            AU = jclass("org.telegram.messenger.AndroidUtilities")
            top = self._safe(lambda: float(get_private_field(st["chat"], "chatListViewPaddingTop") or 0), 0.0)
            box.setTranslationY(top + AU.dp(2))
        except Exception:
            pass

    def _undo_tick(self, st, ent):
        if not self._alive or ent not in st.get("undo_btns", []):
            return
        if ent["left"] <= 0 or self._safe(lambda: st["chat"].getFragmentView() is None, True):
            self._undo_remove(st, ent)
            return
        ent["view"].setText("↩ " + self._t("u_" + ent["u"]["kind"]) + f" · {ent['left']}s")
        self._undo_pos(st)
        ent["left"] -= 1
        run_on_ui_thread(lambda: self._undo_tick(st, ent), 1000)

    def _undo_remove(self, st, ent):
        btns = st.get("undo_btns") or []
        if ent in btns:
            btns.remove(ent)
        ent["click"]._fn = None
        try:
            ent["view"].setOnClickListener(None)
            st["undo_box"].removeView(ent["view"])
        except Exception:
            pass
        if not btns:
            self._undo_clear(st)

    def _undo_clear(self, st):
        for ent in list(st.get("undo_btns") or []):
            ent["click"]._fn = None
        st["undo_btns"] = []
        box = st.pop("undo_box", None)
        if box is not None:
            try:
                p = box.getParent()
                if p is not None:
                    p.removeView(box)
            except Exception:
                pass

    def _undo_go(self, st, ent):
        u = ent["u"]
        st["user_scrolled"] = True                       # 停掉到底重试
        st["resume_seq"] = st.get("resume_seq", 0) + 1   # 停掉回前台的检查
        try:
            st["chat"].scrollToMessageId(int(u["mid"]), 0, True, 0, True, 0)   # select=True：客户端自己的高亮闪烁
            self._log("INFO", f"#{ent['tid']} undo jump: back to {u['kind']} mid={u['mid']}")
        except Exception as e:
            self._err("undo", e)
        self._undo_remove(st, ent)
        st["last"] = None
        self._soon("undo", st)

    def _mark_seen(self, key, mid):
        self._seen[(key, mid)] = True
        while len(self._seen) > 1000:
            self._seen.pop(next(iter(self._seen)))

    def _drop(self, st, mid):
        self._mark_seen(self._key(st), mid)
        p = self._pend.get(self._key(st))
        if not p:
            return
        p["m"] = [r for r in p["m"] if r[0] != mid]
        if not p["m"] and not p.get("x"):
            self._pend.pop(self._key(st), None)
        self._pend_changed()

    def _pend_changed(self):
        while len(self._pend) > 300:
            self._pend.pop(next(iter(self._pend)))
        total = sum(len(p.get("m", [])) for p in self._pend.values())
        while total > _PEND_ITEMS and len(self._pend) > 1:
            total -= len(self._pend.pop(next(iter(self._pend))).get("m", []))
        if not self._pend_dirty:
            self._pend_dirty = True
            run_on_ui_thread(self._flush_pend, 3000)

    def _flush_pend(self):
        if self._pend_dirty:
            self._pend_dirty = False
            try:
                self.set_setting("pending", dict(self._pend))
            except Exception:
                pass

    # ============================================================ mention list window

    def _label(self, r):
        mid, kind, name, body, date = r
        k = self._t("k_reply") if kind == "r" else self._t("k_mention")
        hm = time.strftime("%m-%d %H:%M", time.localtime(int(date)))
        return f"{k} · {name}: {body}  {hm}" if name else f"{k} · {body}  {hm}"

    def _preview(self, st):
        m = self._items(st)
        return self._label(m[-1]) if m else ""

    def _open_window(self, st):
        chat = st.get("chat")
        if chat is None:
            return
        n = self._count(st)
        items = self._items(st)[:50]
        b = AlertDialogBuilder(chat.getParentActivity())
        b.set_title(self._t("win_title", n=n))
        if items:
            ids = [r[0] for r in items]
            b.set_items([self._label(r) for r in items], lambda bld, which: self._goto(st, ids[int(which)]))
            b.set_positive_button(self._t("btn_next"), lambda *a: self._next(st))
        else:
            b.set_message(self._t("win_empty", n=n))
        b.set_neutral_button(self._t("btn_read"), lambda *a: self._read_all(st))
        for fn in (lambda: b.set_cancelable(True), lambda: b.set_canceled_on_touch_outside(True)):
            try:
                fn()
            except Exception:
                pass
        b.show()
        self._log("INFO", f"window opened count={n} listed={len(items)}")

    def _goto(self, st, mid):
        try:
            st["user_scrolled"] = True       # 停掉还在进行的到底重试
            st["chat"].scrollToMessageId(mid, 0, True, 0, True, 0)
            self._log("INFO", "jump to mention (from list)")
        except Exception as e:
            self._err("goto", e)
        self._drop(st, mid)
        st["last"] = None
        self._soon("goto", st)

    def _next(self, st):
        m = self._items(st)
        if m:
            self._goto(st, int(m[0][0]))

    def _read_all(self, st):
        chat = st.get("chat")
        if st.get("thread"):
            # 评论区：客户端的「全部已读」会清掉整个讨论组的 @，这里只清插件的待看列表
            p = self._pend.pop(self._key(st), None) or {"m": []}
            for r in p.get("m", []):
                self._mark_seen(self._key(st), r[0])
            self._pend_changed()
            self._log("INFO", "comments: pending cleared (client mark-all would clear the whole group)", mod="BAR")
            st["last"] = None
            self._refresh(st)
            return
        try:
            did = int(chat.getDialogId())
            get_messages_controller(int(get_private_field(chat, "currentAccount") or 0)).markMentionsAsRead(did, chat.getTopicId())
            set_private_field(chat, "newMentionsCount", 0)
            set_private_field(chat, "hasAllMentionsLocal", True)
            try:
                _invoke(chat, "showMentionDownButton", False, True)
            except Exception:
                pass
            self._log("INFO", "all mentions marked read")
            try:
                from ui.bulletin import BulletinHelper
                BulletinHelper.show_info(self._t("read_done"))
            except Exception:
                pass
        except Exception as e:
            self._err("read_all", e)
        self._pend.pop(self._key(st), None)
        self._pend_changed()
        st["last"] = None
        self._refresh(st)

    # ============================================================ background -> foreground

    def _top_state(self):
        f = get_last_fragment()
        try:
            if f is not None and "ChatActivity" in str(f.getClass().getName()):
                return self._chats.get(int(f.getClassGuid()))
        except Exception:
            pass
        return None

    def _dialog(self, st):
        try:
            return get_messages_controller(int(st["acc"])).dialogs_dict.get(int(st["did"]))
        except Exception:
            return None

    def _incoming_after(self, st, mid):
        n = 0
        try:
            msgs = st["chat"].messages
            for i in range(min(int(msgs.size()), 600)):
                mo = msgs.get(i)
                if int(mo.getId()) > mid and not bool(mo.isOut()):
                    n += 1
        except Exception:
            pass
        return n

    def _on_background(self):
        self._bg_at = time.time()
        self._prune()
        self._flush_pend()
        self._flush_log()
        st = self._top_state()
        if st is None:
            return
        d = self._dialog(st)
        top = 0
        try:
            msgs = st["chat"].messages
            if int(msgs.size()) > 0:
                top = max(int(msgs.get(0).getId()), 0)
        except Exception:
            pass
        st["bg"] = {"u": int(d.unread_count) if d is not None else 0, "top": top}
        st["bg_top"] = top
        self._log("DEBUG", f"#j{int(st['chat'].getClassGuid()) & 0xffff:04x} app to background",
                  [f"unread={st['bg']['u']} top_mid={top}"])

    # ============================================================ 长按预览原生位置（排查用）
    # 复用客户端自己的聊天预览（ChatActivity 预览模式：不标已读、不处理触摸），插件在里面不跳、不加栏，
    # 只隐藏顶栏、置顶栏、输入栏等，剩下的就是客户端原本打开时的位置。按住显示，松手关闭。不截图、不存图。

    _PEEK_HIDE = ("topPanelLayout", "pinnedMessageView", "topChatPanelView", "sideControlsButtonsLayout",
                  "floatingDateView", "actionBarSearchTags", "hashtagSearchTabs", "topicsTabs",
                  "fragmentContextView", "fragmentLocationContextView", "translateButton", "undoView",
                  "topUndoView", "chatActivityEnterView", "chatInputViewsContainer", "bottomOverlay",
                  "bottomOverlayChat", "bottomChannelButtonsLayout")

    def _pv_watch(self, chat, ctx, i):
        """形态二：原生头像预览开着时每 0.5 秒看一次；展开成完整聊天后，按「原生预览展开后」选项决定是否到底。"""
        guid = ctx[3]
        if not self._alive or guid not in self._pv_skip:
            return
        gone = self._safe(lambda: chat.getParentLayout() is None or chat.getFragmentView() is None, True)
        if gone or i >= 1200:
            self._pv_skip.pop(guid, None)
            self._log("DEBUG", f"#j{guid & 0xffff:04x} native preview closed" if gone else
                      f"#j{guid & 0xffff:04x} native preview watch stopped after 10 min")
            return
        if self._safe(lambda: bool(chat.isInPreviewMode()), True):
            run_on_ui_thread(lambda: self._pv_watch(chat, ctx, i + 1), 500)
            return
        self._pv_skip.pop(guid, None)
        self._log("INFO", f"#j{guid & 0xffff:04x} native preview expanded into full chat")
        self._after_load(*ctx, tries=0, expanded=True)

    def _peek_soon(self):
        if self._peek_wait or not self._alive:
            return
        self._peek_wait = True

        def go():
            self._peek_wait = False
            self._peek_install()
        run_on_ui_thread(go, 500)

    def _dialog_pages(self):
        out = []
        try:
            stack = jclass("org.telegram.ui.LaunchActivity").instance.getActionBarLayout().getFragmentStack()
            for i in range(int(stack.size())):
                f = stack.get(i)
                n = str(f.getClass().getName())
                if n.endswith(".DialogsActivity"):
                    out.append(f)
                elif n.endswith(".MainTabsActivity"):
                    d = self._safe(lambda: f.getDialogsActivity())
                    if d is not None:
                        out.append(d)
        except Exception:
            pass
        return out

    def _peek_mode(self):
        """0 关；1 形态一（长按头像以外弹插件预览）；2 形态二（原生头像预览里插件不工作）。"""
        if not self._on("peek"):
            return 0
        return 2 if self._safe(lambda: int(self.get_setting("peek_mode", 1)), 1) == 1 else 1

    def _peek_install(self):
        if not self._alive:
            return
        if self._peek_mode() != 1:
            self._peek_remove()
            return
        self._peeks = [w for w in self._peeks if self._is_peek(w.lv, w)]
        n = 0
        for da in self._dialog_pages():
            for vp in list(get_private_field(da, "viewPages") or []):
                lv = self._safe(lambda: vp.listView)
                if lv is None:
                    continue
                cur = get_private_field(lv, "onItemLongClickListenerExtended")
                if cur is None or any(self._is_peek(lv, w, cur) for w in self._peeks):
                    continue
                w = _PeekLong(self, da, lv, cur)
                lv.setOnItemLongClickListener(w)
                self._peeks.append(w)
                n += 1
        if n:
            self._log("DEBUG", f"peek: long-press wrapped on {n} list(s), total {len(self._peeks)}")

    @staticmethod
    def _is_peek(lv, w, cur=None):
        """列表现在的长按监听是不是这个包装（按 Java 对象身份比较）。"""
        if cur is None:
            cur = get_private_field(lv, "onItemLongClickListenerExtended")
        if cur is None:
            return False
        if cur is w:
            return True
        try:
            S = jclass("java.lang.System")
            return int(S.identityHashCode(cur)) == int(S.identityHashCode(w))
        except Exception:
            return False

    def _peek_remove(self):
        for w in self._peeks:
            try:
                if self._is_peek(w.lv, w):
                    w.lv.setOnItemLongClickListener(w.orig)
            except Exception:
                pass
            w._p = None
        self._peeks = []

    def _peek_why(self, da, view, x, y):
        """不接管这次长按的原因；None 表示由插件打开预览。"""
        if da.getParentActivity() is None or da.getParentLayout() is None:
            return "no activity"
        if self._safe(lambda: bool(da.getActionBar().isActionModeShowed()), False):
            return "selection mode"
        if bool(get_private_field(da, "onlySelect")):
            return "select-only list"
        if self._safe(lambda: bool(jclass("org.telegram.messenger.AndroidUtilities").isTablet()), False):
            return "tablet"
        if bool(view.isPointInsideAvatar(x, y)):
            return "avatar"
        if bool(view.isDialogFolder()) or bool(view.isFolderCell()) or bool(view.isBlocked()):
            return "folder or blocked"
        if self._safe(lambda: bool(da.getParentLayout().isInPreviewMode()), False):
            return "preview already open"
        if self._safe(lambda: bool(get_private_field(da, "filterTabsView").isEditing()), False):
            return "editing folders"
        if self._safe(lambda: bool(get_private_field(da, "rightSlidingDialogContainer").hasFragment()), False):
            return "side panel open"
        did = int(view.getDialogId())
        if bool(jclass("org.telegram.messenger.DialogObject").isEncryptedDialog(did)):
            return "secret chat"
        if self._safe(lambda: bool(da.getMessagesController().isForum(did)), False):
            return "forum"
        return None

    def _peek_try(self, w, view, x, y):
        if self._peek_mode() != 1 or not isinstance(view, jclass("org.telegram.ui.Cells.DialogCell")):
            return False
        da = w.da
        why = self._peek_why(da, view, x, y)
        did = int(view.getDialogId())
        if why:
            if why not in ("avatar", "selection mode"):
                self._log("DEBUG", f"peek skipped: {why}", [f"did={did}"])
            return False
        args = jclass("android.os.Bundle")()
        mid = int(view.getMessageId())
        if did > 0:
            args.putLong("user_id", did)
        else:
            d = did
            chat = da.getMessagesController().getChat(-did)
            if mid != 0 and chat is not None and chat.migrated_to is not None:
                args.putLong("migrated_to", did)
                d = -int(chat.migrated_to.channel_id)
            args.putLong("chat_id", -d)
        if mid != 0:
            args.putInt("message_id", mid)
        if not bool(da.getMessagesController().checkCanOpenChat(args, da)):
            self._log("DEBUG", "peek skipped: client refuses to open", [f"did={did}"])
            return False
        ca = jclass("org.telegram.ui.ChatActivity")(args)
        guid = int(ca.getClassGuid())
        tid = "p%04x" % (guid & 0xffff)
        self._peek_guids[guid] = tid
        while len(self._peek_guids) > 20:
            self._peek_guids.pop(next(iter(self._peek_guids)))
        try:
            _invoke(da, "prepareBlurBitmap")
        except Exception:
            pass
        if not bool(da.presentFragmentAsPreview(ca)):
            self._peek_guids.pop(guid, None)
            self._log("WARN", f"#{tid} peek: client did not open preview", [f"did={did}"])
            return False
        w.open, w.at = ca, time.time()
        self._safe(lambda: view.performHapticFeedback(0))
        self._log("INFO", f"#{tid} peek open: native position, plugin does nothing",
                  [f"did={did} cat={self._cat(int(da.getCurrentAccount()), did)}" + (f" message_id={mid}" if mid else "")])
        for ms in (0, 120, 350, 800, 1500):
            run_on_ui_thread(lambda: self._peek_strip(w, ca), ms)
        return True

    def _peek_strip(self, w, ca):
        """隐藏顶栏、置顶栏、输入栏等（只改可见性，不画任何东西）。"""
        if w.open is not ca:
            return
        views = [self._safe(lambda: ca.getActionBar())] + [get_private_field(ca, n) for n in self._PEEK_HIDE]
        for v in views:
            try:
                if v is not None and int(v.getVisibility()) != 8:
                    v.setVisibility(8)
            except Exception:
                pass

    def _peek_loaded(self, guid, did, load_type, mode, unread, first_unread):
        tid = self._peek_guids.get(guid)
        self._log("INFO", f"#{tid} peek: client loaded messages",
                  [f"load_type={load_type} mode={mode} unread={unread} first_unread={first_unread}"])

        def shot():
            for w in self._peeks:
                ca = w.open
                if ca is not None and self._safe(lambda: int(ca.getClassGuid()), 0) == guid:
                    scr = self._screen(ca)
                    ids = sorted(scr)
                    self._log("DEBUG", f"#{tid} peek: native position on screen",
                              [f"visible={len(ids)} top={ids[0] if ids else 0} bottom={ids[-1] if ids else 0}"
                               f" first_unread_visible={first_unread in scr}"])
                    return
        run_on_ui_thread(shot, 400)

    def _peek_close(self, w):
        ca, w.open = w.open, None
        tid = self._peek_guids.get(self._safe(lambda: int(ca.getClassGuid()), 0), "p?")
        try:
            w.da.finishPreviewFragment()
        except Exception as e:
            self._err("peek close", e)
        self._log("DEBUG", f"#{tid} peek closed after {time.time() - w.at:.1f}s")

    _NUM = {"undo_sec": (1, 600, 5), "resume_min": (1, 50, 1), "cool_sec": (1, 600, 10)}

    @staticmethod
    def _parse_num(raw, lo, hi):
        v = str(raw if raw is not None else "").strip()
        if not v or len(v) > 6 or not all("0" <= ch <= "9" for ch in v):
            return None
        n = int(v)
        return n if lo <= n <= hi else None

    def _num(self, key):
        lo, hi, d = self._NUM[key]
        n = self._parse_num(self.get_setting(key, str(d)), lo, hi)
        return d if n is None else n

    def _undo_sec(self):
        return self._num("undo_sec")

    def _resume_min(self):
        return self._num("resume_min")

    def _num_changed(self, key, value):
        lo, hi, d = self._NUM[key]
        n = self._parse_num(value, lo, hi)
        prev = self._num_ok.get(key, d)
        if n is None:
            self.set_setting(key, str(prev), reload_settings=True)
            self._log("INFO", f"input {key} rejected", [f"raw={str(value)[:40]!r} kept={prev}"])
            try:
                from ui.bulletin import BulletinHelper
                BulletinHelper.show_error(self._t("bad_num", lo=lo, hi=hi, n=prev))
            except Exception:
                pass
        else:
            self._num_ok[key] = n
            if str(value) != str(n):
                self.set_setting(key, str(n), reload_settings=True)
        self._reload()

    def _num_clean(self):
        self._num_ok = {}
        for key, (lo, hi, d) in self._NUM.items():
            raw = self.get_setting(key, str(d))
            n = self._parse_num(raw, lo, hi)
            if n is None or str(raw) != str(n):
                self.set_setting(key, str(d if n is None else n))
            self._num_ok[key] = d if n is None else n

    def _on_foreground(self):
        self._peek_soon()
        st = self._top_state()
        if st is None or not st.get("bg"):
            return
        base = st.pop("bg")
        tid = "j%04x" % (int(st["chat"].getClassGuid()) & 0xffff)
        away = int(time.time() - self._bg_at)
        cat = st.get("cat") or self._cat(st["acc"], st["did"])
        why = None
        if not self._on("jump") or not bool(self.get_setting("resume", False)):
            why = "switch off"
        elif self._is_exc(st["acc"], st.get("exc_did", st["did"])):
            why = "exception"
        elif not self._in_scope(cat):
            why = f"scope excludes {cat}"
        if why:
            self._log("DEBUG", f"#{tid} back to app, no jump: {why}")
            return
        need = self._resume_min()
        st["user_scrolled"] = False
        st["ok_at"] = 0
        st["resume_seq"] = st.get("resume_seq", 0) + 1
        seq = st["resume_seq"]

        def check(i):
            # 新消息可能在回到前台后才同步下来，所以分几次看
            if not self._alive or st.get("user_scrolled") or st.get("resume_seq") != seq:
                return
            d = self._dialog(st) if not st.get("thread") else None   # 评论区：讨论组的未读数含别的串，只看已加载的
            du = (int(d.unread_count) - base["u"]) if d is not None else 0
            n = max(du, self._incoming_after(st, base["top"]))
            if n >= need:
                if self._cool_blocked(st, tid, "back-to-app"):
                    st["dec"] = ("cooldown", str(self._num("cool_sec")), cat)
                    return
                self._log("INFO", f"#{tid} back to app after {away}s: {n} new >= {need}, jump",
                          [f"unread_delta={du} loaded_new={self._incoming_after(st, base['top'])}"])
                st["undo_next"] = {"kind": "resume", "mid": 0}
                st["ref_mid"] = 0
                st["dec"] = ("resume", str(n), cat)
                self._rec_add(st["acc"], st.get("exc_did", st["did"]), cat, "resume", str(n))
                st["cross_hint"] = (base["top"] + 1 if base["top"] else 0, "resume")
                self._sync(st, then=lambda: self._jump(st, tid, 0), force=True, cross=True)
                return
            if i < 2:
                run_on_ui_thread(lambda: check(i + 1), (1200, 2500)[i])
            else:
                self._log("DEBUG", f"#{tid} back to app after {away}s: {n} new < {need}, stay")
        run_on_ui_thread(lambda: check(0), 600)

    # ============================================================ log

    @staticmethod
    def _mod(msg):
        """日志模块：JUMP 到底、BAR @ 与回复栏、PEEK 长按预览、SET 设置、REC 记录与例外、SYS 其他。"""
        m = str(msg)
        low = m.lower()
        if m.startswith("#p") or "preview" in low or low.startswith("peek"):
            return "PEEK"
        if "pending" in low or low.startswith("seen") or " bar" in low or " mentions=" in low or "panel" in low:
            return "BAR"
        if low.startswith(("setting", "num ", "settings")):
            return "SET"
        if low.startswith(("record", "exception")):
            return "REC"
        if m.startswith("#j") or "jump" in low or "back to app" in low or "background" in low:
            return "JUMP"
        return "SYS"

    def _log(self, level, msg, steps=None, mod=None):
        """一条日志 = 一行标题 + 若干分支行（├ / └，最后一行是结论），一起写入。
        标题：日期 时间.毫秒 级别 版本 [模块] 内容"""
        if not self.get_setting("dev_log", True) and level != "ERROR":
            return
        now = time.time()
        ts = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now)) + ".%03d" % (int(now * 1000) % 1000)
        lv = f"{level:<5}"
        lines = [f"{ts} {lv} v{__version__} [{mod or self._mod(msg)}] {msg}"[:_LOG_LINE]]
        for i, s in enumerate(steps or []):
            lines.append(f"{ts} {lv}   {'└' if i == len(steps) - 1 else '├'} {s}"[:_LOG_LINE])
        self._logs.extend(lines)
        if len(self._logs) > _LOG_MAX:
            del self._logs[:len(self._logs) - _LOG_MAX]
        if not self._log_dirty:
            self._log_dirty = True
            try:
                run_on_ui_thread(self._flush_log, 10000)
            except Exception:
                pass

    def _flush_log(self):
        if self._log_dirty:
            self._log_dirty = False
            try:
                self.set_setting("dev_log_lines", list(self._logs))
            except Exception:
                pass

    def _err(self, where, e, mod=None):
        self._log("ERROR", f"{where}: {type(e).__name__}: {e}",
                  [l for l in traceback.format_exc().strip().splitlines()[-4:]], mod=mod)

    @staticmethod
    def _safe(fn, default=None):
        try:
            return fn()
        except Exception:
            return default

    def _report(self):
        head = [f"Jump To Latest {__version__}",
                f"settings jump={self._on('jump')} bar={self._on('bar')} "
                f"scope={[c for c in _CATS if self._in_scope(c)]} peek_mode={self._peek_mode()}/{len(self._peeks)} resume={bool(self.get_setting('resume', False))}"
                f"/{self._resume_min()} native_bottom={self._native_on()} cooldown={self._num('cool_sec')}s lang={self._lang()}",
                f"pending dialogs={len(self._pend)} items={sum(len(p.get('m', [])) for p in self._pend.values())}",
                f"open chats tracked={len(self._chats)}", ""]
        return self._anon_text("\n".join(head + self._logs))

    def _anon_text(self, text):
        """复制出去的日志：对话/用户 id 与 @用户名换成本机稳定的匿名编号（同一个 id 每次都一样）。"""
        def sub(m):
            raw = m.group(0)
            h = hmac.new(self._salt, raw.lstrip("-@").lower().encode(), hashlib.sha256).hexdigest()[:6]
            return ("@u" if raw.startswith("@") else ("-x" if raw.startswith("-") else "x")) + h
        try:
            return _RE_AT.sub(sub, _RE_ID.sub(sub, str(text)))
        except Exception:
            return str(text)

    @staticmethod
    def _is_cont(line):
        return "   ├ " in line[:48] or "   └ " in line[:48]

    def _log_entries(self):
        out = []
        for line in self._logs:
            if out and self._is_cont(line):
                out[-1].append(line)
            else:
                out.append([line])
        return out

    # ============================================================ settings page

    def create_settings(self):
        self._tq_gate("root")
        t = self._t
        scope_sum = self._scope_sum()
        items = [
            Header(text=t("h_general")),
            Selector(key="ui_lang", text=t("ui_lang"), default=0, items=_LANG_NAMES,
                     on_change=lambda *a: self._reload()),
            Header(text=t("h_jump")),
            Switch(key="jump", text=t("jump"), default=True, subtext=t("jump_sub")),
            Text(text=t("scope"), subtext=scope_sum, create_sub_fragment=self._scope_page),
            Text(text=t("exc"), subtext=t("exc_sum", n=len(self._exc)) if self._exc else t("exc_none"),
                 create_sub_fragment=self._exc_page),
            Text(text=t("rec"), subtext=t("rec_sum", n=len(self._recs)), create_sub_fragment=self._rec_page),
            Text(text=t("frm"), subtext=self._from_sum(), create_sub_fragment=self._from_page),
            Switch(key="resume", text=t("resume"), default=False, subtext=t("resume_sub"),
                   on_change=lambda *a: self._reload_sw()),
        ]
        if self.get_setting("resume", False):
            items.append(Input(key="resume_min", text=t("resume_min"), default="1",
                               subtext=t("resume_min_sub", n=self._resume_min()),
                               on_change=lambda v, *a: self._num_changed("resume_min", v)))
        items.append(Switch(key="undo", text=t("undo"), default=True, subtext=t("undo_sub"),
                            on_change=lambda *a: self._reload_sw()))
        if self._on("undo"):
            items.append(Input(key="undo_sec", text=t("undo_sec"), default="5",
                               subtext=t("undo_sec_sub", n=self._undo_sec()),
                               on_change=lambda v, *a: self._num_changed("undo_sec", v)))
        items.append(Switch(key="long_top", text=t("long_top"), default=True, subtext=t("long_top_sub")))
        items.append(Switch(key="native_bottom", text=t("native_bottom"), default=False, subtext=t("native_bottom_sub")))
        items.append(Input(key="cool_sec", text=t("cool_sec"), default="10", subtext=t("cool_sec_sub", n=self._num("cool_sec")),
                           on_change=lambda v, *a: self._num_changed("cool_sec", v)))
        items += [
            Divider(text=t("jump_note")),
            Header(text=t("h_bar")),
            Switch(key="bar", text=t("bar"), default=True, subtext=t("bar_sub"),
                   on_change=lambda *a: self._soon("setting")),
            Divider(text=t("bar_how") + "\n" + t("bar_note")),
            Header(text=t("h_dev")),
            Switch(key="peek", text=t("peek"), default=True, subtext=t("peek_sub"),
                   on_change=lambda *a: (run_on_ui_thread(self._peek_install), self._reload_sw())),
        ]
        if self._on("peek"):
            pm = 1 if self._peek_mode() == 2 else 0
            items.append(Selector(key="peek_mode", text=t("peek_mode"), default=1, items=_T.get(self._lang(), _T["zh"])["pm_items"],
                                  on_change=lambda *a: (run_on_ui_thread(self._peek_install), self._reload())))
            items.append(Divider(text=t("pm_sub%d" % pm)))
        items += [
            Switch(key="dev_log", text=t("dev_log"), default=True),
            Text(text=t("dev_view"), subtext=t("dev_count", n=len(self._logs)), create_sub_fragment=self._log_page),
        ]
        return self._fix_rows(items)

    def _from_sum(self):
        off = [self._t("o_" + o) for o in self._origins() if not self._on("from_" + o)]
        return self._t("from_stay", x="、".join(off)) if off else self._t("from_all")

    def _from_page(self):
        t = self._t
        return self._fix_rows([Header(text=t("frm"))] + [
            Switch(key="from_" + o, text=t("o_" + o), default=True, subtext=t("s_" + o),
                   on_change=lambda *a: self._reload_sw())
            for o in self._origins()] + [Divider(text=t("from_note"))])

    def _scope_sum(self):
        """主页入口副标题：整组全开写组名，部分开写「组名（子项、子项）」。"""
        t = self._t
        on = [c for c in _CATS if self._in_scope(c)]
        if len(on) == len(_CATS):
            return t("scope_all")
        parts = []
        for g, title, subs, _i in _GROUPS:
            sel = [x for x in subs if x in on]
            if (not subs and g in on) or (subs and len(sel) == len(subs)):
                parts.append(t(title))
            elif sel:
                parts.append(t("sc_grp", g=t(title), x=t("sep").join(t("c_" + x) for x in sel)))
        return t("sep").join(parts) if parts else t("scope_none")

    def _scope_page(self):
        """分层（0.5.5）：主项全开 = 开着的开关、子项显示；全关 = 关着的开关、子项隐藏；
        部分开 = 无开关的普通行（同图标，「部分开启 n/m」，点按全部开启）。只读设置，不写。"""
        t = self._t
        items = [Divider(text=t("sc_intro"))]
        for i, (g, title, subs, icon) in enumerate(_GROUPS):
            if i:
                items.append(Divider())
            if not subs:
                items.append(Switch(key="ss_" + g, text=t(title), default=True, icon=icon,
                                    on_change=(lambda gg: (lambda v=None, *a: (
                                        self._sc_set((gg,), self._sc_val("ss_" + gg, v), "main"), self._reload_sw())))(g)))
                continue
            n = sum(1 for x in subs if self._in_scope(x))
            if 0 < n < len(subs):
                items.append(Text(text=t(title), subtext=t("sc_part", n=n, m=len(subs)), icon=icon,
                                  on_click=(lambda ss: (lambda *a: (self._sc_set(ss, True, "enable all"), self._reload())))(subs)))
            else:
                items.append(Switch(key="ss_" + g, text=t(title), default=True, icon=icon,
                                    on_change=(lambda gg, ss: (lambda v=None, *a: (
                                        self._sc_set(ss, self._sc_val("ss_" + gg, v), "main"), self._reload_sw())))(g, subs)))
            if n:
                for x in subs:
                    items.append(Switch(key="ss_" + x, text=t("c_" + x), default=True, icon=_ICONS[x],
                                        on_change=(lambda xx: (lambda v=None, *a: (
                                            self._sc_set((xx,), self._sc_val("ss_" + xx, v), "sub"), self._reload_sw())))(x)))
        return self._fix_rows(items)

    def _log_page(self):
        t = self._t
        ents = self._log_entries()
        lv = [e[0][24:30] if len(e[0]) > 30 and e[0][19] == "." else e[0][20:26] for e in ents]
        rows = [Header(text=t("log_head", n=len(ents), e=sum(1 for x in lv if x.startswith("ERROR")),
                                  w=sum(1 for x in lv if x.startswith("WARN")))),
                Text(text=t("dev_copy"), accent=True, on_click=lambda *a: self._copy_all()),
                Text(text=t("dev_clear"), red=True, on_click=lambda *a: self._clear_log())]
        if not ents:
            rows.append(Divider(text=t("dev_empty")))
            return self._fix_rows(rows)
        rows.append(Header(text=t("log_recent")))
        for e in reversed(ents[-100:]):
            head = e[0]
            i = head.find("] ")
            body = head[i + 2:] if i > 0 else head[20:]
            title = head[11:19] + " " + body[:70]
            sub = e[-1].split("└ ", 1)[-1][:90] if len(e) > 1 else head[20:].split(" ", 1)[0]
            rows.append(Text(text=title, subtext=sub,
                             on_click=(lambda s: (lambda *a: self._copy(self._anon_text(s))))("\n".join(e))))
        return self._fix_rows(rows)

    def _copy(self, s):
        try:
            copy_to_clipboard(s)
            from ui.bulletin import BulletinHelper
            BulletinHelper.show_info(self._t("copied"))
        except Exception:
            pass

    def _copy_all(self):
        self._copy(self._report())

    def _clear_log(self):
        self._logs = []
        self._log_dirty = True
        self._flush_log()
        self._reload()

    def _reload_sw(self):
        """开关回调：exteraless 拨完开关会自己重建当前页、返回时重建上一页，再重建一次只会多占主线程；Nagram XF 不会，仍要。"""
        if not self._exteraless:
            self._reload()

    # ============================================================ 例外（这些聊天不自动到底）

    def _load_exc(self):
        out = {}
        try:
            for k, v in dict(self.get_setting("exc_jump", {}) or {}).items():
                try:
                    k = str(k)
                    a, d = k.split(":")
                    int(a), int(d)
                    v = list(v) if isinstance(v, (list, tuple)) else [str(v), ""]
                    out[k] = [str(v[0])[:40], str(v[1] if len(v) > 1 else "")[:8]]
                except Exception:
                    continue
        except Exception:
            return {}
        while len(out) > _EXC_MAX:
            out.pop(next(iter(out)))
        return out

    def _is_exc(self, acc, did):
        return f"{int(acc)}:{int(did)}" in self._exc

    def _exc_set(self, key, on, name="", cat=""):
        if on:
            self._exc[key] = [str(name)[:40], str(cat)[:8]]
            while len(self._exc) > _EXC_MAX:
                self._exc.pop(next(iter(self._exc)))
        else:
            self._exc.pop(key, None)
        try:
            self.set_setting("exc_jump", dict(self._exc))
            self.set_setting("xj_" + key, bool(on))
        except Exception:
            pass
        self._log("INFO", f"exception {'added' if on else 'removed'} {key}", [f"exceptions={len(self._exc)}"], mod="REC")

    def _exc_clear(self):
        keys = list(self._exc)
        self._exc = {}
        try:
            self.set_setting("exc_jump", {})
            for k in keys:
                self.set_setting("xj_" + k, False)
        except Exception:
            pass
        self._log("INFO", f"exceptions cleared ({len(keys)})", mod="REC")
        self._reload()

    def _dlg_title(self, acc, did):
        try:
            mc = get_messages_controller(acc)
            L = jclass("java.lang.Long")
            DO = jclass("org.telegram.messenger.DialogObject")
            if bool(DO.isEncryptedDialog(did)):
                ec = mc.getEncryptedChat(jclass("java.lang.Integer")(int(DO.getEncryptedChatId(did))))
                u = mc.getUser(L(int(ec.user_id))) if ec is not None else None
                return "🔒 " + (str(jclass("org.telegram.messenger.UserObject").getUserName(u)) if u is not None else str(did)), ""
            if did > 0:
                u = mc.getUser(L(did))
                if u is None:
                    return str(did), ""
                return str(jclass("org.telegram.messenger.UserObject").getUserName(u)), str(getattr(u, "username", "") or "")
            c = mc.getChat(L(-did))
            if c is None:
                return str(did), ""
            return str(getattr(c, "title", "") or did), str(getattr(c, "username", "") or "")
        except Exception:
            return str(did), ""

    def _dlg_index(self):
        """例外页的候选对话：每个账号最近的 _IDX_MAX 个，缓存 _IDX_TTL 秒（exteraless 每次重建设置页都会生成全部子页）。"""
        c = self._idx
        if c is not None and time.time() - c[0] < _IDX_TTL:
            return c[1]
        t0 = time.time()
        rows = []
        for acc in [a[0] for a in self._accounts] or [0]:
            try:
                dl = get_messages_controller(acc).getAllDialogs()
                for i in range(min(int(dl.size()), _IDX_MAX)):
                    try:
                        did = int(dl.get(i).id)
                        name, uname = self._dlg_title(acc, did)
                        rows.append((f"{acc}:{did}", name[:40], uname, self._cat(acc, did), acc, did))
                    except Exception:
                        continue
            except Exception as e:
                self._err("dialog index", e)
        self._idx = (time.time(), rows)
        self._log("DEBUG", f"exception candidates indexed: {len(rows)} in {int((time.time() - t0) * 1000)} ms", mod="REC")
        return rows

    # ---------------------------------------------------------- 搜索框（0.5.4：只在内存）

    def get_setting(self, key, default=None, *a, **k):
        """搜索框的键读内存：exteraless 生成设置页时用 instance.get_setting 取 Input 的当前值。"""
        if key in _TQ_KEYS:
            return getattr(self, "_tq", {}).get(key, "")
        return super().get_setting(key, default, *a, **k)

    def set_setting(self, key, value, *a, **k):
        """搜索框的键不保存：exteraless 点「完成」时先调 instance.set_setting 再调 on_change，这里截下只记内存。"""
        if key in _TQ_KEYS:
            if hasattr(self, "_tq"):
                self._tq_set(key, value, "input")
            return None
        return super().set_setting(key, value, *a, **k)

    def _tq_page(self):
        """当前最上面的页面的编号（identityHashCode）；认不出时 None。"""
        try:
            f = get_last_fragment()
            if f is None:
                return None
            return int(jclass("java.lang.System").identityHashCode(f))
        except Exception:
            return None

    def _tq_stored(self, key):
        try:
            return str(super().get_setting(key, "") or "")
        except Exception:
            return ""

    def _tq_wipe(self, key):
        """删掉客户端替 Input 存下的字（Nagram XF 点「完成」时自己写入）。exteraless 用 remove_setting，Nagram XF 整份重写去掉这个键。"""
        if not self._tq_stored(key):
            return False
        pid = getattr(self, "_exteraless_plugin_id", None) or getattr(self, "id", None) or __id__
        try:
            import plugin_settings as ps
            if hasattr(ps, "remove_setting"):
                if hasattr(ps, "get_settings"):
                    ps.get_settings(pid)
                ps.remove_setting(pid, key)
            elif hasattr(ps, "get_all_settings") and hasattr(ps, "set_all_settings"):
                d = dict(ps.get_all_settings(pid) or {})
                if key in d:
                    d.pop(key, None)
                    ps.set_all_settings(pid, d)
        except Exception as e:
            self._log("WARN", f"search key {key}: remove failed ({type(e).__name__}), overwriting with empty", mod="SET")
        drop = getattr(self, "_exteraless_drop_settings_cache", None)
        if callable(drop):
            self._safe(drop)
        if self._tq_stored(key):
            try:
                super().set_setting(key, "")
            except Exception:
                pass
        return True

    def _tq_migrate(self):
        for key in _TQ_KEYS:
            if self._tq_wipe(key):
                self._log("INFO", f"migrated: cleared persisted search text of {key} (search is in memory only since 0.5.4)", mod="SET")

    def _tq_set(self, key, v, why):
        v = str(v if v is not None else "")[:64]
        old = self._tq.get(key, "")
        self._tq[key] = v
        self._tq_at[key] = (self._tq_page(), time.time())
        self._tq_wipe(key)
        if old != v:
            self._log("DEBUG", f"search {key} set ({why}): {len(v)} chars, kept in memory only", mod="SET")

    def _tq_clear(self, key, why):
        had = bool(self._tq.get(key))
        self._tq[key] = ""
        self._tq_at.pop(key, None)
        self._tq_wipe(key)
        if had:
            self._log("INFO", f"search {key} cleared: {why}", mod="SET")
        if why == "tap":
            self._reload()

    def _tq_gate(self, where):
        """每次生成设置页时调用：字只属于输入它的那一页（同一个页面对象）。
        页内输入、拨开关、列表刷新时最上面还是那一页，保留；离开后再打开是新的页面对象（打开时最上面是上一页），清空。"""
        for key in _TQ_KEYS:
            try:
                stored = self._tq_stored(key)
                if stored:
                    # Nagram XF 点「完成」先自己写入再刷新子页，可能早于 on_change：当作页内输入接过来，然后删掉
                    self._tq_set(key, stored, "client")
                if not self._tq.get(key):
                    continue
                page, at = self._tq_at.get(key) or (None, 0.0)
                cur = self._tq_page()
                keep = (page == cur) if (page is not None and cur is not None) else (time.time() - at < _TQ_HOLD)
                if not keep:
                    self._tq_clear(key, f"page left or reopened ({where})")
            except Exception as e:
                self._err("search gate", e, mod="SET")

    def _exc_page(self):
        t = self._t
        self._tq_gate("exc")
        raw = self._tq.get("exc_q", "")
        q = raw.strip().lower()[:64]
        # default 就是内存里的字：Nagram XF 在没存这个键时显示 default；exteraless 显示 get_setting（已改为读内存）
        items = [Divider(text=t("exc_intro")),
                 Input(key="exc_q", text=t("search"), default=raw,
                       on_change=lambda v=None, *a: (self._tq_set("exc_q", v, "input"), self._reload()))]
        at = len(items)
        sel = list(self._exc.items())
        if sel:
            items.append(Header(text=t("h_exc_sel", n=len(sel))))
            for k, (name, cat) in reversed(sel[-_REC_SHOW:]):
                items.append(Switch(key="xj_" + k, text=name or k, default=True,
                                    subtext=self._cat_name(cat) if cat else "",
                                    on_change=(lambda kk, nn, cc: (lambda v=None, *a: (self._exc_set(kk, bool(v), nn, cc), self._reload_sw())))(k, name, cat)))
        found = []
        for key, name, uname, cat, acc, did in self._dlg_index():
            if key in self._exc:
                continue
            if q and q.lstrip("@") not in name.lower() and q.lstrip("@") not in uname.lower() and q not in str(did):
                continue
            found.append((key, name, cat))
        if q:
            items.insert(at, Text(text=t("q_clear", n=len(found)), subtext=t("q_now", q=raw.strip()[:64]), accent=True,
                                  on_click=lambda *a: self._tq_clear("exc_q", "tap")))
        items.append(Header(text=t("h_found" if q else "h_all", n=len(found))))
        for key, name, cat in found[:100]:
            items.append(Switch(key="xj_" + key, text=name or key, default=False, subtext=self._cat_name(cat),
                                on_change=(lambda kk, nn, cc: (lambda v=None, *a: (self._exc_set(kk, bool(v), nn, cc), self._reload_sw())))(key, name, cat)))
        if len(found) > 100:
            items.append(Divider(text=t("exc_more")))
        if sel:
            items.append(Text(text=t("exc_clear", n=len(sel)), red=True, on_click=lambda *a: self._exc_clear()))
        return self._fix_rows(items)

    # ============================================================ 插件记录（插件替你到底的每一次）

    def _load_recs(self):
        out = []
        try:
            for r in list(self.get_setting("jump_records", []) or [])[-_REC_MAX:]:
                try:
                    out.append([float(r[0]), int(r[1]), int(r[2]), str(r[3])[:40], str(r[4])[:8], str(r[5])[:8], str(r[6])[:16]])
                except Exception:
                    continue
        except Exception:
            return []
        return out

    def _rec_add(self, acc, did, cat, kind, detail):
        name = self._dlg_title(acc, did)[0]
        self._recs.append([time.time(), int(acc), int(did), name[:40], cat, kind, str(detail)[:16]])
        del self._recs[:-_REC_MAX]
        if not self._rec_dirty:
            self._rec_dirty = True
            run_on_ui_thread(self._flush_recs, 3000)

    def _flush_recs(self):
        if self._rec_dirty:
            self._rec_dirty = False
            try:
                self.set_setting("jump_records", [list(r) for r in self._recs])
            except Exception:
                pass

    def _rec_detail(self, r):
        t = self._t
        if r[5] == "resume":
            return t("rec_resume", n=r[6])
        if r[4] == "comments":
            return t("rec_comments")
        if r[6] and r[6] in self._ORIGINS + ("preview", "restore"):
            return t("rec_open_from", x=t("o_" + r[6]))
        return t("rec_open")

    def _rec_page(self):
        t = self._t
        items = [Divider(text=t("rec_intro"))]
        if not self._recs:
            items.append(Header(text=t("rec_empty")))
            return self._fix_rows(items)
        items.append(Header(text=t("rec_head", n=len(self._recs))))
        for r in reversed(self._recs[-_REC_SHOW:]):
            when = time.strftime("%m-%d %H:%M", time.localtime(r[0]))
            cat = self._cat_name(r[4]) if r[4] else ""
            items.append(Text(text=r[3] or str(r[2]), subtext=" · ".join(x for x in (when, cat, self._rec_detail(r)) if x),
                              on_click=(lambda rr: (lambda *a: self._open_chat(rr[1], rr[2], int(rr[6]) if rr[4] == "comments" and rr[5] == "open" and rr[6].isdigit() else 0)))(r)))
        items.append(Text(text=t("rec_clear", n=len(self._recs)), red=True, on_click=lambda *a: self._rec_clear()))
        return self._fix_rows(items)

    def _rec_clear(self):
        n = len(self._recs)
        self._recs = []
        self._rec_dirty = True
        self._flush_recs()
        self._log("INFO", f"records cleared ({n})", mod="REC")
        self._reload()

    def _open_chat(self, acc, did, mid=0):
        """打开记录里的聊天；评论区的记录打开所属频道并定位到那条帖子（重新打开评论区需要联网取讨论串）。"""
        try:
            args = jclass("android.os.Bundle")()
            DO = jclass("org.telegram.messenger.DialogObject")
            if bool(DO.isEncryptedDialog(did)):
                args.putInt("enc_id", int(DO.getEncryptedChatId(did)))
            elif did > 0:
                args.putLong("user_id", did)
            else:
                args.putLong("chat_id", -did)
            if mid > 0:
                args.putInt("message_id", int(mid))
            CA = jclass("org.telegram.ui.ChatActivity")

            def go():
                f = get_last_fragment()
                if f is not None:
                    f.presentFragment(CA(args))
            run_on_ui_thread(go)
            self._log("DEBUG", f"record opened {acc}:{did}", mod="REC")
        except Exception as e:
            self._err("open chat", e)

    # ============================================================ 聊天 ⋮「到底状态」

    def _add_menu(self):
        try:
            self._menu_id = self.add_menu_item(MenuItemData(
                menu_type=MenuItemType.CHAT_ACTION_MENU, text=self._t("menu"), icon="msg_go_down",
                item_id="jump_to_latest_status", on_click=self._on_status))
        except Exception as e:
            self._menu_id = None
            self._err("add menu", e)

    def _remove_menu(self):
        if self._menu_id:
            try:
                self.remove_menu_item(self._menu_id)
            except Exception:
                pass
            self._menu_id = None

    def _why_text(self, dec):
        t = self._t
        why, org, cat = dec
        if why == "jump":
            return t("st_jumped_from", x=t("o_" + org)) if org else t("st_jumped")
        if why == "resume":
            return t("st_resume")
        if why == "exception":
            return t("w_exc")
        if why == "switch off":
            return t("w_switch")
        if why == "special chat mode":
            return t("w_mode")
        if why in ("reply thread", "comments thread"):
            return t("w_thread")
        if why.startswith("native position"):
            return t("w_native")
        if why == "cooldown":
            return t("w_cool", n=org or self._num("cool_sec"))
        if why.startswith("not an open"):
            return t("w_late")
        if why.startswith("opened from"):
            return t("w_from", x=t("o_" + org)) if org else why
        if why.startswith("no unread"):
            return t("w_nounread")
        if why.startswith("scope"):
            return t("w_scope", x=self._cat_name(cat))
        if why == "preview":
            return t("w_preview")
        return why

    def _on_status(self, ctx):
        try:
            g = (lambda k: self._safe(lambda: ctx.get(k)))
            did = g("dialog_id")
            if did is None:
                return
            did = int(did)
            acc = g("account")
            acc = int(acc) if acc is not None else int(jclass("org.telegram.messenger.UserConfig").selectedAccount)
            key = f"{acc}:{did}"
            t = self._t
            cat = self._cat(acc, did)
            st = None
            for s in self._chats.values():
                if int(s.get("acc", -1)) == acc and int(s.get("did", 0)) == did:
                    st = s
            f = get_last_fragment()
            guid = self._safe(lambda: int(f.getClassGuid()), 0)
            if guid in self._chats:
                st = self._chats[guid]
            extra = []
            if st is not None and st.get("thread") and guid in self._chats and int(st.get("did", 0)) == did:
                # 评论区：类型显示「频道评论区」，例外跟随所属频道（设为/取消例外也作用于频道）
                did = int(st.get("exc_did") or did)
                key, cat = f"{acc}:{did}", "comments"
                extra = [t("st_parent", x=self._dlg_title(acc, did)[0])]
            dec = st.get("dec") if st else None
            if dec is None and guid in self._pv_skip:
                dec = ("preview", "", cat)
            exc = key in self._exc
            lines = [t("st_cat", x=self._cat_name(cat)),
                     t("st_scope_in") if self._in_scope(cat) else t("st_scope_out"),
                     t("st_exc_yes") if exc else t("st_exc_no")] + extra + [
                     t("st_last", x=self._why_text(dec)) if dec else t("st_unknown")]
            self._log("DEBUG", f"status viewed {key}", [f"cat={cat} exception={exc} decision={dec}"], mod="REC")
            name = self._dlg_title(acc, did)[0]

            def toggle():
                self._exc_set(key, not exc, name, "channel" if cat == "comments" else cat)
                try:
                    from ui.bulletin import BulletinHelper
                    BulletinHelper.show_info(t("st_done_del" if exc else "st_done_add"))
                except Exception:
                    pass
            run_on_ui_thread(lambda: self._alert(t("st_title"), "\n".join(lines), t("st_exc_del" if exc else "st_exc_add"), toggle))
        except Exception as e:
            self._err("status", e)

    def _alert(self, title, text, btn, fn):
        try:
            f = get_last_fragment()
            b = AlertDialogBuilder(f.getParentActivity() if f is not None else None)
            b.set_title(title)
            b.set_message(text)
            b.set_positive_button(btn, lambda *a: fn())
            for x in (lambda: b.set_cancelable(True), lambda: b.set_canceled_on_touch_outside(True)):
                try:
                    x()
                except Exception:
                    pass
            b.show()
        except Exception as e:
            self._err("alert", e)

    def _reload(self):
        try:
            self._rev = getattr(self, "_rev", 0) + 1
            self.set_setting("ui_rev", self._rev, reload_settings=True)
        except Exception:
            pass

    def _fix_rows(self, items):
        """exteraless：Text 行按标题编号、只比标题，副标题变了不重绘；子页入口需要固定编号才能找回。"""
        for it in items or []:
            try:
                if not isinstance(it, Text):
                    continue
                sub = getattr(it, "subtext", None)
                if sub:
                    raw = f"{it.text}\0{sub}"
                    it.link_alias = "r%08x" % (zlib.crc32(raw.encode("utf-8")) & 0xffffffff)
                if getattr(it, "create_sub_fragment", None) is not None:
                    # 子页入口：exteraless 按 row_id（先 key 后 link_alias）找回已打开的子页，key 只跟标题有关
                    it.key = "act_sub_%08x" % (zlib.crc32(it.text.encode("utf-8")) & 0xffffffff)
            except Exception:
                pass
        return items
