"""
Auto Chat Translate — 让 Telegram 的“翻译为 xx”变成真·自动翻译

原理（零 Hook）：
  TranslateController 判定某个对话“可翻译”时会发出
  NotificationCenter.dialogIsTranslatable，聊天页随即弹出“翻译为中文”栏。
  插件监听这个事件，调用官方的 toggleTranslatingDialog(dialogId, True)，
  和手动点那个按钮走同一条代码路径；翻译引擎、目标语言都沿用客户端设置。
  同时监听 dialogTranslate，区分每次开/关是插件做的还是你手动做的。

功能：
  - 双重开关：客户端插件列表里的开关 + 插件设置里的「自动开启整聊翻译」，两个都开才工作
  - 插件记录：给用户看，插件在哪个对话、什么时候替你点了“翻译为…”
  - 开发者日志：英文完整运行报告（事件、状态快照、判断过程、耗时、完整报错堆栈），可一键复制
  - 资料页简介自动翻译（1.5.0）：打开用户、群组或频道资料页时，简介的语言如果是客户端会弹
    “翻译为…”的语言（识别得出、且不在「不翻译的语言」里），就用客户端的翻译器翻译，
    译文直接替换资料页里的简介文字（1.9.3 起，原位显示），简介下方「个人简介」标签旁多一个同样样式的小按钮，
    点它在「原文」和「译文」之间切换。需要 Nagram 系翻译器（exteraless / Nagram XF）。
    资料页结构认不出时才退回旧的底部提示条。
  - 例外设置（1.6.0）：「翻译为…」和简介各有一套，互不合并，规则相同：
    · DC 例外：排除 DC1–DC5，DC 用客户端资料页同样的方法识别（用户看头像所在 DC，群组/频道优先看统计 DC）
    · 具体例外：按私聊 / 机器人 / 群组 / 频道分类，搜索并勾选
      （1.9.4：搜索词只在内存里，离开或再次打开子页就清空；有搜索词时顶部有「清除搜索」一行）
    两种例外同时生效：命中任何一个就不处理。
  - 聊天右上角 ⋮ 菜单「翻译状态」：当前对话的翻译是手动开启、插件自动开启，还是未开启
  - 频道评论区（1.9.2）：评论区的对话就是频道的讨论组，客户端的「翻译为…」栏和翻译状态都按讨论组存，
    评论区和讨论组共用一份。插件照客户端的做法：评论区跟随讨论组（例外按讨论组；生效范围 1.9.8 起单列「频道评论区」，归在频道下），
    记录里显示为「频道名 · 评论」，点开回到频道里的那条帖子。
  - 新对话（1.9.3）：不在对话列表里的频道预览、第一次打开的机器人等，类型、名字、DC 从对话对象本身读
    （MessagesController 没有时读当前聊天页的 getCurrentChat / getCurrentUser），和其他对话一样按生效范围、例外处理。
  - 设置界面语言：中文（默认）/ Русский / English / فارسی

兼容：exteraless、Nagram XF（plugin 版）、exteraGram / AyuGram（exteraGram 插件 SDK）。
"""

__id__ = "auto_chat_translate"
__name__ = "自动翻译 Auto Chat Translate"
__description__ = "检测到“翻译为…”时自动开启整聊翻译；资料页简介自动翻译（译文原位显示，可切原文）。插件记录、开发者日志、翻译来源，界面支持中/俄/英/波斯语。零 Hook。"
__author__ = "@XVSVT"
__version__ = "1.9.10"
__min_version__ = "11.12.0"
# exteraless 权限模型：只需要 messages.read（监听 NotificationCenter）。ui 默认授予。
__permissions__ = ["messages.read"]

import sys
import threading
import time
import traceback
import zlib
import re
import hmac
import hashlib
import os

from base_plugin import BasePlugin, MenuItemData, MenuItemType
from android_utils import run_on_ui_thread, copy_to_clipboard
from client_utils import get_messages_controller, get_notification_center, get_last_fragment
from hook_utils import get_private_field
from ui.settings import Header, Switch, Divider, Text, Selector, Input
from ui.alert import AlertDialogBuilder
from java import jclass, dynamic_proxy

# ---------------------------------------------------------------- 资源上限（1.9.1 起集中在这里）
_LOG_LIMIT = 1500             # 开发者日志最多保留的行数
_LOG_CHARS = 300_000          # 日志总字数上限（约 0.6 MB 内存），和 _LOG_LIMIT 行数上限同时生效
_LINE_CHARS = 600             # 单行日志的字数上限，超长（异常信息等）截断
_REC_LIMIT = 500              # 插件记录（用户可见的时间线）最多保留的条数
_SRC_LIMIT = 3000             # 对话翻译来源表（插件开启 / 手动）最多保留的对话数
_MAN_LIMIT = 3000             # 人工记录展示信息最多保留的对话数
_EXC_LIMIT = 5000             # 每套具体例外、每套「仍自动翻译」各自最多保留的对话数
_DEDUPE_LIMIT = 500           # 相同跳过原因去重表的条数（内存）
_STATE_LIMIT = 5000           # 每个对话翻译状态 / 翻译栏隐藏状态表的条数（内存）
_BIO_REC_LIMIT = 300          # 简介记录 10 分钟去重表的条数（内存）
_BIO_CACHE_LIMIT = 200        # 简介译文缓存的条数（内存，不落盘）
_BIO_CACHE_CHARS = 4000       # 原文或译文超过这个字数就不进简介译文缓存
_BIO_SEEN_LIMIT = 50          # 已处理过的资料页表的条数（内存）
_BIO_UI_LIMIT = 6             # 同时挂着原位译文（监听器 + 切换按钮）的资料页数（内存），超出时最旧的先清理
_ANON_LIMIT = 2000            # 日志匿名编号缓存的条数（内存），满了整体清空
_LNAME_LIMIT = 300            # 语言显示名缓存的条数（内存）
_META_LIMIT = 20_000          # 对话索引之外临时查到的 DC 缓存上限（内存）
_TITLE_CHARS = 256            # 保存的对话名字数上限
_FIELD_CHARS = 64             # 保存的短字段（类型、语言、来源、编号等）字数上限
_QUERY_CHARS = 200            # 例外搜索词字数上限

_SRC_KEY = "dialog_sources"          # {"acc:did": "p" | "m"}  p=插件开启 m=手动/客户端
_LEGACY_SEEN_KEY = "auto_enabled_dialogs"
_ANON_KEY = "anon_salt"       # 本机随机盐：日志里的对话 id 换成稳定的匿名编号，盐本身不进报告
_RE_ID = re.compile(r"(?<![\w.])-?\d{6,}(?![\w.])")       # 对话/用户 id、电话号码等长数字
_RE_AT = re.compile(r"@[A-Za-z][A-Za-z0-9_]{3,}")          # @用户名
_LOG_KEY = "dev_log_lines"           # 开发者日志（英文）。1.6.3 前误用 "dev_log"，与开关同名，写日志会把开关覆盖回开启
_REC_KEY = "plugin_records"          # 插件记录（给用户看）
_MAN_KEY = "manual_meta"             # 人工记录的展示信息 {"acc:did": record}
_LOG_SHOW = 100
_REC_SHOW = 100
_PERSIST_DELAY = 15.0                # 日志和记录合并写入的间隔（秒），在后台线程写

# ---------------------------------------------------------------- i18n (仅界面；日志固定英文)

_LANGS = ["中文", "Русский", "English", "فارسی"]

