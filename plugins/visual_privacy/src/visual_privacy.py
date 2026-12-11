"""
Visual Privacy（视觉隐私保护）— 把聊天里的照片、视频、GIF 显示成剧透遮罩，点按才看得到

原理：
  客户端画剧透遮罩只看 MessageObject.hasMediaSpoilers()，它读的是 messageOwner.media.spoiler。
  插件只在内存里把这个字段置 True（首次标记时同时设 forceUpdate，让已显示的 cell 重新布局），
  不改服务器上的消息，也不改发送者原本的剧透。
  - Hook 模式（默认）：ChatMessageCell.setMessageObject（6 参）before-hook，在 cell 布局前打标记，不闪现；
    SendMessagesHelper.editMessage（11 参）/ retrySendMessage before-hook：编辑、重发插件打过标记的消息前
    先还原，避免把遮罩保存进本地数据库或发到服务端。任一回调出错：记日志、卸掉全部 Hook、本次改用回退模式。
  - 回退模式（零 Hook）：监听 messagesDidLoad / didReceiveNewMessages，在 UI 线程打标记后刷新当前聊天页，
    会先闪现一下原图；编辑、重发不受保护（见设置说明与 notes）。
  - 只处理照片、视频、GIF；排除贴纸、网页预览、转发预览、阅后即焚 / 付费预览、圆形视频。
  - 发送者本来就加了剧透的媒体：默认不动；「重新遮住已点开的剧透」开启时，已点开的每个实例重新遮住一次。
  - 插件自己加的标记记在内存（account:dialog:msgid → MessageObject）并持久化 key 一份（最多 2000 条），
    以便撤销已经被客户端写进本地数据库的标记。
  - 第 4 处 Hook：SendMessagesHelper.sendMessage(SendMessageParams) before-hook，只拦编辑重传
    （ChatActivityEnterView needResendWhenEdit 路径：replyToMsg 与 parentObject 是同一个被编辑的 MessageObject），
    来源消息是插件标记时先还原 spoiler，再把 params.hasMediaSpoilers 改回 False；其余发送立即返回。
  - 例外（按信任）：指定对话不打码（vex，键 acc:did）；收藏夹按「转发自哪里」放行（vfw，键 acc:peer_id，
    来源取 fwd_from.from_id 和 fwd_from.saved_from_peer，插件处理收藏夹媒体时顺手记下）。
  - 记录（记被遮住消息的类型、发送者和时间，不记内容）：vpp_rec = {"acc:did": {name, type, count, first_ts, last_ts,
    msgs: [{mid, kind, from, date, ts}]}}，同一条消息只在插件第一次给它打标记时计一次、写一条明细（以持久化的 key 判断）；
    最多 300 个对话，超出淘汰最久没有活动的；明细每个对话最多 200 条、合计最多 3000 条，超出淘汰最旧的。
  - 设置页的每个操作写一条 [SET] 日志（键名 旧值 -> 新值；搜索词只记长度，不记对话名）。
  - 生效范围按类型细分，每个类型一个子页：类型开关 + 发送者（私聊：非联系人发来 / 联系人发来 / 我发出；
    私密聊天 / 群组 / 频道 / 机器人：对方发出 / 我发出；收藏夹不分）+ 时间范围（不限 / 最近 N 年·月·天·小时 / 精确起止，
    按 messageOwner.date，界限用 java.util.Calendar 按客户端时区算、每分钟最多算一次）。
  - 聊天右上角 ⋮ 菜单「视觉隐私状态」（0.1.4）：弹窗列出这个对话的类型、总开关、本类型、发送者、时间范围、例外、
    当前遮住条数、临时全部显示和结论；按钮按状态给一个主操作（开启插件 / 开启本类型 / 开启对方发出 / 移除例外，
    从不自动开启「我发出」）+「暂时全部显示 / 结束全部显示」+ 关闭。原来的「本次显示全部」并入这里（离开对话或 10 分钟后恢复）。
  - 小锁标记（0.1.5）：ChatMessageCell.drawBlurredPhoto(Canvas) after-hook，只给插件当前标记表里、遮罩正显示着的媒体
    右上角画一个小锁（不含发送者剧透、点开后、撤销后、临时全部显示）；开关 badge_on，Hook 出错只关这个功能。
  - 设置界面语言：中文（默认）/ Русский / English / فارسی；开发者日志固定英文。

兼容：exteraless、Nagram XF（plugin 版）。
"""

__id__ = "visual_privacy"
__name__ = "视觉隐私保护 Visual Privacy"
__description__ = "视觉隐私保护：把指定范围内的照片、视频、GIF 显示为剧透遮罩，点按才看得到。只改本机显示，编辑/重发前自动还原。界面支持中/俄/英/波斯语。"
__author__ = "@XVSVT"
__version__ = "0.1.7"
__min_version__ = "11.12.0"
# exteraless 权限模型：hooks（Xposed Hook）+ messages.read（读消息对象、监听 NotificationCenter）
# + messages.send：只为拿到 SendMessagesHelper 类来 Hook 编辑 / 重发、在发出前还原插件加的遮罩
# （exteraless 的 jclass 类门禁 plugin_loader._JAVA_CLASS_RULES 把这个类绑在 messages.send 上，hooks 不包含它）。
# 插件本身不发送、不编辑、不删除任何消息。
__permissions__ = ["hooks", "messages.read", "messages.send"]

import sys
import threading
import time
import traceback
import zlib
import re
import hmac
import hashlib
import os

_sleep = time.sleep   # 后台建索引时让出 GIL（模块加载时绑定，测试替换 time 模块也不影响）

from base_plugin import BasePlugin, MenuItemData, MenuItemType, MethodHook
from android_utils import run_on_ui_thread, copy_to_clipboard
from client_utils import get_messages_controller, get_notification_center, get_last_fragment
from ui.settings import Header, Switch, Divider, Text, Selector, Input
from ui.alert import AlertDialogBuilder
from java import jclass, dynamic_proxy

# ---------------------------------------------------------------- 资源上限
_LOG_LIMIT = 1500             # 开发者日志最多保留的行数
_LOG_CHARS = 300_000          # 日志总字数上限
_LINE_CHARS = 600             # 单行日志字数上限
_MARK_LIMIT = 2000            # 插件标记：内存里的对象引用、持久化的 key 各自最多保留的条数
_SCOPE_CACHE_LIMIT = 3000     # 对话类型缓存条数（内存）
_SCOPE_CACHE_TTL = 30.0       # 对话类型缓存秒数（联系人状态可能变）
_RECOV_LIMIT = 2000           # 「重新遮住已点开的剧透」已处理实例表（内存）
_SEEN_LIMIT = 500             # 日志去重表（内存）
_ANON_LIMIT = 2000
_HOLD_SEC = 3.0               # 编辑 / 重发还原后，这条消息暂停重新打码的秒数（等本地数据库写完）
_SHOW_ALL_SEC = 600.0         # 「本次显示全部」最长持续时间
_PERSIST_DELAY = 15.0         # 日志、标记合并写入的间隔（秒），后台线程写
_LOG_SHOW = 100
_EXC_LIMIT = 5000             # 每种例外最多保留的条数（超出删最旧的）
_EXC_SHOW = 100               # 例外子页每个列表最多显示的条数
_FSRC_LIMIT = 500             # 收藏夹里记下的转发来源条数
_IDX_TTL = 30.0               # 对话索引缓存秒数：过期后、且例外页确实开着时才在后台重建，先用旧的
_IDX_SHRINK = 0.8             # 新扫到的对话数 < 上次的 80%：多半是客户端正在重载对话列表，保留旧索引
_IDX_KEEP_MAX = 2             # 连续保留旧索引最多 2 次，第 3 次照收（真的少了很多对话时不会永远不更新）
_IDX_YIELD = 64               # 建索引时每处理 64 个对话让出一次 GIL
_TITLE_CHARS = 128
_REC_LIMIT = 300              # 记录：最多保留的对话数（超出淘汰最久没有活动的）
_REC_DELAY = 10.0             # 记录合并写入的间隔（秒），后台线程写
_REC_SHOW = 100               # 记录子页最多显示的对话数
_REC_NAME_TTL = 600.0         # 记录里的对话名：同一对话最多每 10 分钟重新读一次
_QUERY_CHARS = 100
_REC_MSGS = 200               # 记录明细：每个对话最多保留的消息条数（超出淘汰最旧的）
_REC_MSGS_ALL = 3000          # 记录明细：所有对话合计最多保留的条数（超出淘汰全局最旧的）
_REC_KINDS = ("photo", "video", "gif")
_NAME_TTL = 600.0             # 明细页发送者名缓存秒数
_NAME_CACHE = 3000            # 发送者名缓存条数（内存）
_DET_LOOKUPS = 200            # 明细页每页最多向客户端查名字的次数（其余只显示类型）

# 存储键（不与任何控件键重名；例外开关的控件键是 vx_<acc:did> / vf_<acc:peer>，搜索框是 vq_<分类>）
_LOG_KEY = "dev_log_lines"
_MARK_KEY = "vpp_marks"       # ["acc:did:mid", ...] 插件加过遮罩的消息（旧 → 新）
_ANON_KEY = "anon_salt"
_EXC_KEY = "vex"              # {"acc:did": {title, cat, ts}} 指定对话不打码
_FWD_KEY = "vfw"              # {"acc:peer": {title, cat, ts}} 收藏夹里转发自这些来源的不打码
_FSRC_KEY = "vpp_fsrc"        # ["acc:peer", ...] 收藏夹里出现过的转发来源（旧 → 新）
_REC_KEY = "vpp_rec"          # {"acc:did": {name, type, count, first_ts, last_ts}} 打码记录（按最近活动 旧 → 新）
_STORAGE_KEYS = (_LOG_KEY, _MARK_KEY, _ANON_KEY, _EXC_KEY, _FWD_KEY, _FSRC_KEY, _REC_KEY, "ui_rev")

_REC_TYPES = ("saved", "private", "secret", "group", "channel", "bot")
_REC_TYPE_OF = {"saved": "saved", "contact": "private", "noncontact": "private", "secret": "secret",
                "group": "group", "channel": "channel", "bot": "bot"}

_EXC_CATS = ("private", "groups", "channels", "bots")   # 指定对话的四类子页；收藏夹来源子页是 "saved"

_RE_ID = re.compile(r"(?<![\w.])-?\d{6,}(?![\w.])")
_RE_AT = re.compile(r"@[A-Za-z][A-Za-z0-9_]{3,}")
_RE_MKEY = re.compile(r"\d{1,3}:-?\d{1,20}:\d{1,12}")
_RE_DKEY = re.compile(r"\d{1,3}:-?\d{1,20}")

_ICON_MAIN = "msg_spoiler"

# ---------------------------------------------------------------- i18n（仅界面；日志固定英文）

_LANGS = ["中文", "Русский", "English", "فارسی"]
_LANG_CODES = ["zh", "ru", "en", "fa"]

_T = {
    'zh': {
        'lang': '界面语言',
        'h_general': '通用',
        'h_blur': '打码',
        'h_adv': '高级',
        'exc': '例外',
        'exc_none': '未设置',
        'exc_sum': '{n} 个对话 · {m} 个转发来源',
        'exc_intro': '例外里的对话不打码，适合信任的人、群组、频道和机器人。收藏夹另外按「转发自哪里」放行。',
        'h_exc_dlg': '指定对话',
        'h_exc_saved': '收藏夹',
        'cat_sub': '已设 {n} 个',
        'cat_sub_private': '含私密聊天 · 已设 {n} 个',
        'exc_src': '按转发来源',
        'exc_src_sub': '已设 {n} 个 · 收藏夹里出现过 {m} 个来源',
        'src_intro': '收藏夹里的照片、视频、GIF，如果转发自这里打开的来源，就不打码。列表来自插件处理收藏夹媒体时记下的转发来源。',
        'src_none': '还没有记下转发来源。打开收藏夹看看带媒体的转发消息，来源就会出现在这里。',
        'src_unknown': '未知来源（{id}）',
        'search': '搜索',
        'search_sub': '点按输入名称、@用户名或 id',
        'search_cur': '当前：{q}',
        'search_clr': '清除搜索（{n} 个结果）',
        'h_sel': '已设为例外（{n}）',
        'h_all': '全部（{n}）',
        'h_found': '搜索结果（{n}）',
        'list_more': '只显示前 {n} 个，用搜索可以找到其余的。',
        'list_none': '没有找到',
        'idx_loading': '正在读取对话列表，稍后自动刷新',
        't_secret': '私密聊天',
        'clr_exc': '清除全部例外（{n}）',
        'clr_exc_done': '已清除全部例外',
        'tip_exc': '可把信任的对话设为例外，不打码',
        'enabled': '自动打码',
        'enabled_sub': '把生效范围内的照片、视频、GIF 显示为剧透遮罩，点按即可查看。只改本机显示，不改消息本身',
        'scope': '生效范围',
        'scope_intro': '按消息所在的对话和发送者，选择哪些照片、视频、GIF 要打码。贴纸、网页预览、圆形视频、阅后即焚不处理。',
        'scope_none': '未选择任何类型（不会打码）',
        'scope_sep': '、',
        'sc_part': '部分开启 {n}/{m}',
        'saved': '收藏夹',
        'private': '私聊',
        'sc_noncontacts': '非联系人发来',
        'sc_contacts': '联系人发来',
        'sc_own': '自己发出',
        'secret': '私密聊天',
        'groups': '群组',
        'channels': '频道',
        'bots': '机器人',
        'use_hooks': '使用 Hook（推荐）',
        'use_hooks_sub': '在消息显示之前打码，不会闪现；编辑或重发插件打过码的消息前自动还原，遮罩不会被保存或发出。'
                         '关闭后改用回退模式：消息加载后再打码，可能先闪现一下原图；编辑或重发插件打过码的媒体时，遮罩可能被一起保存进本地或发出',
        'recover': '重新遮住已点开的剧透',
        'recover_sub': '发送者本来就加了剧透、你已经点开的媒体，再次显示时重新遮住（每条只遮一次，再点开就不再遮）',
        'tip_ssd': '剧透遮罩被客户端设置关掉了',
        'tip_ssd_sub': '检测到客户端开启了「直接显示剧透媒体」一类的设置，遮罩不会显示，本插件现在无效。请在客户端设置里关闭它',
        'tip_fb': 'Hook 出错，本次已改用回退模式',
        'tip_fb_sub': '可能先闪现原图，编辑、重发不受保护。重启客户端或重新打开「使用 Hook」会再试一次；详情见开发者日志',
        'menu_show_all': '本次显示全部',
        'show_all_on': '本对话本次不打码，离开对话或 10 分钟后恢复',
        'show_all_off': '已恢复打码',
        'show_all_disabled': '视觉隐私保护的自动打码没有开启',
        'h_log': '开发者日志',
        'log_on': '记录开发者日志',
        'log_on_sub': '关闭后不再写入任何日志，已有日志保留',
        'log_view': '查看开发者日志',
        'log_count': '{n} 条 · 英文',
        'log_copy': '复制完整报告',
        'log_copy_sub': '含环境、设置和全部日志，发给开发者用',
        'log_clear': '清空全部日志',
        'log_copied': '完整报告已复制',
        'log_cleared': '已清空全部日志',
        'log_empty': '暂无日志',
        'log_off_note': '日志记录已关闭',
        'log_line_copied': '这一行已复制',
        'log_tip': '显示最近 {n} 条，最新的在最上面。点按可查看全部分支并复制。',
        'log_recent': '最近日志',
        'lvl_all': '共 {n} 条 · 报错 {e} · 警告 {w}',
        'h_log_entry': '日志详情',
        'copy': '复制',
        'rec_on': '记录打码',
        'rec_on_sub': '记录被遮住消息的类型、发送者和时间，不记内容。关闭后不再记录，已有记录保留',
        'rec': '记录',
        'rec_sum': '{n} 个对话 · 共 {m} 条',
        'rec_intro': '插件第一次给一条照片、视频或 GIF 打码时，在它所在的对话下记一条：记录被遮住消息的类型、发送者和时间，不记内容；同一条消息只记一次。',
        'rec_head': '对话（{n}）',
        'rec_empty': '暂无记录',
        'rec_off_note': '「记录打码」已关闭，不再计数，下面是已有记录',
        'rec_row': '{type} · {n} 条 · {time}',
        'rec_more': '只显示最近 {n} 个对话',
        'rec_tip': '点按查看这个对话里被遮住的消息，长按可删除这一条记录',
        'rec_clear': '删除全部记录（{n}）',
        'rec_cleared': '已删除全部记录',
        'rec_deleted': '已删除这条记录',
        'rec_unknown': '未知对话（{id}）',
        'rec_open': '打开对话',
        'rec_del': '删除这条记录',
        'rec_detail': '{type} · 共 {n} 条\n首次：{first}\n最近：{last}',
        'rt_saved': '收藏夹',
        'rt_private': '私聊',
        'rt_secret': '私密聊天',
        'rt_group': '群组',
        'rt_channel': '频道',
        'rt_bot': '机器人',
        'd_today': '今天 {hm}',
        'd_md': '{m}月{d}日 {hm}',
        'd_ymd': '{y}年{m}月{d}日',
        'rd_msg_deleted': '已删除这一条明细',
        'rd_gone': '这个对话已没有记录',
        'rd_del': '删除这个对话的记录',
        'rd_tip': '点按跳到这条消息，长按删除这一条明细',
        'rd_none': '没有明细',
        'rd_early': '早期记录无明细（{n} 条）',
        'st_off': '已撤销',
        'st_on': '仍遮住',
        'rd_sub': '{date} · 遮住于 {ts}',
        'rd_head': '被遮住的消息（{n}）',
        'k_gif': 'GIF',
        'k_video': '视频',
        'k_photo': '照片',
        'footer': '反馈问题时，打开查看开发者日志，复制完整报告发给开发者即可。',
    },
    'ru': {
        'lang': 'Язык интерфейса',
        'h_general': 'Общие',
        'h_blur': 'Скрытие',
        'h_adv': 'Дополнительно',
        'exc': 'Исключения',
        'exc_none': 'Не заданы',
        'exc_sum': 'Чатов: {n} · источников пересылки: {m}',
        'exc_intro': 'В чатах-исключениях медиа не скрываются — для людей, групп, каналов и ботов, которым вы доверяете. В Избранном можно отдельно разрешить медиа по источнику пересылки.',
        'h_exc_dlg': 'Выбранные чаты',
        'h_exc_saved': 'Избранное',
        'cat_sub': 'Выбрано: {n}',
        'cat_sub_private': 'Включая секретные чаты · выбрано: {n}',
        'exc_src': 'По источнику пересылки',
        'exc_src_sub': 'Выбрано: {n} · встречалось в Избранном: {m}',
        'src_intro': 'Фото, видео и GIF в Избранном, пересланные из включённых здесь источников, не скрываются. В списке — источники пересылок, которые плагин заметил в Избранном.',
        'src_none': 'Источники пересылок пока не встречались. Откройте Избранное с пересланными медиа — они появятся здесь.',
        'src_unknown': 'Неизвестный источник ({id})',
        'search': 'Поиск',
        'search_sub': 'Нажмите, чтобы ввести название, @имя или id',
        'search_cur': 'Сейчас: {q}',
        'search_clr': 'Сбросить поиск ({n})',
        'h_sel': 'Исключения ({n})',
        'h_all': 'Все ({n})',
        'h_found': 'Найдено ({n})',
        'list_more': 'Показаны первые {n}. Остальные можно найти поиском.',
        'list_none': 'Ничего не найдено',
        'idx_loading': 'Загружается список чатов, страница обновится сама',
        't_secret': 'Секретный чат',
        'clr_exc': 'Удалить все исключения ({n})',
        'clr_exc_done': 'Все исключения удалены',
        'tip_exc': 'Чаты, которым вы доверяете, можно сделать исключениями — там медиа не скрываются',
        'enabled': 'Автоматически скрывать медиа',
        'enabled_sub': 'Фото, видео и GIF в выбранных чатах показываются под спойлером, нажмите, чтобы посмотреть. Меняется только отображение на этом устройстве',
        'scope': 'Где действует',
        'scope_intro': 'Выберите по чату и отправителю, какие фото, видео и GIF скрывать. Стикеры, превью ссылок, видеосообщения и исчезающие медиа не трогаются.',
        'scope_none': 'Ничего не выбрано (ничего не скрывается)',
        'scope_sep': ', ',
        'sc_part': 'Частично {n}/{m}',
        'saved': 'Избранное',
        'private': 'Личные чаты',
        'sc_noncontacts': 'От не контактов',
        'sc_contacts': 'От контактов',
        'sc_own': 'Мои сообщения',
        'secret': 'Секретные чаты',
        'groups': 'Группы',
        'channels': 'Каналы',
        'bots': 'Боты',
        'use_hooks': 'Использовать хуки (рекомендуется)',
        'use_hooks_sub': 'Медиа скрываются до показа, без мигания; перед редактированием или повторной отправкой сообщения, скрытого плагином, спойлер снимается и не сохраняется и не отправляется. '
                         'Если выключить — запасной режим: медиа скрываются после загрузки, оригинал может мелькнуть; при редактировании или повторной отправке такого медиа спойлер может сохраниться локально или уйти на сервер',
        'recover': 'Снова скрывать открытые спойлеры',
        'recover_sub': 'Медиа, которые отправитель сам пометил спойлером и вы уже открыли, снова скрываются при следующем показе (один раз; если открыть снова — больше не скрываются)',
        'tip_ssd': 'Спойлеры отключены настройкой клиента',
        'tip_ssd_sub': 'В клиенте включена настройка вроде «Показывать спойлеры сразу»: размытие не рисуется, плагин не работает. Выключите её в настройках клиента',
        'tip_fb': 'Ошибка хука, включён запасной режим',
        'tip_fb_sub': 'Оригинал может мелькнуть, редактирование и повторная отправка не защищены. Перезапустите клиент или снова включите «Использовать хуки»; подробности в журнале',
        'menu_show_all': 'Показать всё (сейчас)',
        'show_all_on': 'В этом чате медиа сейчас не скрываются; снова скроются, когда вы выйдете из чата или через 10 минут',
        'show_all_off': 'Скрытие снова включено',
        'show_all_disabled': 'Автоскрытие визуальной приватности выключено',
        'h_log': 'Журнал разработчика',
        'log_on': 'Вести журнал разработчика',
        'log_on_sub': 'Если выключить, новые строки не пишутся, старые остаются',
        'log_view': 'Открыть журнал',
        'log_count': 'Записей: {n} · English',
        'log_copy': 'Копировать полный отчёт',
        'log_copy_sub': 'Окружение, настройки и весь журнал — для разработчика',
        'log_clear': 'Очистить весь журнал',
        'log_copied': 'Отчёт скопирован',
        'log_cleared': 'Журнал очищен',
        'log_empty': 'Журнал пуст',
        'log_off_note': 'Журнал выключен',
        'log_line_copied': 'Строка скопирована',
        'log_tip': 'Последние {n} записей, новые сверху. Нажмите, чтобы увидеть все ветви и скопировать.',
        'log_recent': 'Последние записи',
        'lvl_all': 'Всего {n} · ошибок {e} · предупреждений {w}',
        'h_log_entry': 'Запись журнала',
        'copy': 'Копировать',
        'rec_on': 'Вести учёт скрытия',
        'rec_on_sub': 'Записывает тип, отправителя и время скрытых сообщений, без содержимого. Если выключить, запись останавливается, старые записи остаются',
        'rec': 'Учёт',
        'rec_sum': 'Чатов: {n} · всего {m}',
        'rec_intro': 'Когда плагин впервые скрывает фото, видео или GIF, в его чате появляется запись: тип, отправитель и время скрытого сообщения, без содержимого; одно сообщение записывается один раз.',
        'rec_head': 'Чаты ({n})',
        'rec_empty': 'Записей пока нет',
        'rec_off_note': '«Вести учёт скрытия» выключено, счёт не ведётся; ниже — старые записи',
        'rec_row': '{type} · {n} шт. · {time}',
        'rec_more': 'Показаны последние {n} чатов',
        'rec_tip': 'Нажмите, чтобы увидеть скрытые сообщения этого чата; долгое нажатие — удалить запись',
        'rec_clear': 'Удалить все записи ({n})',
        'rec_cleared': 'Все записи удалены',
        'rec_deleted': 'Запись удалена',
        'rec_unknown': 'Неизвестный чат ({id})',
        'rec_open': 'Открыть чат',
        'rec_del': 'Удалить запись',
        'rec_detail': '{type} · всего {n}\nВпервые: {first}\nПоследний раз: {last}',
        'rt_saved': 'Избранное',
        'rt_private': 'Личный чат',
        'rt_secret': 'Секретный чат',
        'rt_group': 'Группа',
        'rt_channel': 'Канал',
        'rt_bot': 'Бот',
        'd_today': 'сегодня {hm}',
        'd_md': '{d} {mon} {hm}',
        'd_ymd': '{d} {mon} {y}',
        'rd_msg_deleted': 'Запись о сообщении удалена',
        'rd_gone': 'У этого чата больше нет записей',
        'rd_del': 'Удалить записи этого чата',
        'rd_tip': 'Нажмите, чтобы перейти к сообщению; долгое нажатие — удалить эту запись',
        'rd_none': 'Подробностей нет',
        'rd_early': 'Ранние записи без подробностей ({n} шт.)',
        'st_off': 'скрытие снято',
        'st_on': 'всё ещё скрыто',
        'rd_sub': '{date} · скрыто {ts}',
        'rd_head': 'Скрытые сообщения ({n})',
        'k_gif': 'GIF',
        'k_video': 'Видео',
        'k_photo': 'Фото',
        'footer': 'Чтобы сообщить о проблеме, откройте журнал и скопируйте полный отчёт.',
    },
    'en': {
        'lang': 'Interface language',
        'h_general': 'General',
        'h_blur': 'Blurring',
        'h_adv': 'Advanced',
        'exc': 'Exceptions',
        'exc_none': 'None',
        'exc_sum': '{n} chats · {m} forward sources',
        'exc_intro': 'Media in exception chats are not blurred. Use it for people, groups, channels and bots you trust. In Saved Messages you can also allow media by where they were forwarded from.',
        'h_exc_dlg': 'Chosen chats',
        'h_exc_saved': 'Saved Messages',
        'cat_sub': '{n} chosen',
        'cat_sub_private': 'Includes secret chats · {n} chosen',
        'exc_src': 'By forward source',
        'exc_src_sub': '{n} chosen · {m} seen in Saved Messages',
        'src_intro': 'Photos, videos and GIFs in Saved Messages forwarded from a source turned on here are not blurred. The list shows the forward sources the plugin noticed in Saved Messages.',
        'src_none': 'No forward sources noticed yet. Open Saved Messages with some forwarded media and they will show up here.',
        'src_unknown': 'Unknown source ({id})',
        'search': 'Search',
        'search_sub': 'Tap to type a name, @username or id',
        'search_cur': 'Now: {q}',
        'search_clr': 'Clear search ({n} results)',
        'h_sel': 'Exceptions ({n})',
        'h_all': 'All ({n})',
        'h_found': 'Results ({n})',
        'list_more': 'Showing the first {n}. Use search to find the rest.',
        'list_none': 'Nothing found',
        'idx_loading': 'Reading the chat list; this page refreshes by itself',
        't_secret': 'Secret chat',
        'clr_exc': 'Clear all exceptions ({n})',
        'clr_exc_done': 'All exceptions cleared',
        'tip_exc': 'You can make trusted chats exceptions so their media are not blurred',
        'enabled': 'Blur media automatically',
        'enabled_sub': 'Photos, videos and GIFs in the chosen chats are shown under a spoiler; tap to view. Only the display on this device changes',
        'scope': 'Where it applies',
        'scope_intro': 'Choose by chat and sender which photos, videos and GIFs get blurred. Stickers, link previews, round videos and self-destructing media are left alone.',
        'scope_none': 'Nothing selected (nothing is blurred)',
        'scope_sep': ', ',
        'sc_part': 'Partly on {n}/{m}',
        'saved': 'Saved Messages',
        'private': 'Private chats',
        'sc_noncontacts': 'From non-contacts',
        'sc_contacts': 'From contacts',
        'sc_own': 'Sent by me',
        'secret': 'Secret chats',
        'groups': 'Groups',
        'channels': 'Channels',
        'bots': 'Bots',
        'use_hooks': 'Use hooks (recommended)',
        'use_hooks_sub': 'Media are blurred before they are shown, with no flash; before a message the plugin blurred is edited or resent, the blur is removed so it is never saved or sent. '
                         'When off, fallback mode: media are blurred after loading and may flash first; editing or resending such media may save the blur locally or send it',
        'recover': 'Re-cover opened spoilers',
        'recover_sub': 'Media the sender already marked as spoiler and you have opened are covered again the next time they are shown (once each; open it again and it stays open)',
        'tip_ssd': 'Spoilers are turned off by a client setting',
        'tip_ssd_sub': 'A setting like "Show spoilers directly" is on in the client, so no blur is drawn and this plugin has no effect. Turn it off in the client settings',
        'tip_fb': 'Hook failed, using fallback mode for now',
        'tip_fb_sub': 'Media may flash and editing or resending is not protected. Restart the client or turn "Use hooks" on again to retry; see the developer log',
        'menu_show_all': 'Show all for now',
        'show_all_on': 'Media in this chat are not blurred for now; blurring returns when you leave the chat or after 10 minutes',
        'show_all_off': 'Blurring restored',
        'show_all_disabled': 'Visual privacy auto-blur is off',
        'h_log': 'Developer log',
        'log_on': 'Record developer log',
        'log_on_sub': 'When off, nothing new is written; existing lines stay',
        'log_view': 'View developer log',
        'log_count': '{n} entries · English',
        'log_copy': 'Copy full report',
        'log_copy_sub': 'Environment, settings and the whole log, for the developer',
        'log_clear': 'Clear all logs',
        'log_copied': 'Full report copied',
        'log_cleared': 'All logs cleared',
        'log_empty': 'Log is empty',
        'log_off_note': 'Logging is off',
        'log_line_copied': 'Line copied',
        'log_tip': 'Latest {n} entries, newest first. Tap to see every branch and copy it.',
        'log_recent': 'Recent lines',
        'lvl_all': '{n} entries · {e} errors · {w} warnings',
        'h_log_entry': 'Log entry',
        'copy': 'Copy',
        'rec_on': 'Record blurring',
        'rec_on_sub': 'Records the type, sender and time of blurred messages, never their content. When off, nothing new is recorded; existing records stay',
        'rec': 'Records',
        'rec_sum': '{n} chats · {m} in total',
        'rec_intro': 'The first time the plugin blurs a photo, video or GIF, an entry is added under its chat: the type, sender and time of the blurred message, no content; each message is recorded once.',
        'rec_head': 'Chats ({n})',
        'rec_empty': 'No records yet',
        'rec_off_note': '"Record blurring" is off, nothing new is counted; existing records below',
        'rec_row': '{type} · {n} blurred · {time}',
        'rec_more': 'Showing the latest {n} chats',
        'rec_tip': 'Tap to see the blurred messages of the chat; long-press to delete the record',
        'rec_clear': 'Delete all records ({n})',
        'rec_cleared': 'All records deleted',
        'rec_deleted': 'Record deleted',
        'rec_unknown': 'Unknown chat ({id})',
        'rec_open': 'Open chat',
        'rec_del': 'Delete this record',
        'rec_detail': '{type} · {n} in total\nFirst: {first}\nLatest: {last}',
        'rt_saved': 'Saved Messages',
        'rt_private': 'Private chat',
        'rt_secret': 'Secret chat',
        'rt_group': 'Group',
        'rt_channel': 'Channel',
        'rt_bot': 'Bot',
        'd_today': 'Today {hm}',
        'd_md': '{mon} {d}, {hm}',
        'd_ymd': '{mon} {d}, {y}',
        'rd_msg_deleted': 'Entry deleted',
        'rd_gone': 'No records left for this chat',
        'rd_del': "Delete this chat's records",
        'rd_tip': 'Tap to jump to the message; long-press to delete this entry',
        'rd_none': 'No details',
        'rd_early': 'Earlier records have no details ({n})',
        'st_off': 'blur removed',
        'st_on': 'still blurred',
        'rd_sub': '{date} · blurred {ts}',
        'rd_head': 'Blurred messages ({n})',
        'k_gif': 'GIF',
        'k_video': 'Video',
        'k_photo': 'Photo',
        'footer': 'To report a problem, open the developer log and copy the full report.',
    },
    'fa': {
        'lang': 'زبان رابط',
        'h_general': 'عمومی',
        'h_blur': 'محو کردن',
        'h_adv': 'پیشرفته',
        'exc': 'استثناها',
        'exc_none': 'تنظیم نشده',
        'exc_sum': '{n} گفتگو · {m} منبع بازارسال',
        'exc_intro': 'رسانه\u200cهای گفتگوهای استثنا محو نمی\u200cشوند؛ برای افراد، گروه\u200cها، کانال\u200cها و ربات\u200cهای مورد اعتماد. در پیام\u200cهای ذخیره\u200cشده می\u200cتوانید بر اساس منبع بازارسال هم اجازه دهید.',
        'h_exc_dlg': 'گفتگوهای انتخاب\u200cشده',
        'h_exc_saved': 'پیام\u200cهای ذخیره\u200cشده',
        'cat_sub': '{n} انتخاب\u200cشده',
        'cat_sub_private': 'شامل گفتگوهای محرمانه · {n} انتخاب\u200cشده',
        'exc_src': 'بر اساس منبع بازارسال',
        'exc_src_sub': '{n} انتخاب\u200cشده · {m} منبع دیده\u200cشده در پیام\u200cهای ذخیره\u200cشده',
        'src_intro': 'عکس\u200cها، ویدیوها و GIFهای پیام\u200cهای ذخیره\u200cشده که از منبعی روشن\u200cشده در اینجا بازارسال شده\u200cاند محو نمی\u200cشوند. فهرست، منابع بازارسالی است که افزونه در پیام\u200cهای ذخیره\u200cشده دیده است.',
        'src_none': 'هنوز منبع بازارسالی دیده نشده. پیام\u200cهای ذخیره\u200cشده\u200cای را که رسانهٔ بازارسال\u200cشده دارند باز کنید تا منابع اینجا نمایش داده شوند.',
        'src_unknown': 'منبع ناشناخته ({id})',
        'search': 'جستجو',
        'search_sub': 'برای نوشتن نام، @نام\u200cکاربری یا شناسه بزنید',
        'search_cur': 'اکنون: {q}',
        'search_clr': 'پاک کردن جستجو ({n} نتیجه)',
        'h_sel': 'استثناها ({n})',
        'h_all': 'همه ({n})',
        'h_found': 'نتایج ({n})',
        'list_more': 'فقط {n} مورد اول نمایش داده می\u200cشود؛ بقیه را با جستجو پیدا کنید.',
        'list_none': 'چیزی پیدا نشد',
        'idx_loading': 'در حال خواندن فهرست گفتگوها؛ این صفحه خودش تازه می\u200cشود',
        't_secret': 'گفتگوی محرمانه',
        'clr_exc': 'پاک کردن همهٔ استثناها ({n})',
        'clr_exc_done': 'همهٔ استثناها پاک شد',
        'tip_exc': 'می\u200cتوانید گفتگوهای مورد اعتماد را استثنا کنید تا رسانه\u200cهایشان محو نشوند',
        'enabled': 'محو خودکار رسانه',
        'enabled_sub': 'عکس\u200cها، ویدیوها و GIFهای گفتگوهای انتخاب\u200cشده زیر پوشش اسپویلر نمایش داده می\u200cشوند؛ برای دیدن لمس کنید. فقط نمایش روی همین دستگاه تغییر می\u200cکند',
        'scope': 'محدودهٔ اعمال',
        'scope_intro': 'بر اساس گفتگو و فرستنده انتخاب کنید کدام عکس\u200cها، ویدیوها و GIFها محو شوند. استیکر، پیش\u200cنمایش پیوند، ویدیوی دایره\u200cای و رسانهٔ خودنابودشونده تغییر نمی\u200cکنند.',
        'scope_none': 'چیزی انتخاب نشده (چیزی محو نمی\u200cشود)',
        'scope_sep': '، ',
        'sc_part': 'بخشی روشن {n}/{m}',
        'saved': 'پیام\u200cهای ذخیره\u200cشده',
        'private': 'گفتگوهای خصوصی',
        'sc_noncontacts': 'از غیرمخاطبان',
        'sc_contacts': 'از مخاطبان',
        'sc_own': 'ارسال\u200cشده توسط من',
        'secret': 'گفتگوهای محرمانه',
        'groups': 'گروه\u200cها',
        'channels': 'کانال\u200cها',
        'bots': 'ربات\u200cها',
        'use_hooks': 'استفاده از Hook (پیشنهادی)',
        'use_hooks_sub': 'رسانه پیش از نمایش محو می\u200cشود و چشمک نمی\u200cزند؛ پیش از ویرایش یا ارسال دوبارهٔ پیامی که افزونه محو کرده، پوشش برداشته می\u200cشود تا ذخیره یا ارسال نشود. '
                         'اگر خاموش باشد، حالت جایگزین: رسانه پس از بارگذاری محو می\u200cشود و ممکن است اصل آن لحظه\u200cای دیده شود؛ در ویرایش یا ارسال دوبارهٔ چنین رسانه\u200cای ممکن است پوشش ذخیره یا ارسال شود',
        'recover': 'پوشاندن دوبارهٔ اسپویلرهای باز\u200cشده',
        'recover_sub': 'رسانه\u200cای که فرستنده خودش اسپویلر کرده و شما باز کرده\u200cاید، دفعهٔ بعد دوباره پوشانده می\u200cشود (هر کدام یک بار؛ اگر دوباره باز کنید باز می\u200cماند)',
        'tip_ssd': 'اسپویلرها با تنظیم برنامه خاموش شده\u200cاند',
        'tip_ssd_sub': 'تنظیمی مانند «نمایش مستقیم اسپویلرها» در برنامه روشن است، پس پوششی کشیده نمی\u200cشود و این افزونه اثری ندارد. آن را در تنظیمات برنامه خاموش کنید',
        'tip_fb': 'خطای Hook؛ فعلاً حالت جایگزین فعال است',
        'tip_fb_sub': 'ممکن است رسانه لحظه\u200cای دیده شود و ویرایش یا ارسال دوباره محافظت نمی\u200cشود. برنامه را دوباره باز کنید یا «استفاده از Hook» را دوباره روشن کنید؛ جزئیات در گزارش توسعه\u200cدهنده',
        'menu_show_all': 'فعلاً همه را نشان بده',
        'show_all_on': 'رسانه\u200cهای این گفتگو فعلاً محو نمی\u200cشوند؛ با خروج از گفتگو یا پس از ۱۰ دقیقه دوباره محو می\u200cشوند',
        'show_all_off': 'محو کردن دوباره فعال شد',
        'show_all_disabled': 'محو خودکار حریم خصوصی تصویری خاموش است',
        'h_log': 'گزارش توسعه\u200cدهنده',
        'log_on': 'ثبت گزارش توسعه\u200cدهنده',
        'log_on_sub': 'اگر خاموش باشد چیزی ثبت نمی\u200cشود؛ خطوط قبلی می\u200cمانند',
        'log_view': 'مشاهدهٔ گزارش',
        'log_count': '{n} مورد · English',
        'log_copy': 'کپی گزارش کامل',
        'log_copy_sub': 'محیط، تنظیمات و کل گزارش، برای توسعه\u200cدهنده',
        'log_clear': 'پاک کردن همهٔ گزارش\u200cها',
        'log_copied': 'گزارش کامل کپی شد',
        'log_cleared': 'همهٔ گزارش\u200cها پاک شد',
        'log_empty': 'گزارشی نیست',
        'log_off_note': 'ثبت گزارش خاموش است',
        'log_line_copied': 'خط کپی شد',
        'log_tip': 'آخرین {n} مورد، جدیدترین بالا. برای دیدن همهٔ شاخه\u200cها و کپی لمس کنید.',
        'log_recent': 'خطوط اخیر',
        'lvl_all': '{n} مورد · {e} خطا · {w} هشدار',
        'h_log_entry': 'جزئیات گزارش',
        'copy': 'کپی',
        'rec_on': 'ثبت محوسازی',
        'rec_on_sub': 'نوع، فرستنده و زمان پیام\u200cهای محوشده را ثبت می\u200cکند، بدون محتوا. اگر خاموش باشد چیز تازه\u200cای ثبت نمی\u200cشود و سوابق قبلی می\u200cمانند',
        'rec': 'سوابق',
        'rec_sum': '{n} گفتگو · در مجموع {m}',
        'rec_intro': 'وقتی افزونه برای اولین بار عکس، ویدیو یا GIF را محو می\u200cکند، موردی زیر گفتگوی آن ثبت می\u200cشود: نوع، فرستنده و زمان پیام محوشده، بدون محتوا؛ هر پیام فقط یک بار ثبت می\u200cشود.',
        'rec_head': 'گفتگوها ({n})',
        'rec_empty': 'هنوز سابقه\u200cای نیست',
        'rec_off_note': '«ثبت محوسازی» خاموش است و چیزی شمرده نمی\u200cشود؛ سوابق قبلی در پایین',
        'rec_row': '{type} · {n} مورد · {time}',
        'rec_more': 'فقط {n} گفتگوی اخیر نمایش داده می\u200cشود',
        'rec_tip': 'برای دیدن پیام\u200cهای محوشدهٔ این گفتگو بزنید؛ برای حذف سابقه نگه دارید',
        'rec_clear': 'حذف همهٔ سوابق ({n})',
        'rec_cleared': 'همهٔ سوابق حذف شد',
        'rec_deleted': 'سابقه حذف شد',
        'rec_unknown': 'گفتگوی ناشناخته ({id})',
        'rec_open': 'باز کردن گفتگو',
        'rec_del': 'حذف این سابقه',
        'rec_detail': '{type} · در مجموع {n}\nاولین بار: {first}\nآخرین بار: {last}',
        'rt_saved': 'پیام\u200cهای ذخیره\u200cشده',
        'rt_private': 'گفتگوی خصوصی',
        'rt_secret': 'گفتگوی محرمانه',
        'rt_group': 'گروه',
        'rt_channel': 'کانال',
        'rt_bot': 'ربات',
        'd_today': 'امروز {hm}',
        'd_md': '{d} {mon}، {hm}',
        'd_ymd': '{d} {mon} {y}',
        'rd_msg_deleted': 'مورد حذف شد',
        'rd_gone': 'این گفتگو دیگر سابقه\u200cای ندارد',
        'rd_del': 'حذف سوابق این گفتگو',
        'rd_tip': 'برای رفتن به پیام بزنید؛ برای حذف این مورد نگه دارید',
        'rd_none': 'جزئیاتی نیست',
        'rd_early': 'سوابق قدیمی جزئیات ندارند ({n} مورد)',
        'st_off': 'محو برداشته شد',
        'st_on': 'هنوز محو',
        'rd_sub': '{date} · محو شده در {ts}',
        'rd_head': 'پیام\u200cهای محوشده ({n})',
        'k_gif': 'گیف',
        'k_video': 'ویدیو',
        'k_photo': 'عکس',
        'footer': 'برای گزارش مشکل، گزارش توسعه\u200cدهنده را باز کنید و گزارش کامل را کپی کنید.',
    },
}

# 0.1.3：生效范围按类型细分（类型开关 / 发送者 / 时间范围）的文字，合并进 _T（同名键覆盖旧文字）
_T13 = {
    'zh': {
        'scope_intro': '每类对话单独设置：是否打码、按发送者、按消息时间。贴纸、网页预览、圆形视频、阅后即焚不处理。',
        'sc_own': '我发出',
        'sc_alloff': '全部关闭 0/{m}',
        'sc_tap': '点按全部开启（只开类型和发送者，不改时间范围）',
        'tp_on': '对这类对话打码',
        'tp_on_sub': '关闭后这类对话里的媒体都不打码',
        'h_sender': '发送者',
        'snd_peer': '对方发出',
        'snd_own': '我发出',
        'h_time': '时间范围',
        'tm_mode': '按消息时间',
        'tm_0': '不限',
        'tm_1': '最近几年',
        'tm_2': '最近几月',
        'tm_3': '最近几天',
        'tm_4': '最近几小时',
        'tm_5': '精确范围',
        'tm_n_y': '年数',
        'tm_n_m': '月数',
        'tm_n_d': '天数',
        'tm_n_h': '小时数',
        'tm_n_sub': '{lo}–{hi} 的半角整数',
        'tm_from': '开始时间',
        'tm_to': '结束时间',
        'tm_dt_sub': '12 位半角数字 yyyyMMddHHmm，留空表示不限',
        'tm_intro': '按消息自己的发送时间判断，范围外的不打码，已经打过码的会撤销。「最近几年 / 几月」按日历往回推，时区跟随客户端；精确范围的结束时间包含那一分钟。',
        'sm_off': '关',
        'sm_on': '开',
        'sm_sep': '·',
        'ss_all': '全部发送者',
        'ss_none': '无发送者',
        'ss_peer': '对方',
        'ss_own': '我',
        'ss_noncontacts': '非联系人',
        'ss_contacts': '联系人',
        'tz_any': '不限',
        'tz_y': '{n} 年内',
        'tz_m': '{n} 个月内',
        'tz_d': '{n} 天内',
        'tz_h': '{n} 小时内',
        'tz_ex': '{a} ~ {b}',
        'err_title': '无法保存',
        'err_int': '请输入 {lo}–{hi} 的半角整数（0-9）。已保留原值：{old}',
        'err_dt': '请输入 12 位半角数字 yyyyMMddHHmm（例如 202612071530），或留空表示不限。已保留原值：{old}',
        'err_order': '开始时间不能晚于结束时间。已保留原值：{old}',
        'ok': '好',
    },
    'ru': {
        'scope_intro': 'Каждый тип чатов настраивается отдельно: скрывать ли, от каких отправителей и за какое время. Стикеры, превью ссылок, видеосообщения и исчезающие медиа не трогаются.',
        'sc_own': 'Мои сообщения',
        'sc_alloff': 'Всё выключено 0/{m}',
        'sc_tap': 'Нажмите, чтобы включить всё (только типы и отправителей, период не меняется)',
        'tp_on': 'Скрывать в этом типе чатов',
        'tp_on_sub': 'Если выключено, медиа в таких чатах не скрываются',
        'h_sender': 'Отправитель',
        'snd_peer': 'От собеседников',
        'snd_own': 'Мои сообщения',
        'h_time': 'Период',
        'tm_mode': 'По времени сообщения',
        'tm_0': 'Без ограничений',
        'tm_1': 'Последние N лет',
        'tm_2': 'Последние N месяцев',
        'tm_3': 'Последние N дней',
        'tm_4': 'Последние N часов',
        'tm_5': 'Точный период',
        'tm_n_y': 'Лет',
        'tm_n_m': 'Месяцев',
        'tm_n_d': 'Дней',
        'tm_n_h': 'Часов',
        'tm_n_sub': 'Целое число от {lo} до {hi} (цифры 0-9)',
        'tm_from': 'Начало',
        'tm_to': 'Конец',
        'tm_dt_sub': '12 цифр yyyyMMddHHmm; пусто — без ограничения',
        'tm_intro': 'Учитывается время отправки самого сообщения: вне периода медиа не скрываются, уже скрытые открываются. «Последние N лет / месяцев» отсчитываются по календарю в часовом поясе клиента; конец точного периода включает эту минуту.',
        'sm_off': 'Выкл.',
        'sm_on': 'Вкл.',
        'sm_sep': '·',
        'ss_all': 'все отправители',
        'ss_none': 'нет отправителей',
        'ss_peer': 'собеседники',
        'ss_own': 'я',
        'ss_noncontacts': 'не контакты',
        'ss_contacts': 'контакты',
        'tz_any': 'без ограничений',
        'tz_y': 'за {n} г.',
        'tz_m': 'за {n} мес.',
        'tz_d': 'за {n} дн.',
        'tz_h': 'за {n} ч.',
        'tz_ex': '{a} ~ {b}',
        'err_title': 'Не удалось сохранить',
        'err_int': 'Введите целое число от {lo} до {hi} (цифры 0-9). Оставлено прежнее значение: {old}',
        'err_dt': 'Введите 12 цифр yyyyMMddHHmm (например, 202612071530) или оставьте пустым. Оставлено прежнее значение: {old}',
        'err_order': 'Начало не может быть позже конца. Оставлено прежнее значение: {old}',
        'ok': 'OK',
    },
    'en': {
        'scope_intro': 'Each type of chat has its own settings: whether to blur, by sender, and by message time. Stickers, link previews, round videos and self-destructing media are left alone.',
        'sc_own': 'Sent by me',
        'sc_alloff': 'All off 0/{m}',
        'sc_tap': 'Tap to turn everything on (types and senders only; time ranges stay as they are)',
        'tp_on': 'Blur in this type of chat',
        'tp_on_sub': 'When off, media in these chats are not blurred',
        'h_sender': 'Sender',
        'snd_peer': 'Sent by others',
        'snd_own': 'Sent by me',
        'h_time': 'Time range',
        'tm_mode': 'By message time',
        'tm_0': 'Any time',
        'tm_1': 'Last N years',
        'tm_2': 'Last N months',
        'tm_3': 'Last N days',
        'tm_4': 'Last N hours',
        'tm_5': 'Exact range',
        'tm_n_y': 'Years',
        'tm_n_m': 'Months',
        'tm_n_d': 'Days',
        'tm_n_h': 'Hours',
        'tm_n_sub': 'Whole number {lo}–{hi} (digits 0-9)',
        'tm_from': 'From',
        'tm_to': 'To',
        'tm_dt_sub': '12 digits yyyyMMddHHmm; leave empty for no limit',
        'tm_intro': "Uses the time the message itself was sent: media outside the range are not blurred, and blurred ones are uncovered. \"Last N years / months\" count back on the calendar in the client's time zone; the end of an exact range includes that minute.",
        'sm_off': 'Off',
        'sm_on': 'On',
        'sm_sep': '·',
        'ss_all': 'all senders',
        'ss_none': 'no senders',
        'ss_peer': 'others',
        'ss_own': 'me',
        'ss_noncontacts': 'non-contacts',
        'ss_contacts': 'contacts',
        'tz_any': 'any time',
        'tz_y': 'last {n} y',
        'tz_m': 'last {n} mo',
        'tz_d': 'last {n} d',
        'tz_h': 'last {n} h',
        'tz_ex': '{a} ~ {b}',
        'err_title': 'Not saved',
        'err_int': 'Enter a whole number from {lo} to {hi} (digits 0-9). Kept the previous value: {old}',
        'err_dt': 'Enter 12 digits yyyyMMddHHmm (for example 202612071530), or leave it empty for no limit. Kept the previous value: {old}',
        'err_order': 'The start cannot be later than the end. Kept the previous value: {old}',
        'ok': 'OK',
    },
    'fa': {
        'scope_intro': 'هر نوع گفتگو تنظیمات جداگانه دارد: محو شود یا نه، بر اساس فرستنده و بر اساس زمان پیام. استیکر، پیش\u200cنمایش پیوند، ویدیوی دایره\u200cای و رسانهٔ خودنابودشونده تغییر نمی\u200cکنند.',
        'sc_own': 'ارسال\u200cشده توسط من',
        'sc_alloff': 'همه خاموش 0/{m}',
        'sc_tap': 'برای روشن کردن همه بزنید (فقط نوع\u200cها و فرستنده\u200cها؛ بازهٔ زمانی تغییر نمی\u200cکند)',
        'tp_on': 'محو کردن در این نوع گفتگو',
        'tp_on_sub': 'وقتی خاموش است، رسانه\u200cهای این گفتگوها محو نمی\u200cشوند',
        'h_sender': 'فرستنده',
        'snd_peer': 'ارسال\u200cشده توسط دیگران',
        'snd_own': 'ارسال\u200cشده توسط من',
        'h_time': 'بازهٔ زمانی',
        'tm_mode': 'بر اساس زمان پیام',
        'tm_0': 'بدون محدودیت',
        'tm_1': 'چند سال اخیر',
        'tm_2': 'چند ماه اخیر',
        'tm_3': 'چند روز اخیر',
        'tm_4': 'چند ساعت اخیر',
        'tm_5': 'بازهٔ دقیق',
        'tm_n_y': 'تعداد سال',
        'tm_n_m': 'تعداد ماه',
        'tm_n_d': 'تعداد روز',
        'tm_n_h': 'تعداد ساعت',
        'tm_n_sub': 'عدد صحیح {lo} تا {hi} (ارقام 0-9)',
        'tm_from': 'از',
        'tm_to': 'تا',
        'tm_dt_sub': '۱۲ رقم لاتین yyyyMMddHHmm؛ خالی یعنی بدون محدودیت',
        'tm_intro': 'زمان ارسال خود پیام ملاک است: رسانه\u200cهای بیرون از بازه محو نمی\u200cشوند و محوشده\u200cها باز می\u200cشوند. «چند سال / ماه اخیر» با تقویم و منطقهٔ زمانی کلاینت حساب می\u200cشود؛ پایان بازهٔ دقیق همان دقیقه را هم شامل می\u200cشود.',
        'sm_off': 'خاموش',
        'sm_on': 'روشن',
        'sm_sep': '·',
        'ss_all': 'همهٔ فرستنده\u200cها',
        'ss_none': 'بدون فرستنده',
        'ss_peer': 'دیگران',
        'ss_own': 'من',
        'ss_noncontacts': 'غیرمخاطبان',
        'ss_contacts': 'مخاطبان',
        'tz_any': 'بدون محدودیت',
        'tz_y': '{n} سال اخیر',
        'tz_m': '{n} ماه اخیر',
        'tz_d': '{n} روز اخیر',
        'tz_h': '{n} ساعت اخیر',
        'tz_ex': '{a} ~ {b}',
        'err_title': 'ذخیره نشد',
        'err_int': 'یک عدد صحیح از {lo} تا {hi} با ارقام لاتین (0-9) وارد کنید. مقدار قبلی حفظ شد: {old}',
        'err_dt': '۱۲ رقم لاتین yyyyMMddHHmm وارد کنید (مثلاً 202612071530) یا خالی بگذارید. مقدار قبلی حفظ شد: {old}',
        'err_order': 'زمان شروع نمی\u200cتواند بعد از پایان باشد. مقدار قبلی حفظ شد: {old}',
        'ok': 'باشه',
    },
}
for _l, _d in _T13.items():
    _T[_l].update(_d)