# 界面文字（中 / 俄 / 英 / 波斯）。1.8.3 起合并为一张表，不再分批追加。
_T = {
    'zh': {
        'st_lang_v': '原文 {a} → 译成 {b}',
        'lang_unknown': '未识别',
        'man_on': '有：你手动开启过翻译',
        'man_off': '有：你手动关闭过翻译',
        'man_hide': '有：你点 × 关过翻译栏',
        'auto': '自动开启整聊翻译',
        'auto_sub': '插件自己的开关，与客户端里的插件开关互相独立，两个都打开才工作',
        'lang': '界面语言',
        'groups': '群组',
        'sc_contacts': '联系人',
        'sc_noncontacts': '非联系人',
        'sc_gbasic': '普通群组',
        'sc_cmt': '频道评论区',
        'sc_part': '部分开启 {n}/{m}',
        'channels': '频道',
        'private': '私聊',
        'bots': '机器人',
        'h_log': '开发者日志',
        'log_view': '查看开发者日志',
        'log_count': '{n} 条 · 英文',
        'log_copy': '复制完整报告',
        'log_clear': '清空全部日志',
        'close': '关闭',
        'copy': '复制',
        'footer': '反馈问题时，打开查看开发者日志，复制完整报告发给开发者即可。',
        'menu': '翻译状态',
        'st_title': '翻译状态',
        'st_type': '对话类型',
        'st_now': '整聊翻译',
        'st_on': '已开启',
        'st_off': '未开启',
        'st_by': '由谁开启',
        'by_plugin': '插件自动开启',
        'by_manual': '你手动开启',
        'by_client': '客户端自动开启',
        'by_earlier': '客户端原有状态（插件接管前已开启，或来自缓存）',
        'st_bar': '翻译栏',
        'bar_shown': '已出现（客户端判定需要翻译）',
        'bar_hidden': '你点 × 关掉了',
        'bar_no': '未出现（客户端未判定需要翻译）',
        'st_lang': '语言',
        'st_plugin': '插件',
        'pl_auto_off': '不会自动开启（「翻译为…」自动开启已关闭）',
        'pl_na': '不会自动开启（客户端翻译不可用：需在客户端开启聊天自动翻译，并且有 Premium 或使用非 Telegram 翻译源）',
        'pl_scope': '不会自动开启（此类对话不在生效范围内）',
        'pl_ok': '翻译栏出现时会自动开启',
        'pl_on': '无需操作（已在翻译）',
        'pl_man': '不会自动开启（有人工记录）',
        'takeover_fail': '未能开启翻译',
        'rec_count': '共 {n} 条',
        'rec_empty': '暂无记录',
        'rec_clear': '删除全部记录',
        'rec_cleared': '已删除全部记录',
        'rec_unknown_chat': '未知对话',
        'cmt_title': '{c} · 评论',
        't_cmt': '评论区',
        'cmt_note': '发生在这个频道的评论区。评论区就是讨论组「{g}」，和它共用同一个翻译状态：在评论区开关翻译，讨论组里也跟着变；生效范围看「频道评论区」，例外按这个讨论组。',
        'st_cmt': '讨论组：频道「{c}」的评论区就是这里，共用这里的翻译状态',
        'cmt_grp': '{g}（{c} · 评论）',
        'cmt_tip': '频道评论区与讨论组在客户端共用翻译状态，评论区开启后讨论组也显示为已翻译；例外按讨论组判断。',
        't_private': '私聊',
        't_bot': '机器人',
        't_secret': '私密聊天',
        't_group': '群组',
        't_supergroup': '超级群组',
        't_forum': '话题群组',
        't_channel': '频道',
        't_unknown': '未知',
        'rec_intro': '没有人工记录的地方，插件看到“翻译为…”就替你点；你自己点过“翻译为…”、“显示原文”或关掉过翻译栏的地方，插件不再碰。删除某处的人工记录后，下次打开那里插件会重新代点。点按任意一条可打开对话或删除。',
        'takeover': '删除人工记录并开启翻译',
        'turn_on_now': '立即开启翻译',
        'takeover_done': '已开启翻译',
        'k_auto': '插件代点',
        'k_mon': '人工点了翻译',
        'k_moff': '人工点了显示原文',
        'man_head': '人工记录（{n} 处，插件不会代点）',
        'man_none': '暂无人工记录',
        'tl_head': '全部记录（{n} 条）',
        'opt_open': '打开对话',
        'opt_clear': '删除人工记录',
        'man_cleared': '已删除人工记录，之后翻译栏出现时插件会自动开启',
        'man_clear_all': '删除全部人工记录',
        'man_all_cleared': '已删除全部人工记录',
        'st_manual': '人工记录',
        'st_manual_yes': '有',
        'st_manual_no': '无',
        'opt_del': '删除这条记录',
        'rec_deleted': '已删除这条记录',
        'k_man': '人工记录',
        'tl_tip': '点按一条记录可打开对话或删除它',
        'log_on': '记录开发者日志',
        'log_on_sub': '关闭后不再写入任何日志，已有日志保留',
        'log_copy_sub': '含环境、设置和全部日志，发给开发者用',
        'log_copied': '完整报告已复制',
        'log_cleared': '已清空全部日志',
        'log_empty': '暂无日志',
        'log_off_note': '日志记录已关闭',
        'log_line_copied': '这一行已复制',
        'log_tip': '显示最近 {n} 条，最新的在最上面。每条是一次完整的判断过程，点按可查看全部分支并复制。',
        'log_recent': '最近日志',
        'lvl_all': '共 {n} 条 · 报错 {e} · 警告 {w}',
        'k_mhide': '人工关掉了翻译栏',
        'bio_auto': '自动翻译资料页简介',
        'bio_auto_sub': '打开用户、群组或频道资料页时，简介是客户端会弹“翻译为…”的语言就自动翻译，译文直接替换资料页里的简介；点「个人简介」旁的「原文」按钮可切回原文',
        'bio_na': '当前客户端没有可用的翻译器，此功能不可用',
        'bio_full': '全文',
        'bio_title': '简介译文',
        'bio_pill_orig': '原文',
        'bio_pill_tr': '译文',
        'k_bio': '插件翻译了简介',
        'exc_chat': '「翻译为…」例外设置',
        'exc_bio': '简介翻译例外设置',
        'exc_sum': '排除 {dc} · 具体例外 {n} 处',
        'exc_dc_none': '无 DC',
        'exc_intro_chat': '例外用来避免无意义的自动翻译：本来就看得懂的地方，插件不再自动点“翻译为…”。DC 例外整体排除；被 DC 排除的对话可在分类里单独设为仍自动翻译。',
        'exc_intro_bio': '例外用来避免无意义的自动翻译：本来就看得懂的简介，插件不再自动翻译。DC 例外整体排除；被 DC 排除的对话可在分类里单独设为仍自动翻译。',
        'h_dc': 'DC 例外',
        'dc_item': '排除 {n}',
        'dc_loc1': '美国迈阿密 · 多为美洲号码（如 +1）',
        'dc_loc2': '荷兰阿姆斯特丹 · 多为部分欧洲号码',
        'dc_loc4': '荷兰阿姆斯特丹 · 多为欧洲等地号码',
        'dc_name0': 'DC 未知',
        'dc_loc0': '读不到 DC 的对话 · 多为没设头像的用户、群组或频道',
        'dc_loc5': '新加坡 · 多为亚太号码（如 +86）',
        'dc_tip': 'DC 用客户端资料页显示 DC 的同一方法识别：用户看头像所在 DC，群组和频道优先看统计 DC，其次看头像。识别不出 DC 的（如没有头像）归入「DC 未知」，可以像其他 DC 一样整体排除。DC3 已多年不接受注册、几乎没有用户，所以不列出。',
        'h_spec': '具体例外（{n} 处）',
        'cat_private': '私聊',
        'cat_bot': '机器人',
        'cat_group': '群组',
        'cat_channel': '频道',
        'cat_sub': '已选 {n} 处',
        'clr_exc': '清除所有具体例外（{n}）',
        'clr_exc_done': '已清除所有具体例外',
        'clr_allow': '清除所有「仍自动翻译」（{n}）',
        'clr_allow_done': '已清除所有「仍自动翻译」',
        'clr_all': '清除所有具体设置（{n}）',
        'clr_all_sub': '具体例外和「仍自动翻译」一起清除',
        'clr_all_done': '已清除所有具体设置',
        'search': '搜索',
        'search_sub': '点按输入名称或 @用户名',
        'search_cur': '当前：{q}',
        'search_clr': '清除搜索（{n} 个结果）',
        'h_sel': '已选（{n}）',
        'h_cov': '{dc} 已整体例外（{n}）',
        'cov_tip': '这些对话已被 DC 例外覆盖，插件默认不自动翻译。打开开关 = 仍让插件自动翻译这里。取消该 DC 的例外后，它们恢复为普通条目。',
        'cov_off': '⊘ {dc} 已例外 · 打开=仍自动翻译',
        'st_exc_allow': '{n} 已整体设为例外，但此对话设为仍自动翻译',
        'h_all': '全部（{n}）',
        'h_found': '搜索结果（{n}）',
        'list_more': '只显示前 {n} 个，用搜索可以找到其余的。列表来自已加载的对话，以及插件记录里出现过的地方。',
        'list_none': '没有找到',
        'tip_title': '建议先设置例外',
        'tip_sub': '中文用户建议在「翻译为…」和简介里都排除 DC5',
        'tip_body': '设置例外可以避免无意义的自动翻译。\n\n中文用户建议在「翻译为…」和简介两个例外设置里都排除 DC5：很多中文用户的账号在 DC5，这样能避开大量本来就看得懂的中文聊天和简介。\n\n也可以在具体例外里按私聊、机器人、群组、频道逐个勾选。',
        'tip_apply': '两处都排除 DC5',
        'tip_done': '已在两个例外设置里排除 DC5',
        'st_exc': '例外',
        'st_exc_dc': '{n} 已整体设为例外',
        'st_exc_spec': '此对话已单独设为例外',
        'st_exc_none': '无',
        'pl_exc': '不会自动开启（此对话属于例外）',
        'h_general': '通用',
        'h_chat': '「翻译为…」自动开启',
        'h_bio': '简介自动翻译',
        'rec_view_chat': '「翻译为…」插件记录',
        'rec_view_bio': '简介插件记录',
        'rec_intro_bio': '这里只记录简介自动翻译：每次插件翻译了某处的简介就记一条，同一处 10 分钟内只记一条。点按可打开资料页或删除。',
        'indep_chat': '只管聊天顶部的“翻译为…”栏，与简介互不影响。',
        'indep_bio': '只管资料页的简介，与「翻译为…」互不影响。',
        'h_log_entry': '日志详情',
        'scope_chat': '「翻译为…」生效范围',
        'scope_bio': '简介生效范围',
        'scope_none': '未选择任何类型（不会自动翻译）',
        'scope_sep': '、',
        'scope_intro_chat': '选择「翻译为…」在哪些类型的对话里自动开启。和简介的生效范围分开设置。',
        'scope_intro_bio': '选择在哪些类型的资料页自动翻译简介。和「翻译为…」的生效范围分开设置。',
    },
    'ru': {
        'st_lang_v': 'оригинал {a} → на {b}',
        'lang_unknown': 'не определён',
        'man_on': 'есть: вы сами включили перевод',
        'man_off': 'есть: вы сами выключили перевод',
        'man_hide': 'есть: вы закрыли панель перевода',
        'auto': 'Автоматически переводить чат',
        'auto_sub': 'Собственный переключатель плагина, не зависит от переключателя в списке плагинов — работает, только если включены оба',
        'lang': 'Язык интерфейса',
        'groups': 'Группы',
        'sc_contacts': 'Контакты',
        'sc_noncontacts': 'Не контакты',
        'sc_gbasic': 'Обычные группы',
        'sc_cmt': 'Комментарии канала',
        'sc_part': 'Частично {n}/{m}',
        'channels': 'Каналы',
        'private': 'Личные чаты',
        'bots': 'Боты',
        'h_log': 'Журнал разработчика',
        'log_view': 'Открыть журнал',
        'log_count': 'Записей: {n} · English',
        'log_copy': 'Копировать полный отчёт',
        'log_clear': 'Очистить весь журнал',
        'close': 'Закрыть',
        'copy': 'Копировать',
        'footer': 'Чтобы сообщить о проблеме, откройте журнал и скопируйте полный отчёт.',
        'menu': 'Статус перевода',
        'st_title': 'Статус перевода',
        'st_type': 'Тип чата',
        'st_now': 'Перевод чата',
        'st_on': 'включён',
        'st_off': 'выключен',
        'st_by': 'Кто включил',
        'by_plugin': 'плагин',
        'by_manual': 'вы',
        'by_client': 'клиент автоматически',
        'by_earlier': 'состояние клиента до плагина (или из кэша)',
        'st_bar': 'Панель перевода',
        'bar_shown': 'показана (клиент считает, что нужен перевод)',
        'bar_hidden': 'вы закрыли её ×',
        'bar_no': 'не показана (клиент считает, что перевод не нужен)',
        'st_lang': 'Язык',
        'st_plugin': 'Плагин',
        'pl_auto_off': 'не включит (автовключение «Перевести на…» выключено)',
        'pl_na': 'не включит (перевод в клиенте недоступен: нужна опция автоперевода и Premium либо не-Telegram переводчик)',
        'pl_scope': 'не включит (этот тип чата вне области)',
        'pl_ok': 'включит перевод, когда появится панель',
        'pl_on': 'ничего не нужно (уже переводится)',
        'pl_man': 'не включит (есть ручная запись)',
        'takeover_fail': 'Не удалось включить перевод',
        'rec_count': 'Записей: {n}',
        'rec_empty': 'Пока пусто: плагин ещё ничего не включал',
        'rec_clear': 'Удалить все записи',
        'rec_cleared': 'Все записи удалены',
        'rec_unknown_chat': 'Неизвестный чат',
        'cmt_title': '{c} · комментарии',
        't_cmt': 'комментарии',
        'cmt_note': 'Это было в комментариях канала. Комментарии — это группа обсуждения «{g}», у них общее состояние перевода: если включить или выключить перевод в комментариях, он изменится и в группе. Область действия — «Комментарии канала», исключения — по этой группе.',
        'st_cmt': 'Группа обсуждения: комментарии канала «{c}» — это этот чат, состояние перевода общее',
        'cmt_grp': '{g} ({c} · комментарии)',
        'cmt_tip': 'У комментариев канала и группы обсуждения общий перевод: включён в комментариях — группа тоже показана переведённой. Исключения — по группе.',
        't_private': 'личный чат',
        't_bot': 'бот',
        't_secret': 'секретный чат',
        't_group': 'группа',
        't_supergroup': 'супергруппа',
        't_forum': 'форум',
        't_channel': 'канал',
        't_unknown': 'неизвестно',
        'rec_intro': 'Где нет ручной записи, плагин сам нажимает «Перевести на…». Где вы сами нажимали «Перевести» или «Показать оригинал», плагин ничего не делает. Удалите ручную запись, чтобы плагин снова взял чат.',
        'takeover': 'Удалить запись и перевести',
        'turn_on_now': 'Перевести сейчас',
        'takeover_done': 'Перевод включён',
        'k_auto': 'нажал плагин',
        'k_mon': 'вы включили',
        'k_moff': 'вы показали оригинал',
        'man_head': 'Ручные записи ({n}, плагин не нажимает)',
        'man_none': 'Ручных записей нет',
        'tl_head': 'Все записи ({n})',
        'opt_open': 'Открыть чат',
        'opt_clear': 'Удалить ручную запись',
        'man_cleared': 'Ручная запись удалена. Плагин включит перевод, когда появится панель',
        'man_clear_all': 'Удалить все ручные записи',
        'man_all_cleared': 'Все ручные записи удалены',
        'st_manual': 'Ручная запись',
        'st_manual_yes': 'есть',
        'st_manual_no': 'нет',
        'opt_del': 'Удалить запись',
        'rec_deleted': 'Запись удалена',
        'k_man': 'ручная запись',
        'tl_tip': 'Нажмите на запись, чтобы открыть чат или удалить её',
        'log_on': 'Вести журнал разработчика',
        'log_on_sub': 'Если выключить, новые строки не пишутся, старые остаются',
        'log_copy_sub': 'Окружение, настройки и весь журнал — для разработчика',
        'log_copied': 'Отчёт скопирован',
        'log_cleared': 'Журнал очищен',
        'log_empty': 'Журнал пуст',
        'log_off_note': 'Журнал выключен',
        'log_line_copied': 'Строка скопирована',
        'log_tip': 'Последние {n} записей, новые сверху. Каждая запись — одна проверка целиком; нажмите, чтобы увидеть все ветви и скопировать.',
        'log_recent': 'Последние записи',
        'lvl_all': 'Всего {n} · ошибок {e} · предупреждений {w}',
        'k_mhide': 'вы закрыли панель перевода',
        'bio_auto': 'Автоперевод описания профиля',
        'bio_auto_sub': 'При открытии профиля пользователя, группы или канала описание переводится, если клиент предложил бы «Перевести на…» для этого языка. Перевод показывается прямо на месте описания; кнопка «Оригинал» рядом с подписью возвращает исходный текст',
        'bio_na': 'В этом клиенте нет доступного переводчика, функция недоступна',
        'bio_full': 'Полностью',
        'bio_title': 'Перевод описания',
        'bio_pill_orig': 'Оригинал',
        'bio_pill_tr': 'Перевод',
        'k_bio': 'плагин перевёл описание',
        'exc_chat': 'Исключения для «Перевести на…»',
        'exc_bio': 'Исключения для перевода описаний',
        'exc_sum': 'Исключены {dc} · отдельных: {n}',
        'exc_dc_none': 'DC нет',
        'exc_intro_chat': 'Исключения нужны, чтобы избежать бессмысленного автоперевода: там, где вы и так всё понимаете, плагин не нажимает «Перевести на…». DC исключается целиком; для отдельных чатов в нём можно оставить автоперевод в разделах по типам.',
        'exc_intro_bio': 'Исключения нужны, чтобы избежать бессмысленного автоперевода описаний, которые вы и так понимаете. DC исключается целиком; для отдельных чатов в нём можно оставить автоперевод в разделах по типам.',
        'h_dc': 'Исключения по DC',
        'dc_item': 'Исключить {n}',
        'dc_loc1': 'Майами, США · чаще номера Америки (+1)',
        'dc_loc2': 'Амстердам · часть европейских номеров',
        'dc_loc4': 'Амстердам · европейские и другие номера',
        'dc_name0': 'DC неизвестен',
        'dc_loc0': 'Чаты, у которых DC не определить · обычно без аватара',
        'dc_loc5': 'Сингапур · чаще номера Азии (+86 и др.)',
        'dc_tip': 'DC определяется так же, как в профиле клиента: у пользователя по DC аватара, у групп и каналов сначала по DC статистики, потом по аватару. Если DC определить нельзя (нет аватара), чат попадает в «DC неизвестен», который можно исключить как обычный DC. DC3 не показан: он давно не принимает регистрации, и пользователей там почти нет.',
        'h_spec': 'Отдельные исключения ({n})',
        'cat_private': 'Личные чаты',
        'cat_bot': 'Боты',
        'cat_group': 'Группы',
        'cat_channel': 'Каналы',
        'cat_sub': 'Выбрано: {n}',
        'clr_exc': 'Удалить все отдельные исключения ({n})',
        'clr_exc_done': 'Все отдельные исключения удалены',
        'clr_allow': 'Удалить все «всё же автоперевод» ({n})',
        'clr_allow_done': 'Все «всё же автоперевод» удалены',
        'clr_all': 'Сбросить все отдельные настройки ({n})',
        'clr_all_sub': 'Исключения и «всё же автоперевод» вместе',
        'clr_all_done': 'Все отдельные настройки сброшены',
        'search': 'Поиск',
        'search_sub': 'Нажмите, чтобы ввести название или @имя',
        'search_cur': 'Сейчас: {q}',
        'search_clr': 'Сбросить поиск ({n})',
        'h_sel': 'Выбрано ({n})',
        'h_cov': '{dc} исключён целиком ({n})',
        'cov_tip': 'Эти чаты уже покрыты исключением DC, плагин их не переводит. Включите переключатель, чтобы плагин всё же переводил здесь автоматически. После снятия исключения DC они снова станут обычными.',
        'cov_off': '⊘ {dc} исключён · вкл = всё же автоперевод',
        'st_exc_allow': 'весь {n} в исключениях, но для этого чата автоперевод оставлен',
        'h_all': 'Все ({n})',
        'h_found': 'Найдено ({n})',
        'list_more': 'Показаны первые {n}. Остальные можно найти поиском. Список берётся из загруженных чатов и мест из записей плагина.',
        'list_none': 'Ничего не найдено',
        'tip_title': 'Сначала настройте исключения',
        'tip_sub': 'Китайским пользователям: исключить DC5 в обоих разделах',
        'tip_body': 'Исключения помогают избежать бессмысленного автоперевода.\n\nНапример, китаеязычным пользователям советуют исключить DC5 в обоих разделах.\n\nВ отдельных исключениях можно выбрать конкретные чаты по категориям.',
        'tip_apply': 'Исключить DC5 в обоих',
        'tip_done': 'DC5 исключён в обоих разделах',
        'st_exc': 'Исключение',
        'st_exc_dc': 'весь {n} в исключениях',
        'st_exc_spec': 'этот чат — отдельное исключение',
        'st_exc_none': 'нет',
        'pl_exc': 'не включит (чат в исключениях)',
        'h_general': 'Общие',
        'h_chat': 'Автовключение «Перевести на…»',
        'h_bio': 'Автоперевод описания профиля',
        'rec_view_chat': 'Записи: «Перевести на…»',
        'rec_view_bio': 'Записи: описание профиля',
        'rec_intro_bio': 'Здесь только автоперевод описаний: одна запись на место не чаще раза в 10 минут. Нажмите, чтобы открыть профиль или удалить.',
        'indep_chat': 'Только панель «Перевести на…»; не зависит от описаний.',
        'indep_bio': 'Только описание профиля; не зависит от «Перевести на…».',
        'h_log_entry': 'Запись журнала',
        'scope_chat': 'Где: «Перевести на…»',
        'scope_bio': 'Где: описание профиля',
        'scope_none': 'Ничего не выбрано (автоперевод не сработает)',
        'scope_sep': ', ',
        'scope_intro_chat': 'В каких чатах автоматически включать «Перевести на…». Настраивается отдельно от описаний.',
        'scope_intro_bio': 'Для каких профилей переводить описание. Настраивается отдельно от «Перевести на…».',
    },
    'en': {
        'st_lang_v': 'original {a} → into {b}',
        'lang_unknown': 'not detected',
        'man_on': 'yes: you turned translation on yourself',
        'man_off': 'yes: you turned translation off yourself',
        'man_hide': 'yes: you closed the translate bar',
        'auto': 'Auto-enable chat translation',
        'auto_sub': "The plugin's own switch, independent of the client's plugin toggle — both must be on",
        'lang': 'Interface language',
        'groups': 'Groups',
        'sc_contacts': 'Contacts',
        'sc_noncontacts': 'Non-contacts',
        'sc_gbasic': 'Basic groups',
        'sc_cmt': 'Channel comments',
        'sc_part': 'Partly on {n}/{m}',
        'channels': 'Channels',
        'private': 'Private chats',
        'bots': 'Bots',
        'h_log': 'Developer log',
        'log_view': 'View developer log',
        'log_count': '{n} entries · English',
        'log_copy': 'Copy full report',
        'log_clear': 'Clear all logs',
        'close': 'Close',
        'copy': 'Copy',
        'footer': 'To report a problem, open the developer log and copy the full report.',
        'menu': 'Translation status',
        'st_title': 'Translation status',
        'st_type': 'Chat type',
        'st_now': 'Chat translation',
        'st_on': 'on',
        'st_off': 'off',
        'st_by': 'Turned on by',
        'by_plugin': 'the plugin',
        'by_manual': 'you',
        'by_client': 'the client automatically',
        'by_earlier': 'client state from before the plugin (or cache)',
        'st_bar': 'Translate bar',
        'bar_shown': 'shown (client says this chat needs translation)',
        'bar_hidden': 'you closed it with ×',
        'bar_no': 'not shown (client says no translation needed)',
        'st_lang': 'Language',
        'st_plugin': 'Plugin',
        'pl_auto_off': 'will not turn it on ("Translate to…" auto-enable is off)',
        'pl_na': 'will not turn it on (client translation unavailable: enable in-chat auto-translate, plus Premium or a non-Telegram provider)',
        'pl_scope': 'will not turn it on (this chat type is out of scope)',
        'pl_ok': 'will turn it on when the translate bar appears',
        'pl_on': 'nothing to do (already translating)',
        'pl_man': 'will not turn it on (manual record)',
        'takeover_fail': 'Could not turn on translation',
        'rec_count': '{n} entries',
        'rec_empty': "Nothing yet: the plugin hasn't turned on translation anywhere",
        'rec_clear': 'Delete all records',
        'rec_cleared': 'All records deleted',
        'rec_unknown_chat': 'Unknown chat',
        'cmt_title': '{c} · comments',
        't_cmt': 'comments',
        'cmt_note': 'This happened in the channel comments. The comments are the discussion group “{g}” and share one translation state with it: turning translation on or off in the comments changes it in the group too. Scope uses “Channel comments”; exceptions go on this discussion group.',
        'st_cmt': 'Discussion group: the comments of channel “{c}” are this chat and share its translation state',
        'cmt_grp': '{g} ({c} · comments)',
        'cmt_tip': 'Channel comments share one translation state with their discussion group: on in comments, the group shows translated too. Exceptions follow the group.',
        't_private': 'private chat',
        't_bot': 'bot',
        't_secret': 'secret chat',
        't_group': 'group',
        't_supergroup': 'supergroup',
        't_forum': 'forum',
        't_channel': 'channel',
        't_unknown': 'unknown',
        'rec_intro': 'Where there is no manual record, the plugin taps "Translate to…" for you. Where you tapped Translate or Show original yourself, it does nothing. Clear a chat\'s manual record to hand it back to the plugin.',
        'takeover': 'Delete record and translate',
        'turn_on_now': 'Translate now',
        'takeover_done': 'Translation turned on',
        'k_auto': 'tapped by plugin',
        'k_mon': 'you turned on',
        'k_moff': 'you showed original',
        'man_head': "Manual records ({n}, plugin won't tap)",
        'man_none': 'No manual records',
        'tl_head': 'All records ({n})',
        'opt_open': 'Open chat',
        'opt_clear': 'Delete manual record',
        'man_cleared': 'Manual record deleted. The plugin will turn translation on when the bar appears',
        'man_clear_all': 'Delete all manual records',
        'man_all_cleared': 'All manual records cleared',
        'st_manual': 'Manual record',
        'st_manual_yes': 'yes',
        'st_manual_no': 'none',
        'opt_del': 'Delete this record',
        'rec_deleted': 'Record deleted',
        'k_man': 'manual record',
        'tl_tip': 'Tap a record to open the chat or delete it',
        'log_on': 'Record developer log',
        'log_on_sub': 'When off, nothing new is written; existing lines stay',
        'log_copy_sub': 'Environment, settings and the whole log, for the developer',
        'log_copied': 'Full report copied',
        'log_cleared': 'All logs cleared',
        'log_empty': 'Log is empty',
        'log_off_note': 'Logging is off',
        'log_line_copied': 'Line copied',
        'log_tip': 'Latest {n} entries, newest first. Each entry is one full decision; tap to see every branch and copy it.',
        'log_recent': 'Recent lines',
        'lvl_all': '{n} entries · {e} errors · {w} warnings',
        'k_mhide': 'you closed the translate bar',
        'bio_auto': 'Auto-translate profile bio',
        'bio_auto_sub': 'When you open a user, group or channel profile, the bio is translated if its language is one the client would offer “Translate to…” for. The translation replaces the bio in place; tap “Original” next to the bio label to switch back',
        'bio_na': 'No translator available in this client, so this feature is unavailable',
        'bio_full': 'Full text',
        'bio_title': 'Bio translation',
        'bio_pill_orig': 'Original',
        'bio_pill_tr': 'Translation',
        'k_bio': 'plugin translated the bio',
        'exc_chat': '“Translate to…” exceptions',
        'exc_bio': 'Bio translation exceptions',
        'exc_sum': 'Excluded {dc} · {n} specific',
        'exc_dc_none': 'no DC',
        'exc_intro_chat': 'Exceptions avoid pointless auto-translation: where you already understand the language, the plugin will not tap “Translate to…”. A DC exception covers the whole DC; inside the category pages you can still keep auto-translate for single chats it covers.',
        'exc_intro_bio': 'Exceptions avoid pointless auto-translation of bios you already understand. A DC exception covers the whole DC; inside the category pages you can still keep auto-translate for single chats it covers.',
        'h_dc': 'DC exceptions',
        'dc_item': 'Exclude {n}',
        'dc_loc1': 'Miami, USA · mostly Americas numbers (+1)',
        'dc_loc2': 'Amsterdam · some European numbers',
        'dc_loc4': 'Amsterdam · European and other numbers',
        'dc_name0': 'Unknown DC',
        'dc_loc0': 'Chats whose DC can’t be read · usually no avatar',
        'dc_loc5': 'Singapore · mostly Asia-Pacific numbers (+86 etc.)',
        'dc_tip': 'The DC is read the same way the client’s profile page shows it: users by their avatar DC, groups and channels by the stats DC first, then the avatar. Where no DC can be read (no avatar), the chat falls under “Unknown DC”, which can be excluded like any other DC. DC3 is not listed: it has taken no sign-ups for years and almost no one is on it.',
        'h_spec': 'Specific exceptions ({n})',
        'cat_private': 'Private chats',
        'cat_bot': 'Bots',
        'cat_group': 'Groups',
        'cat_channel': 'Channels',
        'cat_sub': '{n} selected',
        'clr_exc': 'Clear all specific exceptions ({n})',
        'clr_exc_done': 'All specific exceptions cleared',
        'clr_allow': 'Clear all “still auto-translate” ({n})',
        'clr_allow_done': 'All “still auto-translate” cleared',
        'clr_all': 'Clear all per-chat settings ({n})',
        'clr_all_sub': 'Specific exceptions and “still auto-translate” together',
        'clr_all_done': 'All per-chat settings cleared',
        'search': 'Search',
        'search_sub': 'Tap to type a name or @username',
        'search_cur': 'Now: {q}',
        'search_clr': 'Clear search ({n} results)',
        'h_sel': 'Selected ({n})',
        'h_cov': '{dc} excluded as a whole ({n})',
        'cov_tip': 'These chats are already covered by the DC exception, so the plugin skips them. Turn a switch on to still auto-translate there. Once the DC exception is removed, they become normal entries again.',
        'cov_off': '⊘ {dc} excluded · on = still auto-translate',
        'st_exc_allow': 'all of {n} is an exception, but this chat is kept auto-translating',
        'h_all': 'All ({n})',
        'h_found': 'Results ({n})',
        'list_more': 'Showing the first {n}. Use search to find the rest. The list comes from loaded chats and places in the plugin records.',
        'list_none': 'Nothing found',
        'tip_title': 'Set up exceptions first',
        'tip_sub': 'Chinese users: exclude DC5 in both "Translate to…" and bios',
        'tip_body': 'Exceptions avoid pointless auto-translation.\n\nFor example, Chinese-speaking users are advised to exclude DC5 in both exception settings.\n\nSpecific exceptions let you pick chats by category.',
        'tip_apply': 'Exclude DC5 in both',
        'tip_done': 'DC5 excluded in both',
        'st_exc': 'Exception',
        'st_exc_dc': 'all of {n} is an exception',
        'st_exc_spec': 'this chat is a specific exception',
        'st_exc_none': 'none',
        'pl_exc': 'will not turn it on (this chat is an exception)',
        'h_general': 'General',
        'h_chat': 'Auto "Translate to…"',
        'h_bio': 'Auto-translate profile bio',
        'rec_view_chat': '"Translate to…" records',
        'rec_view_bio': 'Bio records',
        'rec_intro_bio': 'Bio auto-translation only: one entry each time the plugin translates a bio, at most one per place every 10 minutes. Tap to open the profile or delete.',
        'indep_chat': 'Only the "Translate to…" bar; independent from bios.',
        'indep_bio': 'Only profile bios; independent from "Translate to…".',
        'h_log_entry': 'Log entry',
        'scope_chat': '"Translate to…" scope',
        'scope_bio': 'Bio scope',
        'scope_none': 'Nothing selected (no auto-translation)',
        'scope_sep': ', ',
        'scope_intro_chat': 'Which kinds of chats get "Translate to…" turned on automatically. Set separately from bios.',
        'scope_intro_bio': 'Which kinds of profiles get their bio translated. Set separately from "Translate to…".',
    },
    'fa': {
        'st_lang_v': 'اصل {a} ← به {b}',
        'lang_unknown': 'تشخیص داده نشد',
        'man_on': 'دارد: خودتان ترجمه را روشن کردید',
        'man_off': 'دارد: خودتان ترجمه را خاموش کردید',
        'man_hide': 'دارد: نوار ترجمه را بستید',
        'auto': 'روشن کردن خودکار ترجمهٔ گفتگو',
        'auto_sub': 'کلید خود افزونه، مستقل از کلید افزونه در فهرست افزونه\u200cهای برنامه؛ هر دو باید روشن باشند',
        'lang': 'زبان رابط',
        'groups': 'گروه\u200cها',
        'sc_contacts': 'مخاطبان',
        'sc_noncontacts': 'غیرمخاطبان',
        'sc_gbasic': 'گروه\u200cهای عادی',
        'sc_cmt': 'نظرات کانال',
        'sc_part': 'بخشی روشن {n}/{m}',
        'channels': 'کانال\u200cها',
        'private': 'گفتگوهای خصوصی',
        'bots': 'ربات\u200cها',
        'h_log': 'گزارش توسعه\u200cدهنده',
        'log_view': 'مشاهدهٔ گزارش',
        'log_count': '{n} مورد · English',
        'log_copy': 'کپی گزارش کامل',
        'log_clear': 'پاک کردن همهٔ گزارش\u200cها',
        'close': 'بستن',
        'copy': 'کپی',
        'footer': 'برای گزارش مشکل، گزارش توسعه\u200cدهنده را باز کنید و گزارش کامل را کپی کنید.',
        'menu': 'وضعیت ترجمه',
        'st_title': 'وضعیت ترجمه',
        'st_type': 'نوع گفتگو',
        'st_now': 'ترجمهٔ گفتگو',
        'st_on': 'روشن',
        'st_off': 'خاموش',
        'st_by': 'روشن\u200cشده توسط',
        'by_plugin': 'افزونه',
        'by_manual': 'شما',
        'by_client': 'خود کلاینت',
        'by_earlier': 'وضعیت قبلی کلاینت (پیش از افزونه یا از حافظهٔ موقت)',
        'st_bar': 'نوار ترجمه',
        'bar_shown': 'نمایش داده شده (کلاینت ترجمه را لازم می\u200cداند)',
        'bar_hidden': 'شما با × بستید',
        'bar_no': 'نمایش داده نشده (کلاینت ترجمه را لازم نمی\u200cداند)',
        'st_lang': 'زبان',
        'st_plugin': 'افزونه',
        'pl_auto_off': 'روشن نمی\u200cکند (روشن\u200cشدن خودکار «ترجمه به…» خاموش است)',
        'pl_na': 'روشن نمی\u200cکند (ترجمهٔ کلاینت در دسترس نیست: ترجمهٔ خودکار گفتگو را فعال کنید، با Premium یا مترجم غیر تلگرامی)',
        'pl_scope': 'روشن نمی\u200cکند (این نوع گفتگو خارج از محدوده است)',
        'pl_ok': 'وقتی نوار ترجمه ظاهر شود روشن می\u200cکند',
        'pl_on': 'کاری لازم نیست (در حال ترجمه)',
        'pl_man': 'روشن نمی\u200cکند (سابقهٔ دستی دارد)',
        'takeover_fail': 'روشن کردن ترجمه ممکن نشد',
        'rec_count': '{n} مورد',
        'rec_empty': 'هنوز چیزی نیست: افزونه جایی ترجمه را روشن نکرده است',
        'rec_clear': 'حذف همهٔ سوابق',
        'rec_cleared': 'همهٔ سوابق حذف شد',
        'rec_unknown_chat': 'گفتگوی ناشناس',
        'cmt_title': '{c} · نظرات',
        't_cmt': 'نظرات',
        'cmt_note': 'این در بخش نظرات کانال رخ داد. بخش نظرات همان گروه گفتگوی «{g}» است و وضعیت ترجمه با آن مشترک است: روشن یا خاموش کردن ترجمه در نظرات، در گروه هم اعمال می\u200cشود. محدوده طبق «نظرات کانال» است و استثنا روی همین گروه گفتگو است.',
        'st_cmt': 'گروه گفتگو: نظرات کانال «{c}» همین گفتگو است و وضعیت ترجمه مشترک است',
        'cmt_grp': '{g} ({c} · نظرات)',
        'cmt_tip': 'نظرات کانال و گروه گفتگو یک وضعیت ترجمه دارند: روشن شدن در نظرات، گروه را هم ترجمه\u200cشده نشان می\u200cدهد. استثنا طبق گروه است.',
        't_private': 'گفتگوی خصوصی',
        't_bot': 'ربات',
        't_secret': 'گفتگوی محرمانه',
        't_group': 'گروه',
        't_supergroup': 'سوپرگروه',
        't_forum': 'انجمن',
        't_channel': 'کانال',
        't_unknown': 'ناشناس',
        'rec_intro': 'جایی که سابقهٔ دستی نیست، افزونه «ترجمه به…» را برایتان می\u200cزند. جایی که خودتان ترجمه یا «نمایش متن اصلی» را زده\u200cاید، کاری نمی\u200cکند. سابقهٔ دستی را پاک کنید تا افزونه دوباره عمل کند.',
        'takeover': 'حذف سابقه و ترجمه',
        'turn_on_now': 'همین حالا ترجمه کن',
        'takeover_done': 'ترجمه روشن شد',
        'k_auto': 'زدهٔ افزونه',
        'k_mon': 'شما روشن کردید',
        'k_moff': 'شما متن اصلی را نشان دادید',
        'man_head': 'سوابق دستی ({n}، افزونه نمی\u200cزند)',
        'man_none': 'سابقهٔ دستی نیست',
        'tl_head': 'همهٔ سوابق ({n})',
        'opt_open': 'باز کردن گفتگو',
        'opt_clear': 'حذف سابقهٔ دستی',
        'man_cleared': 'سابقهٔ دستی حذف شد. افزونه وقتی نوار ظاهر شود ترجمه را روشن می\u200cکند',
        'man_clear_all': 'حذف همهٔ سوابق دستی',
        'man_all_cleared': 'همهٔ سوابق دستی پاک شد',
        'st_manual': 'سابقهٔ دستی',
        'st_manual_yes': 'دارد',
        'st_manual_no': 'ندارد',
        'opt_del': 'حذف این سابقه',
        'rec_deleted': 'سابقه حذف شد',
        'k_man': 'سابقهٔ دستی',
        'tl_tip': 'برای باز کردن گفتگو یا حذف، روی سابقه بزنید',
        'log_on': 'ثبت گزارش توسعه\u200cدهنده',
        'log_on_sub': 'اگر خاموش باشد چیزی ثبت نمی\u200cشود؛ خطوط قبلی می\u200cمانند',
        'log_copy_sub': 'محیط، تنظیمات و کل گزارش، برای توسعه\u200cدهنده',
        'log_copied': 'گزارش کامل کپی شد',
        'log_cleared': 'همهٔ گزارش\u200cها پاک شد',
        'log_empty': 'گزارشی نیست',
        'log_off_note': 'ثبت گزارش خاموش است',
        'log_line_copied': 'خط کپی شد',
        'log_tip': 'آخرین {n} مورد، جدیدترین بالا. هر مورد یک تصمیم کامل است؛ برای دیدن همهٔ شاخه\u200cها و کپی لمس کنید.',
        'log_recent': 'خطوط اخیر',
        'lvl_all': '{n} مورد · {e} خطا · {w} هشدار',
        'k_mhide': 'شما نوار ترجمه را بستید',
        'bio_auto': 'ترجمه خودکار بیوگرافی پروفایل',
        'bio_auto_sub': 'با باز کردن پروفایل کاربر، گروه یا کانال، اگر زبان بیوگرافی از زبان\u200cهایی باشد که کلاینت برایش «ترجمه به…» نشان می\u200cدهد، ترجمه می\u200cشود. ترجمه همان\u200cجا به\u200cجای بیوگرافی نمایش داده می\u200cشود؛ با دکمهٔ «اصلی» کنار برچسب، متن اصلی برمی\u200cگردد',
        'bio_na': 'این کلاینت مترجم در دسترس ندارد، این قابلیت در دسترس نیست',
        'bio_full': 'متن کامل',
        'bio_title': 'ترجمه بیوگرافی',
        'bio_pill_orig': 'اصلی',
        'bio_pill_tr': 'ترجمه',
        'k_bio': 'افزونه بیوگرافی را ترجمه کرد',
        'exc_chat': 'استثناهای «ترجمه به…»',
        'exc_bio': 'استثناهای ترجمه بیوگرافی',
        'exc_sum': 'مستثنا: {dc} · موارد خاص: {n}',
        'exc_dc_none': 'بدون DC',
        'exc_intro_chat': 'استثناها برای جلوگیری از ترجمه خودکار بی\u200cفایده است: جایی که زبان را می\u200cفهمید، افزونه «ترجمه به…» را نمی\u200cزند. استثنای DC کل آن DC را در بر می\u200cگیرد؛ در صفحه\u200cهای دسته\u200cبندی می\u200cتوانید برای گفتگوهای جداگانه ترجمهٔ خودکار را نگه دارید.',
        'exc_intro_bio': 'استثناها برای جلوگیری از ترجمه خودکار بی\u200cفایده بیوگرافی\u200cهایی است که می\u200cفهمید. استثنای DC کل آن DC را در بر می\u200cگیرد؛ در صفحه\u200cهای دسته\u200cبندی می\u200cتوانید برای گفتگوهای جداگانه ترجمهٔ خودکار را نگه دارید.',
        'h_dc': 'استثنای DC',
        'dc_item': 'مستثنا کردن {n}',
        'dc_loc1': 'میامی، آمریکا · بیشتر شماره\u200cهای قاره آمریکا (+1)',
        'dc_loc2': 'آمستردام · بخشی از شماره\u200cهای اروپایی',
        'dc_loc4': 'آمستردام · شماره\u200cهای اروپایی و دیگر مناطق',
        'dc_name0': 'DC نامشخص',
        'dc_loc0': 'گفتگوهایی که DC آن\u200cها خوانده نمی\u200cشود · معمولاً بدون آواتار',
        'dc_loc5': 'سنگاپور · بیشتر شماره\u200cهای آسیا و اقیانوسیه (+86 و…)',
        'dc_tip': 'DC به همان روشی خوانده می\u200cشود که صفحه پروفایل کلاینت نشان می\u200cدهد: کاربران بر اساس DC آواتار، گروه\u200cها و کانال\u200cها اول بر اساس DC آمار و سپس آواتار. جایی که DC خوانده نشود (بدون آواتار)، گفتگو در «DC نامشخص» قرار می\u200cگیرد که مانند DCهای دیگر قابل استثناست. DC3 نمایش داده نمی\u200cشود: سال\u200cهاست ثبت\u200cنام نمی\u200cپذیرد و تقریباً کاربری ندارد.',
        'h_spec': 'استثناهای خاص ({n})',
        'cat_private': 'گفتگوهای خصوصی',
        'cat_bot': 'ربات\u200cها',
        'cat_group': 'گروه\u200cها',
        'cat_channel': 'کانال\u200cها',
        'cat_sub': '{n} انتخاب شده',
        'clr_exc': 'پاک کردن همه استثناهای خاص ({n})',
        'clr_exc_done': 'همه استثناهای خاص پاک شد',
        'clr_allow': 'پاک کردن همه «همچنان ترجمهٔ خودکار» ({n})',
        'clr_allow_done': 'همه «همچنان ترجمهٔ خودکار» پاک شد',
        'clr_all': 'پاک کردن همه تنظیمات تک\u200cگفتگو ({n})',
        'clr_all_sub': 'استثناهای خاص و «همچنان ترجمهٔ خودکار» با هم',
        'clr_all_done': 'همه تنظیمات تک\u200cگفتگو پاک شد',
        'search': 'جستجو',
        'search_sub': 'برای نوشتن نام یا @نام\u200cکاربری بزنید',
        'search_cur': 'اکنون: {q}',
        'search_clr': 'پاک کردن جستجو ({n} نتیجه)',
        'h_sel': 'انتخاب\u200cشده ({n})',
        'h_cov': '{dc} به\u200cطور کامل مستثنا ({n})',
        'cov_tip': 'این گفتگوها با استثنای DC پوشش داده شده\u200cاند و افزونه خودکار ترجمه نمی\u200cکند. با روشن کردن کلید، افزونه همچنان این\u200cجا را خودکار ترجمه می\u200cکند. پس از برداشتن استثنای DC، دوباره موارد عادی می\u200cشوند.',
        'cov_off': '⊘ {dc} مستثنا · روشن = همچنان ترجمهٔ خودکار',
        'st_exc_allow': 'کل {n} استثناست، اما این گفتگو همچنان خودکار ترجمه می\u200cشود',
        'h_all': 'همه ({n})',
        'h_found': 'نتایج ({n})',
        'list_more': 'فقط {n} مورد اول نمایش داده می\u200cشود؛ بقیه را با جستجو پیدا کنید. فهرست از گفتگوهای بارگذاری\u200cشده و مکان\u200cهای ثبت\u200cشده افزونه است.',
        'list_none': 'چیزی پیدا نشد',
        'tip_title': 'اول استثناها را تنظیم کنید',
        'tip_sub': 'کاربران چینی: DC5 را در هر دو بخش مستثنا کنید',
        'tip_body': 'استثناها از ترجمه خودکار بی\u200cفایده جلوگیری می\u200cکنند.\n\nبرای مثال به کاربران چینی\u200cزبان توصیه می\u200cشود DC5 را در هر دو بخش مستثنا کنند.\n\nدر استثناهای خاص می\u200cتوانید گفتگوها را بر اساس دسته انتخاب کنید.',
        'tip_apply': 'DC5 در هر دو مستثنا شود',
        'tip_done': 'DC5 در هر دو بخش مستثنا شد',
        'st_exc': 'استثنا',
        'st_exc_dc': 'کل {n} استثناست',
        'st_exc_spec': 'این گفتگو جداگانه استثناست',
        'st_exc_none': 'ندارد',
        'pl_exc': 'روشن نمی\u200cکند (این گفتگو استثناست)',
        'h_general': 'عمومی',
        'h_chat': 'روشن\u200cکردن خودکار «ترجمه به…»',
        'h_bio': 'ترجمهٔ خودکار بیو',
        'rec_view_chat': 'سوابق «ترجمه به…»',
        'rec_view_bio': 'سوابق بیو',
        'rec_intro_bio': 'فقط ترجمهٔ خودکار بیو: هر بار یک مورد، برای هر جا حداکثر هر ۱۰ دقیقه یک بار. برای باز کردن پروفایل یا حذف لمس کنید.',
        'indep_chat': 'فقط نوار «ترجمه به…»؛ مستقل از بیو.',
        'indep_bio': 'فقط بیو پروفایل؛ مستقل از «ترجمه به…».',
        'h_log_entry': 'جزئیات گزارش',
        'scope_chat': 'محدودهٔ «ترجمه به…»',
        'scope_bio': 'محدودهٔ بیو',
        'scope_none': 'هیچ نوعی انتخاب نشده (ترجمهٔ خودکار انجام نمی\u200cشود)',
        'scope_sep': '، ',
        'scope_intro_chat': '«ترجمه به…» در چه نوع گفتگوهایی خودکار روشن شود. جدا از بیو تنظیم می\u200cشود.',
        'scope_intro_bio': 'بیو در چه نوع پروفایل\u200cهایی ترجمه شود. جدا از «ترجمه به…» تنظیم می\u200cشود.',
    },
}

_LANG_CODES = ["zh", "ru", "en", "fa"]


_EXC_SCOPES = ("chat", "bio")
_EXC_CATS = ("private", "bot", "group", "channel")
# 1.9.4：例外子页的搜索词只放内存（见 _exc_query），这些是旧版落盘用过的键，加载时清掉
_Q_KEYS = frozenset(f"{sc}_q_{c}" for sc in _EXC_SCOPES for c in _EXC_CATS)
_EXC_SHOW = 40
# 只列出实际有用户的 DC：DC3 约 2020 年起不再接受注册，存量用户已迁到 DC1，几乎见不到，直接不提供
_DCS = (1, 2, 4, 5, 0)  # 0 = 读不到 DC（DC 未知），按一个独立 DC 处理
_DIALOG_INDEX_TTL = 600.0  # 对话索引（含每个对话的 DC、用户名）缓存秒数；过期后在后台重建，设置页先用旧的

_TYPE_KEYS = ("private", "bot", "secret", "group", "supergroup", "forum", "channel", "unknown")


# Chaquopy：dynamic_proxy(...) 必须直接作为基类，不能继承 SDK 里已经包装过的子类
def _trim(d, limit):
    """内存里的去重/状态表只留最近的 limit 项（dict 按插入顺序），防止长时间运行越积越多。"""
    try:
        extra = len(d) - limit
        if extra > 0:
            for k in list(d)[:extra + limit // 5]:
                d.pop(k, None)
    except Exception:
        pass


def _cap(d, limit):
    """用户自己设的表（例外、仍自动翻译、人工记录）超过上限时只删最旧的，删到正好 limit 项。"""
    try:
        extra = len(d) - limit
        if extra > 0:
            for k in list(d)[:extra]:
                d.pop(k, None)
            return extra
    except Exception:
        pass
    return 0


# ---------------------------------------------------------------- 读取已保存数据时的校验（1.9.1）
# 设置里存的东西可能被旧版本、手动改动或写坏的文件弄成任意类型：读的时候逐项检查，坏的丢掉，
# 字符串截断，超过上限只留最新的。任何一步出错都退回空值，插件加载绝不能因此失败。

_RE_KEY = re.compile(r"-?\d{1,20}:-?\d{1,20}")   # "acc:did"


def _s(v, n=_FIELD_CHARS):
    return v[:n] if isinstance(v, str) else ("" if v is None else str(v)[:n])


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


def _ok_key(k):
    return isinstance(k, str) and len(k) <= 48 and _RE_KEY.fullmatch(k) is not None


def _ld_lines(v):
    """开发者日志：只要字符串，单行截断，行数和总字数都按上限从最旧的删。"""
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


def _ld_rec(r):
    """一条插件记录 / 人工记录；不合格返回 None。只保留已知字段。"""
    if not isinstance(r, dict):
        return None
    out = {"acc": _int(r.get("acc")), "did": _int(r.get("did"))}
    try:
        out["ts"] = max(0, _int(r.get("ts", 0)))
    except Exception:
        out["ts"] = 0
    if r.get("id") is not None:
        out["id"] = _s(r.get("id"))
    out["title"] = _s(r.get("title") or "", _TITLE_CHARS)
    for f in ("type", "src", "dst", "trigger", "kind"):
        if r.get(f) is not None:
            out[f] = _s(r.get(f))
    if r.get("ctx") == "cmt":  # 1.9.2：发生在频道评论区（did 是讨论组）
        out["ctx"] = "cmt"
        out["ch"] = _s(r.get("ch") or "", _TITLE_CHARS)
        for f in ("chid", "post"):
            try:
                out[f] = max(0, _int(r.get(f, 0)))
            except Exception:
                out[f] = 0
    return out


def _ld_recs(v):
    if not isinstance(v, (list, tuple)):
        return [], (0 if v in (None, "", [], {}) else 1)
    out, bad = [], 0
    for r in v:
        try:
            x = _ld_rec(r)
        except Exception:
            x = None
        if x is None:
            bad += 1
        else:
            out.append(x)
    return out[-_REC_LIMIT:], bad


def _ld_map(v, limit, val):
    """{"acc:did": 值}：键必须是 acc:did，值交给 val 校验（返回 None 表示丢掉），只留最新的 limit 项。"""
    if not isinstance(v, dict):
        return {}, (0 if v in (None, "", [], {}) else 1)
    out, bad = {}, 0
    for k, x in v.items():
        try:
            y = val(x) if _ok_key(k) else None
        except Exception:
            y = None
        if y is None:
            bad += 1
        else:
            out[k] = y
    bad += _cap(out, limit)
    return out, bad


def _ld_src_val(x):
    return x if x in ("p", "m") else None


def _ld_exc_val(x):
    """例外 / 仍自动翻译的一项：{title, type, ts}。"""
    if not isinstance(x, dict):
        return None
    try:
        ts = max(0, _int(x.get("ts", 0)))
    except Exception:
        ts = 0
    return {"title": _s(x.get("title") or "", _TITLE_CHARS), "type": _s(x.get("type") or "unknown"), "ts": ts}



def _isa(obj, cls):
    """Java instanceof. Chaquopy's jclass has no isInstance; use Python isinstance, then Class.isInstance via forName."""
    if obj is None or cls is None:
        return False
    try:
        return isinstance(obj, cls)
    except TypeError:
        pass
    try:
        return bool(cls.isInstance(obj))
    except Exception:
        pass
    try:
        name = getattr(cls, "__javaname__", None) or getattr(cls, "__name__", "")
        return bool(jclass("java.lang.Class").forName(name).isInstance(obj))
    except Exception:
        return False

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
            self._plugin._err("observer", int(account), None, e)


# 简介翻译用到的客户端回调接口（Chaquopy：dynamic_proxy 必须直接作为基类）
class _LangOk(dynamic_proxy(jclass("org.telegram.messenger.LanguageDetector$StringCallback"))):
    def __init__(self, fn):
        super().__init__()
        self._fn = fn

    def run(self, s):
        self._fn(s)


class _LangFail(dynamic_proxy(jclass("org.telegram.messenger.LanguageDetector$ExceptionCallback"))):
    def __init__(self, fn):
        super().__init__()
        self._fn = fn

    def run(self, e):
        self._fn(e)


_TR_CB = []


def _translate_cb_class():
    """Nagram 系翻译器的回调接口；客户端没有这个类时返回 None（简介翻译不可用）。只建一次。"""
    if _TR_CB:
        return _TR_CB[0]
    try:
        iface = jclass("tw.nekomimi.nekogram.translate.Translator$Companion$TranslateCallBack")
    except Exception:
        return None

    class _TrCb(dynamic_proxy(iface)):
        def __init__(self, ok, fail):
            super().__init__()
            self._ok = ok
            self._fail = fail

        def onSuccess(self, translation):
            self._ok(translation)

        def onFailed(self, unsupported, message):
            self._fail(bool(unsupported), message)

    _TR_CB.append(_TrCb)
    return _TrCb


_BIO_VIEW_CB = []
_PILL_TAG = "act_bio_pill"


def _bio_view_cls():
    """资料页原位译文用的监听器（1.9.3）：一个对象同时实现 5 个公开接口，挂在资料页列表和切换按钮上。
    全是普通 View 监听，不是 Hook；回调里的异常一律吞掉，不能让 Java 的布局 / 触摸流程收到 Python 异常。
    客户端缺任何一个接口时返回 None，调用方退回旧的底部提示条。只建一次。"""
    if _BIO_VIEW_CB:
        return _BIO_VIEW_CB[0]
    try:
        ifaces = [jclass(n) for n in (
            "android.view.View$OnLayoutChangeListener",                              # 列表重新布局（notifyItemChanged / 数据刷新后重绑）
            "androidx.recyclerview.widget.RecyclerView$OnChildAttachStateChangeListener",  # 滚动后新绑定的简介格子挂上来
            "android.view.View$OnAttachStateChangeListener",                         # 列表从窗口卸下：资料页关闭 → 清理
            "android.view.View$OnClickListener",                                     # 切换按钮
            "android.view.View$OnTouchListener",                                     # 切换按钮按下：别让列表把这次点击当成点简介
        )]

        class _BioView(dynamic_proxy(*ifaces)):
            def __init__(self, plugin, fid):
                super().__init__()
                self._p = plugin
                self._fid = fid

            def _ev(self, kind, v=None):
                try:
                    self._p._bio_ui_event(self._fid, kind, v)
                except Exception:
                    pass

            def onLayoutChange(self, v, *a):
                self._ev("layout")

            def onChildViewAttachedToWindow(self, v):
                self._ev("child", v)

            def onChildViewDetachedFromWindow(self, v):
                pass

            def onViewAttachedToWindow(self, v):
                self._ev("attach")

            def onViewDetachedFromWindow(self, v):
                self._ev("detach")

            def onClick(self, v):
                self._ev("click")

            def onTouch(self, v, ev):
                try:
                    if int(ev.getActionMasked()) == 0:  # ACTION_DOWN
                        # 一路传到 RecyclerListView：它的点击监听收到后会 cancelClickRunnables，
                        # 不再弹「复制 / 翻译」菜单，也不再高亮整格
                        v.getParent().requestDisallowInterceptTouchEvent(True)
                except Exception:
                    pass
                return False

        _BIO_VIEW_CB.append(_BioView)
        return _BioView
    except Exception:
        return None


class AutoChatTranslatePlugin(BasePlugin):

    # ============================================================ settings access
    # exteraless：插件自己每写一次设置，Python 端的设置缓存就整体作废，之后每个 get_setting 都是一次 JNI。
    # 生成设置页时同一个键会被读上千次（例如每句界面文字都要读一次 ui_lang），所以生成期间做一个短缓存。

    _MEMO_TYPES = (bool, int, float, str, type(None))

    def get_setting(self, key, default=None):
        if key in _Q_KEYS:  # 1.9.4：搜索词只在内存里；exteraless 用它填 Input 的当前值
            e = getattr(self, "_q", {}).get(key)
            return e[0] if e else default
        m = self._memo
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
        if key in _Q_KEYS:
            # exteraless 点「完成」时先经这里存值，再调 on_change：不落盘，on_change（_exc_search）记进内存
            return None
        self._memo = None
        if key == "ui_lang":
            self._ui_lang = None
        return super().set_setting(key, value, reload_settings)

    # ============================================================ lifecycle

    def on_plugin_load(self):
        self._observer = None
        self._accounts = []
        self._toggling = None        # "acc:did" while the plugin itself is toggling
        self._state = {}             # "acc:did" -> last known translating bool
        self._menu_id = None
        self._persist_pending = False
        self._t0 = time.time()
        self._alive = True           # 卸载后置 False：所有延时回调、后台线程看到就直接退出
        self._persist_lock = threading.Lock()
        self._persist_timer = None
        self._repairs = []           # 加载时修复过的已保存数据，session start 后写进日志
        self._memo = None            # 设置页生成期间的 get_setting 缓存，见 get_setting
        self._memo_until = 0.0
        self._ui_lang = None
        self._lname = {}             # (语言代码, 界面语言) -> 显示名，避免每行一次 JNI
        self._dlg_idx = None         # (建立时间, {分类: [...]})
        self._dlg_meta = {}          # acc:did -> (dc, username)
        self._dlg_building = False
        self._exteraless = hasattr(self, "_exteraless_bridge_available")
        self._q = {}                 # 1.9.4：搜索键 -> (搜索词, 输入时所在的子页 fragment)，只在内存里
        self._q_dirty = set()        # Nagram XF 自己把 Input 的值写进了设置：清搜索时要一并抹掉
        q_old = 0
        for k in _Q_KEYS:            # 旧版把搜索词存进了设置，每次打开都还在：加载时清掉
            try:
                if super().get_setting(k, None) not in (None, ""):
                    super().set_setting(k, "")
                    q_old += 1
            except Exception:
                pass
        self._src = self._load(_SRC_KEY, {}, lambda v: _ld_map(v, _SRC_LIMIT, _ld_src_val))
        self._dedupe = {}
        self._hid = {}
        self._bio_seen = {}          # ProfileActivity hashCode -> ts（每次打开资料页只处理一次）
        self._bio_cache = {}         # (target, text) -> (src_lang, translation)，只在内存里
        self._bio_ui = {}            # 1.9.3：ProfileActivity hashCode -> 原位译文的状态（监听器、按钮、原文 / 译文）
        self._cmt_retried = {}       # 1.9.8："acc:did" -> ts，评论区补认只补查一次
        self._retried = {}           # 1.9.3："acc:did" -> ts，类型暂时读不到时只补查一次
        self._bio_last_rec = {}      # "acc:did" -> ts，同一处 10 分钟内只记一条
        self._bio_ok = None
        self._excs = {sc: self._load("exc_" + sc, {}, lambda v: _ld_map(v, _EXC_LIMIT, _ld_exc_val))
                      for sc in _EXC_SCOPES}
        # 1.7.0：被 DC 例外覆盖、但用户要求仍自动翻译的对话（acc:did -> {title,type,ts}）
        self._allows = {sc: self._load("allow_" + sc, {}, lambda v: _ld_map(v, _EXC_LIMIT, _ld_exc_val))
                        for sc in _EXC_SCOPES}
        try:
            legacy = self.get_setting(_LEGACY_SEEN_KEY, "") or ""
            if legacy:
                for k in str(legacy)[:200_000].split(","):
                    k = k.strip()
                    if _ok_key(k) and k not in self._src:
                        self._src[k] = "p"
                self.set_setting(_LEGACY_SEEN_KEY, "")
                self._save_src()
        except Exception:
            pass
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
        self._logs = self._load(_LOG_KEY, [], _ld_lines)
        # 迁移：旧版把日志列表存在开关的键 "dev_log" 里
        try:
            old = self.get_setting("dev_log", True)
            if isinstance(old, (list, tuple)):
                self._logs = _ld_lines(list(_ld_lines(old)[0]) + self._logs)[0]
                self.set_setting(_LOG_KEY, self._logs)
                self.set_setting("dev_log", True)
        except Exception:
            pass
        # 1.8.6：旧版本留下的日志可能带原始 id、@用户名、搜索词，加载时统一去敏感化
        if any(_RE_ID.search(l) or _RE_AT.search(l) or "exception search" in l for l in self._logs):
            self._logs = [self._scrub(l) for l in self._logs]
            self._logs_dirty = True
        self._recs = self._load(_REC_KEY, [], _ld_recs)
        self._man = self._load(_MAN_KEY, {}, lambda v: _ld_map(v, _MAN_LIMIT, _ld_rec))
        self._rid = 0
        for r in self._recs:
            if not r.get("id"):
                r["id"] = self._new_id(r.get("ts", 0))
            k = f"{r.get('acc')}:{r.get('did')}"
            if str(r.get("kind", "")).startswith("manual") and self._src.get(k) == "m":
                self._man[k] = dict(r)  # 1.3.0 升级：从历史里补人工记录信息
        _cap(self._man, _MAN_LIMIT)
        restored_lines = len(self._logs)
        self._log("INFO", "=" * 20 + " session start " + "=" * 20)
        self._log("INFO", f"plugin loaded id={__id__} v{__version__} {self._env()}")
        self._scope_migrate()
        for sc in _EXC_SCOPES:
            self._scope_sync(sc)
        self._log("INFO", f"settings {self._settings_snapshot()}")
        self._log("INFO", f"restored src={len(self._src)} rec={len(self._recs)} log={restored_lines}")
        if q_old:
            self._log("INFO", f"cleared persisted exception search keys={q_old}", mod="EXC")
        if self._repairs:
            self._log("WARN", "stored data repaired on load", steps=[("dropped", r) for r in self._repairs])
        self._add_menu()
        run_on_ui_thread(self._register)

    def _load(self, key, default, fn):
        """读插件自己保存的结构：fn(值) -> (清理后的值, 丢掉的项数)。读不到、类型不对、出错都退回空值。"""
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
            elif key == _REC_KEY:
                self._recs_dirty = True
        return out

    def on_plugin_unload(self):
        self._log("INFO", "plugin unloading")
        self._alive = False
        self._q = {}
        t = self._persist_timer
        if t is not None:
            try:
                t.cancel()
            except Exception:
                pass
        run_on_ui_thread(self._unregister)
        # 还开着的资料页：写回原文、摘掉按钮和监听器（_alive 已经是 False，监听回调不会再动它们）
        run_on_ui_thread(lambda: [self._bio_cleanup(f, restore=True) for f in list(self._bio_ui)])
        if self._menu_id:
            try:
                self.remove_menu_item(self._menu_id)
            except Exception:
                pass
            self._menu_id = None
        self._persist_now(final=True)

    def _register(self):
        if not self._alive or self._observer is not None:
            return  # 加载后马上卸载：注册排在卸载之后执行，不能再挂观察者（否则永远不会被移除）
        try:
            NC = jclass("org.telegram.messenger.NotificationCenter")
            UserConfig = jclass("org.telegram.messenger.UserConfig")
            ev1 = int(NC.dialogIsTranslatable)
            ev2 = int(NC.dialogTranslate)
            ev3 = int(NC.messagesDidLoad)
            # 资料页打开时这三个事件至少会来一个（完整资料加载 / 共享媒体计数），用来触发简介检查
            ev4 = int(NC.userInfoDidLoad)
            ev5 = int(NC.chatInfoDidLoad)
            ev6 = int(NC.mediaCountsDidLoad)
            handlers = {
                ev1: lambda acc, a: self._on_translatable(acc, int(a[0])),
                ev2: lambda acc, a: self._on_translate_changed(acc, int(a[0]), bool(a[1])),
                # 打开对话加载消息时：处理“翻译为…”栏早已弹出、不会再发 dialogIsTranslatable 的对话
                ev3: lambda acc, a: self._on_chat_loaded(acc, int(a[0])),
                ev4: lambda acc, a: self._on_profile_hint(acc, "userInfoDidLoad"),
                ev5: lambda acc, a: self._on_profile_hint(acc, "chatInfoDidLoad"),
                ev6: lambda acc, a: self._on_profile_hint(acc, "mediaCountsDidLoad"),
            }
            self._observer = _Observer(self, handlers)
            self._log("DEBUG", f"event ids isTranslatable={ev1} translate={ev2} msgsLoad={ev3} "
                               f"userInfo={ev4} chatInfo={ev5} mediaCounts={ev6} "
                               f"maxAcc={int(UserConfig.MAX_ACCOUNT_COUNT)}")
            self._log("DEBUG", f"bio translator available={self._bio_available()} "
                               f"languageDetector={self._safe(lambda: jclass('org.telegram.messenger.LanguageDetector').hasSupport())}")
            for account in range(int(UserConfig.MAX_ACCOUNT_COUNT)):
                try:
                    if not UserConfig.getInstance(account).isClientActivated():
                        continue
                    nc = get_notification_center(account)
                    for ev in handlers:
                        nc.addObserver(self._observer, ev)
                    self._accounts.append((account, *handlers.keys()))
                    tc = get_messages_controller(account).getTranslateController()
                    self._log("DEBUG", f"acc={account} observer added featureAvailable(global)="
                                       f"{self._safe(lambda: tc.isFeatureAvailable())}")
                    self._catch_up(account)
                except Exception as e:
                    self._err("register", account, None, e)
            self._log("INFO", f"observers registered accounts={[a[0] for a in self._accounts]}")
            # 对话列表通常几秒后才加载完：之后在后台先建好例外页要用的对话索引，打开设置时就不用现扫
            run_on_ui_thread(self._dialog_index_async, 8000)
        except Exception as e:
            self._err("register", None, None, e)

    def _unregister(self):
        if self._observer is None:
            return
        for account, *evs in self._accounts:
            try:
                nc = get_notification_center(account)
                for ev in evs:
                    nc.removeObserver(self._observer, ev)
            except Exception as e:
                self._err("unregister", account, None, e)
        self._log("INFO", f"observers removed accounts={[a[0] for a in self._accounts]}")
        self._accounts = []
        self._observer = None

    def _catch_up(self, account):
        """只记录客户端缓存里已判定为可翻译的对话数量；真正处理放在打开对话时（_on_chat_loaded），
        避免插件一启动就把几十个你没打开过的对话全部开启。"""
        try:
            tc = get_messages_controller(account).getTranslateController()
            dialogs = get_private_field(tc, "translatableDialogs")
            if dialogs is None:
                self._log("WARN", f"acc={account} field translatableDialogs not readable")
                return
            self._log("DEBUG", f"acc={account} {int(dialogs.size())} dialogs already marked translatable "
                               f"(client cache); they are handled when opened")
        except Exception as e:
            self._err("catch_up", account, None, e)

    def _on_chat_loaded(self, account, dialog_id):
        key = f"{account}:{dialog_id}"
        try:
            tc = get_messages_controller(account).getTranslateController()
            translating = bool(tc.isTranslatingDialog(dialog_id))
            self._state.setdefault(key, translating)
            self._hid.setdefault(key, bool(tc.isTranslateDialogHidden(dialog_id)))
            if translating or not tc.isDialogTranslatable(dialog_id):
                return  # 已在翻译 / 没有“翻译为…”栏：静默，避免每次翻页刷日志
        except Exception as e:
            self._err("chat_loaded", account, dialog_id, e)
            return
        self._on_translatable(account, dialog_id, source="chat_open")

    # ============================================================ settings helpers

    def _auto(self):
        return bool(self.get_setting("enabled", True))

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
        keys = (("enabled", True), ("bio_auto", True), ("ui_lang", 0))
        dcs = {sc: [n for n in _DCS if self.get_setting(f"{sc}_dc{n}", False)] for sc in _EXC_SCOPES}
        excs = {sc: len(getattr(self, "_excs", {}).get(sc, {})) for sc in _EXC_SCOPES}
        scopes = {sc: [c for c in self._SCOPE_ITEMS[sc] if self._scope_on(sc, c)] for sc in _EXC_SCOPES}
        return (" ".join(f"{k}={self.get_setting(k, d)}" for k, d in keys) + f" scope_on={scopes}"
                + f" exc_dc={dcs} exc_specific={excs}")

    # ============================================================ core

    def _snapshot(self, tc, dialog_id):
        """TranslateController 对这个对话的完整状态（开发者日志用）。"""
        rec = "none"
        try:
            arr = get_private_field(tc, "translatingDialogs")
            if arr is None:
                rec = "unreadable"
            elif arr.indexOfKey(dialog_id) >= 0:
                rec = str(bool(arr.get(dialog_id)))
        except Exception as e:
            rec = f"err:{type(e).__name__}"
        return (f"featureAvailable={self._safe(lambda: tc.isFeatureAvailable(dialog_id))} "
                f"translating={self._safe(lambda: tc.isTranslatingDialog(dialog_id))} "
                f"translatable={self._safe(lambda: tc.isDialogTranslatable(dialog_id))} "
                f"barHidden={self._safe(lambda: tc.isTranslateDialogHidden(dialog_id))} "
                f"userRecord={rec} lang={self._langs(tc, dialog_id)}")

    def _on_translatable(self, account, dialog_id, source="event", force=False):
        key = f"{account}:{dialog_id}"
        t_evt = time.time()
        where = self._where(account, dialog_id)
        try:
            mc = get_messages_controller(account)
            tc = mc.getTranslateController()
            evt = {"event": "dialogIsTranslatable", "chat_open": "messagesDidLoad(bar already shown)",
                   "status_menu": "user takeover from status menu",
                   "retry": "re-check (chat object was not loaded at first)",
                   "cmt_retry": "re-check (comments thread may not have been recognized yet)"}.get(source, source)
            tid = self._tid("c")
            head = f"{evt} {where}"
            steps = [("state", f"{self._snapshot(tc, dialog_id)} pluginSource={self._src.get(key, 'none')} "
                               f"trigger={source} thread={self._thread()}")]
            steps.append(("peer", self._peer_log(mc, dialog_id)))   # 1.9.3：新对话也看得出来（不在对话列表里）
            ctx = self._cmt_ctx(account, dialog_id)
            if ctx:
                steps.append(("context", self._cmt_log(ctx)))
            self._state.setdefault(key, bool(tc.isTranslatingDialog(dialog_id)))
            self._hid.setdefault(key, bool(tc.isTranslateDialogHidden(dialog_id)))
            # 按顺序逐项检查，第一项不通过就停；日志里写出走过的每一项
            checks = []
            reason = None
            if not self._auto() and not force:
                reason = "auto_switch_off"
            if reason is None:
                checks.append("switch=on" if self._auto() else "switch=off(ignored: user request)")
                if not tc.isFeatureAvailable(dialog_id):
                    reason = "feature_unavailable(client auto-translate option off, or no Premium with Telegram provider)"
            if reason is None:
                checks.append("feature=ok")
                if tc.isTranslatingDialog(dialog_id):
                    reason = "already_translating"
            if reason is None:
                checks.append("translating=no")
                if force:
                    checks.append("forced_by_user")
            if reason is None and not force:
                if self._user_decided(tc, key, dialog_id):
                    reason = "manual_record_exists"
                else:
                    checks.append("manual=none")
                    ex = None
                    if self._chat_type(mc, dialog_id) == "unknown":
                        # 1.9.3：对象还没进 MessagesController 也不在聊天页里——类型不猜（以前会被算成群组），等一次再查
                        ex = "type_unknown(no chat object yet)"
                        if source != "retry" and key not in self._retried:
                            self._retried[key] = time.time()
                            _trim(self._retried, _DEDUPE_LIMIT)
                            run_on_ui_thread(lambda: self._alive and self._on_translatable(account, dialog_id, source="retry"), 1500)
                            ex += " retry_in=1.5s"
                    else:
                        ex = self._excluded("chat", account, dialog_id, mc)
                    if ex:
                        reason = ex
                    else:
                        checks.append("exception=none")
                        item = self._scope_item(mc, dialog_id, "chat", cmt=bool(ctx))
                        if not self._scope_on("chat", item):
                            reason = (f"out_of_scope(type={self._chat_type(mc, dialog_id)}) "
                                      f"item={self._scope_key('chat', item)}")
                            # 1.9.8：评论区刚打开时聊天页可能还没压栈，因「超级群组」关被跳过的，约 0.8 秒后再认一次
                            if (item == "gsuper" and source not in ("cmt_retry", "status_menu")
                                    and key not in self._cmt_retried):
                                self._cmt_retried[key] = time.time()
                                _trim(self._cmt_retried, _DEDUPE_LIMIT)
                                run_on_ui_thread(lambda: self._alive and self._on_translatable(
                                    account, dialog_id, source="cmt_retry"), 800)
                                reason += " recheck_comments_in=0.8s"
                        else:
                            checks.append(f"scope=ok({self._chat_type(mc, dialog_id)} item={self._scope_key('chat', item)})")
            steps.append(("checks", " → ".join(checks + ([f"✗ {reason}"] if reason else ["✓ all passed"]))))
            if reason and source == "status_menu":
                steps.append(("result", f"SKIP {reason}"))
                self._log("DEBUG", head, mod="CHAT", tid=tid, steps=steps)
                self._bulletin(self._t("takeover_fail"))
                return
            if reason:
                # 同一对话同一原因 60 秒内只记一次，避免客户端反复发事件把日志刷满
                dk = (key, reason)
                last = self._dedupe.get(dk)
                if last and time.time() - last[0] < 60:
                    self._dedupe[dk] = (last[0], last[1] + 1)
                    return
                if last and last[1]:
                    steps.insert(0, ("note", f"{last[1]} identical skips in the previous 60s were suppressed"))
                self._dedupe[dk] = (time.time(), 0)
                _trim(self._dedupe, _DEDUPE_LIMIT)
                steps.append(("result", f"SKIP {reason}"))
                self._log("DEBUG", head, mod="CHAT", tid=tid, steps=steps)
                return
            steps.append(("result", "ENABLE → toggleTranslatingDialog(true) queued on UI thread"))
            self._log("DEBUG", head, mod="CHAT", tid=tid, steps=steps)
        except Exception as e:
            self._err("check", account, dialog_id, e)
            return

        def enable():
            if not force:
                try:
                    c0 = ctx or self._cmt_ctx(account, dialog_id)
                    if c0 and not self._scope_on("chat", "cmt"):
                        self._log("DEBUG", f"AUTO_ON_ABORT {where}", mod="CHAT", tid=tid,
                                  steps=[("context", self._cmt_log(c0)),
                                         ("result", f"SKIP out_of_scope(type=comments) item={self._scope_key('chat', 'cmt')} "
                                                    f"(comments thread recognized right before toggle)")])
                        return
                except Exception as e:
                    self._err("enable", account, dialog_id, e)
                    return
            self._toggling = key
            self._toggling_tid = tid
            t_run = time.time()
            try:
                ok = bool(tc.toggleTranslatingDialog(dialog_id, True))
                dt_total = int((time.time() - t_evt) * 1000)
                dt_wait = int((t_run - t_evt) * 1000)
                if ok:
                    self._src[key] = "p"
                    self._state[key] = True
                    self._save_src()
                    # 评论区刚打开时聊天页可能还没压栈（客户端先收消息再 presentFragment），这里再认一次
                    c2 = ctx or self._cmt_ctx(account, dialog_id)
                    self._log("INFO", f"AUTO_ON {where} {self._langs(tc, dialog_id)}", mod="CHAT", tid=tid,
                              steps=[("timing", f"latency={dt_total}ms (queue {dt_wait}ms) thread={self._thread()}"),
                                     ("context", self._cmt_log(c2)) if c2 else None,
                                     ("after", self._snapshot(tc, dialog_id))])
                    self._add_record(account, dialog_id, mc, tc, source, kind="auto", ctx=c2)
                    if source == "status_menu":
                        self._bulletin(self._t("takeover_done"))
                else:
                    if source == "status_menu":
                        self._bulletin(self._t("takeover_fail"))
                    self._log("WARN", f"AUTO_ON_NOOP {where}", mod="CHAT", tid=tid,
                              steps=[("why", "toggleTranslatingDialog returned false (state changed)"),
                                     ("after", self._snapshot(tc, dialog_id))])
            except Exception as e:
                self._err("enable", account, dialog_id, e)
            finally:
                self._toggling = None

        # 下一帧执行，避开 NotificationCenter 正在广播时的嵌套 post
        run_on_ui_thread(enable)

    def _on_translate_changed(self, account, dialog_id, value):
        """dialogTranslate：每次开/关翻译都会发；不是插件自己触发的就记为手动。"""
        key = f"{account}:{dialog_id}"
        prev = self._state.get(key)
        origin = "plugin" if self._toggling == key else "external"
        where = self._where(account, dialog_id)
        head = f"dialogTranslate {where} value={value}"
        steps = [("origin", f"{origin} prevKnown={prev}")]
        if origin == "plugin":
            self._log("DEBUG", head, mod="CHAT", tid=getattr(self, "_toggling_tid", None),
                      steps=steps + [("result", "IGNORE plugin's own toggle")])
            return
        # 点翻译栏 × ：setHideTranslateDialog 也会发 dialogTranslate；栏从“显示”变成“隐藏”就算一次人工操作
        try:
            hidden_now = bool(get_messages_controller(account).getTranslateController().isTranslateDialogHidden(dialog_id))
        except Exception:
            hidden_now = None
        was_hidden = self._hid.get(key)
        steps.append(("bar", f"hidden {was_hidden} → {hidden_now}"))
        if hidden_now is not None:
            self._hid[key] = hidden_now
        ctx = self._cmt_ctx(account, dialog_id)
        if ctx:
            steps.append(("context", self._cmt_log(ctx)))
        self._state[key] = value
        _trim(self._state, _STATE_LIMIT)
        _trim(self._hid, _STATE_LIMIT)
        if hidden_now and was_hidden is False:
            kind, tag = "manual_hide", "MANUAL_HIDE"
        elif prev is not None and prev == value:
            self._log("DEBUG", head, mod="CHAT", steps=steps + [("result", "IGNORE no state change (target language / refresh)")])
            return
        elif prev is None and not value:
            self._log("DEBUG", head, mod="CHAT",
                      steps=steps + [("result", "IGNORE first sight value=false (cache/refresh)")])
            return
        else:
            kind, tag = ("manual_on", "MANUAL_ON") if value else ("manual_off", "MANUAL_OFF")
        self._log("INFO", f"{tag} {where}", mod="CHAT",
                  steps=steps + [("result", "MANUAL record saved → plugin will not tap here any more")])
        self._mark_manual(account, dialog_id, kind, tag, ctx)

    def _mark_manual(self, account, dialog_id, kind, tag, ctx=None):
        key = f"{account}:{dialog_id}"
        self._src[key] = "m"
        self._save_src()
        try:
            mc = get_messages_controller(account)
            self._add_record(account, dialog_id, mc, mc.getTranslateController(), "manual", kind=kind, ctx=ctx)
        except Exception as e:
            self._err("manual_record", account, dialog_id, e)

    def _user_decided(self, tc, key, dialog_id):
        """有人工记录（插件观察到你自己点过“翻译为…”或“显示原文”）→ 不代点。
        内部翻译状态另由 isTranslatingDialog 判断：已经在翻译就不再点。"""
        return self._src.get(key) == "m"

    # ------------------------------------------------------------ 频道评论区（1.9.2）
    # 客户端（exteraless / Nagram XF 的 ChatActivity）打开评论区时，用 getDiscussionMessage 拿到讨论组里的那条
    # 转发帖，以 chat_id=讨论组 新开一个 ChatActivity（setThreadMessages，isComments=true）。
    # TranslateController 的「可翻译 / 正在翻译 / 栏已隐藏」都只按 dialogId 存，没有话题或评论区维度，
    # 所以评论区里的「翻译为…」栏就是讨论组的那一份。插件只需认出“这次发生在评论区”，用来显示和写日志。

    def _cmt_ctx(self, account, did):
        """最上层的同一对话聊天页是频道评论区时返回 {"ch": 频道名, "chid": 频道 id, "post": 帖子 id}，否则 None。
        只读公开字段（isComments、getThreadMessage、replyOriginalChat），不 Hook。"""
        if did is None or did >= 0:
            return None
        try:
            top = get_last_fragment()
            if top is None:
                return None
            frags = [top]
            try:
                st = top.getParentLayout().getFragmentStack()
                n = int(st.size())
                frags = [st.get(i) for i in range(n - 1, max(-1, n - 9), -1)] + frags
            except Exception:
                pass
            for f in frags:  # 从上往下找第一个就是这个对话的聊天页
                try:
                    if f is None or int(f.getDialogId()) != did:
                        continue
                    if not bool(f.isComments):
                        return None
                except Exception:
                    continue
                return self._cmt_read(account, f)
        except Exception:
            pass
        return None

    def _cmt_read(self, account, f):
        chid = post = 0
        try:
            fwd = f.getThreadMessage().messageOwner.fwd_from
            chid = int(getattr(fwd.from_id, "channel_id", 0) or 0)
            post = int(getattr(fwd, "channel_post", 0) or 0)
        except Exception:
            pass
        oc = None
        try:
            oc = f.replyOriginalChat
        except Exception:
            pass
        try:
            if not chid and oc is not None:
                chid = int(oc.id)
        except Exception:
            pass
        title = None
        try:
            c = get_messages_controller(account).getChat(chid) if chid else None
            title = getattr(c, "title", None) or getattr(oc, "title", None)
        except Exception:
            pass
        return {"ch": _s(str(title) if title else "", _TITLE_CHARS), "chid": chid, "post": post}

    def _cmt_log(self, ctx):
        return (f"channel comments thread: shares the linked group's state "
                f"channel={ctx.get('chid') or '?'} post={ctx.get('post') or '?'}")

    def _rec_title(self, r):
        """记录标题：评论区显示为「频道名 · 评论」，其他照旧用对话名。"""
        if r.get("ctx") == "cmt":
            return self._t("cmt_title", c=r.get("ch") or r.get("title") or self._t("rec_unknown_chat"))
        return r.get("title") or self._t("rec_unknown_chat")

    def _linked_channel(self, mc, did):
        """群组是某个频道的讨论组时返回频道名（ChatFull.linked_chat_id），否则 None。"""
        try:
            if did >= 0 or self._chat_type(mc, did) == "channel":
                return None
            full = mc.getChatFull(-did)
            lid = int(getattr(full, "linked_chat_id", 0) or 0) if full is not None else 0
            c = mc.getChat(lid) if lid else None
            return (getattr(c, "title", None) or self._t("rec_unknown_chat")) if lid else None
        except Exception:
            return None

    def _cls(self, name):
        c = self.__dict__.setdefault("_cls_cache", {})
        if name not in c:
            c[name] = jclass(name)
        return c[name]

    def _chat_type(self, mc, dialog_id):
        try:
            DialogObject = self._cls("org.telegram.messenger.DialogObject")
            if DialogObject.isEncryptedDialog(dialog_id):
                return "secret"
        except Exception:
            pass
        peer = self._peer_obj(mc, dialog_id)
        if dialog_id > 0:
            if peer is not None and getattr(peer, "bot", False):
                return "bot"
            return "private"
        chat = peer
        if chat is None:
            return "unknown"
        ChatObject = self._cls("org.telegram.messenger.ChatObject")
        if ChatObject.isChannelAndNotMegaGroup(chat):
            return "channel"
        if getattr(chat, "forum", False):
            return "forum"
        if getattr(chat, "megagroup", False):
            return "supergroup"
        return "group"

    def _chat_title(self, mc, dialog_id):
        try:
            p = self._peer_obj(mc, dialog_id)
            if p is None:
                return None
            if dialog_id > 0:
                name = " ".join(x for x in (getattr(p, "first_name", None), getattr(p, "last_name", None)) if x)
                return name or (("@" + p.username) if getattr(p, "username", None) else None)
            return getattr(p, "title", None)
        except Exception:
            return None

    # ------------------------------------------------------------ 新对话（1.9.3）
    # 源码依据：TranslateController.checkDialogTranslatable 只按 dialogId 统计消息语言，达到阈值就
    # translatableDialogs.add + 450ms 后发 dialogIsTranslatable，全程不看对话列表；ChatActivity.checkTranslation
    # 对屏幕上每条消息调用它，频道预览 / 第一次打开的机器人也一样。插件的判断链（开关 → 功能 → 人工 → 例外 → 范围）
    # 原本也不查对话列表，只是类型、名字、DC 全靠 MessagesController.getUser/getChat/getChatFull：
    # 对象不在里面时类型成了 unknown（被算进「群组」范围）、记录没有名字；ChatFull 还没到时 DC 只能看头像。
    # 现在 MessagesController 没有时，读正在打开的聊天页（ChatActivity.getCurrentUser / getCurrentChat /
    # getCurrentChatInfo，公开方法）；还读不到的，类型不猜，等一次再查。

    def _chat_page(self, did):
        """当前页和 fragment 栈里第一个正在显示这个对话的聊天页（有 getCurrentChat 的）。后台建索引时不查页面。"""
        if threading.current_thread().name == "act-dialog-index":
            return None
        for f in self._frags_top_down():
            try:
                if int(f.getDialogId()) == did and hasattr(f, "getCurrentChat"):
                    return f
            except Exception:
                continue
        return None

    def _peer_obj(self, mc, did, src=None):
        """对话对象（TLRPC.User / TLRPC.Chat）：先 MessagesController，再正在打开的聊天页。"""
        try:
            o = mc.getUser(did) if did > 0 else mc.getChat(-did)
        except Exception:
            o = None
        if o is not None:
            if src is not None:
                src.append("controller")
            return o
        f = self._chat_page(did)
        try:
            o = (f.getCurrentUser() if did > 0 else f.getCurrentChat()) if f is not None else None
        except Exception:
            o = None
        if src is not None:
            src.append("chat_page" if o is not None else "none")
        return o

    def _peer_log(self, mc, did):
        src = []
        self._peer_obj(mc, did, src)
        try:
            inlist = "yes" if mc.dialogs_dict.get(did) is not None else "no"
        except Exception:
            inlist = "?"
        dc = self._peer_dc(mc, did, page=True)
        return f"in_dialog_list={inlist} object_from={src[0] if src else 'none'} dc={dc or 'unknown'}"

    # 生效范围：两种自动翻译各一套。「翻译为…」键为 scope_*，简介为 bio_scope_*。
    # 1.9.8：分层。子项（_SCOPE_ITEMS）是真正生效的开关；主项 *_m_* 只是「该组子项是否全开」的镜像（_scope_sync）。
    # 1.9.7 的 scope_private / scope_groups / scope_channels / bio_scope_private / bio_scope_groups 由 _scope_migrate 迁走后不再读。
    # 设置页的行（组名或单项名）；图标；文字键
    _SCOPE_ROWS = ("private", "bots", "groups", "channels")
    _SCOPE_IC = {"private": "msg_contacts", "bots": "msg_bot", "groups": "msg_groups", "channels": "msg_channel",
                 "secret": "msg_secret", "gforum": "msg_topics"}   # 子项没写的用所在组的图标
    _SCOPE_LBL = {"secret": "t_secret", "gsuper": "t_supergroup", "gforum": "t_forum", "chan": "t_channel"}   # 其余子项为 sc_<子项>
    _SCOPE_ITEMS = {
        "chat": ("contacts", "noncontacts", "secret", "bots", "gbasic", "gsuper", "gforum", "chan", "cmt"),
        "bio": ("contacts", "noncontacts", "bots", "gbasic", "gsuper", "gforum", "channels"),
    }
    # 主项 -> 子项。机器人、简介的频道本身就是独立一项，没有主项。
    _SCOPE_GROUPS = {
        "chat": {"private": ("contacts", "noncontacts", "secret"),
                 "groups": ("gbasic", "gsuper", "gforum"),
                 "channels": ("chan", "cmt")},
        "bio": {"private": ("contacts", "noncontacts"),
                "groups": ("gbasic", "gsuper", "gforum")},
    }
    # 1.9.7 旧键 -> 新子项（bots、bio channels 沿用原键，不用迁）
    _SCOPE_LEGACY = {
        "chat": {"private": ("contacts", "noncontacts", "secret"),
                 "groups": ("gbasic", "gsuper", "gforum", "cmt"),
                 "channels": ("chan",)},
        "bio": {"private": ("contacts", "noncontacts"),
                "groups": ("gbasic", "gsuper", "gforum")},
    }
    _SCOPE_VER_KEY = "scope_v"

    def _scope_key(self, scope, cat):
        return f"scope_{cat}" if scope == "chat" else f"bio_scope_{cat}"

    def _scope_main_key(self, scope, grp):
        return f"scope_m_{grp}" if scope == "chat" else f"bio_scope_m_{grp}"

    def _scope_default(self, scope, cat):
        # 「翻译为…」默认不管机器人（沿用旧行为）；其余默认全开（与 1.9.7 旧默认等价）
        return not (scope == "chat" and cat == "bots")

    def _scope_on(self, scope, cat):
        grp = self._SCOPE_GROUPS[scope].get(cat)
        if grp is not None and cat not in self._SCOPE_ITEMS[scope]:
            # 旧的大类名（设置页摘要还在用）：该组子项全开才算开
            return all(self._scope_on(scope, c) for c in grp)
        return bool(self.get_setting(self._scope_key(scope, cat), self._scope_default(scope, cat)))

    def _scope_migrate(self):
        """1.9.7 → 1.9.8：大类开关拆成子项。只做一次（scope_v=2），只写与默认不同的值。"""
        try:
            if _int(self.get_setting(self._SCOPE_VER_KEY, 0)) >= 2:
                return
        except Exception:
            pass
        changed = []
        for sc, m in self._SCOPE_LEGACY.items():
            for old, subs in m.items():
                ok = self._scope_key(sc, old)
                try:
                    v = self.get_setting(ok, None)
                except Exception:
                    v = None
                if v is None:
                    continue
                v = bool(v)
                for c in subs:
                    if v != self._scope_default(sc, c):
                        k = self._scope_key(sc, c)
                        self.set_setting(k, v)
                        changed.append(f"{k}={v}")
        self.set_setting(self._SCOPE_VER_KEY, 2)
        self._log("INFO", f"SCOPE migrated legacy keys v2 changed=[{', '.join(changed)}]", mod="SET")

    def _scope_sync(self, scope):
        """主项键 = 该组子项是否全开；只在不一致时写。"""
        for grp, subs in self._SCOPE_GROUPS[scope].items():
            want = all(self._scope_on(scope, c) for c in subs)
            k = self._scope_main_key(scope, grp)
            try:
                cur = self.get_setting(k, None)
            except Exception:
                cur = None
            if cur is None or bool(cur) != want:
                self.set_setting(k, want)

    def _scope_user(self, mc, did):
        """私密聊天对应的用户对象（读不到返回 None）。"""
        try:
            DialogObject = self._cls("org.telegram.messenger.DialogObject")
            enc = mc.getEncryptedChat(int(DialogObject.getEncryptedChatId(did)))
            uid = int(getattr(enc, "user_id", 0) or 0) if enc is not None else 0
            return mc.getUser(uid) if uid else None
        except Exception:
            return None

    def _scope_item(self, mc, dialog_id, scope="chat", cmt=False):
        """对话属于哪个子项。cmt=True（已认出频道评论区）时「翻译为…」按 cmt。"""
        if scope == "chat" and cmt:
            return "cmt"
        t = self._chat_type(mc, dialog_id)
        if t == "secret":
            if scope == "chat":
                return "secret"
            user = self._scope_user(mc, dialog_id)
        elif dialog_id > 0:
            if t == "bot":
                return "bots"
            user = self._peer_obj(mc, dialog_id)
        else:
            user = None
            if t == "channel":
                return "chan" if scope == "chat" else "channels"
            if t == "forum":
                return "gforum"
            if t == "supergroup":
                return "gsuper"
            return "gbasic"   # group，以及对象读不到（unknown）时：与旧版「算进群组」一致
        if user is not None and getattr(user, "bot", False):
            return "bots"
        try:
            contact = bool(getattr(user, "contact", False)) if user is not None else False
        except Exception:
            contact = False
        return "contacts" if contact else "noncontacts"

    def _in_scope(self, mc, dialog_id, scope="chat", cmt=False):
        return self._scope_on(scope, self._scope_item(mc, dialog_id, scope, cmt))

    def _scope_lbl(self, c):
        v = self._t(self._SCOPE_LBL.get(c) or (c if c in self._SCOPE_ROWS else "sc_" + c))
        return v[:1].upper() + v[1:]

    def _scope_rows(self, scope):
        """[(行名, 子项, 已开子项)]；单项的子项为 None。"""
        g = self._SCOPE_GROUPS[scope]
        return [(r, g.get(r), [c for c in g.get(r) or (r,) if self._scope_on(scope, c)]) for r in self._SCOPE_ROWS]

    def _scope_summary(self, scope):
        """主页入口副标题：全开的组写组名，部分开写「组名（已开子项、…）」，全关不写。"""
        sep, L = self._t("scope_sep"), self._scope_lbl
        out = [L(r) + ((" (%s)", "（%s）")[sep == "、"] % sep.join(map(L, on)) if subs and len(on) < len(subs) else "")
               for r, subs, on in self._scope_rows(scope) if on]
        return sep.join(out) or self._t("scope_none")

    def _scope_set(self, scope, grp, v, tap=False):
        """写该组全部子项并同步主项。tap=True：点按了「部分开启」行。"""
        for c in self._SCOPE_GROUPS[scope][grp]:
            self.set_setting(self._scope_key(scope, c), v)
        self._scope_sync(scope)
        if tap:
            self._log("INFO", f"scope partial tap {self._scope_main_key(scope, grp)} -> on", mod="SET")
            self._ui_refresh("scope_tap")

    def _scope_page(self, scope):
        """分层：组全开 = 主项开关开 + 子项开关；全关 = 主项开关关、子项隐藏；部分开 = 主项换成 Text（点按全开）。"""
        t, L, S = self._t, self._scope_lbl, self._scope_sync
        items = [Divider(text=t("scope_intro_" + scope) + ("\n" + t("cmt_tip") if scope == "chat" else ""))]
        for r, subs, on in self._scope_rows(scope):
            items += [Divider()] * (len(items) > 1)
            ic = self._SCOPE_IC[r]
            if not subs:
                k = self._scope_key(scope, r)
                items.append(Switch(key=k, text=L(r), default=self._scope_default(scope, r), icon=ic, on_change=self._switch_cb(k)))
                continue
            k = self._scope_main_key(scope, r)
            if 0 < len(on) < len(subs):
                items.append(Text(text=L(r), subtext=t("sc_part", n=len(on), m=len(subs)), icon=ic,
                                  on_click=(lambda g: lambda *a: self._scope_set(scope, g, True, 1))(r)))
            else:
                items.append(Switch(key=k, text=L(r), default=bool(on), subtext=t("scope_sep").join(map(L, subs)), icon=ic,
                                    on_change=self._switch_cb(k, pre=(lambda g: lambda v: self._scope_set(scope, g, bool(v)))(r))))
            for c in subs if on else ():
                k = self._scope_key(scope, c)
                items.append(Switch(key=k, text=L(c), default=self._scope_default(scope, c), icon=self._SCOPE_IC.get(c, ic),
                                    on_change=self._switch_cb(k, pre=lambda v: S(scope))))
        return items

    def _save_src(self):
        if len(self._src) > _SRC_LIMIT:
            keys = list(self._src.keys())[-_SRC_LIMIT:]
            self._src = {k: self._src[k] for k in keys}
        self.set_setting(_SRC_KEY, self._src)

    # ============================================================ profile bio (1.5.0)
    # 规则照搬客户端对每条消息的判断（TranslateController.checkDialogTranslatable）：
    #   LanguageDetector 识别出语言、不是 und、且不在「不翻译的语言」(getRestrictedLanguages) 里 → 可翻译。
    # 目标语言 = TranslateController.getDialogTranslateTo(资料页对应的对话)。
    # 翻译器 = 客户端长按简介「翻译」用的同一个 Nagram Translator（提供方沿用客户端设置）。

    def _bio_on(self):
        return bool(self.get_setting("bio_auto", True))

    def _bio_available(self):
        if self._bio_ok is None:
            try:
                jclass("tw.nekomimi.nekogram.translate.Translator")
                jclass("tw.nekomimi.nekogram.translate.TranslatorKt")
                self._bio_ok = _translate_cb_class() is not None
            except Exception:
                self._bio_ok = False
        return self._bio_ok

    def _on_profile_hint(self, account, ev):
        if not self._bio_on():
            return
        # 事件可能在资料页动画完成前到达：稍后看两次当前页面，同一资料页只处理一次
        for delay in (700, 1800):
            run_on_ui_thread((lambda e: (lambda: self._check_profile(account, e)))(ev), delay)

    def _check_profile(self, account, ev):
        if not self._alive:
            return
        try:
            frag = get_last_fragment()
            if frag is None or not str(frag.getClass().getName()).endswith(".ProfileActivity"):
                return
            try:
                if int(frag.getCurrentAccount()) != account:
                    return
            except Exception:
                pass
            did = int(frag.getDialogId())
            fid = int(frag.hashCode())
            seen_key = f"{fid}:{did}"   # 1.9.3：有简介时再带上简介的 crc，资料页开着时简介换了也会重新翻译
            if seen_key in self._bio_seen:
                return
            mc = get_messages_controller(account)
            where = self._where(account, did)
            if did > 0:
                if did == int(jclass("org.telegram.messenger.UserConfig").getInstance(account).getClientUserId()):
                    self._bio_seen[seen_key] = time.time()
                    return  # 自己的资料页不翻
                info = frag.getUserInfo()
            else:
                info = frag.getChatInfo()
            text = getattr(info, "about", None) if info is not None else None
            text = str(text).strip() if text else ""
            if not text:
                return  # 资料可能还没加载完，等下一次事件
            seen_key = f"{seen_key}:{zlib.crc32(text.encode('utf-8', 'replace'))}"
            if seen_key in self._bio_seen:
                return
            self._bio_seen[seen_key] = time.time()
            if len(self._bio_seen) > _BIO_SEEN_LIMIT:
                for k in sorted(self._bio_seen, key=self._bio_seen.get)[:_BIO_SEEN_LIMIT // 2]:
                    self._bio_seen.pop(k, None)
            tid = self._tid("b")
            head = f"profile opened {where}"
            steps = [("seen", f"trigger={ev} len={len(text)} thread={self._thread()}")]
            checks = []

            def stop(result, level="DEBUG"):
                steps.append(("checks", " → ".join(checks + [f"✗ {result}"])))
                steps.append(("result", f"SKIP {result}"))
                self._log(level, head, mod="BIO", tid=tid, steps=steps)

            ex = self._excluded("bio", account, did, mc, chat_full=info if did < 0 else None)
            if ex:
                return stop(ex)
            checks.append("exception=none")
            item = self._scope_item(mc, did, "bio")
            if not self._scope_on("bio", item):
                return stop(f"out_of_scope(type={self._chat_type(mc, did)}) item={self._scope_key('bio', item)}")
            checks.append(f"scope=ok({self._chat_type(mc, did)} item={self._scope_key('bio', item)})")
            if not self._bio_available():
                return stop("no_translator_in_client")
            checks.append("translator=ok")
            tc = mc.getTranslateController()
            target = str(tc.getDialogTranslateTo(did) or "")
            if not target:
                return stop("no_target_language")
            checks.append(f"target={target}")
            cached = self._bio_cache.get((target, text))
            if cached:
                steps.append(("checks", " → ".join(checks)))
                steps.append(("result", f"SHOW cached translation {cached[0]}->{target}"))
                self._log("DEBUG", head, mod="BIO", tid=tid, steps=steps)
                self._bio_show(account, did, fid, cached[0], target, cached[1], mc, tc, tid)
                return
            LD = jclass("org.telegram.messenger.LanguageDetector")
            if not LD.hasSupport():
                return stop("language_detector_unsupported")
            steps.append(("checks", " → ".join(checks)))
            steps.append(("result", "DETECT language (async)"))
            self._log("DEBUG", head, mod="BIO", tid=tid, steps=steps)
            t0 = time.time()
            LD.detectLanguage(
                text,
                _LangOk(lambda lang: self._bio_on_lang(account, did, fid, text, target, lang, t0, tid)),
                _LangFail(lambda e: self._log("WARN", f"DETECT_FAILED {where}", mod="BIO", tid=tid, steps=[("error", str(e))])),
            )
        except Exception as e:
            self._err("bio_check", account, None, e)

    def _bio_on_lang(self, account, did, fid, text, target, lang, t0, tid=None):
        where = self._where(account, did)
        try:
            lang = str(lang) if lang is not None else ""
            restricted = jclass("org.telegram.ui.RestrictedLanguagesSelectActivity").getRestrictedLanguages()
            reason = None
            if not lang or lang == "und":
                reason = "language_unknown(und)"
            elif bool(restricted.contains(lang)):
                reason = f"language_in_do_not_translate_list({lang})"
            elif lang.split("-")[0] == target.split("-")[0]:
                reason = f"already_target_language({lang})"
            lsteps = [("lang", f"detected={lang} target={target} detect={int((time.time() - t0) * 1000)}ms"),
                      ("restricted", str(sorted(str(x) for x in restricted.toArray())))]
            if reason:
                self._log("DEBUG", f"LANG {where}", mod="BIO", tid=tid, steps=lsteps + [("result", f"SKIP {reason}")])
                return
            Translator = jclass("tw.nekomimi.nekogram.translate.Translator")
            locale = jclass("tw.nekomimi.nekogram.translate.TranslatorKt").getCode2Locale(target)
            cb_cls = _translate_cb_class()
            t1 = time.time()

            def ok(res):
                res = str(res or "").strip()
                if not res:
                    self._log("WARN", f"TRANSLATE_EMPTY {where}", mod="BIO", tid=tid)
                    return
                if len(text) <= _BIO_CACHE_CHARS and len(str(res)) <= _BIO_CACHE_CHARS:
                    self._bio_cache[(target, text)] = (lang, res)
                    while len(self._bio_cache) > _BIO_CACHE_LIMIT:
                        self._bio_cache.pop(next(iter(self._bio_cache)))
                self._log("INFO", f"TRANSLATED {where} {lang}->{target}", mod="BIO", tid=tid,
                          steps=[("size", f"in={len(text)} out={len(res)} chars"),
                                 ("timing", f"latency={int((time.time() - t1) * 1000)}ms")])
                mc = get_messages_controller(account)
                self._bio_show(account, did, fid, lang, target, res, mc, mc.getTranslateController(), tid)

            def fail(unsupported, msg):
                self._log("WARN", f"TRANSLATE_FAILED {where}", mod="BIO", tid=tid,
                          steps=[("error", f"unsupported={unsupported} {msg}")])

            self._log("DEBUG", f"LANG {where}", mod="BIO", tid=tid,
                      steps=lsteps + [("result", f"TRANSLATE {lang}->{target} (async)")])
            # Translator.translate(Locale, String, provider=0 → 客户端设置的翻译提供方, callback)
            Translator.translate(locale, text, 0, cb_cls(ok, fail))
        except Exception as e:
            self._err("bio_translate", account, did, e)

    def _bio_show(self, account, did, fid, src, dst, translation, mc, tc, tid=None):
        key = f"{account}:{did}"
        now = time.time()
        if now - self._bio_last_rec.get(key, 0) > 600:
            self._bio_last_rec[key] = now
            _trim(self._bio_last_rec, _BIO_REC_LIMIT)
            try:
                self._recs_dirty = True
                self._recs.append({
                    "id": self._new_id(), "ts": int(now), "acc": account, "did": did,
                    "title": _s(self._chat_title(mc, did) or "", _TITLE_CHARS), "type": self._chat_type(mc, did),
                    "src": str(src), "dst": str(dst), "trigger": "profile", "kind": "bio",
                })
                if len(self._recs) > _REC_LIMIT:
                    self._recs = self._recs[-_REC_LIMIT:]
                self._schedule_persist()
            except Exception as e:
                self._err("bio_record", account, did, e)
        # 1.9.3：译文原位替换资料页里的简介；所有 View 操作都在主线程（翻译回调可能在别的线程）
        run_on_ui_thread(lambda: self._bio_place(account, did, fid, translation, tid))

    # ------------------------------------------------------------ 简介译文原位显示（1.9.3）
    # 源码依据（exteraless 979e175 / Nagram XF 9d736f2，AboutLinkCell 两边逐字相同）：
    #   ProfileActivity 的 userInfoRow / channelInfoRow 都是 VIEW_TYPE_ABOUT_LINK → AboutLinkCell；
    #   onBindViewHolder 调 setTextAndValue(about, "个人简介"/"描述", parseLinks)。setTextAndValue 是公开方法，
    #   自己做链接识别（MessageObject.addLinks：网址、@用户名、#话题）、表情替换、「更多」折叠和高度计算；
    #   文字相同时直接 return（比的是私有字段 oldText）。底下那个小标签是私有字段 valueTextView（单行 TextView），
    #   它和插件加的按钮都放在私有字段 container（FrameLayout）里。
    #   AboutLinkCell.drawChild 返回 false、只手动画 container，所以按钮必须加进 container 才画得出来。
    #   RecyclerListView 判断“点到可点击的子 View 就不算点格子”只看格子的直接子 View，container 不可点，
    #   所以按钮按下时 requestDisallowInterceptTouchEvent，列表的 onRequestDisallowInterceptTouchEvent 会取消这次格子点击。
    # 不改 userInfo.about / chatInfo.about（会进缓存），只改格子显示；客户端重绑时会写回原文，插件在重绑后再写一次译文。

    def _bio_place(self, account, did, fid, translation, tid=None):
        if not self._alive:
            return
        where = self._where(account, did)
        try:
            frag = self._find_profile(fid)
            if frag is None:
                self._log("DEBUG", f"NOT_SHOWN {where}", mod="BIO", tid=tid,
                          steps=[("result", "profile was closed before the result arrived")])
                return
            self._bio_prune()
            sess = self._bio_ui.get(fid)
            why = None
            if sess is None:
                sess, why = self._bio_session(frag, fid, account, did)
            if sess is not None:
                sess.update(tr=translation, tr_shown=None, showing="tr", did=did, tid=tid, stale=False)
                res = self._bio_apply(sess)
                if res is not False:
                    self._log("INFO", f"INPLACE {where}", mod="BIO", tid=tid,
                              steps=[("result", "bio text replaced in place; toggle pill added"
                                      if res else "bio cell not on screen yet; applied when it is bound")])
                    return
                why = "bio cell has no oldText/valueTextView fields"
                self._bio_cleanup(fid)
            self._bio_bulletin(frag, account, did, translation, tid, why)
        except Exception as e:
            self._err("bio_inplace", account, did, e)

    def _find_profile(self, fid):
        """在当前页和它的 fragment 栈（自上而下最多 9 个）里找这个资料页（按 hashCode）。"""
        for f in self._frags_top_down():
            try:
                if int(f.hashCode()) == fid and str(f.getClass().getName()).endswith(".ProfileActivity"):
                    return f
            except Exception:
                continue
        return None

    def _frags_top_down(self):
        top = get_last_fragment()
        if top is None:
            return []
        frags = [top]
        try:
            st = top.getParentLayout().getFragmentStack()
            n = int(st.size())
            frags += [st.get(i) for i in range(n - 1, max(-1, n - 9), -1)]
        except Exception:
            pass
        return [f for f in frags if f is not None]

    def _frag_gone(self, frag):
        """资料页已销毁或不在栈里。BaseFragment.isFinished（公开字段）在 onFragmentDestroy 里置真。"""
        try:
            if bool(getattr(frag, "isFinished", False)):
                return True
            pl = frag.getParentLayout()
            if pl is None:
                return True
            return not bool(pl.getFragmentStack().contains(frag))
        except Exception:
            return True

    def _profile_list(self, frag):
        """资料页的列表：私有字段 listView（两个客户端同名）；读不到就在 fragment 的 View 树里找装着 AboutLinkCell 的 RecyclerView。"""
        rv = get_private_field(frag, "listView")
        if rv is not None:
            return rv
        try:
            alc = self._cls("org.telegram.ui.Cells.AboutLinkCell")
            rvc = self._cls("androidx.recyclerview.widget.RecyclerView")
            todo, seen = [frag.getFragmentView()], 0
            while todo and seen < 400:
                v = todo.pop(0)
                seen += 1
                if v is None:
                    continue
                if _isa(v, rvc):
                    for i in range(int(v.getChildCount())):
                        if _isa(v.getChildAt(i), alc):
                            return v
                if hasattr(v, "getChildCount"):
                    try:
                        todo.extend(v.getChildAt(i) for i in range(int(v.getChildCount())))
                    except Exception:
                        pass
        except Exception:
            pass
        return None

    def _bio_session(self, frag, fid, account, did):
        cls = _bio_view_cls()
        if cls is None:
            return None, "view listener interfaces not available"
        try:
            self._cls("org.telegram.ui.Cells.AboutLinkCell")
        except Exception:
            return None, "AboutLinkCell class not found"
        rv = self._profile_list(frag)
        if rv is None:
            return None, "profile list view not found"
        parse = True
        if did < 0:
            try:
                chat = get_messages_controller(account).getChat(-did)
                parse = bool(self._cls("org.telegram.messenger.ChatObject").isChannel(chat)) and not bool(getattr(chat, "megagroup", False))
            except Exception:
                parse = False
        lsn = cls(self, fid)
        sess = {"frag": frag, "rv": rv, "lsn": lsn, "acc": account, "did": did, "parse": parse,
                "cell": None, "orig": None, "tr": None, "tr_shown": None, "showing": "tr",
                "pills": [], "busy": False, "stale": False, "pos": None, "ts": time.time()}
        rv.addOnLayoutChangeListener(lsn)
        rv.addOnChildAttachStateChangeListener(lsn)
        rv.addOnAttachStateChangeListener(lsn)
        self._bio_ui[fid] = sess
        while len(self._bio_ui) > _BIO_UI_LIMIT:
            self._bio_cleanup(min(self._bio_ui, key=lambda k: self._bio_ui[k]["ts"]), why="limit")
        return sess, None

    def _bio_cell(self, sess, child=None):
        """当前挂在资料页列表上的 AboutLinkCell；格子没变就不重新找。"""
        rv = sess["rv"]
        alc = self._cls("org.telegram.ui.Cells.AboutLinkCell")
        if child is not None and _isa(child, alc):
            sess["cell"] = child
            return child
        cell = sess["cell"]
        if cell is not None:
            try:
                if cell.getParent() == rv:
                    return cell
            except Exception:
                pass
        sess["cell"] = None
        for i in range(int(rv.getChildCount())):
            v = rv.getChildAt(i)
            if _isa(v, alc):
                sess["cell"] = v
                return v
        return None

    def _bio_apply(self, sess, child=None):
        """让格子显示该显示的那份文字，并摆好切换按钮。True=已显示，None=格子还不在屏幕上，False=格子结构认不出。"""
        if sess.get("busy"):
            return True  # setTextAndValue 触发的那次布局回调
        sess["busy"] = True
        try:
            cell = self._bio_cell(sess, child)
            if cell is None:
                return None
            cur = get_private_field(cell, "oldText")
            vt = get_private_field(cell, "valueTextView")
            if cur is None or vt is None:
                return False
            cur = str(cur)
            if sess["orig"] is None:
                if cur == sess["tr_shown"]:
                    return True
                sess["orig"] = cur
            elif cur != sess["orig"] and cur != sess["tr_shown"]:
                # 客户端换了简介（资料重新加载出新内容）：旧译文作废，按钮先藏起来，新简介由下一次资料事件重新翻译
                if not sess["stale"]:
                    self._log("DEBUG", f"INPLACE_STALE {self._where(sess['acc'], sess['did'])}", mod="BIO", tid=sess.get("tid"),
                              steps=[("result", "client bound a different bio text; old translation dropped")])
                sess.update(orig=cur, tr=None, tr_shown=None, showing="orig", stale=True)
            use_tr = sess["showing"] == "tr" and bool(sess["tr"])
            want = sess["tr"] if use_tr else sess["orig"]
            shown = sess["tr_shown"] if use_tr else sess["orig"]
            if cur != shown:
                value = vt.getText() if int(vt.getVisibility()) == 0 else None
                cell.setTextAndValue(want, str(value) if value is not None else None, sess["parse"])
                after = get_private_field(cell, "oldText")
                if use_tr:
                    sess["tr_shown"] = str(after) if after is not None else want
                if use_tr and shown is not None and cur == sess["orig"]:
                    self._log("DEBUG", f"INPLACE_REAPPLY {self._where(sess['acc'], sess['did'])}", mod="BIO", tid=sess.get("tid"),
                              steps=[("result", "cell re-bound with original text; translation rewritten")])
            self._bio_pill(sess, cell, vt)
            return True
        finally:
            sess["busy"] = False

    def _bio_pill(self, sess, cell, vt):
        """切换按钮：照抄资料页「用户名」行的二维码图标（TextDetailCell 的 imageView：48dp、圆形水波纹、图标着色），
        放在简介格子最右侧、与「个人简介」标签同一行；「更多」折叠按钮在时让到它左边。"""
        container = vt.getParent()
        pill = None
        for i in range(int(container.getChildCount())):
            v = container.getChildAt(i)
            try:
                if str(v.getTag()) == _PILL_TAG:
                    pill = v
                    break
            except Exception:
                continue
        show = bool(sess["tr"]) and int(vt.getVisibility()) == 0
        if pill is None:
            if not show:
                return
            pill = self._make_pill(vt, sess["lsn"], sess.get("rv"))
            FLP = self._cls("android.widget.FrameLayout$LayoutParams")
            sz = int(self._cls("org.telegram.messenger.AndroidUtilities").dp(48))
            lp = FLP(sz, sz, 85)   # 85 = RIGHT|BOTTOM
            container.addView(pill, lp)
            sess["pills"].append((container, pill))
            del sess["pills"][:-4]
            sess["pos"] = None
        label = self._t("bio_pill_orig" if sess["showing"] == "tr" else "bio_pill_tr")
        try:
            if str(pill.getContentDescription()) != label:
                pill.setContentDescription(label)   # 无障碍朗读：点了会切到哪一份
        except Exception:
            pass
        try:
            pill.setAlpha(1.0 if sess["showing"] == "tr" else 0.5)   # 显示原文时图标变淡，表示译文已收起
        except Exception:
            pass
        vis = 0 if show else 8   # VISIBLE / GONE
        if int(pill.getVisibility()) != vis:
            pill.setVisibility(vis)
        if not show:
            return
        h = int(vt.getHeight())
        if h <= 0:
            return
        dp = self._cls("org.telegram.messenger.AndroidUtilities").dp
        sz = int(dp(48))
        vlp = vt.getLayoutParams()
        rtl = (int(getattr(vlp, "gravity", 83)) & 7) == 5    # Gravity.RIGHT：RTL 时放左侧
        # 图标中心对齐标签中心；标签比 48dp 矮时 bottomMargin 为负，不能截成 0（1.9.6 截成 0 导致图标偏上）
        bottom = int(getattr(vlp, "bottomMargin", 0)) + (h - sz) // 2
        side = int(dp(12))                                   # 与 TextDetailCell 图标的 12dp 边距相同
        # 「更多」不是靠 visibility 显隐：它一直 VISIBLE、由格子在 shouldExpand 且未展开时自己画出来。
        # 只在真的折叠着（shouldExpand 且 expandT<1）时让位；1.9.6 只看 visibility，导致图标一直偏左
        try:
            if not rtl and bool(get_private_field(cell, "shouldExpand")) and float(get_private_field(cell, "expandT") or 0) < 1:
                more = get_private_field(cell, "showMoreTextBackgroundView")
                if more is not None:
                    side += int(more.getWidth())
        except Exception:
            pass
        grav = 83 if rtl else 85
        pos = (side, bottom, grav)
        if pos == sess["pos"]:
            return
        lp = pill.getLayoutParams()
        lp.gravity = grav
        lp.bottomMargin = bottom
        if rtl:
            lp.leftMargin, lp.rightMargin = side, 0
        else:
            lp.rightMargin, lp.leftMargin = side, 0
        pill.setLayoutParams(lp)
        sess["pos"] = pos

    def _make_pill(self, vt, lsn, rv=None):
        ctx = vt.getContext()
        pill = self._cls("android.widget.ImageView")(ctx)
        pill.setTag(_PILL_TAG)
        pill.setScaleType(self._cls("android.widget.ImageView$ScaleType").CENTER)
        AU = self._cls("org.telegram.messenger.AndroidUtilities")
        Theme = self._cls("org.telegram.ui.ActionBar.Theme")
        icon = None
        try:
            res = ctx.getResources()
            rid = int(res.getIdentifier("msg_translate", "drawable", ctx.getPackageName()))
            if rid:
                icon = res.getDrawable(rid).mutate()
        except Exception:
            icon = None
        if icon is not None:
            cf = None
            # 优先照抄同页二维码 / 日期图标的着色，保证和它们完全一样
            try:
                tdc = self._cls("org.telegram.ui.Cells.TextDetailCell")
                for i in range(int(rv.getChildCount()) if rv is not None else 0):
                    c = rv.getChildAt(i)
                    if _isa(c, tdc):
                        d = c.getImageView().getDrawable()
                        if d is not None and d.getColorFilter() is not None:
                            cf = d.getColorFilter()
                            break
            except Exception:
                cf = None
            if cf is None:
                try:
                    PD = self._cls("android.graphics.PorterDuff$Mode")
                    cf = self._cls("android.graphics.PorterDuffColorFilter")(int(Theme.getColor(Theme.key_actionBarDefaultIcon)), PD.MULTIPLY)
                except Exception:
                    cf = None
            if cf is not None:
                icon.setColorFilter(cf)
            pill.setImageDrawable(icon)
        else:
            pill.setImageDrawable(None)
        try:
            pill.setBackground(Theme.createSimpleSelectorCircleDrawable(int(AU.dp(48)), 0, int(Theme.getColor(Theme.key_listSelector))))
        except Exception:
            pass
        pill.setOnClickListener(lsn)
        pill.setOnTouchListener(lsn)
        return pill

    def _bio_ui_event(self, fid, kind, v=None):
        if not self._alive:
            return
        sess = self._bio_ui.get(fid)
        if sess is None:
            return
        try:
            if kind == "detach":
                if self._frag_gone(sess["frag"]):
                    self._bio_cleanup(fid, why="fragment_destroyed")
                else:
                    # 被别的页面盖住也会卸下：过一会儿再看一次（只这一次，不轮询）；真关掉了就清理
                    run_on_ui_thread(lambda: self._bio_recheck(fid), 1500)
                return
            if kind == "click":
                if not sess["tr"]:
                    return
                sess["showing"] = "orig" if sess["showing"] == "tr" else "tr"
                self._log("DEBUG", f"INPLACE_TOGGLE {self._where(sess['acc'], sess['did'])}", mod="BIO", tid=sess.get("tid"),
                          steps=[("result", f"now showing {'translation' if sess['showing'] == 'tr' else 'original'}")])
            if kind == "child" and v is not None and not _isa(v, self._cls("org.telegram.ui.Cells.AboutLinkCell")):
                return
            if self._bio_apply(sess, v if kind == "child" else None) is False:
                self._bio_cleanup(fid, why="cell_structure_changed")
        except Exception as e:
            self._err("bio_inplace", sess.get("acc"), sess.get("did"), e)

    def _bio_recheck(self, fid):
        sess = self._bio_ui.get(fid)
        if sess is not None and self._frag_gone(sess["frag"]):
            self._bio_cleanup(fid, why="fragment_destroyed")

    def _bio_prune(self):
        for fid in [k for k, s in self._bio_ui.items() if self._frag_gone(s["frag"])]:
            self._bio_cleanup(fid, why="fragment_destroyed")

    def _bio_cleanup(self, fid, why="", restore=False):
        """摘掉监听器和按钮，丢掉对资料页 / 列表 / 格子的引用；restore=True（卸载插件）时把还开着的格子写回原文。"""
        sess = self._bio_ui.pop(fid, None)
        if not sess:
            return
        rv, lsn = sess.get("rv"), sess.get("lsn")
        for fn in ("removeOnLayoutChangeListener", "removeOnChildAttachStateChangeListener", "removeOnAttachStateChangeListener"):
            try:
                getattr(rv, fn)(lsn)
            except Exception:
                pass
        if restore and sess.get("orig") and sess.get("showing") == "tr" and sess.get("tr_shown"):
            try:
                cell = sess.get("cell")
                vt = get_private_field(cell, "valueTextView") if cell is not None else None
                if cell is not None and str(get_private_field(cell, "oldText")) == sess["tr_shown"]:
                    value = vt.getText() if vt is not None and int(vt.getVisibility()) == 0 else None
                    cell.setTextAndValue(sess["orig"], str(value) if value is not None else None, sess["parse"])
            except Exception:
                pass
        for container, pill in sess.get("pills", []):
            try:
                pill.setOnClickListener(None)
                pill.setOnTouchListener(None)
                container.removeView(pill)
            except Exception:
                pass
        if self._alive:
            self._log("DEBUG", f"INPLACE_RELEASED {self._where(sess.get('acc'), sess.get('did'))}", mod="BIO", tid=sess.get("tid"),
                      steps=[("why", why or "released")])
        sess.clear()

    def _bio_bulletin(self, frag, account, did, translation, tid, why):
        """退路：资料页结构认不出（客户端改了 AboutLinkCell / ProfileActivity）时才用旧的底部提示条 +「全文」。"""
        self._log("WARN", f"INPLACE_UNSUPPORTED {self._where(account, did)}", mod="BIO", tid=tid,
                  steps=[("why", why or "unknown"), ("result", "fallback: bottom bulletin with full-text button")])
        flat = " ".join(translation.split())
        short = flat if len(flat) <= 90 else flat[:88].rstrip() + "…"

        def full():
            run_on_ui_thread(lambda: self._show_alert(self._t("bio_title"), translation, [
                ("pos", self._t("copy"), lambda: copy_to_clipboard(translation)),
            ]))
        try:
            from ui.bulletin import BulletinHelper
            icon = 0
            try:
                icon = int(getattr(jclass("org.telegram.messenger.R$raw"), "msg_translate"))
            except Exception:
                pass
            BulletinHelper.show_with_button(short, icon, self._t("bio_full"), full, fragment=frag)
        except Exception as e:
            self._err("bio_bulletin", account, did, e)

    # ============================================================ exceptions (1.6.0)
    # 两套：scope="chat"（翻译为…）与 scope="bio"（简介），互不合并，逻辑相同。
    # DC 例外：settings 键 {scope}_dc{1..5}；具体例外：exc_{scope} = {"acc:did": {"title","type"}}。
    # 两者同时生效：命中任何一个就不处理。

    def _peer_dc(self, mc, did, chat_full=None, page=False):
        """与客户端 ProfileActivity.getDc() 同一规则：用户看头像 DC；群组/频道先看 stats_dc，再看头像 DC。0=识别不出。"""
        try:
            DialogObject = self._cls("org.telegram.messenger.DialogObject")
            if DialogObject.isEncryptedDialog(did):
                enc = mc.getEncryptedChat(int(DialogObject.getEncryptedChatId(did)))
                did = int(enc.user_id) if enc is not None else 0
                if not did:
                    return 0
            if did > 0:
                u = self._peer_obj(mc, did)
                photo = getattr(u, "photo", None) if u is not None else None
                return int(getattr(photo, "dc_id", 0) or 0) if photo is not None else 0
            full = chat_full if chat_full is not None else mc.getChatFull(-did)
            if full is None and page:  # 1.9.3：新打开的频道 / 群组，ChatFull 可能只在聊天页手里（只在判断时查，建索引时不查）
                f = self._chat_page(did)
                try:
                    full = f.getCurrentChatInfo() if f is not None else None
                except Exception:
                    full = None
            dc = int(getattr(full, "stats_dc", 0) or 0) if full is not None else 0
            if dc:
                return dc
            c = self._peer_obj(mc, did)
            photo = getattr(c, "photo", None) if c is not None else None
            return int(getattr(photo, "dc_id", 0) or 0) if photo is not None else 0
        except Exception:
            return 0

    def _excluded(self, scope, account, did, mc, chat_full=None):
        """命中例外返回原因字符串，否则 None。"""
        if f"{account}:{did}" in self._excs.get(scope, {}):
            return "exception_specific"
        if any(self.get_setting(f"{scope}_dc{n}", False) for n in _DCS):
            dc = self._peer_dc(mc, did, chat_full, page=True)
            if dc in _DCS and self.get_setting(f"{scope}_dc{dc}", False):
                if f"{account}:{did}" in self._allows.get(scope, {}):
                    return None  # DC 已例外，但用户在具体设置里要求这里仍自动翻译
                return f"exception_dc(DC{dc})" if dc else "exception_dc(unknown)"
        return None

    def _dc_allowed(self, scope, account, did, mc):
        """DC 例外命中但被用户设为仍自动翻译时返回 DC 号，否则 0（仅用于状态显示）。"""
        if f"{account}:{did}" not in self._allows.get(scope, {}):
            return None
        dc = self._peer_dc(mc, did)
        return dc if dc in _DCS and self.get_setting(f"{scope}_dc{dc}", False) else None

    def _dcn(self, n):
        """DC 显示名：DC5 / DC 未知。"""
        return f"DC{n}" if n else self._t("dc_name0")

    def _row_dc(self, k, acc, did):
        """对话的 DC：优先用索引里已经取好的，不在索引里的才现查一次并记住。"""
        hit = self._dlg_meta.get(k)
        if hit is not None:
            return hit[0]
        try:
            dc = self._peer_dc(get_messages_controller(acc), did)
        except Exception:
            dc = 0
        if len(self._dlg_meta) < _META_LIMIT:
            self._dlg_meta[k] = (dc, "")
        return dc

    def _exc_cat(self, ctype):
        if ctype in ("private", "secret"):
            return "private"
        if ctype == "bot":
            return "bot"
        if ctype == "channel":
            return "channel"
        if ctype in ("group", "supergroup", "forum"):
            return "group"
        return None

    def _exc_summary(self, scope):
        dcs = [self._dcn(n) for n in _DCS if self.get_setting(f"{scope}_dc{n}", False)]
        return self._t("exc_sum", dc=("、" if self._lang() == "zh" else ", ").join(dcs) if dcs else self._t("exc_dc_none"), n=len(self._excs[scope]))

    def _exc_page(self, scope):
        t = self._t
        items = [Divider(text=t("exc_intro_" + scope) + ("\n" + t("cmt_tip") if scope == "chat" else "")), Header(text=t("h_dc"))]
        for n in _DCS:
            items.append(Switch(key=f"{scope}_dc{n}", text=t("dc_item", n=self._dcn(n)), subtext=t(f"dc_loc{n}"), default=False,
                                on_change=self._switch_cb(f"{scope}_dc{n}", mod="EXC")))
        items.append(Divider(text=t("dc_tip")))
        sel = self._excs[scope]
        items.append(Header(text=t("h_spec", n=len(sel))))
        icons = {"private": "msg_contacts", "bot": "msg_bot", "group": "msg_groups", "channel": "msg_channel"}
        for cat in _EXC_CATS:
            n = sum(1 for v in sel.values() if self._exc_cat(v.get("type")) == cat)
            items.append(Text(text=t("cat_" + cat), subtext=t("cat_sub", n=n), icon=icons[cat],
                              create_sub_fragment=(lambda c: (lambda: self._exc_cat_page(scope, c)))(cat)))
        # 1.7.2：三个清除按钮，各自只在有可清除的内容时出现；“清除所有具体设置”只在两种都有时出现
        na = len(self._allows[scope])
        if sel:
            items.append(Text(text=t("clr_exc", n=len(sel)), red=True, icon="msg_delete",
                              on_click=lambda *a: self._exc_clear(scope, "exc")))
        if na:
            items.append(Text(text=t("clr_allow", n=na), red=True, icon="msg_delete",
                              on_click=lambda *a: self._exc_clear(scope, "allow")))
        if sel and na:
            items.append(Text(text=t("clr_all", n=len(sel) + na), subtext=t("clr_all_sub"), red=True, icon="msg_clear",
                              on_click=lambda *a: self._exc_clear(scope, "all")))
        return items

    def _dialog_index(self):
        """对话索引：{分类: [(acc:did, 标题, 类型, acc, did)]}，每个对话的 DC 和用户名放在 _dlg_meta。
        exteraless 每次重建设置页都会把所有子页一起生成，所以这里绝不能每次都扫对话列表：
        第一次同步建好（插件加载后会先在后台预热），之后过期了在后台重建，先返回旧的。"""
        cache = self._dlg_idx
        if cache is None:
            self._build_dialog_index()
            return self._dlg_idx[1]
        if time.time() - cache[0] >= _DIALOG_INDEX_TTL:
            self._dialog_index_async()
        return cache[1]

    def _dialog_index_async(self):
        if self._dlg_building or not self._alive:
            return
        self._dlg_building = True

        def work():
            try:
                self._build_dialog_index()
            finally:
                self._dlg_building = False
        threading.Thread(target=work, name="act-dialog-index", daemon=True).start()

    def _build_dialog_index(self):
        t0 = time.time()
        idx = {c: [] for c in _EXC_CATS}
        meta = {}
        seen, scanned = set(), 0
        for account in [a[0] for a in self._accounts] or [0]:
            try:
                mc = get_messages_controller(account)
                dialogs = mc.getAllDialogs()
                n = int(dialogs.size())
                for i in range(n):
                    # 后台线程读的是客户端正在用的列表，期间可能被主线程增删：越界就到此为止，单条出错跳过
                    if not self._alive:
                        return idx
                    try:
                        if i >= int(dialogs.size()):
                            break
                        did = int(dialogs.get(i).id)
                    except Exception:
                        break
                    k = f"{account}:{did}"
                    if k in seen:
                        continue
                    seen.add(k)
                    scanned += 1
                    ctype = self._chat_type(mc, did)
                    cat = self._exc_cat(ctype)
                    if cat:
                        idx[cat].append((k, self._chat_title(mc, did) or "", ctype, account, did))
                        meta[k] = (self._peer_dc(mc, did), self._username(mc, did))
            except Exception as e:
                self._err("dialog_index", account, None, e)
        for r in reversed(self._recs):
            k = f"{r.get('acc')}:{r.get('did')}"
            cat = self._exc_cat(r.get("type"))
            if k in seen or not cat:
                continue
            seen.add(k)
            try:
                idx[cat].append((k, r.get("title") or "", r.get("type"), int(r.get("acc")), int(r.get("did"))))
            except Exception:
                pass
        # 1.9.2：在评论区出现过的讨论组，名字后面标上频道，方便按频道名搜到并设例外
        chs = {}
        for r in list(self._recs) + list(self._man.values()):
            if r.get("ctx") == "cmt" and r.get("ch"):
                chs[f"{r.get('acc')}:{r.get('did')}"] = r.get("ch")
        if chs:
            idx["group"] = [(k, self._t("cmt_grp", g=ti or self._t("rec_unknown_chat"), c=chs[k]) if k in chs else ti, ct, a, d)
                            for k, ti, ct, a, d in idx["group"]]
        self._dlg_meta = meta
        self._dlg_idx = (time.time(), idx)
        self._log("DEBUG", f"dialog index built dialogs={scanned} took={int((time.time() - t0) * 1000)}ms "
                           f"thread={threading.current_thread().name}", mod="EXC")
        return idx

    def _exc_candidates(self, cat):
        """已加载的对话 + 插件记录里出现过的地方，按对话列表顺序。"""
        return self._dialog_index().get(cat, [])

    def _username(self, mc, did):
        try:
            if mc is None:
                return ""
            o = mc.getUser(did) if did > 0 else mc.getChat(-did)
            return str(getattr(o, "username", "") or "") if o is not None else ""
        except Exception:
            return ""

    def _exc_cat_page(self, scope, cat):
        t = self._t
        qkey = f"{scope}_q_{cat}"
        q = self._exc_query(qkey).strip()
        items = [Input(key=qkey, text=t("search"), default="",
                       subtext=t("search_cur", q=q) if q else t("search_sub"), icon="msg_search",
                       on_change=lambda v=None, *a: self._exc_search(qkey, v))]
        sel = self._excs[scope]
        on_dcs = {n for n in _DCS if self.get_setting(f"{scope}_dc{n}", False)}
        cand = self._exc_candidates(cat)
        accdid = {k: (acc, did) for k, _t, _c, acc, did in cand}

        def covered(k):
            """被已开启的 DC 例外覆盖时返回 DC 号（0=DC 未知），否则 None。"""
            if not on_dcs:
                return None
            if k in accdid:
                acc, did = accdid[k]
            else:
                try:
                    a_, d_ = k.split(":", 1)
                    acc, did = int(a_), int(d_)
                except Exception:
                    return None
            dc = self._row_dc(k, acc, did)
            return dc if dc in on_dcs else None

        cov = {}  # dc -> [(k,title,ctype)]
        chosen = []
        for k, v in sel.items():
            if self._exc_cat(v.get("type")) != cat:
                continue
            dc = covered(k)
            if dc is not None:
                cov.setdefault(dc, []).append((k, v.get("title") or "", v.get("type")))
            else:
                chosen.append((k, v))
        if chosen:
            items.append(Header(text=t("h_sel", n=len(chosen))))
            for k, v in chosen:
                items.append(self._exc_switch(scope, k, v.get("title") or t("rec_unknown_chat"), v.get("type")))
        ql = q.lower().lstrip("@")
        rows, ncov = [], 0
        for k, title, ctype, acc, did in cand:
            if k in sel:
                continue
            if ql:
                if not (ql in title.lower() or ql == str(did)):
                    uname = (self._dlg_meta.get(k) or (0, ""))[1]
                    if ql not in uname.lower():
                        continue
            dc = covered(k)
            if dc is not None:
                cov.setdefault(dc, []).append((k, title, ctype))
                ncov += 1
            else:
                rows.append((k, title, ctype))
        if q:  # 1.9.4：有搜索词时紧跟搜索框给一行「清除搜索」，一点回到完整列表
            items.insert(1, Text(text=t("search_clr", n=len(rows) + ncov), icon="msg_clear", accent=True,
                                 on_click=lambda *a: self._exc_search_clear(qkey)))
        items.append(Header(text=t("h_found" if q else "h_all", n=len(rows))))
        if not rows:
            items.append(Divider(text=t("list_none")))
        for k, title, ctype in rows[:_EXC_SHOW]:
            items.append(self._exc_switch(scope, k, title or t("rec_unknown_chat"), ctype))
        if len(rows) > _EXC_SHOW:
            items.append(Divider(text=t("list_more", n=_EXC_SHOW)))
        # 被 DC 例外覆盖的对话：放在最后，“变暗”显示，开关含义改为“是否仍自动翻译”
        for dc in sorted(cov, key=lambda d: (d == 0, d)):  # DC 未知排最后
            lst = cov[dc]
            lst.sort(key=lambda r: (r[0] not in self._allows[scope],))  # 已设仍自动翻译的排前
            items.append(Header(text=t("h_cov", dc=self._dcn(dc), n=len(lst))))
            for k, title, ctype in lst[:_EXC_SHOW]:
                items.append(self._allow_switch(scope, k, title or t("rec_unknown_chat"), ctype, dc))
            if len(lst) > _EXC_SHOW:
                items.append(Divider(text=t("list_more", n=_EXC_SHOW)))
            items.append(Divider(text=t("cov_tip")))
        return items

    def _exc_switch(self, scope, k, title, ctype):
        skey = f"x_{scope}_{k}"
        cur = k in self._excs[scope]  # 显示以例外列表为准；清除全部时已同步把开关键写回 False
        tk = "t_" + str(ctype)
        return Switch(key=skey, text=title, default=cur,
                      subtext=self._t(tk) if tk in _T["zh"] else None,
                      on_change=lambda v=None, *a: self._exc_toggle(scope, k, title, ctype, v))

    def _allow_switch(self, scope, k, title, ctype, dc):
        cur = k in self._allows[scope]
        tk = "t_" + str(ctype)
        typ = self._t(tk) if tk in _T["zh"] else ""
        sub = self._t("cov_off", dc=self._dcn(dc))  # 副标题固定：开关本身已显示状态
        return Switch(key=f"a_{scope}_{k}", text=title, default=cur, icon="msg_filled_blocked",
                      subtext=(typ + " · " + sub) if typ else sub,
                      on_change=lambda v=None, *a: self._allow_toggle(scope, k, title, ctype, v))

    def _allow_toggle(self, scope, k, title, ctype, value):
        if bool(value):
            self._allows[scope][k] = {"title": _s(title or "", _TITLE_CHARS), "type": _s(ctype), "ts": int(time.time())}
            self._cap_user_map(scope, "allow")
            if k in self._excs[scope]:  # 要求仍自动翻译 → 同时去掉它的具体例外，避免互相矛盾
                self._excs[scope].pop(k, None)
                self.set_setting(f"x_{scope}_{k}", False)
                self.set_setting("exc_" + scope, self._excs[scope])
        else:
            self._allows[scope].pop(k, None)
        self.set_setting("allow_" + scope, self._allows[scope])
        self._ui_refresh("allow", from_switch=True)
        self._log("INFO", f"DC_ALLOW {scope} {'added' if value else 'removed'} key={k} type={ctype} "
                          f"total={len(self._allows[scope])}")

    def _exc_toggle(self, scope, k, title, ctype, value):
        if bool(value):
            self._excs[scope][k] = {"title": _s(title or "", _TITLE_CHARS), "type": _s(ctype), "ts": int(time.time())}
            self._cap_user_map(scope, "exc")
            if k in self._allows[scope]:  # 设为具体例外 → 去掉“仍自动翻译”
                self._allows[scope].pop(k, None)
                self.set_setting(f"a_{scope}_{k}", False)
                self.set_setting("allow_" + scope, self._allows[scope])
        else:
            self._excs[scope].pop(k, None)
        self.set_setting("exc_" + scope, self._excs[scope])
        self._ui_refresh("exc", from_switch=True)
        self._log("INFO", f"EXCEPTION {scope} {'added' if value else 'removed'} key={k} type={ctype} "
                          f"total={len(self._excs[scope])}")

    def _cap_user_map(self, scope, what):
        """例外 / 仍自动翻译超过 _EXC_LIMIT：删最旧的，同时把它们的开关键写回 False。"""
        d = self._excs[scope] if what == "exc" else self._allows[scope]
        if len(d) <= _EXC_LIMIT:
            return
        drop = list(d)[:len(d) - _EXC_LIMIT]
        for k in drop:
            d.pop(k, None)
            self.set_setting(f"{'x' if what == 'exc' else 'a'}_{scope}_{k}", False)
        self._log("WARN", f"{'EXCEPTION' if what == 'exc' else 'DC_ALLOW'} {scope} cap reached "
                          f"limit={_EXC_LIMIT} dropped_oldest={len(drop)}")

    def _exc_query(self, qkey):
        """1.9.4：当前搜索词。搜索词记着输入时所在的子页（get_last_fragment）；那一页已经关掉
        （isFinished / 不在栈里）或换成了新打开的一页，就清空。这样在页里输入、列表刷新时保留，
        离开子页、再次打开、设置页重新生成时自动清空，两个客户端都适用：
        exteraless 每次生成设置树都会把所有子页一起生成，Nagram XF 在打开子页时（新页还没压栈）
        和刷新时调用子页函数。取不到 fragment 时保留，靠「清除搜索」一行清。"""
        e = self._q.get(qkey)
        if e and (e[1] is None or not self._frag_gone(e[1])):
            return e[0]
        if e or qkey in self._q_dirty:
            self._q_drop(qkey, "left")
        return ""

    def _q_drop(self, qkey, why):
        self._q.pop(qkey, None)
        if qkey in self._q_dirty:  # Nagram XF 的 Input 直接读设置里的值，要抹掉，否则搜索框里还留着
            self._q_dirty.discard(qkey)
            try:
                super().set_setting(qkey, "")
            except Exception:
                pass
        self._log("DEBUG", f"exception search {qkey} cleared why={why}", mod="EXC")

    def _exc_search(self, qkey, value):
        v = str(value or "")[:_QUERY_CHARS]
        self._log("DEBUG", f"exception search {qkey} -> {len(v)} chars", mod="EXC")
        if self._dlg_idx is not None and time.time() - self._dlg_idx[0] > 30:
            self._build_dialog_index()
        if not self._exteraless:
            self._q_dirty.add(qkey)
        if v.strip():
            self._q[qkey] = (v, get_last_fragment())
        else:
            self._q_drop(qkey, "empty")
        self._q_reload()

    def _exc_search_clear(self, qkey):
        self._q_drop(qkey, "row")
        self._q_reload()

    def _q_reload(self):
        # 搜索词不再写设置，改写 ui_rev 触发重建（和旧版一样，在回调所在线程立即重建）
        self._ui_rev = getattr(self, "_ui_rev", 0) + 1
        self.set_setting("ui_rev", self._ui_rev, reload_settings=True)

    def _exc_clear(self, scope, what="all"):
        """what: exc=只清具体例外；allow=只清“仍自动翻译”；all=两种都清。"""
        n = na = 0
        if what in ("exc", "all"):
            n = len(self._excs[scope])
            for k in list(self._excs[scope]):
                self.set_setting(f"x_{scope}_{k}", False)
            self._excs[scope] = {}
            self.set_setting("exc_" + scope, {})
        if what in ("allow", "all"):
            na = len(self._allows[scope])
            for k in list(self._allows[scope]):
                self.set_setting(f"a_{scope}_{k}", False)
            self._allows[scope] = {}
            self.set_setting("allow_" + scope, {})
        self.set_setting(f"{scope}_clr_ts", int(time.time()), reload_settings=True)
        self._log("INFO", f"EXCEPTION {scope} clear what={what} specific={n} dc_allows={na}")
        self._bulletin(self._t({"exc": "clr_exc_done", "allow": "clr_allow_done"}.get(what, "clr_all_done")))

    def _scope_has_exc(self, scope):
        return bool(self._excs[scope]) or bool(self._allows[scope]) or any(
            self.get_setting(f"{scope}_dc{n}", False) for n in _DCS)

    def _tip_items(self, scope=None):
        """只要两套例外里有任何一项设置（DC、具体例外、仍自动翻译），就不再提示；
        否则在设置页最顶部显示一个总的建议，一键在两套里都排除 DC5。"""
        if any(self._scope_has_exc(sc) for sc in _EXC_SCOPES):
            return []
        return [Text(text=self._t("tip_title"), subtext=self._t("tip_sub"), icon="msg_info", accent=True,
                     on_click=lambda *a: run_on_ui_thread(self._show_tip)),
                Divider()]

    def _show_tip(self, *a):
        self._show_alert(self._t("tip_title"), self._t("tip_body"), [
            ("pos", self._t("tip_apply"), self._apply_dc5),
        ])

    def _apply_dc5(self, *a):
        for sc in _EXC_SCOPES:
            self.set_setting(f"{sc}_dc5", True)
        self._log("INFO", "EXCEPTION chat+bio: DC5 excluded via suggestion", mod="EXC")
        self._ui_refresh("tip_dc5")
        self._bulletin(self._t("tip_done"))

    # ============================================================ plugin records (user-facing)

    def _new_id(self, ts=None):
        self._rid = getattr(self, "_rid", 0) + 1
        return f"{int(ts if ts is not None else time.time())}-{self._rid}"

    def _add_record(self, account, dialog_id, mc, tc, source, kind="auto", ctx=None):
        try:
            src_lang = self._safe(lambda: tc.getDialogDetectedLanguage(dialog_id)) or ""
            dst_lang = self._safe(lambda: tc.getDialogTranslateTo(dialog_id)) or ""
            rec = {
                "id": self._new_id(),
                "ts": int(time.time()),
                "acc": account,
                "did": dialog_id,
                "title": _s(self._chat_title(mc, dialog_id) or "", _TITLE_CHARS),
                "type": self._chat_type(mc, dialog_id),
                "src": str(src_lang),
                "dst": str(dst_lang),
                "trigger": source,
                "kind": kind,
            }
            ctx = ctx or self._cmt_ctx(account, dialog_id)
            if ctx:
                rec.update(ctx, ctx="cmt")
            self._recs.append(rec)
            self._recs_dirty = True
            if kind.startswith("manual"):
                k = f"{account}:{dialog_id}"
                self._man.pop(k, None)
                self._man[k] = dict(rec)
                _cap(self._man, _MAN_LIMIT)
                self.set_setting(_MAN_KEY, self._man)
            if len(self._recs) > _REC_LIMIT:
                self._recs = self._recs[-_REC_LIMIT:]
            self._schedule_persist()
        except Exception as e:
            self._err("add_record", account, dialog_id, e)

    def _lang_name(self, code):
        if not code or code in ("?", "und"):
            return "?"
        ck = (code, self._lang())
        hit = self._lname.get(ck)
        if hit is None:
            try:
                Locale = jclass("java.util.Locale")
                hit = str(Locale.forLanguageTag(code).getDisplayLanguage(Locale.forLanguageTag(ck[1]))) or code
            except Exception:
                hit = code
            if len(self._lname) >= _LNAME_LIMIT:
                self._lname.clear()
            self._lname[ck] = hit
        return hit

    def _fmt_sub(self, r, with_kind=True):
        """一行放得下：动作 · 时间 · 语言（动作放最前，避免被截断）"""
        t = self._t
        ts = r.get("ts", 0)
        tk = "t_cmt" if r.get("ctx") == "cmt" else "t_" + str(r.get("type", "unknown"))
        parts = [t(tk) if tk in _T["zh"] else str(r.get("type", "?"))]
        if with_kind:
            parts.append(t({"manual_on": "k_mon", "manual_off": "k_moff", "manual_hide": "k_mhide", "manual": "k_man", "bio": "k_bio"}.get(r.get("kind"), "k_auto")))
        if ts:
            same_day = time.strftime("%Y%m%d", time.localtime(ts)) == time.strftime("%Y%m%d")
            parts.append(time.strftime("%H:%M" if same_day else "%m-%d %H:%M", time.localtime(ts)))
        if r.get("src") or r.get("dst"):
            parts.append(f"{self._lang_name(r.get('src'))}→{self._lang_name(r.get('dst'))}")
        return " · ".join(parts)

    def _type_icon(self, r):
        if r.get("ctx") == "cmt":
            return "msg_channel"
        return {"private": "msg_contacts", "bot": "msg_bot", "secret": "msg_secret", "group": "msg_groups",
                "supergroup": "msg_groups", "forum": "msg_topics", "channel": "msg_channel"}.get(r.get("type"), "msg_translate")

    def _manual_places(self):
        out = []
        for key, v in self._src.items():
            if v != "m":
                continue
            try:
                acc, did = (int(x) for x in key.split(":"))
            except Exception:
                continue
            meta = self._man.get(key)
            if meta is None:
                try:
                    mc = get_messages_controller(acc)
                    title, ctype = self._chat_title(mc, did) or "", self._chat_type(mc, did)
                except Exception:
                    title, ctype = "", "unknown"
                meta = {"ts": 0, "title": title, "type": ctype, "src": "", "dst": "", "kind": "manual"}
            meta = dict(meta, acc=acc, did=did)
            out.append(meta)
        out.sort(key=lambda r: r.get("ts", 0), reverse=True)
        return out

    def _rec_items(self, scope="chat"):
        t = self._t
        if scope == "bio":
            recs = [r for r in self._recs if r.get("kind") == "bio"]
            items = [Divider(text=t("rec_intro_bio")), Header(text=t("tl_head", n=len(recs)))]
            if not recs:
                items.append(Divider(text=t("rec_empty")))
            for r in reversed(recs[-_REC_SHOW:]):
                cb = (lambda rr: (lambda *a: self._record_options(rr)))(r)
                items.append(Text(text=r.get("title") or t("rec_unknown_chat"), subtext=self._fmt_sub(r),
                                  icon=self._type_icon(r), on_click=cb))
            if recs:
                items.append(Text(text=t("rec_clear"), red=True, icon="msg_delete",
                                  on_click=lambda *a: self._clear_records("bio")))
                items.append(Divider(text=t("tl_tip")))
            return items
        recs = [r for r in self._recs if r.get("kind") != "bio"]
        items = [Divider(text=t("rec_intro"))]
        man = self._manual_places()
        items.append(Header(text=t("man_head", n=len(man))))
        if not man:
            items.append(Divider(text=t("man_none")))
        for r in man:
            items.append(Text(text=self._rec_title(r), subtext=self._fmt_sub(r),
                              icon=self._type_icon(r),
                              on_click=(lambda rr: (lambda *a: self._manual_options(rr)))(r)))
        if man:
            items.append(Text(text=t("man_clear_all"), red=True, icon="msg_delete",
                              on_click=self._clear_all_manual))
        items.append(Header(text=t("tl_head", n=len(recs))))
        if not recs:
            items.append(Divider(text=t("rec_empty")))
        for r in reversed(recs[-_REC_SHOW:]):
            manual = str(r.get("kind", "")).startswith("manual")
            cb = (lambda rr: (lambda *a: self._record_options(rr)))(r)
            items.append(Text(text=self._rec_title(r), subtext=self._fmt_sub(r),
                              icon=self._type_icon(r), on_click=cb))
        if recs:
            items.append(Text(text=t("rec_clear"), red=True, icon="msg_delete",
                              on_click=lambda *a: self._clear_records("chat")))
            items.append(Divider(text=t("tl_tip")))
        return items

    def _opt_msg(self, r):
        """记录详情：评论区的记录多一行说明它和哪个讨论组共用翻译状态。"""
        m = self._fmt_sub(r)
        if r.get("ctx") == "cmt":
            m += "\n\n" + self._t("cmt_note", g=r.get("title") or self._t("rec_unknown_chat"))
        return m

    def _manual_options(self, r):
        title = self._rec_title(r)
        run_on_ui_thread(lambda: self._show_alert(title, self._opt_msg(r), [
            ("pos", self._t("opt_open"), lambda: self._open_chat(r)),
            ("neutral", self._t("opt_clear"), lambda: self._clear_manual(r.get("acc"), r.get("did"))),
        ]))

    def _record_options(self, r):
        title = self._rec_title(r)
        run_on_ui_thread(lambda: self._show_alert(title, self._opt_msg(r), [
            ("pos", self._t("opt_open"), lambda: self._open_chat(r)),
            ("neutral", self._t("opt_del"), lambda: self._delete_record(r.get("id"))),
        ]))

    def _delete_record(self, rid):
        before = len(self._recs)
        self._recs = [r for r in self._recs if r.get("id") != rid]
        self.set_setting(_REC_KEY, self._recs, reload_settings=True)
        self._log("INFO", f"RECORD_DELETED by user id={rid} removed={before - len(self._recs)}")
        self._bulletin(self._t("rec_deleted"))

    def _clear_manual(self, account, dialog_id, quiet=False):
        key = f"{account}:{dialog_id}"
        had = self._src.pop(key, None)
        self._man.pop(key, None)
        self._save_src()
        self.set_setting(_MAN_KEY, self._man, reload_settings=True)
        self._log("INFO", f"MANUAL_CLEARED by user acc={account} id={dialog_id} prev={had}")
        if not quiet:
            self._bulletin(self._t("man_cleared"))

    def _clear_all_manual(self, *args):
        keys = [k for k, v in self._src.items() if v == "m"]
        for k in keys:
            self._src.pop(k, None)
        self._man = {}
        self._save_src()
        self.set_setting(_MAN_KEY, self._man, reload_settings=True)
        self._log("INFO", f"MANUAL_CLEARED_ALL by user places={len(keys)}")
        self._bulletin(self._t("man_all_cleared"))

    def _open_chat(self, r):
        try:
            did = int(r.get("did"))
            Bundle = jclass("android.os.Bundle")
            ChatActivity = jclass("org.telegram.ui.ChatActivity")
            DialogObject = jclass("org.telegram.messenger.DialogObject")
            args = Bundle()
            if DialogObject.isEncryptedDialog(did):
                args.putInt("enc_id", int(DialogObject.getEncryptedChatId(did)))
            elif did > 0:
                args.putLong("user_id", did)
            else:
                args.putLong("chat_id", -did)
                # 评论区记录：频道还在缓存里就打开频道并定位到那条帖子（评论入口在帖子下面），否则打开讨论组
                chid, post = int(r.get("chid") or 0), int(r.get("post") or 0)
                if r.get("ctx") == "cmt" and chid and r.get("kind") != "bio" and \
                        get_messages_controller(int(r.get("acc") or 0)).getChat(chid) is not None:
                    args.putLong("chat_id", chid)
                    if post:
                        args.putInt("message_id", post)

            target_cls = ChatActivity
            if r.get("kind") == "bio" and not DialogObject.isEncryptedDialog(did):
                target_cls = jclass("org.telegram.ui.ProfileActivity")  # 简介记录 → 打开资料页

            def go():
                fragment = get_last_fragment()
                if fragment is not None:
                    fragment.presentFragment(target_cls(args))
            run_on_ui_thread(go)
            self._log("DEBUG", f"record opened acc={r.get('acc')} id={did} comments={r.get('ctx') == 'cmt'}")
        except Exception as e:
            self._err("open_chat", r.get("acc"), r.get("did"), e)

    def _clear_records(self, scope="chat", *args):
        # 只删这一种自动翻译的记录时间线；人工记录（插件是否代点）各自单独删除
        if scope not in ("chat", "bio"):
            scope = "chat"
        keep = [r for r in self._recs if (r.get("kind") == "bio") != (scope == "bio")]
        n = len(self._recs) - len(keep)
        self._recs = keep
        self.set_setting(_REC_KEY, self._recs, reload_settings=True)
        self._log("INFO", f"RECORDS cleared by user scope={scope} removed={n}", mod="REC")
        self._bulletin(self._t("rec_cleared"))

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
        return " ".join(parts)

    def _thread(self):
        try:
            Looper = jclass("android.os.Looper")
            return "main" if Looper.myLooper() == Looper.getMainLooper() else threading.current_thread().name
        except Exception:
            return threading.current_thread().name

    def _safe(self, fn):
        try:
            return fn()
        except Exception as e:
            return f"err:{type(e).__name__}"

    def _where(self, account, dialog_id):
        if account is None or dialog_id is None:
            return f"acc={account}"
        t = "unknown"
        try:
            t = self._chat_type(get_messages_controller(account), dialog_id)
        except Exception:
            pass
        return f"acc={account} chat={t} id={dialog_id}"

    def _langs(self, tc, dialog_id):
        src = self._safe(lambda: tc.getDialogDetectedLanguage(dialog_id)) or "?"
        dst = self._safe(lambda: tc.getDialogTranslateTo(dialog_id)) or "?"
        return f"{src}->{dst}"

    def _err(self, stage, account, dialog_id, e):
        tb = traceback.format_exc().rstrip()
        self._log("ERROR", f"{stage} failed {self._where(account, dialog_id)}",
                  mod="BIO" if stage.startswith("bio") else ("CHAT" if stage in ("check", "enable", "manual_record") else None),
                  steps=[("error", f"{type(e).__name__}: {e}")]
                  + [("trace", l.strip()) for l in tb.splitlines()[1:-1][-6:]])

    _MODS = (("BIO", "BIO"), ("MANUAL_CLEARED", "REC"), ("RECORD", "REC"), ("record", "REC"),
             ("EXCEPTION", "EXC"), ("DC_ALLOW", "EXC"), ("exception", "EXC"), ("dialog index", "EXC"),
             ("setting", "SET"), ("SETTING", "SET"), ("TAKEOVER", "CHAT"), ("STATUS", "CHAT"),
             ("AUTO_ON", "CHAT"), ("MANUAL", "CHAT"), ("EVT", "CHAT"), ("DECISION", "CHAT"),
             ("STATE", "CHAT"), ("chat menu", "CHAT"), ("dialogTranslate", "CHAT"))

    def _tid(self, prefix):
        """一次判断流程的编号：异步完成的结果用同一个编号，便于在时间线上对上。"""
        self._tid_n = getattr(self, "_tid_n", 0) + 1
        return f"{prefix}{self._tid_n}"

    def _log(self, level, msg, force=False, mod=None, steps=None, tid=None):
        """一条日志 = 一行标题 + 若干分支行（├ / └）。分支行和标题同一时间写入，不会被别的日志插进中间。
        格式：日期 时间 级别 v版本 [模块] #编号 内容（1.9.1 起标题行带版本号，分支行不带）；模块：CHAT=「翻译为…」 BIO=简介 EXC=例外 REC=记录 SET=设置 SYS=插件"""
        if not force and not self.get_setting("dev_log", True):
            return
        if mod is None:
            first = msg.lstrip()
            mod = next((m for pfx, m in self._MODS if first.startswith(pfx)), "SYS")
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
        self._log_chars = getattr(self, "_log_chars", None)
        if self._log_chars is None:
            self._log_chars = sum(len(l) for l in self._logs)
        else:
            self._log_chars += sum(len(l) for l in lines)
        if self._log_chars > _LOG_CHARS:
            # 超过字数上限：从最旧的开始删，删到上限的 80%，避免每条都触发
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
            h = hmac.new(getattr(self, "_salt", b"act"), raw.lstrip("-").encode(), hashlib.sha256).hexdigest()[:6]
            hit = ("-" if raw.startswith("-") else "") + "x" + h
            if len(cache) > _ANON_LIMIT:
                cache.clear()
            cache[raw] = hit
        return hit

    def _scrub(self, line):
        """开发者日志去敏感化：长数字（对话/用户 id、电话）换成本机稳定的匿名编号 x1a2b3c（同一对话始终同一个编号，
        方便对照），@用户名换成 @***，单行截断。对话名、简介原文、译文、搜索词本来就不写进日志。"""
        try:
            line = str(line)
            # 时间戳不受影响：日期时间都是短数字；先把行首时间戳分出来，只处理后面的内容
            head, body = line[:24], line[24:]
            if "exception search" in body and " -> " in body and not body.rstrip().endswith(" chars"):
                body = body.split(" -> ", 1)[0] + " -> [redacted]"   # 旧版把搜索词原样写进了日志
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
        """拆一行日志：(日期, 时间, 级别, 版本, 其余)。1.9.1 前保存的行没有版本，版本为 ""；拆不开时只有“其余”。"""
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
        """把日志行按条分组：标题行 + 它后面的分支行。"""
        out = []
        for line in self._logs:
            if out and self._is_cont(line):
                out[-1].append(line)
            else:
                out.append([line])
        return out

    def _schedule_persist(self):
        """合并写入：15 秒内的改动一起写。日志最长 1500 行，整体序列化和写盘放在后台线程，不占主线程。"""
        if self._persist_pending:
            return
        if not self._alive:
            return
        self._persist_pending = True
        t = threading.Timer(_PERSIST_DELAY, self._persist_now)
        t.daemon = True
        self._persist_timer = t
        t.start()

    def _persist_now(self, final=False):
        """后台定时器和卸载都会调到这里：加锁，避免两边同时写；卸载后定时器不再写。"""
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
            if getattr(self, "_recs_dirty", True):
                self._recs_dirty = False
                self.set_setting(_REC_KEY, list(self._recs))
        except Exception:
            pass

    def _report(self):
        head = [
            "Auto Chat Translate - developer report",
            f"generated={time.strftime('%Y-%m-%d %H:%M:%S %z')} plugin=v{__version__}",
            f"env: {self._env()}",
            f"settings: {self._settings_snapshot()}",
            f"accounts_observed={[a[0] for a in self._accounts]} sources={len(self._src)} "
            f"(plugin={sum(1 for v in self._src.values() if v == 'p')}, manual={sum(1 for v in self._src.values() if v == 'm')}) "
            f"records={len(self._recs)} uptime={int(time.time() - self._t0)}s",
            "legend: <time> <level> v<plugin version> [module] #id title, then branch lines (├ step, └ result); "
            "lines saved before v1.9.1 have no version; "
            "entries sharing an #id belong to the same decision (c=Translate-to bar, b=profile bio)",
            "modules: CHAT=auto Translate-to bar  BIO=profile bio  EXC=exceptions  REC=records  SET=settings  SYS=plugin",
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
            if not cx.getResources().getIdentifier(ok, "drawable", cx.getPackageName()):
                ok = "msg_text_check"
        except Exception:
            pass
        icons = {"ERROR": "msg_report", "WARN": "msg_warning", "INFO": ok, "DEBUG": "msg_log"}
        for en in reversed(entries[-_LOG_SHOW:]):
            _d, ts, level, ver, body = self._head(en[0])
            # 分支行里最后一行（└）是结论，放在副标题里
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
        # 弹窗里去掉日期，只留时间，分支更好读；复制的是完整内容
        shown = "\n".join((l.split(" ", 1)[1] if l[:4].isdigit() and " " in l else l) for l in line.split("\n"))
        run_on_ui_thread(lambda: self._show_alert(self._t("h_log_entry"), shown,
                                                  [("pos", self._t("copy"), do_copy)]))

    def _copy_report(self, *args):
        copy_to_clipboard(self._report())
        self._bulletin(self._t("log_copied"))

    def _clear_logs(self, *args):
        n = len(self._logs)
        self._logs = []
        self._log_chars = 0
        self._dedupe = {}
        self._logs_dirty = False
        self.set_setting(_LOG_KEY, [])
        self._log("INFO", f"developer log cleared by user ({n} lines)")
        self._persist_now()
        self._ui_refresh("log_clear")
        self._bulletin(self._t("log_cleared"))

    def _on_log_switch(self, value=None, *args):
        self._log("INFO", f"SETTING dev_log -> {value}", force=True, mod="SET")
        self._schedule_persist()
        self._ui_refresh("dev_log", from_switch=True)

    def _bulletin(self, text):
        try:
            from ui.bulletin import BulletinHelper
            BulletinHelper.show_info(text)
        except Exception:
            pass

    # ============================================================ chat menu: translation status

    def _add_menu(self):
        try:
            self._menu_id = self.add_menu_item(MenuItemData(
                menu_type=MenuItemType.CHAT_ACTION_MENU,
                text=self._t("menu"),
                icon="msg_translate",
                item_id="auto_chat_translate_status",
                on_click=self._on_status_click,
            ))
            self._log("DEBUG", f"chat menu item added id={self._menu_id}")
        except Exception as e:
            self._err("add_menu", None, None, e)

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

    def _on_status_click(self, ctx):
        try:
            account = self._ctx_get(ctx, "account")
            dialog_id = self._ctx_get(ctx, "dialog_id")
            if dialog_id is None:
                self._log("WARN", "status menu clicked without dialog_id in context")
                return
            account = int(account) if account is not None else \
                int(jclass("org.telegram.messenger.UserConfig").selectedAccount)
            dialog_id = int(dialog_id)
            tc = get_messages_controller(account).getTranslateController()
            self._log("DEBUG", f"STATUS_VIEW {self._where(account, dialog_id)} {self._snapshot(tc, dialog_id)} "
                               f"pluginSource={self._src.get(f'{account}:{dialog_id}', 'none')}")
            text = self._status_text(account, dialog_id)
            buttons = self._status_buttons(account, dialog_id, tc)
            run_on_ui_thread(lambda: self._show_alert(self._t("st_title"), text, buttons))
        except Exception as e:
            self._err("status", None, None, e)

    def _can_turn_on(self, tc, dialog_id):
        """Turning on makes sense only if: feature available, not translating yet,
        client marked the chat translatable, and detected language is known and differs from target."""
        def norm(x):
            x = (str(x) if x is not None else "").strip().lower().replace("_", "-")
            return "" if x in ("", "und", "none", "null") or x.startswith("err:") else x.split("-")[0]
        try:
            if not tc.isFeatureAvailable(dialog_id) or tc.isTranslatingDialog(dialog_id):
                return False
            if not tc.isDialogTranslatable(dialog_id):
                return False
        except Exception:
            return False
        src = norm(self._safe(lambda: tc.getDialogDetectedLanguage(dialog_id)))
        dst = norm(self._safe(lambda: tc.getDialogTranslateTo(dialog_id)))
        return bool(src and dst and src != dst)

    def _status_buttons(self, account, dialog_id, tc):
        """At most one button, and only when it really does something:
        manual record + can turn on -> delete record and turn on
        manual record otherwise      -> delete record
        no record + can turn on      -> turn on now
        anything else                -> no button (tap outside / back to dismiss)"""
        manual = self._src.get(f"{account}:{dialog_id}") == "m"
        can_on = self._can_turn_on(tc, dialog_id)
        if manual and can_on:
            return [("pos", self._t("takeover"), lambda: self._takeover(account, dialog_id))]
        if manual:
            return [("pos", self._t("opt_clear"), lambda: self._clear_manual(account, dialog_id))]
        if can_on:
            return [("pos", self._t("turn_on_now"), lambda: self._takeover(account, dialog_id))]
        return None

    def _takeover(self, account, dialog_id):
        key = f"{account}:{dialog_id}"
        old = self._src.get(key)
        if old == "m":
            self._clear_manual(account, dialog_id, quiet=True)
        self._log("INFO", f"TAKEOVER requested by user {self._where(account, dialog_id)} prev={old}")
        self._on_translatable(account, dialog_id, source="status_menu", force=True)

    def _status_text(self, account, dialog_id):
        key = f"{account}:{dialog_id}"
        mc = get_messages_controller(account)
        tc = mc.getTranslateController()
        ctype = self._chat_type(mc, dialog_id)
        available = bool(tc.isFeatureAvailable(dialog_id))
        on = bool(tc.isTranslatingDialog(dialog_id))
        recorded = False
        try:
            arr = get_private_field(tc, "translatingDialogs")
            recorded = arr is not None and arr.indexOfKey(dialog_id) >= 0
        except Exception:
            pass
        src = self._src.get(key)
        if on:
            if src == "p":
                by = self._t("by_plugin")
            elif src == "m":
                by = self._t("by_manual")
            elif recorded:
                by = self._t("by_earlier")
            else:
                by = self._t("by_client")
        else:
            by = None  # only shown while translating
        man_txt = self._t("st_manual_no")
        if src == "m":
            mk = (self._man.get(key) or {}).get("kind")
            man_txt = self._t({"manual_on": "man_on", "manual_off": "man_off",
                               "manual_hide": "man_hide"}.get(mk, "st_manual_yes"))
        def _ln(c):
            n = self._lang_name(c) if c and not str(c).startswith("err:") else "?"
            return self._t("lang_unknown") if n == "?" else n

        if tc.isTranslateDialogHidden(dialog_id):
            bar = self._t("bar_hidden")
        elif tc.isDialogTranslatable(dialog_id):
            bar = self._t("bar_shown")
        else:
            bar = self._t("bar_no")

        exc = self._excluded("chat", account, dialog_id, mc)
        allow_dc = self._dc_allowed("chat", account, dialog_id, mc) if not exc else None
        if allow_dc is not None:
            exc_txt = self._t("st_exc_allow", n=self._dcn(allow_dc))
        elif not exc:
            exc_txt = self._t("st_exc_none")
        elif exc.startswith("exception_dc"):
            exc_txt = self._t("st_exc_dc", n=self._dcn(self._peer_dc(mc, dialog_id)))
        else:
            exc_txt = self._t("st_exc_spec")
        # same order as the real decision in _on_translatable
        if on:
            pl = self._t("pl_man") if src == "m" else self._t("pl_on")
        elif not self._auto():
            pl = self._t("pl_auto_off")
        elif not available:
            pl = self._t("pl_na")
        elif src == "m":
            pl = self._t("pl_man")
        elif exc:
            pl = self._t("pl_exc")
        elif not self._in_scope(mc, dialog_id, cmt=bool(self._cmt_ctx(account, dialog_id))):
            pl = self._t("pl_scope")
        else:
            pl = self._t("pl_ok")

        tkey = "t_" + ctype
        lch = self._linked_channel(mc, dialog_id)
        lines = [
            f"{self._t('st_type')}: {self._t(tkey) if tkey in _T['zh'] else ctype}",
        ] + ([self._t("st_cmt", c=lch)] if lch else []) + [
            f"{self._t('st_now')}: {self._t('st_on') if on else self._t('st_off')}",
        ] + ([f"{self._t('st_by')}: {by}"] if by else []) + [
            f"{self._t('st_bar')}: {bar}",
            f"{self._t('st_lang')}: " + self._t("st_lang_v",
                a=_ln(self._safe(lambda: tc.getDialogDetectedLanguage(dialog_id))),
                b=_ln(self._safe(lambda: tc.getDialogTranslateTo(dialog_id)))),
            f"{self._t('st_manual')}: {man_txt}",
            f"{self._t('st_exc')}: {exc_txt}",
            f"{self._t('st_plugin')}: {pl}",
        ]
        return "\n".join(lines)

    def _show_alert(self, title, message, buttons=None):
        try:
            fragment = get_last_fragment()
            activity = fragment.getParentActivity() if fragment is not None else None
            b = AlertDialogBuilder(activity)
            b.set_title(title)
            b.set_message(message)
            if buttons:
                for kind, label, fn in buttons:
                    cb = (lambda f: (lambda *a: f()))(fn)
                    if kind == "pos":
                        b.set_positive_button(label, cb)
                    elif kind == "neg":
                        b.set_negative_button(label, cb)
                    else:
                        b.set_neutral_button(label, cb)
            # no "close" button: tap outside or press back to dismiss
            for fn in (lambda: b.set_cancelable(True), lambda: b.set_canceled_on_touch_outside(True)):
                try:
                    fn()
                except Exception:
                    pass
            b.show()
        except Exception as e:
            self._err("alert", None, None, e)

    # ============================================================ settings change callbacks

    def _on_lang_change(self, value=None, *args):
        try:
            v = int(value) if value is not None else int(self.get_setting("ui_lang", 0))
        except Exception:
            v = 0
        self._lname = {}
        self.set_setting("ui_lang", v, reload_settings=True)
        self._refresh_menu()
        self._log("INFO", f"setting ui_lang -> {_LANG_CODES[v] if 0 <= v < len(_LANG_CODES) else v}")

    def _setting_logger(self, key):
        return lambda value=None, *a: self._log("INFO", f"setting {key} -> {value}", mod="SET")

    def _switch_cb(self, key, mod="SET", pre=None):
        """普通开关：记一条日志，需要时刷新其他页（摘要、分区会变）。pre(value) 先执行（1.9.8 生效范围用）。"""
        def cb(value=None, *a):
            if pre:
                pre(value)
            self._log("INFO", f"setting {key} -> {value}", mod=mod)
            self._ui_refresh(key, from_switch=True)
        return cb

    # ============================================================ settings page

    def create_settings(self):
        for k in list(self._q):  # 1.9.4：设置页重新生成时，已离开的子页的搜索词清掉
            self._exc_query(k)
        # exteraless 在这之后马上逐个生成子页并读取每个开关的值，缓存要覆盖这整段
        self._memo = {}
        self._memo_until = time.time() + 1.0
        return self._fix_rows(self._build_settings())

    def _fix_rows(self, items):
        """exteraless 的设置页按 (类型 + 标题) 给 Text 行编号，DiffUtil 只比标题，
        副标题（计数、摘要、时间）变了也不会重绘。给每个带副标题的 Text 一个随内容变化的
        link_alias，内容一变编号就变，行就会重绘。子页同样处理。"""
        for it in items or []:
            try:
                sub = getattr(it, "subtext", None)
                if isinstance(it, Text) and sub and not getattr(it, "link_alias", None):
                    raw = f"{it.text}\0{sub}\0{getattr(it, 'icon', '')}\0{getattr(it, 'red', False)}"
                    it.link_alias = "r%08x" % (zlib.crc32(raw.encode("utf-8")) & 0xffffffff)
                f = getattr(it, "create_sub_fragment", None)
                if f is not None and isinstance(it, Text) and self._exteraless and not getattr(it, "key", None):
                    # 1.8.3：exteraless 打开子页后，靠“入口行的 row_id”在新的设置树里找回这个子页。
                    # row_id 优先取 key，其次 link_alias；上面的 link_alias 会随副标题（计数、摘要）变化，
                    # 一变就找不回子页，子页只能用打开时的旧数据，开关按旧值取反写回，看起来就是“改了又弹回去”。
                    # 所以给入口行一个只跟标题有关的固定 key（Text 本身不输出 key，只影响 row_id）。
                    raw = f"{it.text}\0{getattr(it, 'icon', '')}"
                    it.key = "act_sub_%08x" % (zlib.crc32(raw.encode("utf-8")) & 0xffffffff)
                if f is not None and not getattr(f, "_act_fixed", False):
                    g = (lambda fn: (lambda: self._fix_rows(fn())))(f)
                    g._act_fixed = True
                    it.create_sub_fragment = g
            except Exception:
                pass
        return items

    def _ui_refresh(self, why="", from_switch=False):
        """数据变了、界面要跟着变时调用：合并 150ms 内的多次请求，触发一次设置页重建（所有已打开的页）。
        from_switch=True：用户在设置页拨了开关。exteraless 拨完会立刻自己重建当前页，返回上一页时
        也会自己比对并重建，这时再重建一遍只会让主线程多跑一整轮，所以跳过；Nagram XF 不会自己刷新，仍然要。"""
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
                self._err("ui_refresh", None, None, e)
        try:
            run_on_ui_thread(go, 150)
        except Exception:
            go()

    def _build_settings(self):
        t = self._t
        L = self._setting_logger
        n_chat = sum(1 for r in self._recs if r.get("kind") != "bio")
        n_bio = len(self._recs) - n_chat
        return [
            *self._tip_items(),
            Header(text=t("h_general")),
            Selector(key="ui_lang", text=t("lang"), default=0, items=_LANGS, icon="msg_language",
                     on_change=self._on_lang_change),
            Divider(),
            # ---- 「翻译为…」自动开启：开关 → 生效范围 → 例外 → 记录（与简介互不影响）
            Header(text=t("h_chat")),
            Switch(key="enabled", text=t("auto"), default=True, subtext=t("auto_sub"),
                   icon="msg_translate", on_change=L("enabled")),
            Text(text=t("scope_chat"), subtext=self._scope_summary("chat"), icon="msg_settings",
                 create_sub_fragment=lambda: self._scope_page("chat")),
            Text(text=t("exc_chat"), subtext=self._exc_summary("chat"), icon="msg_block",
                 create_sub_fragment=lambda: self._exc_page("chat")),
            Text(text=t("rec_view_chat"), subtext=t("rec_count", n=n_chat), icon="msg_list",
                 create_sub_fragment=lambda: self._rec_items("chat")),
            Divider(text=t("indep_chat")),
            # ---- 简介自动翻译：开关 → 生效范围 → 例外 → 记录
            Header(text=t("h_bio")),
            Switch(key="bio_auto", text=t("bio_auto"), default=True,
                   subtext=t("bio_auto_sub") if self._bio_available() else t("bio_na"),
                   icon="msg_info", on_change=L("bio_auto")),
            Text(text=t("scope_bio"), subtext=self._scope_summary("bio"), icon="msg_settings",
                 create_sub_fragment=lambda: self._scope_page("bio")),
            Text(text=t("exc_bio"), subtext=self._exc_summary("bio"), icon="msg_block",
                 create_sub_fragment=lambda: self._exc_page("bio")),
            Text(text=t("rec_view_bio"), subtext=t("rec_count", n=n_bio), icon="msg_list",
                 create_sub_fragment=lambda: self._rec_items("bio")),
            Divider(text=t("indep_bio")),
            # ---- 开发者日志：复制、清空都在查看页里
            Header(text=t("h_log")),
            Switch(key="dev_log", text=t("log_on"), default=True, subtext=t("log_on_sub"),
                   icon="msg_log", on_change=self._on_log_switch),
            Text(text=t("log_view"), subtext=t("log_count", n=len(self._log_entries())), icon="msg_stats",
                 create_sub_fragment=self._log_items),
            Divider(text=t("footer")),
        ]