del _l, _d


# 0.1.4：聊天 ⋮ 菜单「视觉隐私状态」弹窗 +「点按全部开启」不含「我发出」的文字，合并进 _T（同名键覆盖旧文字）
_T14 = {
    'zh': {
        'sc_tap': '点按全部开启（不含「我发出」，不改时间范围）',
        'menu_status': '视觉隐私状态',
        'vs_title': '视觉隐私状态',
        'st_type': '对话类型',
        'dt_saved': '收藏夹',
        'dt_contact': '私聊（联系人）',
        'dt_noncontact': '私聊（非联系人）',
        'dt_secret': '私密聊天',
        'dt_bot': '机器人',
        'dt_group': '群组',
        'dt_channel': '频道',
        'dt_unknown': '未知（对话信息还没加载）',
        'st_master': '总开关',
        'v_on': '开',
        'v_off': '关',
        'st_thistype': '本类型',
        'st_snd': '发送者',
        'v_none': '无',
        'st_time': '时间范围',
        'tr_any': '不限',
        'tr_y': '最近 {n} 年',
        'tr_m': '最近 {n} 个月',
        'tr_d': '最近 {n} 天',
        'tr_h': '最近 {n} 小时',
        'tr_ex': '{a} 至 {b}',
        'tr_from': '{a} 之后',
        'tr_to': '{b} 之前',
        'st_exc': '例外',
        'ex_none': '无',
        'ex_dialog': '本对话是指定例外，不打码',
        'ex_fwd': '按转发来源放行 {n} 个来源',
        'st_cur': '当前',
        'cur_n': '已遮住本对话 {n} 条',
        'st_tmp': '临时全部显示',
        'tmp_off': '未开启',
        'tmp_on': '剩余 {m} 分钟',
        'st_res': '插件',
        'res_yes': '会遮住新媒体',
        'res_part': '会遮住新媒体（只限：{s}）',
        'res_no': '不会遮住（{r}）',
        'r_disabled': '总开关已关闭',
        'r_unknown': '认不出这个对话',
        'r_type': '本类型已关闭',
        'r_snd': '本对话的发送者都没有开启',
        'r_exc': '本对话是例外',
        'r_show': '正在临时全部显示',
        'r_tend': '时间范围已结束',
        'r_tstart': '时间范围还没开始',
        'b_enable': '开启插件',
        'b_type': '开启本类型',
        'b_snd_peer': '开启对方发出',
        'b_snd_noncontacts': '开启非联系人发来',
        'b_snd_contacts': '开启联系人发来',
        'b_unexc': '移除例外',
        'b_show': '暂时全部显示',
        'b_unshow': '结束全部显示',
        'b_close': '关闭',
        'done_enable': '已开启视觉隐私保护',
        'done_on': '已开启：{x}',
        'done_unexc': '已移除这个对话的例外',
    },
    'ru': {
        'sc_tap': 'Нажмите, чтобы включить всё (кроме «Мои сообщения»; период не меняется)',
        'menu_status': 'Статус визуальной приватности',
        'vs_title': 'Статус визуальной приватности',
        'st_type': 'Тип чата',
        'dt_saved': 'Избранное',
        'dt_contact': 'Личный чат (контакт)',
        'dt_noncontact': 'Личный чат (не контакт)',
        'dt_secret': 'Секретный чат',
        'dt_bot': 'Бот',
        'dt_group': 'Группа',
        'dt_channel': 'Канал',
        'dt_unknown': 'Неизвестно (данные чата ещё не загружены)',
        'st_master': 'Главный переключатель',
        'v_on': 'вкл',
        'v_off': 'выкл',
        'st_thistype': 'Этот тип',
        'st_snd': 'Отправители',
        'v_none': 'нет',
        'st_time': 'Период',
        'tr_any': 'без ограничений',
        'tr_y': 'последние {n} г.',
        'tr_m': 'последние {n} мес.',
        'tr_d': 'последние {n} дн.',
        'tr_h': 'последние {n} ч',
        'tr_ex': 'с {a} по {b}',
        'tr_from': 'после {a}',
        'tr_to': 'до {b}',
        'st_exc': 'Исключения',
        'ex_none': 'нет',
        'ex_dialog': 'этот чат — исключение, медиа не скрываются',
        'ex_fwd': 'пропускаются пересылки из источников: {n}',
        'st_cur': 'Сейчас',
        'cur_n': 'скрыто в этом чате: {n}',
        'st_tmp': 'Временно показать всё',
        'tmp_off': 'не включено',
        'tmp_on': 'осталось {m} мин',
        'st_res': 'Плагин',
        'res_yes': 'будет скрывать новые медиа',
        'res_part': 'будет скрывать новые медиа (только: {s})',
        'res_no': 'не будет скрывать ({r})',
        'r_disabled': 'главный переключатель выключен',
        'r_unknown': 'чат не распознан',
        'r_type': 'этот тип выключен',
        'r_snd': 'для этого чата не выбран ни один отправитель',
        'r_exc': 'этот чат — исключение',
        'r_show': 'сейчас временно показано всё',
        'r_tend': 'период уже закончился',
        'r_tstart': 'период ещё не начался',
        'b_enable': 'Включить плагин',
        'b_type': 'Включить этот тип',
        'b_snd_peer': 'Включить «От собеседников»',
        'b_snd_noncontacts': 'Включить «От не контактов»',
        'b_snd_contacts': 'Включить «От контактов»',
        'b_unexc': 'Убрать исключение',
        'b_show': 'Временно показать всё',
        'b_unshow': 'Закончить показ',
        'b_close': 'Закрыть',
        'done_enable': 'Визуальная приватность включена',
        'done_on': 'Включено: {x}',
        'done_unexc': 'Исключение для этого чата убрано',
    },
    'en': {
        'sc_tap': 'Tap to turn everything on (except "Sent by me"; time ranges stay as they are)',
        'menu_status': 'Visual privacy status',
        'vs_title': 'Visual privacy status',
        'st_type': 'Chat type',
        'dt_saved': 'Saved Messages',
        'dt_contact': 'Private chat (contact)',
        'dt_noncontact': 'Private chat (non-contact)',
        'dt_secret': 'Secret chat',
        'dt_bot': 'Bot',
        'dt_group': 'Group',
        'dt_channel': 'Channel',
        'dt_unknown': 'Unknown (chat info not loaded yet)',
        'st_master': 'Main switch',
        'v_on': 'On',
        'v_off': 'Off',
        'st_thistype': 'This type',
        'st_snd': 'Senders',
        'v_none': 'None',
        'st_time': 'Time range',
        'tr_any': 'Any time',
        'tr_y': 'Last {n} year(s)',
        'tr_m': 'Last {n} month(s)',
        'tr_d': 'Last {n} day(s)',
        'tr_h': 'Last {n} hour(s)',
        'tr_ex': '{a} to {b}',
        'tr_from': 'After {a}',
        'tr_to': 'Before {b}',
        'st_exc': 'Exceptions',
        'ex_none': 'None',
        'ex_dialog': 'This chat is an exception (not blurred)',
        'ex_fwd': 'Forwards from {n} source(s) are not blurred',
        'st_cur': 'Now',
        'cur_n': '{n} blurred in this chat',
        'st_tmp': 'Show all for now',
        'tmp_off': 'Off',
        'tmp_on': '{m} min left',
        'st_res': 'Plugin',
        'res_yes': 'Will blur new media',
        'res_part': 'Will blur new media (only: {s})',
        'res_no': 'Will not blur ({r})',
        'r_disabled': 'main switch is off',
        'r_unknown': 'chat not recognised',
        'r_type': 'this type is off',
        'r_snd': 'no sender is on for this chat',
        'r_exc': 'this chat is an exception',
        'r_show': 'showing all for now',
        'r_tend': 'the time range has ended',
        'r_tstart': 'the time range has not started yet',
        'b_enable': 'Turn plugin on',
        'b_type': 'Turn this type on',
        'b_snd_peer': 'Turn on "Sent by others"',
        'b_snd_noncontacts': 'Turn on "From non-contacts"',
        'b_snd_contacts': 'Turn on "From contacts"',
        'b_unexc': 'Remove exception',
        'b_show': 'Show all for now',
        'b_unshow': 'Stop showing all',
        'b_close': 'Close',
        'done_enable': 'Visual privacy turned on',
        'done_on': 'Turned on: {x}',
        'done_unexc': 'Exception removed for this chat',
    },
    'fa': {
        'sc_tap': 'برای روشن کردن همه بزنید (به\u200cجز «ارسال\u200cشده توسط من»؛ بازهٔ زمانی تغییر نمی\u200cکند)',
        'menu_status': 'وضعیت حریم خصوصی تصویری',
        'vs_title': 'وضعیت حریم خصوصی تصویری',
        'st_type': 'نوع گفتگو',
        'dt_saved': 'پیام\u200cهای ذخیره\u200cشده',
        'dt_contact': 'گفتگوی خصوصی (مخاطب)',
        'dt_noncontact': 'گفتگوی خصوصی (غیرمخاطب)',
        'dt_secret': 'گفتگوی محرمانه',
        'dt_bot': 'ربات',
        'dt_group': 'گروه',
        'dt_channel': 'کانال',
        'dt_unknown': 'نامشخص (اطلاعات گفتگو هنوز بارگیری نشده)',
        'st_master': 'کلید اصلی',
        'v_on': 'روشن',
        'v_off': 'خاموش',
        'st_thistype': 'این نوع',
        'st_snd': 'فرستنده\u200cها',
        'v_none': 'هیچ',
        'st_time': 'بازهٔ زمانی',
        'tr_any': 'بدون محدودیت',
        'tr_y': '{n} سال اخیر',
        'tr_m': '{n} ماه اخیر',
        'tr_d': '{n} روز اخیر',
        'tr_h': '{n} ساعت اخیر',
        'tr_ex': 'از {a} تا {b}',
        'tr_from': 'پس از {a}',
        'tr_to': 'پیش از {b}',
        'st_exc': 'استثناها',
        'ex_none': 'هیچ',
        'ex_dialog': 'این گفتگو استثناست (محو نمی\u200cشود)',
        'ex_fwd': 'بازارسال از {n} منبع محو نمی\u200cشود',
        'st_cur': 'اکنون',
        'cur_n': '{n} مورد در این گفتگو محو شده',
        'st_tmp': 'فعلاً همه را نشان بده',
        'tmp_off': 'خاموش',
        'tmp_on': '{m} دقیقه مانده',
        'st_res': 'افزونه',
        'res_yes': 'رسانه\u200cهای جدید را محو می\u200cکند',
        'res_part': 'رسانه\u200cهای جدید را محو می\u200cکند (فقط: {s})',
        'res_no': 'محو نمی\u200cکند ({r})',
        'r_disabled': 'کلید اصلی خاموش است',
        'r_unknown': 'گفتگو شناسایی نشد',
        'r_type': 'این نوع خاموش است',
        'r_snd': 'هیچ فرستنده\u200cای برای این گفتگو روشن نیست',
        'r_exc': 'این گفتگو استثناست',
        'r_show': 'فعلاً همه نشان داده می\u200cشود',
        'r_tend': 'بازهٔ زمانی تمام شده',
        'r_tstart': 'بازهٔ زمانی هنوز شروع نشده',
        'b_enable': 'روشن کردن افزونه',
        'b_type': 'روشن کردن این نوع',
        'b_snd_peer': 'روشن کردن «ارسال طرف مقابل»',
        'b_snd_noncontacts': 'روشن کردن «از غیرمخاطبان»',
        'b_snd_contacts': 'روشن کردن «از مخاطبان»',
        'b_unexc': 'حذف استثنا',
        'b_show': 'فعلاً همه را نشان بده',
        'b_unshow': 'پایان نمایش همه',
        'b_close': 'بستن',
        'done_enable': 'حریم خصوصی تصویری روشن شد',
        'done_on': 'روشن شد: {x}',
        'done_unexc': 'استثنای این گفتگو حذف شد',
    },
}
for _l, _d in _T14.items():
    _T[_l].update(_d)
del _l, _d

_T15 = {
    'zh': {'badge_on': '显示小锁标记', 'badge_on_sub': '在插件遮住的媒体右上角显示一个小锁；发送者自己加的剧透不显示'},
    'ru': {'badge_on': 'Показывать значок замка', 'badge_on_sub': 'Маленький замок в углу медиа, скрытых плагином; не для спойлеров отправителя'},
    'en': {'badge_on': 'Show lock badge', 'badge_on_sub': "A small lock in the corner of media the plugin has blurred; not on the sender's own spoilers"},
    'fa': {'badge_on': 'نمایش نشان قفل', 'badge_on_sub': 'یک قفل کوچک در گوشهٔ رسانه‌هایی که افزونه پوشانده؛ نه روی اسپویلرهای خود فرستنده'},
}
for _l, _d in _T15.items():
    _T[_l].update(_d)
del _l, _d

# 记录里的日期：月份名（界面语言），索引 1-12
_MONTHS = {
    'ru': ("", "янв.", "февр.", "мар.", "апр.", "мая", "июн.", "июл.", "авг.", "сент.", "окт.", "нояб.", "дек."),
    'en': ("", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"),
    'fa': ("", "ژانویه", "فوریه", "مارس", "آوریل", "مه", "ژوئن", "ژوئیه", "اوت", "سپتامبر", "اکتبر", "نوامبر", "دسامبر"),
}


# ---------------------------------------------------------------- 通用工具（同 Auto Chat Translate）

def _trim(d, limit):
    """内存表只留最近的 limit 项（dict 按插入顺序）。"""
    try:
        extra = len(d) - limit
        if extra > 0:
            for k in list(d)[:extra + limit // 5]:
                d.pop(k, None)
    except Exception:
        pass


def _cap(d, limit):
    """超过上限时只删最旧的，删到正好 limit 项。"""
    try:
        extra = len(d) - limit
        if extra > 0:
            for k in list(d)[:extra]:
                d.pop(k, None)
            return extra
    except Exception:
        pass
    return 0


def _int(v):
    if isinstance(v, bool):
        return int(v)
    if isinstance(v, int):
        return v
    if isinstance(v, float) and v == v and abs(v) < 1e18:
        return int(v)
    if isinstance(v, str) and re.fullmatch(r"-?\d{1,20}", v.strip()):
        return int(v.strip())
    raise ValueError("not an int")


def _ld_lines(v):
    """开发者日志：只要字符串，单行截断，行数和总字数按上限从最旧的删。"""
    if not isinstance(v, (list, tuple)):
        return [], (0 if v in (None, "", [], {}) else 1)
    out, bad = [], 0
    for line in v:
        if not isinstance(line, str):
            bad += 1
            continue
        if len(line) > _LINE_CHARS + 20:
            line = line[:_LINE_CHARS] + " …(truncated)"
        out.append(line)
    out = out[-_LOG_LIMIT:]
    total, cut = sum(len(l) for l in out), 0
    while cut < len(out) and total > _LOG_CHARS:
        total -= len(out[cut]); cut += 1
    return out[cut:], bad


def _ld_marks(v):
    """持久化的标记 key 列表 -> 有序 dict（旧 → 新），坏项丢掉，只留最新 _MARK_LIMIT 条。"""
    if not isinstance(v, (list, tuple)):
        return {}, (0 if v in (None, "", [], {}) else 1)
    out, bad = {}, 0
    for k in v:
        if isinstance(k, str) and len(k) <= 40 and _RE_MKEY.fullmatch(k):
            out.pop(k, None)
            out[k] = 1
        else:
            bad += 1
    bad += _cap(out, _MARK_LIMIT)
    return out, bad


def _ld_exc(v):
    """例外表 {"acc:did": {title, cat, ts}} -> 有序 dict（旧 → 新），坏项丢掉，只留最新 _EXC_LIMIT 条。"""
    if not isinstance(v, dict):
        return {}, (0 if v in (None, "", [], {}) else 1)
    out, bad = {}, 0
    for k, x in v.items():
        if not (isinstance(k, str) and len(k) <= 30 and _RE_DKEY.fullmatch(k) and isinstance(x, dict)):
            bad += 1
            continue
        try:
            ts = max(0, _int(x.get("ts", 0)))
        except Exception:
            ts = 0
        title = x.get("title")
        cat = x.get("cat")
        out[k] = {"title": title[:_TITLE_CHARS] if isinstance(title, str) else "",
                  "cat": cat if cat in _EXC_CATS + ("saved",) else "private", "ts": ts}
    bad += _cap(out, _EXC_LIMIT)
    return out, bad


def _ld_fsrc(v):
    """收藏夹转发来源 ["acc:peer", ...] -> 有序 dict（旧 → 新），只留最新 _FSRC_LIMIT 条。"""
    if not isinstance(v, (list, tuple)):
        return {}, (0 if v in (None, "", [], {}) else 1)
    out, bad = {}, 0
    for k in v:
        if isinstance(k, str) and len(k) <= 30 and _RE_DKEY.fullmatch(k):
            out.pop(k, None)
            out[k] = 1
        else:
            bad += 1
    bad += _cap(out, _FSRC_LIMIT)
    return out, bad


def _ld_msgs(v):
    """一个对话的明细 [{mid, kind, from, date, ts}] -> 按 ts 旧 → 新的列表；坏项、重复 mid 丢掉，只留最新 _REC_MSGS 条。"""
    if not isinstance(v, (list, tuple)):
        return [], (0 if v in (None, "", [], {}) else 1)
    out, seen, bad = [], set(), 0
    for x in v:
        try:
            if not isinstance(x, dict) or x.get("kind") not in _REC_KINDS:
                raise ValueError
            mid = _int(x.get("mid"))
            f = x.get("from")
            f = _int(f) if f not in (None, "", 0) else None
            date, ts = max(0, _int(x.get("date", 0))), max(0, _int(x.get("ts", 0)))
            if mid <= 0 or mid in seen:
                raise ValueError
        except Exception:
            bad += 1
            continue
        seen.add(mid)
        out.append({"mid": mid, "kind": x["kind"], "from": f or None, "date": date, "ts": ts})
    out.sort(key=lambda m: m["ts"])
    if len(out) > _REC_MSGS:
        bad += len(out) - _REC_MSGS
        out = out[-_REC_MSGS:]
    return out, bad


def _cap_msgs(rec, limit=_REC_MSGS_ALL):
    """所有对话的明细合计超过 limit 时，逐条淘汰全局最旧（ts 最小）的明细；计数不变（显示为早期记录）。返回淘汰条数。"""
    total = sum(len(r.get("msgs") or ()) for r in rec.values())
    cut = 0
    while total > limit:
        best = min((r for r in rec.values() if r.get("msgs")), key=lambda r: r["msgs"][0]["ts"], default=None)
        if best is None:
            break
        best["msgs"].pop(0)
        total -= 1
        cut += 1
    return cut


def _ld_rec(v):
    """打码记录 {"acc:did": {name, type, count, first_ts, last_ts}} -> 有序 dict（按 last_ts 旧 → 新），
    坏项丢掉，超过 _REC_LIMIT 时淘汰最久没有活动的。"""
    if not isinstance(v, dict):
        return {}, (0 if v in (None, "", [], {}) else 1)
    rows, bad = [], 0
    for k, x in v.items():
        if not (isinstance(k, str) and len(k) <= 30 and _RE_DKEY.fullmatch(k) and isinstance(x, dict)):
            bad += 1
            continue
        try:
            n = _int(x.get("count", 0))
            last = max(0, _int(x.get("last_ts", 0)))
            first = max(0, _int(x.get("first_ts", last)))
        except Exception:
            bad += 1
            continue
        if n <= 0:
            bad += 1
            continue
        name = x.get("name")
        typ = x.get("type")
        msgs, b2 = _ld_msgs(x.get("msgs"))   # 0.1.1 及更早没有 msgs：当作空明细（显示为早期记录）
        bad += b2
        rows.append((last, k, {"name": name[:_TITLE_CHARS] if isinstance(name, str) else "",
                               "type": typ if typ in _REC_TYPES else "private", "count": max(n, len(msgs)),
                               "first_ts": min(first, last) if last else first, "last_ts": last, "msgs": msgs}))
    rows.sort(key=lambda r: r[0])
    out = {k: r for _l, k, r in rows}
    bad += _cap(out, _REC_LIMIT)
    bad += _cap_msgs(out)
    return out, bad


def _peer_id(peer):
    """TLRPC.Peer -> dialog id（用户 > 0，群组 / 频道 < 0）；没有返回 0。"""
    if peer is None:
        return 0
    try:
        u = int(getattr(peer, "user_id", 0) or 0)
        if u:
            return u
        c = int(getattr(peer, "channel_id", 0) or 0) or int(getattr(peer, "chat_id", 0) or 0)
        return -c if c else 0
    except Exception:
        return 0


def _jlist(lst):
    """java.util.List / Python 序列 -> Python list；读不了返回 []。"""
    if lst is None:
        return []
    if isinstance(lst, (list, tuple)):
        return list(lst)
    try:
        return [lst.get(i) for i in range(int(lst.size()))]
    except Exception:
        try:
            return list(lst)
        except Exception:
            return []


# Chaquopy：dynamic_proxy(...) 必须直接作为基类
class _Observer(dynamic_proxy(jclass("org.telegram.messenger.NotificationCenter$NotificationCenterDelegate"))):

    def __init__(self, plugin, handlers):
        super().__init__()
        self._plugin = plugin
        self._handlers = handlers   # {event_id: fn(account, args)}

    def didReceivedNotification(self, notification_id, account, args):
        try:
            fn = self._handlers.get(int(notification_id))
            if fn is not None and getattr(self._plugin, "_alive", True):
                fn(int(account), args)
        except Exception as e:
            self._plugin._err("observer", e, mod="FB")


class _MarkTable(dict):
    """插件标记表（"acc:did:mid" -> MessageObject）+ 小锁索引 bd：mid -> ((acc, did), ...)，随增删维护，绘制时 O(1) 查。"""
    __slots__ = ("bd",)

    def __init__(self):
        super().__init__()
        self.bd = {}

    def _ix(self, key, add):
        try:
            a, d, m = (int(x) for x in key.split(":"))
        except Exception:
            return
        bd, p = self.bd, (a, d)
        v = bd.get(m)
        if add:
            if v is None:
                bd[m] = (p,)
            elif p not in v:
                bd[m] = v + (p,)
        elif v is not None:
            v = tuple(x for x in v if x != p)
            if v:
                bd[m] = v
            else:
                bd.pop(m, None)

    def __setitem__(self, k, v):
        if k not in self:
            self._ix(k, True)
        super().__setitem__(k, v)

    def __delitem__(self, k):
        super().__delitem__(k)
        self._ix(k, False)

    def pop(self, k, *d):
        if k in self:
            self._ix(k, False)
        return super().pop(k, *d)

    def clear(self):
        super().clear()
        self.bd = {}


class _BadgeHook(MethodHook):
    """ChatMessageCell.drawBlurredPhoto(Canvas) after-hook（只在 cell 画剧透遮罩时调用）。热路径：标记表为空立即返回；
    否则 getMessageObject + getId 查 dict，不是插件标记就返回；不分配 Java 对象、不写日志。"""
    _kind = "badge"

    def __init__(self, plugin):
        super().__init__()
        self._p = plugin

    def after_hooked_method(self, param):
        p = self._p
        if not p._bd_on:
            return
        bd = p._marks.bd
        if not bd:
            return
        try:
            cell = param.thisObject
            mo = cell.getMessageObject()
            if mo is None:
                return
            v = bd.get(mo.getId())
            if v is None:
                return
            acc, did = mo.currentAccount, mo.getDialogId()
            for a, d in v:
                if a == acc and d == did:
                    break
            else:
                return
            # 点开后 / 揭开动画中 / 刚打标记还没重新布局（forceUpdate 未被 cell 清零）都不画
            if mo.isMediaSpoilersRevealed or mo.forceUpdate:
                return
            f = p._bd_rev
            if f is not None and f.getFloat(cell) != 0.0:
                return
            img = cell.getPhotoImage()
            r = int(img.getImageX2()) - p._bd_m
            t = int(img.getImageY()) + p._bd_m
            s = p._bd_sz
            cv = param.args[0]
            bg = p._bd_bg
            bg.setBounds(r - s, t, r, t + s)
            bg.draw(cv)
            x, y, w, h = p._bd_box
            ic = p._bd_ic
            ic.setBounds(r - s + x, t + y, r - s + x + w, t + y + h)
            ic.draw(cv)
        except Exception as e:
            p._bd_error(e)


class _Hook(MethodHook):
    """四处 before-hook 共用：kind = bind / edit / retry / send。回调异常由插件统一处理（切回回退模式）。"""

    def __init__(self, plugin, kind):
        super().__init__()
        self._p = plugin
        self._kind = kind

    def before_hooked_method(self, param):
        p = self._p
        if not getattr(p, "_alive", False) or getattr(p, "_hook_dead", False):
            return
        try:
            if self._kind == "bind":
                p._on_bind(param)
            elif self._kind == "send":
                p._on_send(param)
            elif self._kind == "edit":
                p._on_edit(param)
            else:
                p._on_retry(param)
        except Exception as e:
            p._hook_error(self._kind, e)


class VisualPrivacyPlugin(BasePlugin):

    # ============================================================ settings access（生成设置页期间短缓存，同翻译插件）

    _MEMO_TYPES = (bool, int, float, str, type(None))

    def get_setting(self, key, default=None):
        m = getattr(self, "_memo", None)
        if m is None or not isinstance(default, self._MEMO_TYPES):
            return super().get_setting(key, default)
        if time.time() > self._memo_until:
            self._memo = None
            return super().get_setting(key, default)
        mk = (key, type(default), default)
        if mk not in m:
            m[mk] = super().get_setting(key, default)
        return m[mk]

    def set_setting(self, key, value, reload_settings=False):
        self._memo = None
        self._cfg_reset()
        if key == "ui_lang":
            self._ui_lang = None
        return super().set_setting(key, value, reload_settings)

    # 热路径（每次 cell 绑定）读的开关放进内存缓存：插件自己写设置、开关回调、范围变化时清空，最多 5 秒过期
    def _cfg(self, key, default):
        c = self.__dict__.get("_cc")
        now = time.time()
        if c is None or now - self.__dict__.get("_cc_t", 0) > 5.0:
            c = self._cc = {}
            self._cc_t = now
        if key not in c:
            c[key] = self.get_setting(key, default)
        return c[key]

    def _cfg_reset(self):
        self._cc = None

    # ============================================================ lifecycle

    def on_plugin_load(self):
        self._alive = True
        self._t0 = time.time()
        self._memo = None
        self._memo_until = 0.0
        self._ui_lang = None
        self._cc = None
        self._exteraless = hasattr(self, "_exteraless_bridge_available")
        self._lock = threading.RLock()          # 标记表：Hook 回调（UI 线程 / 发送线程）和设置回调都会动
        self._persist_lock = threading.Lock()
        self._persist_pending = False
        self._persist_timer = None
        self._timers = []
        self._repairs = []
        self._menu_id = None
        self._hooks = []                        # [(kind, unhook)]
        self._hook_dead = False                 # 回调出错 / 装不上：本次会话改用回退模式
        self._hook_fail = ""                    # 出错的位置（给设置页提示和日志）
        self._mode = "none"                     # hooks / fallback / none
        self._observer = None
        self._accounts = []
        self._marks = _MarkTable()              # "acc:did:mid" -> MessageObject（当前由插件加着遮罩）+ 小锁索引
        self._bd_on = False                     # 小锁：Hook 已装、图标已备好（热路径只看这一项）
        self._bd_hook = None
        self._bd_dead = False                   # 小锁：装不上 / 回调出错，本次会话关闭（用户重新打开开关时再试）
        self._bd_state = "off"                  # on / off / failed（报告用）
        self._bd_rev = None                     # ChatMessageCell.mediaSpoilerRevealProgress（反射，取不到就不判断）
        self._bd_icon = "-"
        self._hold = {}                         # "acc:did:mid" -> 截止时间（编辑 / 重发后暂停重新打码）
        self._recov = {}                        # "acc:did:mid" -> MessageObject.hashCode（已重新遮住过的实例）
        self._scope_cache = {}                  # "acc:did" -> (ts, 类别, 附加信息)
        self._show_all = {}                     # "acc:did" -> (截止时间, fragment)
        self._seen = {}                         # 日志去重
        self._ssd = False                       # 检测到客户端「直接显示剧透」
        self._stats = {"marked": 0, "unmarked": 0, "recovered": 0, "edit_restore": 0, "retry_restore": 0, "send_restore": 0}
        try:
            salt = self.get_setting(_ANON_KEY, "") or ""
        except Exception:
            salt = ""
        if not isinstance(salt, str) or not re.fullmatch(r"[0-9a-f]{16,128}", salt):
            salt = os.urandom(16).hex()
            try:
                self.set_setting(_ANON_KEY, salt)
            except Exception:
                pass
        self._salt = salt.encode()
        self._anon_cache = {}
        self._pkeys_dirty = False
        self._fsrc_dirty = False
        self._rec_dirty = False
        self._logs = self._load(_LOG_KEY, [], _ld_lines)
        self._pkeys = self._load(_MARK_KEY, [], _ld_marks)   # 持久化的「插件加过遮罩」key（读到坏项时 _load 置脏）
        self._vex = self._load(_EXC_KEY, {}, _ld_exc)        # 指定对话不打码
        self._vfw = self._load(_FWD_KEY, {}, _ld_exc)        # 收藏夹：转发自这些来源的不打码
        self._fsrc = self._load(_FSRC_KEY, [], _ld_fsrc)     # 收藏夹里出现过的转发来源
        self._rec_pending = False
        self._rec_timer = None
        self._rec_name_t = {}                   # "acc:did" -> 上次读对话名的时间（内存）
        self._name_c = {}                       # "acc:peer" -> (名字, 读取时间)：明细页发送者名缓存（内存）
        self._rec = self._load(_REC_KEY, {}, _ld_rec)        # 打码记录（按对话汇总条数 + 每条被遮住消息的类型、发送者、时间）
        if self._rec_dirty:
            self._rec_schedule()
        self._dlg_idx = None                    # (建立时间, {分类: [(key, 标题, 用户名, acc, did, 类型)]}, {来源 key: (标题, 用户名)})
        self._dlg_building = False
        self._idx_wanted = False                # 设置页要过索引但当时还没有：建好后刷新一次
        self._idx_n = 0                         # 上次采用的索引扫到的对话数（缩水保护用）
        self._idx_rej = 0                       # 连续因缩水保留旧索引的次数
        self._q = {}                            # 搜索框键 -> (搜索词, 输入时所在的子页 fragment)，只在内存
        self._q_dirty = set()                   # Nagram XF 的 Input 自己写了设置：清搜索时一并抹掉
        self._tip_keep = None                   # 例外建议：从无到有时所在的设置页 fragment，页面还开着时先不撤
        restored = len(self._logs)
        self._lang_last = self._lang()          # [SET] 日志里界面语言的旧值
        self._log("INFO", "=" * 20 + " session start " + "=" * 20)
        self._log("INFO", f"plugin loaded id={__id__} v{__version__} {self._env()}")
        self._tb = {}                           # 类型 -> (过期时间, 时间界限)：每分钟最多算一次
        self._vt_load()
        self._scope_migrate()
        self._log("INFO", f"settings {self._settings_snapshot()}")
        self._log("INFO", f"restored marks={len(self._pkeys)} log_lines={restored}")
        if self._repairs:
            self._log("WARN", "stored data repaired on load", steps=[("dropped", r) for r in self._repairs])
        self._add_menu()
        run_on_ui_thread(self._start)
        # 对话列表通常几秒后才加载完：之后在后台先建好例外页要用的索引，打开设置时不用现扫
        self._later(8.0, self._dialog_index_async)

    def _load(self, key, default, fn):
        try:
            v = self.get_setting(key, default)
        except Exception:
            v = default
        try:
            out, bad = fn(v)
        except Exception:
            out, bad = fn(default)[0], 1
        if bad:
            self._repairs.append(f"{key}={bad}")
            if key == _LOG_KEY:
                self._logs_dirty = True
            elif key == _MARK_KEY:
                self._pkeys_dirty = True
            elif key == _FSRC_KEY:
                self._fsrc_dirty = True
            elif key == _REC_KEY:
                self._rec_dirty = True
        return out

    def _start(self):
        if not self._alive:
            return
        self._apply_mode("load")
        self._reapply("load")
        self._bd_apply("load")

    def on_plugin_unload(self):
        self._log("INFO", "plugin unloading", mod="SYS")
        self._alive = False
        for t in [self._persist_timer, self._rec_timer] + list(self._timers):
            try:
                if t is not None:
                    t.cancel()
            except Exception:
                pass
        self._timers = []
        self._bd_remove("unload")
        self._remove_hooks("unload")
        self._unregister_fallback()
        self._undo_all("unload")
        if self._menu_id:
            try:
                self.remove_menu_item(self._menu_id)
            except Exception:
                pass
            self._menu_id = None
        self._persist_now(final=True)
        self._rec_flush(final=True)

    def _later(self, sec, fn):
        """后台定时器，到点后在 UI 线程执行 fn；卸载时统一取消。"""
        def go():
            try:
                self._timers.remove(t)
            except Exception:
                pass
            if self._alive:
                run_on_ui_thread(fn)
        t = threading.Timer(sec, go)
        t.daemon = True
        self._timers.append(t)
        t.start()
        return t

    # ============================================================ settings helpers

    def _on(self):
        return bool(self._cfg("enabled", True))

    def _lang(self):
        if self._ui_lang is None:
            try:
                i = int(self.get_setting("ui_lang", 0))
            except Exception:
                i = 0
            self._ui_lang = _LANG_CODES[i] if 0 <= i < len(_LANG_CODES) else "zh"
        return self._ui_lang

    def _t(self, key, **kw):
        s = _T.get(self._lang(), _T["zh"]).get(key) or _T["zh"].get(key, key)
        return s.format(**kw) if kw else s

    def _settings_snapshot(self):
        keys = (("enabled", True), ("rec_on", True), ("use_hooks", True), ("recover_revealed", False), ("badge_on", True),
                ("ui_lang", 0))
        return (" ".join(f"{k}={self.get_setting(k, d)}" for k, d in keys) + f" scope={self._scope_snap()}"
                f" exc_dialogs={len(self._vex)} exc_forward={len(self._vfw)} saved_sources={len(self._fsrc)}"
                f" records={len(self._rec)}")

    # ============================================================ 生效范围（0.1.3：按类型细分，每个类型一个子页）
    # 每个类型：类型开关 vs_<类型>；发送者开关（私聊沿用 vs_noncontacts / vs_contacts / vs_own，
    # 私密聊天 / 群组 / 频道 / 机器人为 vs_<类型>_peer / vs_<类型>_own，收藏夹没有）；
    # 时间范围 vt_<类型>_mode（0 不限 / 1 年 / 2 月 / 3 天 / 4 小时 / 5 精确）+ vt_<类型>_y|m|d|h|from|to（字符串）。
    # 数据键 = 控件键。时间值的「最后一次合法值」放在内存 _vt（客户端先写设置再回调，拒绝时用它写回）。

    _SCOPE_ROWS = ("saved", "private", "secret", "groups", "channels", "bots")
    _SCOPE_SND = {"saved": (), "private": ("noncontacts", "contacts", "own"), "secret": ("peer", "own"),
                  "groups": ("peer", "own"), "channels": ("peer", "own"), "bots": ("peer", "own")}
    _SCOPE_DEF = {"saved": True, "private": True, "secret": True, "groups": False, "channels": False, "bots": False}
    _SND_DEF = {"noncontacts": True, "contacts": False, "own": False, "peer": True}
    _SCOPE_IC = {"saved": "msg_saved", "private": "msg_contacts", "secret": "msg_secret", "groups": "msg_groups",
                 "channels": "msg_channel", "bots": "msg_bot"}
    _SCOPE_LBL = {"noncontacts": "sc_noncontacts", "contacts": "sc_contacts", "own": "sc_own"}
    _OLD_PRIVATE = ("noncontacts", "contacts", "own")   # 0.1.2 私聊子项（键沿用）
    _TM_UNITS = (None, "y", "m", "d", "h", "ex")
    _TM_NAMES = ("any", "years", "months", "days", "hours", "exact")
    _TM_RANGE = {"y": (1, 5), "m": (1, 12), "d": (1, 30), "h": (1, 24)}
    _TM_DEF = {"y": "1", "m": "1", "d": "7", "h": "24", "from": "", "to": ""}
    _TB_TTL = 60.0                                     # 时间界限缓存秒数（热路径不每条消息调 Java Calendar）

    def _scope_key(self, t):
        return "vs_" + t

    def _snd_key(self, t, s):
        return "vs_" + s if t == "private" else f"vs_{t}_{s}"

    def _type_on(self, t):
        return bool(self._cfg("vs_" + t, self._SCOPE_DEF.get(t, False)))

    def _snd_on(self, t, s):
        return bool(self._cfg(self._snd_key(t, s), self._SND_DEF.get(s, False)))

    def _scope_switch_keys(self, t=None, own=True):
        """类型开关 + 发送者开关的 (键, 默认值)。own=False 时不含「我发出」（vs_own / vs_<类型>_own）：
        「部分开启 n/m」和「点按全部开启」都只数、只开这些（0.1.4）。"""
        out = []
        for r in (t,) if t else self._SCOPE_ROWS:
            out.append((self._scope_key(r), self._SCOPE_DEF[r]))
            out += [(self._snd_key(r, s), self._SND_DEF[s]) for s in self._SCOPE_SND[r] if own or s != "own"]
        return out

    def _scope_migrate(self):
        """0.1.2 → 0.1.3：私聊多了类型开关 vs_private = 旧三个子项任一开启（子项键沿用，行为不变）；
        其它类型的类型开关沿用 vs_<类型>；新的发送者键、时间范围用默认值（对方开、我关、不限）。"""
        try:
            if self.get_setting("vs_private", None) is not None:
                return
            old = [self.get_setting("vs_" + s, None) for s in self._OLD_PRIVATE]
            v = any(bool(o if o is not None else self._SND_DEF[s]) for o, s in zip(old, self._OLD_PRIVATE))
            self.set_setting("vs_private", v)
            prior = any(o is not None for o in old) or self.get_setting("vs_m_private", None) is not None or \
                any(self.get_setting("vs_" + r, None) is not None for r in self._SCOPE_ROWS if r != "private")
            if prior:
                self._log("INFO", f"MIGRATE scope 0.1.2 -> 0.1.3: vs_private={v} (any of vs_noncontacts/vs_contacts/vs_own); "
                                  "type keys vs_saved/vs_secret/vs_groups/vs_channels/vs_bots kept; new sender keys "
                                  "vs_<type>_peer=True vs_<type>_own=False; time ranges vt_*=any", mod="SET")
        except Exception as e:
            self._err("scope_migrate", e, mod="SET")

    # ---------------------------------------------------------------- 时间范围：值、校验

    def _vt_key(self, t, u):
        return f"vt_{t}_{'mode' if u == 'mode' else u}"

    def _vt_load(self):
        """加载时读一次全部时间设置（坏值换成默认），之后界面和热路径只读内存 _vt。"""
        self._vt = {}
        for t in self._SCOPE_ROWS:
            try:
                m = int(self.get_setting(self._vt_key(t, "mode"), 0))
            except Exception:
                m = 0
            self._vt[(t, "mode")] = m if 0 <= m < len(self._TM_UNITS) else 0
            for u, d in self._TM_DEF.items():
                try:
                    raw = self.get_setting(self._vt_key(t, u), d)
                except Exception:
                    raw = d
                ok, norm, _e = self._tm_check(u, raw if isinstance(raw, str) else str(raw))
                self._vt[(t, u)] = norm if ok else d
            a, b = self._vt[(t, "from")], self._vt[(t, "to")]
            if a and b and a > b:
                self._vt[(t, "from")] = self._vt[(t, "to")] = ""

    def _tm_mode(self, t):
        return self._vt.get((t, "mode"), 0)

    def _tm_val(self, t, u):
        return self._vt.get((t, u), self._TM_DEF[u])

    @classmethod
    def _tm_check(cls, u, raw):
        """(合法, 规范化后的值, 错误键)。只接受半角数字；N 类必须在范围内；精确时间 12 位 yyyyMMddHHmm 或空。"""
        s = str(raw if raw is not None else "").strip(" \t\r\n")
        if u in cls._TM_RANGE:
            lo, hi = cls._TM_RANGE[u]
            if not re.fullmatch(r"[0-9]{1,6}", s) or not lo <= int(s) <= hi:
                return False, None, "err_int"
            return True, str(int(s)), None
        if s == "":
            return True, "", None
        if not re.fullmatch(r"[0-9]{12}", s):
            return False, None, "err_dt"
        y, mo, d, hh, mm = int(s[:4]), int(s[4:6]), int(s[6:8]), int(s[8:10]), int(s[10:12])
        if not (1970 <= y <= 2100 and 1 <= mo <= 12 and hh <= 23 and mm <= 59):
            return False, None, "err_dt"
        dim = (31, 29 if (y % 4 == 0 and y % 100 != 0) or y % 400 == 0 else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)[mo - 1]
        if not 1 <= d <= dim:
            return False, None, "err_dt"
        return True, s, None

    # ---------------------------------------------------------------- 时间范围：界限（缓存 60 秒）

    def _tbounds(self, t):
        """(下限秒或 None, 上限秒或 None) 或 None（不限）。热路径：只查内存，60 秒内最多算一次（才会调 Java Calendar）。"""
        tb = self._tb
        now = time.time()
        hit = tb.get(t)
        if hit is not None and now < hit[0]:
            return hit[1]
        b = self._tb_calc(t, now)
        tb[t] = (now + self._TB_TTL, b)
        return b

    def _tb_calc(self, t, now):
        m = self._tm_mode(t)
        u = self._TM_UNITS[m] if 0 <= m < len(self._TM_UNITS) else None
        if u is None:
            return None
        try:
            if u == "ex":
                a, b = self._tm_val(t, "from"), self._tm_val(t, "to")
                if not a and not b:
                    return None
                return (self._dt_sec(a) if a else None, self._dt_sec(b) + 59 if b else None)
            n = int(self._tm_val(t, u))
            if u == "h":
                return (int(now) - n * 3600, None)
            Cal = self._cls("java.util.Calendar")
            c = Cal.getInstance()
            c.add({"y": Cal.YEAR, "m": Cal.MONTH, "d": Cal.DAY_OF_MONTH}[u], -n)
            return (int(c.getTimeInMillis()) // 1000, None)
        except Exception as e:
            self._err(f"time_bounds({t})", e, mod="SET")
            return None   # 算不出来：不按时间放行（照常打码）

    def _dt_sec(self, s):
        """yyyyMMddHHmm（客户端默认时区）→ 秒。用 Java Calendar + TimeZone.getDefault()，不用 python time 的时区。"""
        Cal = self._cls("java.util.Calendar")
        c = Cal.getInstance(self._cls("java.util.TimeZone").getDefault())
        c.clear()
        c.set(int(s[:4]), int(s[4:6]) - 1, int(s[6:8]), int(s[8:10]), int(s[10:12]), 0)
        return int(c.getTimeInMillis()) // 1000

    @staticmethod
    def _in_bounds(b, date):
        if not b or not date or date <= 0:
            return True   # 读不到消息时间：不按时间放行
        lo, hi = b
        return (lo is None or date >= lo) and (hi is None or date <= hi)

    # ---------------------------------------------------------------- 摘要

    def _scope_lbl(self, c):
        return self._t(self._SCOPE_LBL.get(c, c))

    def _snd_lbl(self, t, s):
        return self._t(self._SCOPE_LBL[s]) if t == "private" else self._t("snd_" + s)

    def _dt_log(self, s):
        """日志里的时间值：空 → '-'，12 位 → 2026-01-01T00:00（避免被 _scrub 当成长 id）。"""
        return "-" if not s else f"{s[:4]}-{s[4:6]}-{s[6:8]}T{s[8:10]}:{s[10:12]}" if len(s) == 12 else s

    def _dt_disp(self, s):
        return f"{s[:4]}-{s[4:6]}-{s[6:8]} {s[8:10]}:{s[10:12]}" if s else "…"

    def _tm_summary(self, t):
        m = self._tm_mode(t)
        u = self._TM_UNITS[m]
        if u is None:
            return self._t("tz_any")
        if u == "ex":
            a, b = self._tm_val(t, "from"), self._tm_val(t, "to")
            if not a and not b:
                return self._t("tz_any")
            return self._t("tz_ex", a=self._dt_disp(a), b=self._dt_disp(b))
        return self._t("tz_" + u, n=self._tm_val(t, u))

    def _snd_summary(self, t):
        subs = self._SCOPE_SND[t]
        on = [s for s in subs if self._snd_on(t, s)]
        if len(on) == len(subs):
            return self._t("ss_all")
        if not on:
            return self._t("ss_none")
        sep = self._t("scope_sep")
        return sep.join(self._t("ss_" + s) for s in on)

    def _type_summary(self, t):
        """类型行副标题：关 / 开·对方·不限。"""
        if not self._type_on(t):
            return self._t("sm_off")
        sep = " " + self._t("sm_sep") + " "
        parts = [self._t("sm_on")] + ([self._snd_summary(t)] if self._SCOPE_SND[t] else []) + [self._tm_summary(t)]
        return sep.join(parts)

    def _scope_summary(self):
        """主设置页「生效范围」副标题：开启的类型，发送者不全开 / 时间有限制时括号说明。"""
        sep = self._t("scope_sep")
        out = []
        for t in self._SCOPE_ROWS:
            if not self._type_on(t):
                continue
            ex = []
            subs = self._SCOPE_SND[t]
            if subs and sum(self._snd_on(t, s) for s in subs) < len(subs):
                ex.append(self._snd_summary(t))
            if self._tm_mode(t):
                ex.append(self._tm_summary(t))
            lbl = self._scope_lbl(t)
            if ex:
                inner = (" " + self._t("sm_sep") + " ").join(ex)
                lbl += ("（%s）" if sep == "、" else " (%s)") % inner
            out.append(lbl)
        return sep.join(out) or self._t("scope_none")

    def _scope_snap(self):
        """设置快照（报告 / 日志）：saved:on/any private:on[noncontacts]/any groups:off[peer]/d7 secret:on[peer]/exact(…-…)。"""
        out = []
        for t in self._SCOPE_ROWS:
            s = f"{t}:{'on' if self._type_on(t) else 'off'}"
            if self._SCOPE_SND[t]:
                s += "[" + (",".join(x for x in self._SCOPE_SND[t] if self._snd_on(t, x)) or "-") + "]"
            u = self._TM_UNITS[self._tm_mode(t)]
            s += "/" + ("any" if u is None else f"exact({self._tm_val(t, 'from')}-{self._tm_val(t, 'to')})" if u == "ex"
                        else f"{u}{self._tm_val(t, u)}")
            out.append(s)
        return " ".join(out)

    def _scope_count(self, t=None):
        ks = self._scope_switch_keys(t, own=False)
        return sum(1 for k, d in ks if bool(self._cfg(k, d))), len(ks)

    # ---------------------------------------------------------------- 回调

    def _scope_all_on(self, t=None):
        """「点按全部开启」：只开类型开关和发送者开关，不含「我发出」，不动时间范围。t=None 为全部类型。"""
        n, m = self._scope_count(t)
        ks = [k for k, _d in self._scope_switch_keys(t, own=False)]
        for k in ks:
            self.set_setting(k, True)
        self._set_log("vs_*" if t is None else f"vs_{t}*", f"partial({n}/{m})", True, "keys=" + ",".join(ks))
        self._scope_changed()
        self._ui_refresh("scope_tap")

    def _scope_changed(self, *a):
        self._scope_cache = {}
        self._tb = {}
        self._cfg_reset()
        run_on_ui_thread(lambda: self._reapply("scope"))

    def _tm_mode_cb(self, t):
        def cb(value=None, *a):
            try:
                v = int(value)
            except Exception:
                v = 0
            if not 0 <= v < len(self._TM_UNITS):
                v = 0
            old = self._tm_mode(t)
            self._vt[(t, "mode")] = v
            self._set_log(self._vt_key(t, "mode"), self._TM_NAMES[old], self._TM_NAMES[v])
            self._scope_changed()
            self._ui_refresh("time_mode")   # 两个 SDK 都重建：换出这个模式的输入框
        return cb

    def _tm_input_cb(self, t, u):
        def cb(value=None, *a):
            key = self._vt_key(t, u)
            old = self._tm_val(t, u)
            ok, norm, err = self._tm_check(u, value)
            if ok and u in ("from", "to") and norm:
                other = self._tm_val(t, "to" if u == "from" else "from")
                if other and ((u == "from" and norm > other) or (u == "to" and norm < other)):
                    ok, err = False, "err_order"
            if not ok:
                raw = str(value if value is not None else "").strip()
                shown = raw if re.fullmatch(r"[0-9]{1,5}", raw) else self._dt_log(raw) if re.fullmatch(r"[0-9]{12}", raw) \
                    else f"len={len(raw)}"   # 不记任意文字；12 位数字写成日期（否则会被 _scrub 当成 id 匿名化）
                self.set_setting(key, old, reload_settings=True)   # 客户端已写入新值：写回旧值并刷新
                self._set_log(key, self._dt_log(old), "rejected", f"input={shown} reason={err[4:]}")
                lo, hi = self._TM_RANGE.get(u, (0, 0))
                msg = self._t(err, lo=lo, hi=hi, old=old or self._t("tz_any"))
                run_on_ui_thread(lambda: self._show_alert(self._t("err_title"), msg, [("pos", self._t("ok"), lambda: None)]))
                return
            self._vt[(t, u)] = norm
            if norm != value:
                self.set_setting(key, norm)   # 去掉空格 / 前导零后写回规范值
            if norm == old:
                self._ui_refresh("time_value")
                return
            self._set_log(key, self._dt_log(old), self._dt_log(norm))
            self._scope_changed()
            self._ui_refresh("time_value")
        return cb

    # ---------------------------------------------------------------- 页面

    def _scope_part_row(self, t=None):
        n, m = self._scope_count(t)
        if n >= m:
            return []
        return [Text(text=self._t("sc_part", n=n, m=m) if n else self._t("sc_alloff", m=m), subtext=self._t("sc_tap"),
                     icon="msg_select", accent=True, on_click=lambda *a: self._scope_all_on(t))]

    def _scope_page(self):
        """主页：（部分开启 n/m，点按全部开启）→ 每个类型一行，点按进入子页；副标题是这个类型的摘要。"""
        t = self._t
        items = [Divider(text=t("scope_intro"))] + self._scope_part_row()
        for r in self._SCOPE_ROWS:
            items.append(Text(text=self._scope_lbl(r), subtext=self._type_summary(r), icon=self._SCOPE_IC[r],
                              create_sub_fragment=(lambda x: lambda: self._type_page(x))(r)))
        return items

    def _type_page(self, r):
        """类型子页：（部分开启）→ 本类型开关 → 发送者开关 → 时间范围（单选 + 当前模式的输入框）。"""
        t = self._t
        ic = self._SCOPE_IC[r]
        k = self._scope_key(r)
        items = self._scope_part_row(r) if self._SCOPE_SND[r] else []
        items.append(Switch(key=k, text=t("tp_on"), default=self._SCOPE_DEF[r], subtext=t("tp_on_sub"), icon=ic,
                            on_change=self._switch_cb(k, pre=lambda v: self._scope_changed())))
        if self._SCOPE_SND[r]:
            items += [Divider(), Header(text=t("h_sender"))]
            for s in self._SCOPE_SND[r]:
                sk = self._snd_key(r, s)
                items.append(Switch(key=sk, text=self._snd_lbl(r, s), default=self._SND_DEF[s],
                                    on_change=self._switch_cb(sk, pre=lambda v: self._scope_changed())))
        mk = self._vt_key(r, "mode")
        items += [Divider(), Header(text=t("h_time")),
                  Selector(key=mk, text=t("tm_mode"), default=0, items=[t(f"tm_{i}") for i in range(6)], icon="msg_recent",
                           on_change=self._tm_mode_cb(r))]
        u = self._TM_UNITS[self._tm_mode(r)]
        if u in self._TM_RANGE:
            lo, hi = self._TM_RANGE[u]
            items.append(Input(key=self._vt_key(r, u), text=t("tm_n_" + u), default=self._TM_DEF[u],
                               subtext=t("tm_n_sub", lo=lo, hi=hi), icon="msg_edit", on_change=self._tm_input_cb(r, u)))
        elif u == "ex":
            for e in ("from", "to"):
                items.append(Input(key=self._vt_key(r, e), text=t("tm_" + e), default="", subtext=t("tm_dt_sub"),
                                   icon="msg_edit", on_change=self._tm_input_cb(r, e)))
        items.append(Divider(text=t("tm_intro")))
        return items

    # ============================================================ 判断：对话类别、媒体类型、是否打码

    def _cls(self, name):
        c = self.__dict__.setdefault("_cls_cache", {})
        if name not in c:
            c[name] = jclass(name)
        return c[name]

    def _key(self, mo):
        try:
            mid = int(mo.getId())
            if mid <= 0:
                return None   # 本地发送中的消息（负 id）：不打码，避免写进发送流程
            return f"{int(mo.currentAccount)}:{int(mo.getDialogId())}:{mid}"
        except Exception:
            return None

    def _dialog_class(self, acc, did):
        """对话类别（缓存 30 秒）：saved / secret / bot / contact / noncontact / group / channel / unknown。"""
        ck = f"{acc}:{did}"
        now = time.time()
        hit = self._scope_cache.get(ck)
        if hit is not None and now - hit[0] < _SCOPE_CACHE_TTL:
            return hit[1], hit[2]
        cls, extra = self._dialog_class_raw(acc, did)
        if cls != "unknown":
            self._scope_cache[ck] = (now, cls, extra)
            _trim(self._scope_cache, _SCOPE_CACHE_LIMIT)
        return cls, extra

    def _dialog_class_raw(self, acc, did):
        uid = int(self._cls("org.telegram.messenger.UserConfig").getInstance(acc).getClientUserId())
        if did == uid:
            return "saved", None
        mc = get_messages_controller(acc)
        DialogObject = self._cls("org.telegram.messenger.DialogObject")
        if DialogObject.isEncryptedDialog(did):
            peer = 0
            try:   # 私密聊天对端（以后做例外时按对端用户匹配）
                enc = mc.getEncryptedChat(int(DialogObject.getEncryptedChatId(did)))
                peer = int(getattr(enc, "user_id", 0) or 0) if enc is not None else 0
            except Exception:
                pass
            return "secret", peer
        if did > 0:
            user = mc.getUser(did)
            if user is not None and bool(getattr(user, "bot", False)):
                return "bot", None
            contact = bool(getattr(user, "contact", False)) if user is not None else False
            return ("contact" if contact else "noncontact"), None
        chat = mc.getChat(-did)
        if chat is None:
            return "unknown", None
        if self._cls("org.telegram.messenger.ChatObject").isChannelAndNotMegaGroup(chat):
            return "channel", None
        return "group", None

    def _scope_item(self, mo):
        """(类型, 发送者, 对话类别)。类型 None 表示认不出（不处理）。发送者：私聊 noncontacts / contacts / own，
        私密聊天 / 群组 / 频道 / 机器人 peer / own（按 isOut），收藏夹 None（不区分发送者）。"""
        acc, did = int(mo.currentAccount), int(mo.getDialogId())
        cls, _extra = self._dialog_class(acc, did)
        if cls in ("contact", "noncontact"):
            if bool(mo.isOut()):
                return "private", "own", cls
            return "private", ("contacts" if cls == "contact" else "noncontacts"), cls
        if cls == "saved":
            return "saved", None, cls
        t = {"secret": "secret", "bot": "bots", "group": "groups", "channel": "channels"}.get(cls)
        return t, (("own" if bool(mo.isOut()) else "peer") if t else None), cls

    def _media_kind(self, mo):
        """(类型, 不处理的原因)：只处理 photo / video / gif。"""
        owner = getattr(mo, "messageOwner", None)
        media = getattr(owner, "media", None) if owner is not None else None
        if media is None:
            return None, "no_media"
        try:
            cn = str(media.getClass().getSimpleName())
        except Exception:
            cn = type(media).__name__
        if "WebPage" in cn:
            return None, "webpage"
        if bool(getattr(mo, "isRepostPreview", False)):
            return None, "repost_preview"
        if bool(mo.needDrawBluredPreview()):
            return None, "blurred_preview"
        if bool(mo.isSticker()) or bool(mo.isAnimatedSticker()):
            return None, "sticker"
        if bool(mo.isRoundVideo()):
            return None, "round_video"
        if bool(mo.isGif()):
            return "gif", None
        if bool(mo.isVideo()):
            return "video", None
        if bool(mo.isPhoto()):
            return "photo", None
        return None, "other"

    def _fwd_peers(self, mo):
        """收藏夹消息的转发来源：fwd_from.from_id 和 fwd_from.saved_from_peer（去重，可能为空）。"""
        try:
            fwd = getattr(mo.messageOwner, "fwd_from", None)
        except Exception:
            return ()
        if fwd is None:
            return ()
        out = []
        for peer in (getattr(fwd, "from_id", None), getattr(fwd, "saved_from_peer", None)):
            pid = _peer_id(peer)
            if pid and pid not in out:
                out.append(pid)
        return out

    def _note_src(self, acc, peers):
        """处理收藏夹媒体时顺手记下转发来源（给收藏夹例外子页列出）。在 _lock 内调用。"""
        for pid in peers:
            k = f"{acc}:{pid}"
            if k in self._fsrc:
                continue
            self._fsrc[k] = 1
            _cap(self._fsrc, _FSRC_LIMIT)
            self._fsrc_dirty = True
            self._log_once(f"src:{k}", "DEBUG", f"SAVED forward source noted acc={acc} id={pid} total={len(self._fsrc)}",
                           mod="EXC")
            self._schedule_persist()

    def _is_exception(self, acc, did, mo=None, item=None):
        """命中例外返回原因，否则 None。指定对话按 acc:did；收藏夹按转发来源 acc:peer。"""
        if self._vex and f"{acc}:{did}" in self._vex:
            return "exception_dialog"
        if item == "saved" and mo is not None:
            peers = self._fwd_peers(mo)
            if peers:
                self._note_src(acc, peers)
                if self._vfw:
                    for pid in peers:
                        if f"{acc}:{pid}" in self._vfw:
                            return "exception_forward"
        return None

    def _show_all_on(self, acc, did):
        e = self._show_all.get(f"{acc}:{did}")
        if e is None:
            return False
        until, frag = e
        if time.time() > until or (frag is not None and self._frag_gone(frag)):
            self._show_all.pop(f"{acc}:{did}", None)
            self._log("INFO", f"SHOW_ALL ended {self._where(acc, did)} "
                              f"reason={'timeout' if time.time() > until else 'left_chat'}", mod="MENU")
            return False
        return True

    def _should(self, mo):
        """(是否打码, 子项或原因)。"""
        if not self._on():
            return False, "disabled"
        item, snd, cls = self._scope_item(mo)
        if item is None:
            return False, f"unknown_dialog({cls})"
        if not self._type_on(item):
            return False, f"out_of_scope(item={self._scope_key(item)})"
        if snd is not None and not self._snd_on(item, snd):
            return False, f"out_of_scope(item={self._snd_key(item, snd)})"
        tb = self._tbounds(item)
        if tb is not None and not self._in_bounds(tb, int(getattr(mo.messageOwner, "date", 0) or 0)):
            return False, f"out_of_time(item={self._vt_key(item, 'mode')})"
        acc, did = int(mo.currentAccount), int(mo.getDialogId())
        exc = self._is_exception(acc, did, mo, item)
        if exc:
            return False, exc
        if self._show_all_on(acc, did):
            return False, "show_all"
        return True, item

    # ============================================================ 打标记 / 撤销

    def _apply(self, mo, via="hook"):
        """对一条消息做判断并打标记 / 撤销。返回 'mark' / 'unmark' / 'recover' / None。"""
        if mo is None or not self._alive:
            return None
        kind, _why = self._media_kind(mo)
        if kind is None:
            return None
        key = self._key(mo)
        if key is None:
            return None
        with self._lock:
            h = self._hold.get(key)
            if h is not None:
                if time.time() < h:
                    return None
                self._hold.pop(key, None)
            ok, item = self._should(mo)
            media = mo.messageOwner.media
            sp = bool(media.spoiler)
            ours = key in self._marks or key in self._pkeys
            if not ok:
                if ours and sp:
                    self._unmark(mo, media)
                    self._marks.pop(key, None)
                    self._stats["unmarked"] += 1
                    self._log_once(f"un:{item}:{key.rsplit(':', 1)[0]}", "DEBUG",
                                   f"UNMARK {self._where_mo(mo)} reason={item} via={via}", mod="MARK")
                    return "unmark"
                return None
            if sp and not ours:
                # 发送者本来就加了剧透：默认不动；recover_revealed 开启时，已点开的每个实例重新遮住一次
                if (self._cfg("recover_revealed", False) and bool(getattr(mo, "isMediaSpoilersRevealed", False))):
                    hc = self._hash(mo)
                    if self._recov.get(key) != hc:
                        mo.isMediaSpoilersRevealed = False
                        mo.forceUpdate = True
                        self._recov[key] = hc
                        _trim(self._recov, _RECOV_LIMIT)
                        self._stats["recovered"] += 1
                        self._log_once(f"rc:{key.rsplit(':', 1)[0]}", "DEBUG",
                                       f"RECOVER re-covered sender spoiler {self._where_mo(mo)} kind={kind} via={via}", mod="MARK")
                        return "recover"
                return None
            first = not sp
            if first:
                media.spoiler = True
                mo.forceUpdate = True
                self._stats["marked"] += 1
            self._marks.pop(key, None)
            self._marks[key] = mo
            _cap(self._marks, _MARK_LIMIT)
            if key not in self._pkeys:
                # 第一次给这条消息打标记（持久化的 key 里还没有）：记录计一次；重新绑定、恢复后再打都不计
                self._pkeys[key] = 1
                _cap(self._pkeys, _MARK_LIMIT)
                self._pkeys_dirty = True
                self._schedule_persist()
                if first and self._cfg("rec_on", True):
                    self._rec_add(key, mo, kind)
        if first:
            self._log_once(f"mk:{key.rsplit(':', 1)[0]}", "DEBUG",
                           f"MARK first media in dialog {self._where_mo(mo)} item={self._scope_key(item)} kind={kind} "
                           f"via={via}", mod="MARK")
            self._check_ssd(mo)
            return "mark"
        return None

    def _unmark(self, mo, media=None):
        try:
            (media if media is not None else mo.messageOwner.media).spoiler = False
            mo.forceUpdate = True
        except Exception as e:
            self._err("unmark", e, mod="MARK")

    def _hash(self, mo):
        try:
            return int(mo.hashCode())
        except Exception:
            return id(mo)

    def _check_ssd(self, mo):
        """客户端「直接显示剧透」检测：插件已置 spoiler=True、且不是阅后即焚预览，hasMediaSpoilers() 却是 False。"""
        try:
            if bool(mo.needDrawBluredPreview()):
                return
            has = bool(mo.hasMediaSpoilers())
        except Exception as e:
            self._err("ssd_check", e, mod="MARK")
            return
        if not has and not self._ssd:
            self._ssd = True
            self._log("WARN", "SSD client shows spoilers directly: hasMediaSpoilers() is false right after marking",
                      mod="MARK", steps=[("effect", "blur is not drawn; plugin has no visible effect"),
                                         ("hint", "settings page shows a tip")])
            self._ui_refresh("ssd")
        elif has and self._ssd:
            self._ssd = False
            self._log("INFO", "SSD spoilers are drawn again (client setting turned off)", mod="MARK")
            self._ui_refresh("ssd")

    def _reapply(self, why):
        """撤销所有现在不该打码的插件标记；回退模式下再给当前聊天页的消息打标记；最后刷新当前聊天页。在 UI 线程调用。"""
        n_un = 0
        n_mk = 0
        with self._lock:
            for key, mo in list(self._marks.items()):
                try:
                    ok, _r = self._should(mo) if self._alive else (False, "unload")
                except Exception as e:
                    self._err("reapply", e, mod="MARK")
                    ok = False
                if not ok:
                    self._unmark(mo)
                    self._marks.pop(key, None)
                    n_un += 1
        frag = self._chat_frag()
        if frag is not None and self._mode == "fallback" and self._alive:
            for mo in _jlist(getattr(frag, "messages", None)):
                try:
                    if self._apply(mo, via="fallback") == "mark":
                        n_mk += 1
                except Exception as e:
                    self._err("reapply_mark", e, mod="FB")
                    break
        self._stats["unmarked"] += n_un
        self._refresh_chat(frag)
        self._log("INFO", f"REAPPLY why={why} mode={self._mode} unmarked={n_un} marked_now={n_mk} "
                          f"active_marks={len(self._marks)} chat_open={'yes' if frag is not None else 'no'}", mod="MARK")

    def _undo_all(self, why):
        """撤销全部内存标记（字段立即改回），当前聊天页在 UI 线程刷新。持久化的 key 保留：已落库的下次加载时还能认出。"""
        with self._lock:
            items = list(self._marks.items())
            for _k, mo in items:
                self._unmark(mo)
            self._marks.clear()
        run_on_ui_thread(lambda: self._refresh_chat())
        self._log("INFO", f"UNDO_ALL why={why} unmarked={len(items)} kept_db_keys={len(self._pkeys)}", mod="MARK")

    def _chat_frag(self):
        try:
            f = get_last_fragment()
        except Exception:
            return None
        if f is None:
            return None
        try:
            if str(f.getClass().getName()).endswith(".ChatActivity"):
                return f
            return None
        except Exception:
            pass
        return f if hasattr(f, "updateVisibleRows") else None

    def _refresh_chat(self, frag=None):
        frag = frag if frag is not None else self._chat_frag()
        if frag is None:
            return
        try:
            frag.updateVisibleRows()
        except Exception as e:
            self._err("refresh_chat", e, mod="MARK")

    def _frag_gone(self, frag):
        """fragment 已销毁或不在栈里（BaseFragment.isFinished 公开字段在 onFragmentDestroy 里置真）。"""
        try:
            if bool(getattr(frag, "isFinished", False)):
                return True
            pl = frag.getParentLayout()
            if pl is None:
                return True
            return not bool(pl.getFragmentStack().contains(frag))
        except Exception:
            return True

    # ============================================================ Hook 回调

    def _on_bind(self, param):
        mo = param.args[0]
        if mo is not None:
            self._apply(mo, via="hook")

    def _release(self, mo, why):
        """编辑 / 重发前：插件加的遮罩先还原，并暂停这条消息重新打码 _HOLD_SEC 秒（等本地数据库写完）。返回是否还原了。"""
        key = self._key(mo)
        if key is None:
            return False
        with self._lock:
            if key not in self._marks and key not in self._pkeys:
                return False
            media = getattr(getattr(mo, "messageOwner", None), "media", None)
            if media is None or not bool(media.spoiler):
                self._marks.pop(key, None)
                return False
            self._unmark(mo, media)
            self._marks.pop(key, None)
            self._hold[key] = time.time() + _HOLD_SEC
            _trim(self._hold, 200)
        if self._bd_on:
            run_on_ui_thread(self._bd_inval)
        self._later(_HOLD_SEC + 0.2, lambda: self._refresh_chat())
        return True

    def _on_edit(self, param):
        args = param.args
        mo = args[0]
        if mo is None or not self._release(mo, "edit"):
            return
        self._stats["edit_restore"] += 1
        tid = self._tid("e")
        new_media = any(args[i] is not None for i in (2, 4, 5))   # photo / document / path：替换媒体
        steps = [("spoiler", "restored to false before edit")]
        passed = bool(args[9])
        if not new_media and passed:
            args[9] = False
            steps.append(("arg9", "hasMediaSpoilers true -> false (original value)"))
        elif new_media:
            steps.append(("arg9", f"kept {passed} (media replaced: value comes from the editor)"))
        else:
            steps.append(("arg9", "already false"))
        steps.append(("hold", f"re-mark paused {_HOLD_SEC:.0f}s"))
        self._log("INFO", f"EDIT_RESTORE {self._where_mo(mo)} retry={bool(args[8])}", mod="HOOK", tid=tid, steps=steps)

    def _on_retry(self, param):
        mo = param.args[0]
        if mo is None or not self._release(mo, "retry"):
            return
        self._stats["retry_restore"] += 1
        self._log("INFO", f"RETRY_RESTORE {self._where_mo(mo)}", mod="HOOK", tid=self._tid("r"),
                  steps=[("spoiler", "restored to false before resend"), ("hold", f"re-mark paused {_HOLD_SEC:.0f}s")])

    def _on_send(self, param):
        """sendMessage(SendMessageParams)：只管编辑重传（ChatActivityEnterView needResendWhenEdit 路径把被编辑的
        MessageObject 同时放进 replyToMsg 和 parentObject，hasMediaSpoilers 事先由它的 hasMediaSpoilers() 算好）。
        其余发送：replyToMsg 或 parentObject 为空就立即返回。"""
        sp = param.args[0]
        if sp is None:
            return
        rt = sp.replyToMsg
        if rt is None:
            return
        po = sp.parentObject
        if po is None:
            return
        if po is not rt:
            try:
                if not bool(rt.equals(po)):
                    return
            except Exception:
                return
        key = self._key(rt)
        if key is None or (key not in self._marks and key not in self._pkeys):
            return
        if not self._release(rt, "resend_edit"):
            return
        self._stats["send_restore"] = self._stats.get("send_restore", 0) + 1
        passed = bool(sp.hasMediaSpoilers)
        steps = [("spoiler", "restored to false before edit-resend")]
        if passed:
            sp.hasMediaSpoilers = False
            steps.append(("params", "hasMediaSpoilers true -> false (original value)"))
        else:
            steps.append(("params", "hasMediaSpoilers already false"))
        steps.append(("hold", f"re-mark paused {_HOLD_SEC:.0f}s"))
        self._log("INFO", f"SEND_RESTORE edit-resend {self._where_mo(rt)}", mod="HOOK", tid=self._tid("s"), steps=steps)

    def _hook_error(self, kind, e):
        """任一 Hook 回调出错：记日志，本次会话卸掉全部 Hook，改用回退模式。"""
        self._err(f"hook_{kind}", e, mod="HOOK")
        if self._hook_dead:
            return
        self._hook_dead = True
        self._hook_fail = kind
        self._log("WARN", f"HOOK callback failed kind={kind}; switching to fallback mode for this session", mod="HOOK")
        run_on_ui_thread(lambda: (self._apply_mode("hook_error"), self._reapply("hook_error"), self._ui_refresh("hook_error")))

    # ============================================================ 小锁标记（0.1.5）

    def _bd_apply(self, why):
        """按 badge_on 装 / 卸 drawBlurredPhoto after-hook，然后重绘当前聊天页可见的 cell。在 UI 线程调用。"""
        if self._alive and bool(self.get_setting("badge_on", True)) and not self._bd_dead:
            if self._bd_hook is None:
                self._bd_install(why)
        else:
            self._bd_remove(why)
        self._bd_inval()

    def _bd_install(self, why):
        try:
            cell = self._cls("org.telegram.ui.Cells.ChatMessageCell")
            try:   # 直接按签名取（1 次反射）；取不到再遍历
                ms = [self._jcls_of(cell).getDeclaredMethod("drawBlurredPhoto", self._cls("android.graphics.Canvas"))]
            except Exception:
                ms = self._find_methods(cell, "drawBlurredPhoto", 1, "Canvas")
            if not ms:
                raise RuntimeError("ChatMessageCell.drawBlurredPhoto(Canvas) not found")
            self._bd_make()
            self._bd_rev = self._bd_field(cell, "mediaSpoilerRevealProgress")
            try:
                ms[0].setAccessible(True)
            except Exception:
                pass
            h = self.hook_method(ms[0], _BadgeHook(self))
            if h is None:
                raise RuntimeError("hook_method returned None")
        except Exception as e:
            self._bd_dead, self._bd_on, self._bd_state = True, False, "failed"
            self._log("WARN", f"BADGE unavailable, lock badge off for this session ({type(e).__name__}: {e}); "
                              "blur and other hooks unaffected", mod="HOOK")
            return False
        self._bd_hook, self._bd_on, self._bd_state = h, True, "on"
        self._log("INFO", f"BADGE hook installed why={why} method=ChatMessageCell.drawBlurredPhoto(Canvas) after "
                          f"icon={self._bd_icon} reveal_field={'yes' if self._bd_rev is not None else 'no'}", mod="HOOK")
        return True

    def _bd_remove(self, why):
        self._bd_on = False
        h, self._bd_hook = self._bd_hook, None
        if self._bd_state == "on":
            self._bd_state = "off"
        if h is None:
            return
        try:
            self.unhook_method(h)
        except Exception as e:
            self._err("unhook_badge", e, mod="HOOK")
        self._log("INFO", f"BADGE hook removed why={why}", mod="HOOK")

    def _bd_error(self, e):
        """绘制回调出错：只关小锁（本次会话），遮罩和其它 Hook 照常。"""
        if self._bd_dead:
            return
        self._bd_dead, self._bd_on, self._bd_state = True, False, "failed"
        self._err("hook_badge", e, mod="HOOK")
        self._log("WARN", "BADGE draw callback failed; lock badge off for this session (blur unaffected)", mod="HOOK")
        run_on_ui_thread(lambda: (self._bd_remove("error"), self._bd_inval()))

    def _bd_make(self):
        """图标和底色只建一次：客户端自带的锁图标（找不到依次换），染白，放在半透明黑色圆上。"""
        if getattr(self, "_bd_ic", None) is not None:
            return
        ctx = self._cls("org.telegram.messenger.ApplicationLoader").applicationContext
        res, pkg = ctx.getResources(), ctx.getPackageName()
        icon = None
        for n in ("msg_mini_lock2", "ic_lock_white", "msg_secret"):
            rid = int(res.getIdentifier(n, "drawable", pkg) or 0)
            if rid:
                icon, self._bd_icon = res.getDrawable(rid).mutate(), n
                break
        if icon is None:
            raise RuntimeError("no lock icon resource")
        icon.setColorFilter(self._cls("android.graphics.PorterDuffColorFilter")(
            -1, self._cls("android.graphics.PorterDuff$Mode").SRC_IN))
        bg = self._cls("android.graphics.drawable.GradientDrawable")()
        bg.setShape(1)                 # OVAL
        bg.setColor(-2013265920)       # 0x88000000
        AU = self._cls("org.telegram.messenger.AndroidUtilities")
        s, inner = int(AU.dp(20)), int(AU.dp(12))
        iw, ih = int(icon.getIntrinsicWidth()), int(icon.getIntrinsicHeight())
        k = inner / max(iw, ih, 1) if iw > 0 and ih > 0 else 1.0
        w, h = (max(1, int(iw * k)), max(1, int(ih * k))) if iw > 0 and ih > 0 else (inner, inner)
        self._bd_sz, self._bd_m = s, int(AU.dp(6))
        self._bd_box = ((s - w) // 2, (s - h) // 2, w, h)
        self._bd_bg, self._bd_ic = bg, icon

    def _jcls_of(self, cls):
        try:
            return cls if isinstance(cls, jclass("java.lang.Class")) else cls.getClass()
        except Exception:
            return cls.getClass()

    def _bd_field(self, cls, name):
        try:
            f = self._jcls_of(cls).getDeclaredField(name)
            f.setAccessible(True)
            return f
        except Exception:
            return None

    def _bd_inval(self):
        """重绘当前聊天页可见的 cell（小锁随标记变化立即出现 / 消失）。在 UI 线程调用。"""
        frag = self._chat_frag()
        if frag is None:
            return
        try:
            lv = frag.getChatListView()
            for i in range(int(lv.getChildCount())):
                lv.getChildAt(i).invalidate()
        except Exception as e:
            self._log_once("bdinv", "WARN", f"BADGE invalidate failed: {type(e).__name__}", mod="HOOK")

    def _on_badge(self, value=None):
        if value:
            self._bd_dead = False   # 用户重新打开：再试一次
            if self._bd_state == "failed":
                self._bd_state = "off"
        run_on_ui_thread(lambda: self._bd_apply("badge_on" if value else "badge_off"))

    # ============================================================ 模式：Hook / 回退

    def _find_methods(self, cls, name, nparams=None, first="MessageObject"):
        out = []
        try:
            k = cls if isinstance(cls, jclass("java.lang.Class")) else cls.getClass()
        except Exception:
            k = cls.getClass()   # Chaquopy: getClass() on a jclass wrapper returns its java.lang.Class
        for m in _jlist(k.getDeclaredMethods()):
            try:
                if str(m.getName()) != name:
                    continue
                pts = _jlist(m.getParameterTypes())
                if nparams is not None and len(pts) != nparams:
                    continue
                if not pts or not str(pts[0].getName()).endswith(first):
                    continue
                out.append(m)
            except Exception:
                continue
        return out

    def _install_hooks(self):
        """四处 before-hook，全部装上才算成功；任何一处失败就全部卸掉。"""
        tid = self._tid("h")
        steps = []
        try:
            cell = self._cls("org.telegram.ui.Cells.ChatMessageCell")
            smh = self._cls("org.telegram.messenger.SendMessagesHelper")
            if smh is None:   # exteraless：没有 messages.send 时类门禁返回 None
                raise RuntimeError("class SendMessagesHelper unavailable (exteraless: messages.send not granted)")
            if cell is None:
                raise RuntimeError("class ChatMessageCell unavailable")
            plan = (("bind", self._find_methods(cell, "setMessageObject", 6)),
                    ("edit", self._find_methods(smh, "editMessage", 11)),
                    ("retry", self._find_methods(smh, "retrySendMessage")),
                    ("send", self._find_methods(smh, "sendMessage", 1, "SendMessagesHelper$SendMessageParams")))
            for kind, ms in plan:
                if not ms:
                    raise RuntimeError(f"method for {kind} not found")
                for m in ms:
                    try:
                        m.setAccessible(True)
                    except Exception:
                        pass
                    h = self.hook_method(m, _Hook(self, kind))
                    if h is None:
                        raise RuntimeError(f"hook_method returned None for {kind}")
                    self._hooks.append((kind, h))
                steps.append((kind, f"{len(ms)} method(s) hooked"))
        except Exception as e:
            self._hook_fail = "install"
            self._err("hook_install", e, mod="HOOK")
            self._remove_hooks("install_failed")
            return False
        self._log("INFO", "HOOKS installed", mod="HOOK", tid=tid, steps=steps)
        return True

    def _remove_hooks(self, why):
        if not self._hooks:
            return
        n = 0
        for kind, h in self._hooks:
            try:
                self.unhook_method(h)
                n += 1
            except Exception as e:
                self._err(f"unhook_{kind}", e, mod="HOOK")
        self._hooks = []
        self._log("INFO", f"HOOKS removed why={why} count={n}", mod="HOOK")

    def _apply_mode(self, why):
        """按 use_hooks 和本次是否出过错，装 Hook 或注册回退监听（互斥）。"""
        if not self._alive:
            return
        want = bool(self.get_setting("use_hooks", True)) and not self._hook_dead
        if want:
            self._unregister_fallback()
            if not self._hooks and not self._install_hooks():
                self._hook_dead = True
                want = False
        if not want:
            self._remove_hooks(why)
            self._register_fallback()
        old, self._mode = self._mode, ("hooks" if want else "fallback")
        if old != self._mode:
            self._log("INFO", f"MODE {old} -> {self._mode} why={why}", mod="HOOK" if want else "FB",
                      steps=[("note", "fallback: marks after load (may flash); edit/resend not protected; "
                                      "race with async DB write")] if not want else None)

    def _register_fallback(self):
        if self._observer is not None or not self._alive:
            return
        try:
            NC = self._cls("org.telegram.messenger.NotificationCenter")
            UserConfig = self._cls("org.telegram.messenger.UserConfig")
            ev1, ev2 = int(NC.messagesDidLoad), int(NC.didReceiveNewMessages)
            handlers = {
                ev1: lambda acc, a: self._fb_messages(acc, a[0], a[2], "messagesDidLoad"),
                ev2: lambda acc, a: self._fb_messages(acc, a[0], a[1], "didReceiveNewMessages"),
            }
            self._observer = _Observer(self, handlers)
            for account in range(int(UserConfig.MAX_ACCOUNT_COUNT)):
                try:
                    if not UserConfig.getInstance(account).isClientActivated():
                        continue
                    nc = get_notification_center(account)
                    for ev in handlers:
                        nc.addObserver(self._observer, ev)
                    self._accounts.append((account, *handlers.keys()))
                except Exception as e:
                    self._err("fb_register", e, mod="FB")
            self._log("INFO", f"FALLBACK observers registered accounts={[a[0] for a in self._accounts]}", mod="FB")
        except Exception as e:
            self._err("fb_register", e, mod="FB")

    def _unregister_fallback(self):
        if self._observer is None:
            return
        for account, *evs in self._accounts:
            try:
                nc = get_notification_center(account)
                for ev in evs:
                    nc.removeObserver(self._observer, ev)
            except Exception as e:
                self._err("fb_unregister", e, mod="FB")
        self._log("INFO", f"FALLBACK observers removed accounts={[a[0] for a in self._accounts]}", mod="FB")
        self._accounts = []
        self._observer = None

    def _fb_messages(self, account, did, lst, ev):
        """回退模式：消息加载 / 新消息到达后打标记，并刷新正在显示这个对话的聊天页（下一帧，排在聊天页自己的处理之后）。"""
        if self._mode != "fallback" or not self._on():
            return
        n = 0
        for mo in _jlist(lst):
            if self._apply(mo, via="fallback") == "mark":
                n += 1
        if n:
            try:
                did = int(did)
            except Exception:
                did = None
            frag = self._chat_frag()
            if frag is not None and did is not None:
                try:
                    same = int(frag.getDialogId()) == did
                except Exception:
                    same = False
                if same:
                    run_on_ui_thread(lambda: self._refresh_chat(frag), 32)
            self._log_once(f"fb:{account}:{did}:{ev}", "DEBUG",
                           f"FALLBACK {ev} {self._where(account, did)} marked={n}", mod="FB")

    # ============================================================ 聊天 ⋮ 菜单：视觉隐私状态（0.1.4，并入本次显示全部）

    def _add_menu(self):
        # item_id 沿用 0.1.3 的 visual_privacy_show_all（菜单只有这一项，id 不变）
        try:
            self._menu_id = self.add_menu_item(MenuItemData(
                menu_type=MenuItemType.CHAT_ACTION_MENU,
                text=self._t("menu_status"),
                icon="msg_views",
                item_id="visual_privacy_show_all",
                on_click=self._on_status,
            ))
            self._log("DEBUG", f"chat menu item added id={self._menu_id}", mod="MENU")
        except Exception as e:
            self._err("add_menu", e, mod="MENU")

    def _refresh_menu(self):
        if self._menu_id:
            try:
                self.remove_menu_item(self._menu_id)
            except Exception:
                pass
            self._menu_id = None
        self._add_menu()

    def _ctx_get(self, ctx, name):
        try:
            return ctx.get(name)
        except Exception:
            return None

    def _ctx_ids(self, ctx, what):
        acc = self._ctx_get(ctx, "account")
        did = self._ctx_get(ctx, "dialog_id")
        if did is None:
            self._log("WARN", f"{what} menu clicked without dialog_id in context", mod="MENU")
            return None
        acc = int(acc) if acc is not None else int(self._cls("org.telegram.messenger.UserConfig").selectedAccount)
        return acc, int(did)

    def _on_show_all(self, ctx):
        """临时全部显示：开着就结束，没开就开始（10 分钟或离开对话后恢复）。状态弹窗的第二个按钮调这里。"""
        try:
            ids = self._ctx_ids(ctx, "show-all")
            if ids is None:
                return
            acc, did = ids
            if not self._on():
                self._bulletin(self._t("show_all_disabled"))
                return
            k = f"{acc}:{did}"
            if self._show_all_on(acc, did):
                self._show_all.pop(k, None)
                self._set_log(f"show_all[{k}]", "on", "off", "cancelled by user")
                self._bulletin(self._t("show_all_off"))
                run_on_ui_thread(lambda: self._reapply("show_all_off"))
                return
            frag = self._chat_frag()
            try:
                if frag is not None and int(frag.getDialogId()) != did:
                    frag = None
            except Exception:
                frag = None
            self._show_all[k] = (time.time() + _SHOW_ALL_SEC, frag)
            self._later(_SHOW_ALL_SEC + 1, lambda: self._reapply("show_all_timeout")
                        if not self._show_all_on(acc, did) else None)
            self._set_log(f"show_all[{k}]", "off", "on", f"until=+{int(_SHOW_ALL_SEC)}s "
                                                          f"bound_to_chat={'yes' if frag is not None else 'no'}")
            self._bulletin(self._t("show_all_on"))
            run_on_ui_thread(lambda: self._reapply("show_all"))
        except Exception as e:
            self._err("show_all", e, mod="MENU")

    # ---------------------------------------------------------------- 状态弹窗

    _DT_TYPE = {"saved": "saved", "contact": "private", "noncontact": "private", "secret": "secret", "bot": "bots",
                "group": "groups", "channel": "channels"}

    def _status_info(self, acc, did):
        """这个对话现在的判断依据（只读内存、缓存和 30 秒的对话类别缓存，不扫列表）。顺序同 _should。"""
        cls, _x = self._dialog_class(acc, did)
        t = self._DT_TYPE.get(cls)
        k = f"{acc}:{did}"
        info = {"acc": acc, "did": did, "cls": cls, "t": t, "on": self._on(), "type_on": False, "subs": (), "cov": [],
                "peer": None, "rel_on": [], "time": None, "exc": None, "nfw": 0, "sa": False, "left": 0,
                "marks": sum(1 for mk in list(self._marks) if mk.startswith(k + ":"))}
        if t is not None:
            subs = self._SCOPE_SND[t]
            peer = (("contacts" if cls == "contact" else "noncontacts") if t == "private" else "peer") if subs else None
            info.update(type_on=self._type_on(t), subs=subs, peer=peer, cov=[s for s in subs if self._snd_on(t, s)],
                        rel_on=[s for s in (peer, "own") if s and self._snd_on(t, s)])
            tb, now = self._tbounds(t), int(time.time())
            if tb is not None and not self._in_bounds(tb, now):
                info["time"] = "r_tstart" if tb[0] is not None and now < tb[0] else "r_tend"
            if self._vex and k in self._vex:
                info["exc"] = "dialog"
            if t == "saved":
                info["nfw"] = sum(1 for x in self._vfw if x.startswith(f"{acc}:"))
        if self._show_all_on(acc, did):
            info["sa"] = True
            info["left"] = max(1, int((self._show_all[k][0] - time.time() + 59) // 60))
        return info

    def _status_verdict(self, s):
        """(会不会遮住新媒体, 原因键或只限的发送者)。"""
        if not s["on"]:
            return False, "r_disabled"
        if s["t"] is None:
            return False, "r_unknown"
        if not s["type_on"]:
            return False, "r_type"
        if s["subs"] and not s["rel_on"]:
            return False, "r_snd"
        if s["time"]:
            return False, s["time"]
        if s["exc"]:
            return False, "r_exc"
        if s["sa"]:
            return False, "r_show"
        return True, (s["rel_on"] if s["subs"] and len(s["rel_on"]) < 2 else None)

    def _tr_text(self, t):
        u = self._TM_UNITS[self._tm_mode(t)]
        if u is None:
            return self._t("tr_any")
        if u == "ex":
            a, b = self._tm_val(t, "from"), self._tm_val(t, "to")
            if a and b:
                return self._t("tr_ex", a=self._dt_disp(a), b=self._dt_disp(b))
            if a:
                return self._t("tr_from", a=self._dt_disp(a))
            if b:
                return self._t("tr_to", b=self._dt_disp(b))
            return self._t("tr_any")
        return self._t("tr_" + u, n=self._tm_val(t, u))

    def _status_text(self, s):
        t = self._t
        sep = t("scope_sep")
        onoff = lambda v: t("v_on") if v else t("v_off")
        lines = [f"{t('st_type')}: {t('dt_' + s['cls']) if s['t'] else t('dt_unknown')}",
                 f"{t('st_master')}: {onoff(s['on'])}"]
        if s["t"] is not None:
            lines.append(f"{t('st_thistype')}: {onoff(s['type_on'])}")
            if s["subs"]:
                lines.append(f"{t('st_snd')}: " + (sep.join(t('ss_' + x) for x in s["cov"]) or t("v_none")))
            lines.append(f"{t('st_time')}: {self._tr_text(s['t'])}")
            exc = t("ex_dialog") if s["exc"] else t("ex_fwd", n=s["nfw"]) if s["nfw"] else t("ex_none")
            lines.append(f"{t('st_exc')}: {exc}")
        lines.append(f"{t('st_cur')}: {t('cur_n', n=s['marks'])}")
        lines.append(f"{t('st_tmp')}: " + (t("tmp_on", m=s["left"]) if s["sa"] else t("tmp_off")))
        ok, why = self._status_verdict(s)
        if ok:
            res = t("res_part", s=sep.join(t("ss_" + x) for x in why)) if why else t("res_yes")
        else:
            res = t("res_no", r=t(why))
        lines.append(f"{t('st_res')}: {res}")
        return "\n".join(lines)

    def _status_primary(self, s):
        """主操作（最多一个）：总开关关 → 开启插件；本类型关 → 开启本类型；本对话的对方 / 联系人 / 非联系人发送者关
        → 开启它（从不自动开「我发出」）；本对话是指定例外 → 移除例外；其余没有。返回 (动作, 按钮文字键) 或 None。"""
        if not s["on"]:
            return "enable", "b_enable"
        if s["t"] is None:
            return None
        if not s["type_on"]:
            return "type", "b_type"
        if s["peer"] and not self._snd_on(s["t"], s["peer"]):
            return "sender", "b_snd_" + s["peer"]
        if s["exc"]:
            return "unexc", "b_unexc"
        return None

    def _status_buttons(self, s):
        out = []
        p = self._status_primary(s)
        if p:
            out.append(("pos", self._t(p[1]), (lambda a: lambda: self._status_act(a, s["acc"], s["did"]))(p[0])))
        if s["on"] and s["t"] is not None and (s["sa"] or s["marks"] > 0):   # 0.1.5：本对话没有遮住的媒体时不给「暂时全部显示」
            ctx = {"account": s["acc"], "dialog_id": s["did"]}
            out.append(("neu", self._t("b_unshow" if s["sa"] else "b_show"), lambda: self._on_show_all(ctx)))
        out.append(("neg", self._t("b_close"), lambda: None))
        return out

    def _on_status(self, ctx):
        """⋮ 菜单「视觉隐私状态」。在 UI 线程：只读内存 / 缓存，拼文字，弹窗。"""
        try:
            ids = self._ctx_ids(ctx, "status")
            if ids is None:
                return
            s = self._status_info(*ids)
            ok, why = self._status_verdict(s)
            self._log("DEBUG", f"STATUS view {self._where(s['acc'], s['did'])} chat={s['cls']} enabled={s['on']} "
                               f"type_on={s['type_on']} senders=[{','.join(s['cov'])}] exception={s['exc'] or '-'} "
                               f"fwd_exc={s['nfw']} active_marks={s['marks']} show_all={s['sa']} "
                               f"verdict={'blur' if ok else why}", mod="MENU")
            text, buttons = self._status_text(s), self._status_buttons(s)
            run_on_ui_thread(lambda: self._show_alert(self._t("vs_title"), text, buttons))
        except Exception as e:
            self._err("status", e, mod="MENU")

    def _status_act(self, act, acc, did):
        """状态弹窗主按钮：写设置 + [SET] 日志 + 走原有的撤销 / 刷新逻辑（_reapply），设置页开着时刷新。"""
        try:
            s = self._status_info(acc, did)
            t, via = s["t"], f"via=status_menu chat={s['cls']}"
            if act == "enable":
                self.set_setting("enabled", True)
                self._set_log("enabled", False, True, via)
                self._on_enabled(True)
                msg = self._t("done_enable")
            elif act == "type" and t:
                k = self._scope_key(t)
                self.set_setting(k, True)
                self._set_log(k, False, True, via)
                self._scope_changed()
                msg = self._t("done_on", x=self._scope_lbl(t))
            elif act == "sender" and t and s["peer"]:
                k = self._snd_key(t, s["peer"])
                self.set_setting(k, True)
                self._set_log(k, False, True, via)
                self._scope_changed()
                msg = self._t("done_on", x=self._snd_lbl(t, s["peer"]))
            elif act == "unexc":
                k = f"{acc}:{did}"
                if self._vex.pop(k, None) is None:
                    return
                self.set_setting(self._exc_ckey("private", k), False)
                self.set_setting(_EXC_KEY, dict(self._vex))
                self._set_log(self._exc_ckey("private", k), True, False, f"dialog exception removed total={len(self._vex)} {via}")
                run_on_ui_thread(lambda: self._reapply("exception_off"))
                msg = self._t("done_unexc")
            else:
                return
            self._ui_refresh("status_" + act)
            self._bulletin(msg)
        except Exception as e:
            self._err("status_action", e, mod="MENU")

    # ============================================================ developer log (English only)

    def _env(self):
        parts = []
        try:
            bv = jclass("org.telegram.messenger.BuildVars")
            parts.append(f"app={bv.BUILD_VERSION_STRING}({bv.BUILD_VERSION})")
        except Exception:
            pass
        try:
            ctx = jclass("org.telegram.messenger.ApplicationLoader").applicationContext
            parts.append(f"pkg={ctx.getPackageName()}")
        except Exception:
            pass
        try:
            B = jclass("android.os.Build")
            V = jclass("android.os.Build$VERSION")
            parts.append(f"android={V.RELEASE}(sdk{V.SDK_INT}) vendor={B.MANUFACTURER}")
        except Exception:
            pass
        parts.append(f"python={sys.version.split()[0]}")
        parts.append(f"sdk={'exteraless' if self._exteraless else 'other'}")
        return " ".join(parts)

    def _where(self, acc, did):
        return f"acc={acc} id={did}"

    def _where_mo(self, mo):
        try:
            acc, did = int(mo.currentAccount), int(mo.getDialogId())
            cls = self._scope_cache.get(f"{acc}:{did}", (0, "?"))[1]
            return f"acc={acc} chat={cls} id={did} msg={int(mo.getId())}"
        except Exception:
            return "msg=?"

    def _err(self, stage, e, mod=None):
        tb = traceback.format_exc().rstrip()
        self._log("ERROR", f"{stage} failed", mod=mod or "SYS",
                  steps=[("error", f"{type(e).__name__}: {e}")]
                  + [("trace", l.strip()) for l in tb.splitlines()[1:-1][-6:]])

    def _tid(self, prefix):
        self._tid_n = getattr(self, "_tid_n", 0) + 1
        return f"{prefix}{self._tid_n}"

    def _log_once(self, dkey, level, msg, mod=None):
        """同一个 dkey 本次会话只记一次（每条消息打标记都记会刷屏）。"""
        if dkey in self._seen:
            return
        self._seen[dkey] = 1
        _trim(self._seen, _SEEN_LIMIT)
        self._log(level, msg, mod=mod)

    def _log(self, level, msg, force=False, mod=None, steps=None, tid=None):
        """一条日志 = 一行标题 + 若干分支行（├ / └）。格式：日期 时间 级别 v版本 [模块] #编号 内容。
        模块：MARK=打标记/撤销 HOOK=Hook FB=回退模式 MENU=聊天菜单 SET=设置 EXC=例外 REC=记录 SYS=插件"""
        if not force and not self._cfg("dev_log", True):
            return
        mod = mod or "SYS"
        now = time.time()
        stamp = f"{time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(now))}.{int(now * 1000) % 1000:03d} {level:<5}"
        head_lines = str(msg).split("\n")
        lines = [f"{stamp} v{__version__} [{mod}]{' #' + tid if tid else ''} {head_lines[0]}"]
        for extra in head_lines[1:]:
            lines.append(f"{stamp}   │ {extra}")
        steps = [st for st in (steps or []) if st]
        for i, st in enumerate(steps):
            label, text = st if isinstance(st, tuple) else ("", st)
            branch = "└" if i == len(steps) - 1 else "├"
            lines.append(f"{stamp}   {branch} {label + ':' if label else ''} {text}".rstrip())
        lines = [self._scrub(l) for l in lines]
        for line in lines:
            try:
                self.log(line)
            except Exception:
                pass
        self._logs.extend(lines)
        if len(self._logs) > _LOG_LIMIT:
            self._logs = self._logs[-_LOG_LIMIT:]
            self._log_chars = None
        if getattr(self, "_log_chars", None) is None:
            self._log_chars = sum(len(l) for l in self._logs)
        else:
            self._log_chars += sum(len(l) for l in lines)
        if self._log_chars > _LOG_CHARS:
            total, cut = self._log_chars, 0
            while cut < len(self._logs) and total > _LOG_CHARS * 0.8:
                total -= len(self._logs[cut]); cut += 1
            self._logs = self._logs[cut:]
            self._log_chars = total
        self._logs_dirty = True
        self._schedule_persist()

    def _anon(self, m):
        raw = m.group(0)
        cache = self.__dict__.setdefault("_anon_cache", {})
        hit = cache.get(raw)
        if hit is None:
            h = hmac.new(getattr(self, "_salt", b"vpp"), raw.lstrip("-").encode(), hashlib.sha256).hexdigest()[:6]
            hit = ("-" if raw.startswith("-") else "") + "x" + h
            if len(cache) > _ANON_LIMIT:
                cache.clear()
            cache[raw] = hit
        return hit

    def _scrub(self, line):
        """长数字（对话/用户 id）换成本机稳定的匿名编号，@用户名换成 @***，单行截断。"""
        try:
            line = str(line)
            head, body = line[:24], line[24:]
            body = _RE_ID.sub(self._anon, body)
            body = _RE_AT.sub("@***", body)
            line = head + body
            if len(line) > _LINE_CHARS:
                line = line[:_LINE_CHARS] + " …(truncated)"
            return line
        except Exception:
            return line

    _RE_VER = re.compile(r"v\d+(?:\.\d+){1,3} ")

    @classmethod
    def _head(cls, line):
        parts = str(line).split(" ", 3)
        if len(parts) != 4 or not parts[0][:4].isdigit():
            return "", "", "", "", str(line)
        rest = parts[3]
        body = rest.lstrip(" ")
        m = cls._RE_VER.match(body)
        if m:
            return parts[0], parts[1], parts[2], m.group(0)[1:-1], body[m.end():]
        return parts[0], parts[1], parts[2], "", rest

    @classmethod
    def _is_cont(cls, line):
        d, _tm, _lv, ver, body = cls._head(line)
        return bool(d) and not ver and body.lstrip(" ")[:1] in ("├", "└", "│")

    def _log_entries(self):
        out = []
        for line in self._logs:
            if out and self._is_cont(line):
                out[-1].append(line)
            else:
                out.append([line])
        return out

    def _schedule_persist(self):
        """合并写入：15 秒内的改动一起写，在后台线程。"""
        if self._persist_pending or not self._alive:
            return
        self._persist_pending = True
        t = threading.Timer(_PERSIST_DELAY, self._persist_now)
        t.daemon = True
        self._persist_timer = t
        t.start()

    def _persist_now(self, final=False):
        if not final and not self._alive:
            return
        with self._persist_lock:
            self._persist_pending = False
            self._persist_timer = None
            self._persist_write()

    def _persist_write(self):
        try:
            if getattr(self, "_logs_dirty", True):
                self._logs_dirty = False
                self.set_setting(_LOG_KEY, list(self._logs))
            if self._pkeys_dirty:
                self._pkeys_dirty = False
                with self._lock:
                    keys = list(self._pkeys)
                self.set_setting(_MARK_KEY, keys)
            if self._fsrc_dirty:
                self._fsrc_dirty = False
                with self._lock:
                    srcs = list(self._fsrc)
                self.set_setting(_FSRC_KEY, srcs)
        except Exception:
            pass

    def _report(self):
        head = [
            "Visual Privacy - developer report",
            f"generated={time.strftime('%Y-%m-%d %H:%M:%S %z')} plugin=v{__version__}",
            f"env: {self._env()}",
            f"settings: {self._settings_snapshot()}",
            f"mode={self._mode} hooks={len(self._hooks)}+badge={1 if self._bd_hook is not None else 0} "
            f"badge={self._bd_state} badge_icon={self._bd_icon} badge_index={len(self._marks.bd)} hook_dead={self._hook_dead} hook_fail={self._hook_fail or '-'} "
            f"ssd={self._ssd} active_marks={len(self._marks)} db_keys={len(self._pkeys)} records={len(self._rec)} "
            f"rec_details={sum(len(r.get('msgs') or ()) for r in self._rec.values())} show_all={len(self._show_all)} "
            f"stats={self._stats} uptime={int(time.time() - self._t0)}s",
            "legend: <time> <level> v<plugin version> [module] #id title, then branch lines (├ step, └ result)",
            "modules: MARK=blur/unblur  HOOK=hooks  FB=fallback mode  MENU=chat menu  SET=settings  EXC=exceptions  REC=records  SYS=plugin",
            "-" * 60,
        ]
        return "\n".join(head + self._logs)

    def _log_items(self):
        t = self._t
        entries = self._log_entries()
        e = sum(1 for en in entries if self._head(en[0])[2] == "ERROR")
        w = sum(1 for en in entries if self._head(en[0])[2] == "WARN")
        items = [Header(text=t("lvl_all", n=len(entries), e=e, w=w)),
                 Text(text=t("log_copy"), subtext=t("log_copy_sub"), icon="msg_copy", on_click=self._copy_report),
                 Text(text=t("log_clear"), red=True, icon="msg_delete", on_click=self._clear_logs)]
        if not self.get_setting("dev_log", True):
            items.append(Divider(text=t("log_off_note")))
        items.append(Header(text=t("log_recent")))
        if not entries:
            items.append(Divider(text=t("log_empty")))
            return items
        ok = "msg_check"
        try:   # exteraGram / AyuGram have no msg_check (id 0): msg_text_check exists on all four clients
            cx = self._cls("org.telegram.messenger.ApplicationLoader").applicationContext
            if not int(cx.getResources().getIdentifier(ok, "drawable", cx.getPackageName()) or 0):
                ok = "msg_text_check"
        except Exception:
            pass
        icons = {"ERROR": "msg_report", "WARN": "msg_warning", "INFO": ok, "DEBUG": "msg_log"}
        for en in reversed(entries[-_LOG_SHOW:]):
            _d, ts, level, ver, body = self._head(en[0])
            tail = ""
            if len(en) > 1:
                tail = en[-1].split(" ", 3)[-1].strip().lstrip("└├│ ").strip()
                if len(tail) > 70:
                    tail = tail[:68] + "…"
            sub = f"{ts} · {level}" + (f" · v{ver}" if ver and ver != __version__ else "") + (f" · {tail}" if tail else "")
            full = "\n".join(en)
            items.append(Text(text=body.strip(), subtext=sub, icon=icons.get(level, "msg_log"),
                              on_click=(lambda ln: (lambda *a: self._show_line(ln)))(full)))
        items.append(Divider(text=t("log_tip", n=_LOG_SHOW)))
        return items

    def _show_line(self, line):
        def do_copy():
            copy_to_clipboard(line)
            self._bulletin(self._t("log_line_copied"))
        shown = "\n".join((l.split(" ", 1)[1] if l[:4].isdigit() and " " in l else l) for l in line.split("\n"))
        run_on_ui_thread(lambda: self._show_alert(self._t("h_log_entry"), shown, [("pos", self._t("copy"), do_copy)]))

    def _copy_report(self, *args):
        copy_to_clipboard(self._report())
        self._bulletin(self._t("log_copied"))

    def _clear_logs(self, *args):
        n = len(self._logs)
        self._logs = []
        self._log_chars = 0
        self._seen = {}
        self._logs_dirty = False
        self.set_setting(_LOG_KEY, [])
        self._set_log(_LOG_KEY, f"{n} lines", "0", "developer log cleared by user")
        self._persist_now()
        self._ui_refresh("log_clear")
        self._bulletin(self._t("log_cleared"))

    def _on_log_switch(self, value=None, *args):
        self._switch_cb("dev_log", pre=lambda v: self._schedule_persist())(value)

    def _bulletin(self, text):
        try:
            from ui.bulletin import BulletinHelper
            BulletinHelper.show_info(text)
        except Exception:
            pass

    def _show_alert(self, title, message, buttons=None):
        try:
            fragment = get_last_fragment()
            activity = fragment.getParentActivity() if fragment is not None else None
            b = AlertDialogBuilder(activity)
            b.set_title(title)
            b.set_message(message)
            for kind, label, fn in buttons or ():
                cb = (lambda f: (lambda *a: f()))(fn)
                if kind == "pos":
                    b.set_positive_button(label, cb)
                elif kind == "neg":
                    b.set_negative_button(label, cb)
                else:
                    b.set_neutral_button(label, cb)
            for fn in (lambda: b.set_cancelable(True), lambda: b.set_canceled_on_touch_outside(True)):
                try:
                    fn()
                except Exception:
                    pass
            b.show()
        except Exception as e:
            self._err("alert", e)

    # ============================================================ 例外（按信任）：指定对话 / 收藏夹转发来源

    def _exc_cat_of(self, cls):
        """对话类别 -> 例外子页分类；收藏夹和认不出的返回 None。"""
        if cls in ("contact", "noncontact", "secret"):
            return "private"
        return {"bot": "bots", "group": "groups", "channel": "channels"}.get(cls)

    def _exc_store(self, cat):
        return self._vfw if cat == "saved" else self._vex

    def _exc_ckey(self, cat, k):
        """开关控件键：指定对话 vx_<acc:did>，收藏夹来源 vf_<acc:peer>（和数据键 vex / vfw 不同）。"""
        return ("vf_" if cat == "saved" else "vx_") + k

    def _exc_count(self):
        return len(self._vex) + len(self._vfw)

    def _accounts_active(self):
        out = []
        try:
            UC = self._cls("org.telegram.messenger.UserConfig")
            for a in range(int(UC.MAX_ACCOUNT_COUNT)):
                try:
                    if UC.getInstance(a).isClientActivated():
                        out.append(a)
                except Exception:
                    continue
        except Exception:
            pass
        return out or [0]

    def _peer_title(self, mc, did):
        """(标题, 用户名)；读不到返回 ("", "")。私密聊天用对端用户。"""
        try:
            DialogObject = self._cls("org.telegram.messenger.DialogObject")
            if DialogObject.isEncryptedDialog(did):
                enc = mc.getEncryptedChat(int(DialogObject.getEncryptedChatId(did)))
                uid = int(getattr(enc, "user_id", 0) or 0) if enc is not None else 0
                return self._peer_title(mc, uid) if uid else ("", "")
            o = mc.getUser(did) if did > 0 else mc.getChat(-did)
            if o is None:
                return "", ""
            uname = str(getattr(o, "username", "") or "")
            if did > 0:
                name = " ".join(str(x) for x in (getattr(o, "first_name", None), getattr(o, "last_name", None)) if x)
                return (name or ("@" + uname if uname else ""))[:_TITLE_CHARS], uname
            return str(getattr(o, "title", "") or "")[:_TITLE_CHARS], uname
        except Exception:
            return "", ""

    def _dialog_index(self):
        """对话索引。设置页生成时只读缓存：没有就在后台建（建好后刷新设置页）；过期（30 秒）后只有例外页确实开着
        （_idx_needed）才在后台重建，先用旧的。exteraless 每次重建设置树都会生成全部子页，0.1.3 因此在设置页开着时
        每 30 秒重建一次（建完写日志 → 合并写入 → 设置树重建 → 又过期），0.1.4 起不再这样。"""
        cache = self._dlg_idx
        if cache is None:
            self._idx_wanted = True
            self._dialog_index_async()
        elif time.time() - cache[0] >= _IDX_TTL and not self._dlg_building and self._idx_needed():
            self._dialog_index_async()
        return cache

    def _frag_title(self, f):
        for get in (lambda: f.getTitle(), lambda: f.getActionBar().getTitle()):
            try:
                v = get()
                if v is not None:
                    return str(v)
            except Exception:
                continue
        return None

    def _idx_needed(self):
        """例外页是否开着。Nagram XF 只在子页打开（或开着时重建）时才调 create_sub_fragment，调到就是需要；
        exteraless 生成设置树时一次生成全部子页，所以看栈里有没有标题是「例外」（或例外建议行）的设置页。
        只读栈和标题，不碰对话列表。"""
        if not self._exteraless:
            return True
        titles = {self._t("exc"), self._t("tip_exc")}
        try:
            f = get_last_fragment()
            stack = _jlist(f.getParentLayout().getFragmentStack()) if f is not None else []
        except Exception:
            return False
        return any(self._frag_title(x) in titles for x in stack)

    def _dialog_index_async(self):
        if self._dlg_building or not self._alive:
            return
        self._dlg_building = True

        def work():
            try:
                self._build_dialog_index()
            except Exception as e:
                self._err("dialog_index", e, mod="EXC")
            finally:
                self._dlg_building = False
            if self._idx_wanted and self._alive:
                self._idx_wanted = False
                self._ui_refresh("dialog_index")
        threading.Thread(target=work, name="vpp-dialog-index", daemon=True).start()

    def _build_dialog_index(self):
        t0 = time.time()
        idx = {c: [] for c in _EXC_CATS}
        seen, scanned = set(), 0
        for acc in self._accounts_active():
            try:
                mc = get_messages_controller(acc)
                uid = int(self._cls("org.telegram.messenger.UserConfig").getInstance(acc).getClientUserId())
                dialogs = mc.getAllDialogs()
                for i in range(int(dialogs.size())):
                    # 后台线程读客户端正在用的列表，期间可能被主线程增删：越界就到此为止
                    if not self._alive:
                        return None
                    if i and i % _IDX_YIELD == 0:
                        _sleep(0)   # 让出 GIL：主线程上的 Hook 回调不必等这个循环
                    try:
                        if i >= int(dialogs.size()):
                            break
                        did = int(dialogs.get(i).id)
                    except Exception:
                        break
                    k = f"{acc}:{did}"
                    if k in seen or did == uid:
                        continue
                    seen.add(k)
                    scanned += 1
                    try:
                        cls, _x = self._dialog_class_raw(acc, did)
                    except Exception:
                        continue
                    cat = self._exc_cat_of(cls)
                    if cat:
                        title, uname = self._peer_title(mc, did)
                        idx[cat].append((k, title, uname, acc, did, cls))
            except Exception as e:
                self._err("dialog_index", e, mod="EXC")
        src = {}
        for k in list(self._fsrc):
            try:
                a_, p_ = k.split(":", 1)
                src[k] = self._peer_title(get_messages_controller(int(a_)), int(p_))
            except Exception:
                src[k] = ("", "")
        took = int((time.time() - t0) * 1000)
        prev, prev_n = self._dlg_idx, self._idx_n
        if prev is not None and prev_n and scanned < prev_n * _IDX_SHRINK and self._idx_rej < _IDX_KEEP_MAX:
            # 客户端正在重载对话列表时 getAllDialogs 只有一部分：保留旧的对话列表（来源名照常更新），30 秒后再试
            self._idx_rej += 1
            self._dlg_idx = (time.time(), prev[1], src)
            self._log("DEBUG", f"dialog index kept previous: scan found dialogs={scanned} < {int(_IDX_SHRINK * 100)}% of "
                               f"previous {prev_n} (list probably still loading) kept={self._idx_rej}/{_IDX_KEEP_MAX} "
                               f"took={took}ms", mod="EXC")
            return self._dlg_idx
        accepted = f" accepted_after_kept={self._idx_rej}" if prev_n and scanned < prev_n * _IDX_SHRINK else ""
        self._idx_rej = 0
        self._idx_n = scanned
        self._dlg_idx = (time.time(), idx, src)
        self._log("DEBUG", f"dialog index built dialogs={scanned} sources={len(src)} took={took}ms{accepted}", mod="EXC")
        return self._dlg_idx

    def _exc_summary(self):
        n, m = len(self._vex), len(self._vfw)
        return self._t("exc_sum", n=n, m=m) if n or m else self._t("exc_none")

    def _exc_page(self):
        t = self._t
        items = [Divider(text=t("exc_intro")), Header(text=t("h_exc_dlg"))]
        for cat in _EXC_CATS:
            n = sum(1 for v in self._vex.values() if v.get("cat") == cat)
            items.append(Text(text=t(cat), subtext=t("cat_sub_private" if cat == "private" else "cat_sub", n=n),
                              icon=self._SCOPE_IC[cat],
                              create_sub_fragment=(lambda c: (lambda: self._exc_cat_page(c)))(cat)))
        items += [Divider(), Header(text=t("h_exc_saved")),
                  Text(text=t("exc_src"), subtext=t("exc_src_sub", n=len(self._vfw), m=len(self._fsrc)),
                       icon=self._SCOPE_IC["saved"], create_sub_fragment=lambda: self._exc_cat_page("saved"))]
        total = self._exc_count()
        if total:
            items += [Divider(), Text(text=t("clr_exc", n=total), red=True, icon="msg_delete", on_click=self._exc_clear)]
        return items

    def _exc_rows(self, cat, cache):
        """(key, 标题, 用户名, 对话 id, 副标题) 候选行。只读缓存，不查客户端。"""
        if cat == "saved":
            src = cache[2] if cache is not None else {}
            out = []
            for k in reversed(list(self._fsrc)):
                title, uname = src.get(k) or ("", "")
                out.append((k, title, uname, k.split(":", 1)[1], None))
            return out
        rows = cache[1].get(cat, []) if cache is not None else []
        return [(k, ti, un, str(did), self._t("t_secret") if cls == "secret" else None)
                for k, ti, un, _acc, did, cls in rows]

    def _exc_cat_page(self, cat):
        t = self._t
        qkey = "vq_" + cat
        q = self._exc_query(qkey).strip()
        items = [Input(key=qkey, text=t("search"), default="", subtext=t("search_cur", q=q) if q else t("search_sub"),
                       icon="msg_search", on_change=lambda v=None, *a: self._exc_search(qkey, v))]
        if cat == "saved":
            items.append(Divider(text=t("src_intro")))
        store = self._exc_store(cat)
        cache = self._dialog_index()
        chosen = [(k, v) for k, v in store.items() if v.get("cat") == cat]
        if chosen:
            items.append(Header(text=t("h_sel", n=len(chosen))))
            for k, v in reversed(chosen[-_EXC_SHOW:]):
                items.append(self._exc_switch(cat, k, v.get("title") or t("src_unknown", id=k.split(":", 1)[1]), None))
        if cache is None and cat != "saved":
            items.append(Divider(text=t("idx_loading")))
            return items
        ql = q.lower().lstrip("@")
        rows = []
        for k, title, uname, sid, sub in self._exc_rows(cat, cache):
            if k in store:
                continue
            if ql and not (ql in title.lower() or (uname and ql in uname.lower()) or ql == sid.lstrip("-")
                           or ql == sid):
                continue
            rows.append((k, title or t("src_unknown", id=sid), sub))
        if q:
            items.insert(1, Text(text=t("search_clr", n=len(rows)), icon="msg_clear", accent=True,
                                 on_click=lambda *a: self._exc_search_clear(qkey)))
        items.append(Header(text=t("h_found" if q else "h_all", n=len(rows))))
        if not rows:
            items.append(Divider(text=t("src_none") if cat == "saved" and not self._fsrc else t("list_none")))
        for k, title, sub in rows[:_EXC_SHOW]:
            items.append(self._exc_switch(cat, k, title, sub))
        if len(rows) > _EXC_SHOW:
            items.append(Divider(text=t("list_more", n=_EXC_SHOW)))
        return items

    def _exc_switch(self, cat, k, title, sub):
        ck = self._exc_ckey(cat, k)
        return Switch(key=ck, text=title, default=k in self._exc_store(cat), subtext=sub,
                      on_change=lambda v=None, *a: self._exc_toggle(cat, k, title, v))

    def _exc_toggle(self, cat, k, title, value):
        store = self._exc_store(cat)
        was_empty = not self._exc_count()
        if bool(value):
            store.pop(k, None)
            store[k] = {"title": str(title or "")[:_TITLE_CHARS], "cat": cat, "ts": int(time.time())}
            for old in list(store)[:max(0, len(store) - _EXC_LIMIT)]:
                store.pop(old, None)
                self.set_setting(self._exc_ckey(cat, old), False)
            if was_empty:
                self._tip_keep = self._settings_frags()   # 建议行所在的设置页还开着：先不撤，免得子页找不回
        else:
            store.pop(k, None)
        self.set_setting(_FWD_KEY if cat == "saved" else _EXC_KEY, dict(store))
        self._set_log(self._exc_ckey(cat, k), not bool(value), bool(value),
                      f"{'forward source' if cat == 'saved' else 'dialog'} exception cat={cat} total={len(store)}")
        run_on_ui_thread(lambda: self._reapply("exception_on" if value else "exception_off"))
        self._ui_refresh("exception", from_switch=True)

    def _exc_clear(self, *a):
        n = self._exc_count()
        for cat, store in (("private", self._vex), ("saved", self._vfw)):
            for k in list(store):
                self.set_setting(self._exc_ckey(cat, k), False)
        self._vex, self._vfw = {}, {}
        self.set_setting(_EXC_KEY, {})
        self.set_setting(_FWD_KEY, {})
        self._tip_keep = None
        self._set_log("vex+vfw", n, 0, "clear all exceptions")
        run_on_ui_thread(lambda: self._reapply("exception_clear"))
        self._ui_refresh("exception_clear")
        self._bulletin(self._t("clr_exc_done"))

    def _exc_query(self, qkey):
        """当前搜索词：记着输入时所在的子页，那一页关掉了就清空（同翻译插件 1.9.4，简化）。"""
        e = self._q.get(qkey)
        if e and (e[1] is None or not self._frag_gone(e[1])):
            return e[0]
        if e or qkey in self._q_dirty:
            self._q_drop(qkey)
        return ""

    def _q_drop(self, qkey):
        self._q.pop(qkey, None)
        if qkey in self._q_dirty:   # Nagram XF 的 Input 直接读设置里的值，要抹掉
            self._q_dirty.discard(qkey)
            try:
                super().set_setting(qkey, "")
            except Exception:
                pass

    def _exc_search(self, qkey, value):
        v = str(value or "")[:_QUERY_CHARS]
        old = len((self._q.get(qkey) or ("",))[0])
        if not self._exteraless:
            self._q_dirty.add(qkey)
        if v.strip():
            try:
                frag = get_last_fragment()
            except Exception:
                frag = None
            self._q[qkey] = (v, frag)
        else:
            self._q_drop(qkey)
        self._set_log(qkey, f"len={old}", f"len={len(v.strip()) and len(v)}", "search text not logged")
        self._q_reload()

    def _exc_search_clear(self, qkey):
        old = len((self._q.get(qkey) or ("",))[0])
        self._q_drop(qkey)
        self._set_log(qkey, f"len={old}", "len=0", "search cleared")
        self._q_reload()

    def _q_reload(self):
        self._ui_rev = getattr(self, "_ui_rev", 0) + 1
        self.set_setting("ui_rev", self._ui_rev, reload_settings=True)

    def _settings_frags(self):
        """当前设置页和栈里同一类的页面（插件设置的根页和子页是同一个类）。"""
        try:
            f = get_last_fragment()
        except Exception:
            return []
        if f is None:
            return []
        try:
            cn = str(f.getClass().getName())
            same = [x for x in _jlist(f.getParentLayout().getFragmentStack()) if str(x.getClass().getName()) == cn]
            return same or [f]
        except Exception:
            return [f]

    def _exc_tip_visible(self):
        """还没设任何例外时显示；刚从无到有、建议所在的设置页还开着时也先留着（exteraless 按行找回已打开的子页）。"""
        if not self._exc_count():
            return True
        keep = self._tip_keep
        if keep and not all(self._frag_gone(f) for f in keep):
            return True
        self._tip_keep = None
        return False

    # ============================================================ 记录：按对话汇总打码条数（不记内容）

    def _msg_from(self, mo, did, saved):
        """明细里的 from：收藏夹取原转发来源（fwd_from，没有就空），其它对话取发送者 peer id（读不到为空）。"""
        try:
            if saved:
                peers = self._fwd_peers(mo)
                return peers[0] if peers else None
            pid = _peer_id(getattr(mo.messageOwner, "from_id", None))
            if not pid:
                try:
                    pid = int(mo.getFromChatId())
                except Exception:
                    pid = 0
            return pid or None
        except Exception:
            return None

    def _rec_msg(self, mkey, mo, kind, saved):
        """一条明细 {mid, kind, from, date, ts}：只有类型、发送者 id 和两个时间，不含说明文字、缩略图或任何内容。"""
        mid = int(mkey.rsplit(":", 1)[1])
        if kind is None:
            kind = self._media_kind(mo)[0]
        if kind not in _REC_KINDS or mid <= 0:
            return None
        try:
            date = max(0, int(getattr(mo.messageOwner, "date", 0) or 0))
        except Exception:
            date = 0
        return {"mid": mid, "kind": kind, "from": self._msg_from(mo, int(mkey.split(":", 2)[1]), saved),
                "date": date, "ts": int(time.time())}

    def _rec_add(self, mkey, mo, kind=None):
        """插件第一次给 mkey（acc:did:mid）打标记时调用，在 _lock 内。对话按最近活动排到最后，超出上限淘汰最旧的；
        同时写一条明细（同一 mid 只写一次；每对话最多 _REC_MSGS 条、合计最多 _REC_MSGS_ALL 条，超出淘汰最旧的）。"""
        try:
            dk = mkey.rsplit(":", 1)[0]
            acc, did = int(mo.currentAccount), int(mo.getDialogId())
            now = int(time.time())
            r = self._rec.get(dk)
            mid = int(mkey.rsplit(":", 1)[1])
            if r is not None and any(m.get("mid") == mid for m in r.get("msgs") or ()):
                return   # 已经记过（持久化 key 被挤出后又出现）：不重复计数、不重复写明细
            r = self._rec.pop(dk, None)
            new = r is None
            if new:
                r = {"name": "", "type": "private", "count": 0, "first_ts": now, "last_ts": now, "msgs": []}
            r["count"] = int(r.get("count", 0)) + 1
            r["last_ts"] = now
            if new or not r.get("name") or now - self._rec_name_t.get(dk, 0) > _REC_NAME_TTL:
                self._rec_name_t[dk] = now
                _trim(self._rec_name_t, _REC_LIMIT * 2)
                cls = self._dialog_class(acc, did)[0]
                r["type"] = _REC_TYPE_OF.get(cls, r.get("type") or "private")
                if r["type"] != "saved":
                    name = self._peer_title(get_messages_controller(acc), did)[0]
                    if name:
                        r["name"] = name
            msgs = r.setdefault("msgs", [])
            try:
                m = self._rec_msg(mkey, mo, kind, r.get("type") == "saved")
            except Exception:
                m = None
            if m is not None:
                msgs.append(m)
                if len(msgs) > _REC_MSGS:
                    del msgs[:len(msgs) - _REC_MSGS]
            self._rec[dk] = r
            ev = _cap(self._rec, _REC_LIMIT)
            mev = _cap_msgs(self._rec) if m is not None else 0
            if mev:
                self._log_once("rec_mevict", "INFO", f"REC detail limit {_REC_MSGS_ALL} reached; evicting oldest "
                                                     f"entries (counts kept)", mod="REC")
            self._rec_dirty = True
            self._rec_schedule()
            if new:
                # 0.1.3 用 _log_once(rec:dk)：同一会话里这个对话的记录被删掉（单条 / 删除全部 / 明细删到 0 / 超出上限淘汰）
                # 后再次新建时，日志被去重表吞掉。现在每次新建都记，再次新建时标 recreated=yes。
                again = f"rec:{dk}" in self._seen
                self._seen[f"rec:{dk}"] = 1
                _trim(self._seen, _SEEN_LIMIT)
                self._log("DEBUG", f"REC new dialog {self._where(acc, did)} type={r['type']} dialogs={len(self._rec)}"
                                   + (" recreated=yes" if again else ""), mod="REC")
            if ev:
                self._log_once("rec_evict", "INFO", f"REC limit {_REC_LIMIT} reached; evicting least recently "
                                                    f"active dialogs (first time this session: {ev})", mod="REC")
        except Exception as e:
            self._err("record_add", e, mod="REC")

    def _rec_schedule(self):
        """合并写入：10 秒内的改动一起写，在后台线程。"""
        if self._rec_pending or not self._alive:
            return
        self._rec_pending = True
        t = threading.Timer(_REC_DELAY, self._rec_flush)
        t.daemon = True
        self._rec_timer = t
        t.start()

    def _rec_flush(self, final=False):
        if not final and not self._alive:
            return
        with self._persist_lock:
            self._rec_pending = False
            self._rec_timer = None
            if not self._rec_dirty:
                return
            with self._lock:
                self._rec_dirty = False
                data = self._rec_data()
            try:
                self.set_setting(_REC_KEY, data)
            except Exception:
                self._rec_dirty = True

    def _rec_data(self):
        """要写入的记录（深拷贝，明细列表不和内存共用）。在 _lock 内调用。"""
        return {k: dict(v, msgs=[dict(m) for m in v.get("msgs") or ()]) for k, v in self._rec.items()}

    def _rec_totals(self):
        with self._lock:
            return len(self._rec), sum(int(r.get("count", 0)) for r in self._rec.values())

    def _rec_summary(self):
        n, m = self._rec_totals()
        return self._t("rec_sum", n=n, m=m)

    def _fmt_ts(self, ts):
        """按界面语言格式化：今天只显示时间，今年显示月日 + 时间，更早显示年月日。"""
        if not ts:
            return "-"
        lt, now = time.localtime(ts), time.localtime(time.time())
        hm = time.strftime("%H:%M", lt)
        lang = self._lang()
        mon = _MONTHS.get(lang, _MONTHS["en"])[lt.tm_mon] if lang != "zh" else ""
        kw = dict(hm=hm, y=lt.tm_year, m=lt.tm_mon, d=lt.tm_mday, mon=mon)
        if (lt.tm_year, lt.tm_yday) == (now.tm_year, now.tm_yday):
            return self._t("d_today", **kw)
        return self._t("d_md" if lt.tm_year == now.tm_year else "d_ymd", **kw)

    def _rec_name(self, dk, r):
        if r.get("type") == "saved":
            return self._t("saved")
        return r.get("name") or self._t("rec_unknown", id=dk.split(":", 1)[1])

    def _rec_sub(self, r):
        return self._t("rec_row", type=self._t("rt_" + r.get("type", "private")), n=r.get("count", 0),
                       time=self._fmt_ts(r.get("last_ts", 0)))

    def _records_page(self):
        """记录子页：按 last_ts 倒序。点按打开对话，长按弹出详情（打开 / 删除这一条）；底部删除全部。"""
        t = self._t
        with self._lock:
            rows = sorted(((k, dict(v)) for k, v in self._rec.items()), key=lambda kv: kv[1].get("last_ts", 0),
                          reverse=True)
        items = [Divider(text=t("rec_intro"))]
        if not self._cfg("rec_on", True):
            items.append(Divider(text=t("rec_off_note")))
        items.append(Header(text=t("rec_head", n=len(rows))))
        if not rows:
            items.append(Divider(text=t("rec_empty")))
            return items
        ic = {"saved": "msg_saved", "private": "msg_contacts", "secret": "msg_secret", "group": "msg_groups",
              "channel": "msg_channel", "bot": "msg_bot"}
        for dk, r in rows[:_REC_SHOW]:
            it = Text(text=self._rec_name(dk, r), subtext=self._rec_sub(r), icon=ic.get(r.get("type"), "msg_list"),
                      create_sub_fragment=(lambda k: (lambda: self._rec_detail_page(k)))(dk),
                      on_long_click=(lambda k: (lambda *a: self._rec_options(k)))(dk))
            if self._exteraless:   # 子页入口的固定 key 按对话算（同名对话不撞车），_fix_rows 不再按标题生成
                it.key = "vpp_rd_%08x" % (zlib.crc32(dk.encode()) & 0xffffffff)
            items.append(it)
        if len(rows) > _REC_SHOW:
            items.append(Divider(text=t("rec_more", n=_REC_SHOW)))
        items += [Divider(text=t("rec_tip")),
                  Text(text=t("rec_clear", n=len(rows)), red=True, icon="msg_delete", on_click=self._rec_clear)]
        return items

    def _rec_options(self, dk):
        """长按：详情 + 打开对话 / 删除这一条。"""
        with self._lock:
            r = dict(self._rec.get(dk) or {})
        if not r:
            return
        t = self._t
        msg = t("rec_detail", type=t("rt_" + r.get("type", "private")), n=r.get("count", 0),
                first=self._fmt_ts(r.get("first_ts", 0)), last=self._fmt_ts(r.get("last_ts", 0)))
        title = self._rec_name(dk, r)
        run_on_ui_thread(lambda: self._show_alert(title, msg, [
            ("pos", t("rec_open"), lambda: self._rec_open(dk)),
            ("neutral", t("rec_del"), lambda: self._rec_delete(dk)),
        ]))

    def _rec_open(self, dk, mid=0):
        """打开记录里的对话（同翻译插件：ChatActivity + Bundle，私密聊天 enc_id，用户 user_id，群 / 频道 chat_id）。
        mid > 0 时 Bundle 带 message_id，由客户端原生跳转并高亮（同 Jump to Latest 0.5.5 的 _open_chat）。"""
        try:
            acc, did = (int(x) for x in dk.split(":", 1))
            Bundle = jclass("android.os.Bundle")
            ChatActivity = jclass("org.telegram.ui.ChatActivity")
            DialogObject = self._cls("org.telegram.messenger.DialogObject")
            args = Bundle()
            if DialogObject.isEncryptedDialog(did):
                args.putInt("enc_id", int(DialogObject.getEncryptedChatId(did)))
            elif did > 0:
                args.putLong("user_id", did)
            else:
                args.putLong("chat_id", -did)
            if mid > 0:
                args.putInt("message_id", int(mid))

            def go():
                fragment = get_last_fragment()
                if fragment is not None:
                    fragment.presentFragment(ChatActivity(args))
            run_on_ui_thread(go)
            self._log("DEBUG", f"REC opened {self._where(acc, did)}" + (f" message_id={mid}" if mid > 0 else ""), mod="REC")
        except Exception as e:
            self._err("record_open", e, mod="REC")

    def _rec_delete(self, dk):
        with self._lock:
            r = self._rec.pop(dk, None)
            self._rec_name_t.pop(dk, None)
            self._rec_dirty = False
            data = self._rec_data()
        self.set_setting(_REC_KEY, data, reload_settings=True)
        self._set_log(f"vpp_rec[{dk}]", (r or {}).get("count", 0), "deleted",
                      f"details={len((r or {}).get('msgs') or ())} dialogs_left={len(data)}")
        self._bulletin(self._t("rec_deleted"))

    def _rec_del_msg(self, dk, mid):
        """明细子页长按：删掉这一条明细，对话计数同时减 1（减到 0 就删掉这个对话的记录）。"""
        with self._lock:
            r = self._rec.get(dk)
            msgs = (r or {}).get("msgs") or []
            hit = [m for m in msgs if m.get("mid") == mid]
            if r is None or not hit:
                return
            msgs.remove(hit[0])
            old = int(r.get("count", 0))
            r["count"] = old - 1
            if r["count"] <= 0:
                self._rec.pop(dk, None)
                self._rec_name_t.pop(dk, None)
            self._rec_dirty = False
            data = self._rec_data()
        self.set_setting(_REC_KEY, data, reload_settings=True)
        self._set_log(f"vpp_rec[{dk}].count", old, old - 1, f"detail msg={mid} deleted")
        self._bulletin(self._t("rd_msg_deleted"))

    def _rec_clear(self, *a):
        with self._lock:
            n, m = len(self._rec), sum(int(r.get("count", 0)) for r in self._rec.values())
            self._rec = {}
            self._rec_name_t = {}
            self._rec_dirty = False
        self.set_setting(_REC_KEY, {}, reload_settings=True)
        self._set_log("vpp_rec", f"dialogs={n} total={m}", "0", "all records deleted")
        self._bulletin(self._t("rec_cleared"))

    def _sender_name(self, acc, pid, budget):
        """发送者名：先查缓存（10 分钟），没有再向 MessagesController 查；budget[0] 是本页还能查的次数。查不到返回 ""。"""
        if not pid:
            return ""
        k = f"{acc}:{pid}"
        hit = self._name_c.get(k)
        now = time.time()
        if hit is not None and now - hit[1] < _NAME_TTL:
            return hit[0]
        if budget[0] <= 0:
            return hit[0] if hit is not None else ""
        budget[0] -= 1
        try:
            name = self._peer_title(get_messages_controller(acc), int(pid))[0]
        except Exception:
            name = ""
        self._name_c.pop(k, None)
        self._name_c[k] = (name, now)
        _trim(self._name_c, _NAME_CACHE)
        return name

    def _rec_policy(self, acc, did, typ):
        """按当前设置判断这个对话里一条「没在内存里」的插件标记现在是否仍会被遮住：返回 fn(明细) -> 'on' / 'off' / None。
        只读内存（开关缓存、例外表、范围缓存、时间界限缓存），不做重活。发送者按明细的 from 推断（from == 自己 → 我发出）。"""
        try:
            if not self._on() or f"{acc}:{did}" in self._vex or self._show_all_on(acc, did):
                return lambda m: "off"
            other = "peer"
            if typ == "private":
                cls = self._dialog_class(acc, did)[0]
                if cls not in ("contact", "noncontact"):
                    return lambda m: None
                other = "contacts" if cls == "contact" else "noncontacts"
            item = {"saved": "saved", "private": "private", "secret": "secret", "group": "groups", "channel": "channels",
                    "bot": "bots"}.get(typ)
            if item is None:
                return lambda m: None
            if not self._type_on(item):
                return lambda m: "off"
            uid = int(self._cls("org.telegram.messenger.UserConfig").getInstance(acc).getClientUserId())
            tb = self._tbounds(item)

            def pol(m):
                f = m.get("from")
                if item == "saved":
                    if f and f"{acc}:{f}" in self._vfw:
                        return "off"
                elif not self._snd_on(item, "own" if f == uid else other):
                    return "off"
                return "on" if self._in_bounds(tb, int(m.get("date") or 0)) else "off"
            return pol
        except Exception:
            return lambda m: None

    def _rec_state(self, dk, m, pol):
        """仍遮住 'on' / 已撤销 'off' / 取不到 None：内存标记直接看 spoiler；只在持久化 key 里的按当前设置判断。"""
        k = f"{dk}:{m.get('mid')}"
        mo = self._marks.get(k)
        if mo is not None:
            try:
                return "on" if bool(mo.messageOwner.media.spoiler) else "off"
            except Exception:
                return None
        if k in self._hold:
            return "off"
        if k not in self._pkeys:
            return None
        return pol(m)

    def _rec_detail_page(self, dk):
        """记录明细子页：打开对话 → 被遮住的消息（按消息时间倒序；点按跳到这条，长按删掉这一条）→ 早期记录 → 删除这个对话的记录。
        exteraless 每次重建设置树都会生成全部子页：这里只读内存，名字走缓存，每页最多向客户端查 _DET_LOOKUPS 次。"""
        t = self._t
        with self._lock:
            r = self._rec.get(dk)
            r = dict(r, msgs=list(r.get("msgs") or ())) if r is not None else None
        if r is None:
            return [Divider(text=t("rd_gone"))]
        acc, did = (int(x) for x in dk.split(":", 1))
        msgs = sorted(r["msgs"], key=lambda m: (m.get("date", 0), m.get("mid", 0)), reverse=True)
        items = [Text(text=t("rec_open"), accent=True, on_click=lambda *a: self._rec_open(dk)), Divider(),
                 Header(text=t("rd_head", n=len(msgs)))]
        pol = self._rec_policy(acc, did, r.get("type"))
        budget = [_DET_LOOKUPS]
        sep = " · "
        for m in msgs:
            kind = t("k_" + m.get("kind", "photo"))
            name = self._sender_name(acc, m.get("from"), budget)
            sub = t("rd_sub", date=self._fmt_ts(m.get("date", 0)), ts=self._fmt_ts(m.get("ts", 0)))
            st = self._rec_state(dk, m, pol)
            if st:
                sub += sep + t("st_" + st)
            mid = int(m.get("mid", 0))
            it = Text(text=kind + (sep + name if name else ""), subtext=sub, icon="msg_photos",
                      on_click=(lambda x: (lambda *a: self._rec_open(dk, x)))(mid),
                      on_long_click=(lambda x: (lambda *a: self._rec_del_msg(dk, x)))(mid))
            if self._exteraless:   # 同样内容的两行也要不同的 alias；Nagram XF 带长按的行不加（见 _fix_rows）
                it.link_alias = "m%08x" % (zlib.crc32(f"{dk}:{mid}\0{it.text}\0{sub}".encode("utf-8")) & 0xffffffff)
            items.append(it)
        if not msgs:
            items.append(Divider(text=t("rd_none")))
        early = int(r.get("count", 0)) - len(msgs)
        if early > 0:
            items.append(Divider(text=t("rd_early", n=early)))
        items += [Divider(text=t("rd_tip")),
                  Text(text=t("rd_del"), red=True, icon="msg_delete", on_click=lambda *a: self._rec_delete(dk))]
        return items

    # ============================================================ settings change callbacks

    def _on_lang_change(self, value=None, *args):
        try:
            v = int(value) if value is not None else int(self.get_setting("ui_lang", 0))
        except Exception:
            v = 0
        old = getattr(self, "_lang_last", None) or "?"
        self.set_setting("ui_lang", v, reload_settings=True)
        self._refresh_menu()
        self._lang_last = self._lang()
        self._set_log("ui_lang", old, _LANG_CODES[v] if 0 <= v < len(_LANG_CODES) else v)

    def _set_log(self, key, old, new, extra="", force=False):
        """设置页操作的统一日志：[SET] 键名: 旧值 -> 新值（英文；不写对话名、搜索词，对话 id 由 _scrub 匿名化）。"""
        self._log("INFO", f"{key}: {old} -> {new}" + (f" ({extra})" if extra else ""), mod="SET", force=force)

    def _switch_cb(self, key, mod="SET", pre=None):
        """普通开关：pre(value) 先执行，再记 [SET] 日志（开关只在值变化时回调，旧值 = 新值取反），需要时刷新设置页。
        dev_log 开关本身强制记录（关掉的那一下也要留痕）。"""
        def cb(value=None, *a):
            self._cfg_reset()   # 客户端已经写好了新值
            if pre:
                pre(value)
            try:
                new = bool(value) if value is not None else bool(self.get_setting(key, False))
            except Exception:
                new = value
            self._set_log(key, (not new) if isinstance(new, bool) else "?", new, force=key == "dev_log")
            self._ui_refresh(key, from_switch=True)
        return cb

    def _on_enabled(self, value=None):
        run_on_ui_thread(lambda: self._reapply("enabled_on" if value else "enabled_off"))

    def _on_use_hooks(self, value=None):
        if value:
            self._hook_dead = False   # 用户重新打开：再试一次
            self._hook_fail = ""
        run_on_ui_thread(lambda: (self._apply_mode("use_hooks"), self._reapply("use_hooks")))

    def _on_recover(self, value=None):
        self._recov = {}
        run_on_ui_thread(lambda: self._refresh_chat())

    # ============================================================ settings page

    def create_settings(self):
        self._memo = {}
        self._memo_until = time.time() + 1.0
        return self._fix_rows(self._build_settings())

    def _fix_rows(self, items):
        """exteraless：带副标题的 Text 给随内容变化的 link_alias（副标题变了才会重绘）；
        子页入口行给只跟标题有关的固定 key（打开的子页能在新设置树里找回）。子页同样处理。"""
        for it in items or []:
            try:
                sub = getattr(it, "subtext", None)
                # Nagram XF：有 link_alias 时长按只弹「复制链接」，不调 on_long_click，所以带长按的行不加
                if isinstance(it, Text) and sub and not getattr(it, "link_alias", None) and \
                        (self._exteraless or not getattr(it, "on_long_click", None)):
                    raw = f"{it.text}\0{sub}\0{getattr(it, 'icon', '')}\0{getattr(it, 'red', False)}"
                    it.link_alias = "r%08x" % (zlib.crc32(raw.encode("utf-8")) & 0xffffffff)
                f = getattr(it, "create_sub_fragment", None)
                if f is not None and isinstance(it, Text) and self._exteraless and not getattr(it, "key", None):
                    raw = f"{it.text}\0{getattr(it, 'icon', '')}"
                    it.key = "vpp_sub_%08x" % (zlib.crc32(raw.encode("utf-8")) & 0xffffffff)
                if f is not None and not getattr(f, "_vpp_fixed", False):
                    g = (lambda fn: (lambda: self._fix_rows(fn())))(f)
                    g._vpp_fixed = True
                    it.create_sub_fragment = g
            except Exception:
                pass
        return items

    def _ui_refresh(self, why="", from_switch=False):
        """合并 150ms 内的多次请求，触发一次设置页重建。exteraless 拨开关后自己会重建，跳过。"""
        if from_switch and self._exteraless:
            return
        if getattr(self, "_ui_refresh_pending", False):
            return
        self._ui_refresh_pending = True

        def go():
            self._ui_refresh_pending = False
            if not self._alive:
                return
            try:
                self._ui_rev = getattr(self, "_ui_rev", 0) + 1
                self.set_setting("ui_rev", self._ui_rev, reload_settings=True)
            except Exception as e:
                self._err("ui_refresh", e, mod="SET")
        try:
            run_on_ui_thread(go, 150)
        except Exception:
            go()

    def _tip_items(self):
        t = self._t
        out = []
        if self._ssd:
            out.append(Text(text=t("tip_ssd"), subtext=t("tip_ssd_sub"), icon="msg_warning", accent=True))
        if self._hook_dead and bool(self.get_setting("use_hooks", True)):
            out.append(Text(text=t("tip_fb"), subtext=t("tip_fb_sub"), icon="msg_warning", accent=True))
        if self._exc_tip_visible():   # 整个插件唯一的一条建议
            out.append(Text(text=t("tip_exc"), icon="msg_info", accent=True, create_sub_fragment=self._exc_page))
        return out + [Divider()] if out else []

    def _build_settings(self):
        """顺序：顶部提示 → 通用（界面语言） → 打码（总开关 → 记录打码 → 生效范围 → 例外 → 记录 → 重新遮住已点开的剧透 → 显示小锁标记）
        → 高级（使用 Hook） → 开发者日志。"""
        t = self._t
        return [
            *self._tip_items(),
            Header(text=t("h_general")),
            Selector(key="ui_lang", text=t("lang"), default=0, items=_LANGS, icon="msg_language",
                     on_change=self._on_lang_change),
            Divider(),
            Header(text=t("h_blur")),
            Switch(key="enabled", text=t("enabled"), default=True, subtext=t("enabled_sub"), icon=_ICON_MAIN,
                   on_change=self._switch_cb("enabled", pre=self._on_enabled)),
            Switch(key="rec_on", text=t("rec_on"), default=True, subtext=t("rec_on_sub"), icon="msg_stats",
                   on_change=self._switch_cb("rec_on")),
            Text(text=t("scope"), subtext=self._scope_summary(), icon="msg_settings",
                 create_sub_fragment=self._scope_page),
            Text(text=t("exc"), subtext=self._exc_summary(), icon="msg_block", create_sub_fragment=self._exc_page),
            Text(text=t("rec"), subtext=self._rec_summary(), icon="msg_list", create_sub_fragment=self._records_page),
            Switch(key="recover_revealed", text=t("recover"), default=False, subtext=t("recover_sub"), icon="msg_photos",
                   on_change=self._switch_cb("recover_revealed", pre=self._on_recover)),
            Switch(key="badge_on", text=t("badge_on"), default=True, subtext=t("badge_on_sub"), icon="msg_secret",
                   on_change=self._switch_cb("badge_on", pre=self._on_badge)),
            Divider(),
            Header(text=t("h_adv")),
            Switch(key="use_hooks", text=t("use_hooks"), default=True, subtext=t("use_hooks_sub"), icon="msg_settings",
                   on_change=self._switch_cb("use_hooks", pre=self._on_use_hooks)),
            Divider(),
            Header(text=t("h_log")),
            Switch(key="dev_log", text=t("log_on"), default=True, subtext=t("log_on_sub"),
                   icon="msg_log", on_change=self._on_log_switch),
            Text(text=t("log_view"), subtext=t("log_count", n=len(self._log_entries())), icon="msg_stats",
                 create_sub_fragment=self._log_items),
            Divider(text=t("footer")),
        ]
