"""
储存细化（Storage Tuner）0.2.20 — 补上客户端没有的储存清理规则，尽量融进客户端「存储使用情况」页，不多加弹窗

设置位置（设置 → 数据和存储 → 存储使用情况，CacheControlActivity）：
  - 「自动删除已缓存媒体」私聊 / 群聊 / 频道 / 动态：弹出菜单多一项「自定义…」，按小时或天输入半角整数；
    设了值 = 这一类开启（右边显示自定义值）；在菜单里选客户端自带的值 = 这一类关闭。单个对话用客户端自己的「添加例外」。
  - 「缓存大小限制」滑块换成三档：「1 GB 内」「50 GB 内」「无限制」。选前两档时滑块下面直接出现一条可以拖动的细调条
    （客户端自己的 SlideIntChooseView：1–1000 MB 每格 1 MB / 100 MB–50 GB 每格 100 MB），松手后保存。
  - 滑块下面一行「清理时机」：客户端样式的弹出菜单（启动时、定时、空间不足时、立即清理一次），全是固定选项。
  - 最后一节「下载与保存文件夹」：「最近下载」「保存文件夹」两行，各自一个弹出菜单（固定选项）。
  插件自己的设置页：界面语言、存储页入口、保存文件夹的位置和文件类型、清理记录、例外、开发者日志；
  接不进存储页（或弹出菜单 / 滑块）时多一个备用入口，清理照常进行。
和客户端设置对齐：
  - 自定义时长比客户端这一行短时，客户端这一行调成「不比自定义更早删除」的最短一档（否则永久）。客户端给单个对话设的时长优先。
  - 选了插件上限：客户端的 cache_limit 设成不小于它的最小一档（客户端不会更早删）；「无限制」= 插件上限关、客户端不限。
功能：
  1. 缓存总上限：任意 MB，超出时先删最久没用的文件（lastUsage = atime，atime 无效时用 mtime）。
  3. 按对话类型的保留时长：私聊、群聊、频道（含超级群，同客户端）、动态，单位小时或天。
  4. 清理时机：启动时、每 15/30/60 分钟或 3 小时、剩余空间低于 1/2/5 GB、以及「立即清理一次」。
  5. 下载列表清理（默认关）：「最近下载」只保留最近 N 天 / 最新 N 条（同客户端「从下载中删除」），卡住超过 N 小时的下载自动取消。
  6. 保存文件夹清理（默认关）：只清理 Download/<保存路径>（含按对话名分的子文件夹），不弹确认；「Saved Attachments」永远不动。
  （2. 分类上限在 0.2.4 去掉了。）
安全：
  - 不删正在播放 / 录制 / 下载 / 上传的文件，也不删 5 分钟内刚写过的文件和下载临时文件。
  - 功能 1、3 只扫客户端缓存目录，不碰保存文件夹和「保存到相册」的公共目录；客户端设成「永久保留」的对话一律保留。
实现：Hook（每部分单独安装，装不上 / 回调出错只关这一部分并记 WARN）：
  rows   CacheControlActivity.updateRows(boolean) 前后 + ListAdapter.onBindViewHolder 后 + ListAdapter.isEnabled 后
  info   ItemInner.asInfo(String) 后（在说明行之前插入插件行；没被调用时 updateRows 之后备用插入）
  popup  KeepMediaPopupView.update(int) 后（加「自定义…」）
  km     CacheByChatsController.setKeepMedia(int, int) 前（选客户端自带值时取消自定义）
  slider ListAdapter.onCreateViewHolder 后（缓存上限滑块：换成三档 + 细调条，回调和触摸监听由插件处理）
  扫描、查表、删除都在插件自己的后台线程（threading.Thread / threading.Timer）里分批做；Hook 回调只做轻量的列表和文字操作。
界面：中文（默认）/ Русский / English / فارسی；开发者日志固定英文。兼容：exteraless（主要）、Nagram XF（plugin 版）。
"""

__id__ = "storage_tuner"
__name__ = "储存细化 Storage Tuner"
__description__ = "储存细化：在客户端「存储使用情况」页里加上自定义保留时长（小时/天）、可拖动的缓存上限（MB）、清理时机，以及下载列表和保存文件夹的自动清理。界面支持中/俄/英/波斯语。"
__author__ = "@XVSVT"
__version__ = "0.2.20"
__min_version__ = "11.12.0"
# files：扫描、删除客户端缓存目录和保存文件夹里的文件。
# messages.read：读对话类型 / 名称（例外列表、按对话类型的保留时长）和下载列表里的消息对象。
# hooks：把设置放进客户端「存储使用情况」页（见上面的 Hook 列表），并让客户端自带的保留时长 / 缓存上限不和插件冲突。
# 不引用客户端配置类，不发送任何东西。
__permissions__ = ["files", "messages.read", "hooks"]

import sys
import os
import re
import time
import zlib
import stat as _st
import hmac
import hashlib
import threading
import traceback

from base_plugin import BasePlugin, MethodHook
from android_utils import run_on_ui_thread, copy_to_clipboard
from client_utils import get_last_fragment
from ui.settings import Header, Switch, Divider, Text, Selector, Input
from ui.alert import AlertDialogBuilder
from java import jclass, dynamic_proxy, jarray

_sleep = time.sleep

# ---------------------------------------------------------------- 资源上限 / 时间常量
_LOG_LIMIT = 1500
_LOG_CHARS = 300_000
_LINE_CHARS = 600
_LOG_SHOW = 100
_PERSIST_DELAY = 15.0         # 日志合并写入间隔（秒）
_REC_DELAY = 10.0             # 记录 / 状态合并写入间隔（秒），带脏标记
_REC_LIMIT = 300              # 记录总条数
_REC_SHOW = 100
_REC_DET = 40                 # 每条记录最多保存的明细行
_EXC_LIMIT = 2000
_EXC_SHOW = 100
_TOP_N = 100                  # 用量里按对话统计的前 N 个
_META_LIMIT = 60000           # 文件 -> 对话 的内存缓存条数
_BATCH = 300                  # 查文件归属时每批的文件数
_YIELD = 400                  # 扫描时每处理 N 个文件让出一次 GIL
_FRESH_SEC = 300              # 5 分钟内写过的文件不删
_STUCK_SEC = 600            # 0.2.9：卡住 10 分钟即取消（固定）
_STUCK_CHK = 120.0          # 有下载时每 2 分钟查一次是否卡住
_TICK_SEC = 60.0              # 定时检查间隔
_START_DELAY = 25.0           # 启动后多久执行「启动时」清理
_LOW_CHECK_SEC = 300          # 剩余空间检查间隔
_LOW_GAP_SEC = 1800           # 低空间触发后至少隔 30 分钟才会再次触发
_MEASURE_TTL = 600            # 打开设置页时，用量超过 10 分钟才在后台重算
_DL_STATE_LIMIT = 500
_TITLE_CHARS = 96
_ANON_LIMIT = 2000
_SEEN_LIMIT = 500

# 存储键（数据）。控件键从不与之重名：数据键一律以 "d_" 开头，控件键不以 "d_" 开头
_LOG_KEY = "d_log"
_REC_KEY = "d_rec"            # [{ts, f, tr, n, b, fl, det:[...]}]（旧 → 新）
_USE_KEY = "d_use"            # 最近一次用量（分类合计），重启后设置页先显示它
_DL_KEY = "d_dl"              # {"acc:did:mid": [首次看到, 进度, 最近一次进度变化]} 正在下载的跟踪
_TIPX_KEY = "d_tipx"          # 已忽略的例外建议 ["acc:did", ...]
_ANON_KEY = "d_salt"
_XKEY = {"f1": "d_x1", "f3": "d_x3", "f5": "d_x5", "f6": "d_x6"}   # 各功能的例外
_MIG_KEY = "d_mig"            # 已做过的升级迁移（最新一步的版本号），每步只做一次
_STORAGE_KEYS = (_LOG_KEY, _REC_KEY, _USE_KEY, _DL_KEY, _TIPX_KEY, _ANON_KEY, _MIG_KEY, "ui_rev") + tuple(_XKEY.values())
# 0.1.0 的保留时长默认值（0.2.0 改成全 0 = 不自定义）。0.1.0 用户没改过的行没有存值，只是显示默认值，
# 所以 0.2.0 升级后看起来「全变成 0」。0.2.1 对从 0.1.x 升级上来的用户补回这些值（见 _migrate）。
# 有存值的行 0.2.0 照常读到（键名没变），所以「没有存值」就等于 0.1.0 时显示的是默认值，不用再去解析旧日志里的快照。
_DUR_010 = {"private": "0", "group": "14", "channel": "3", "story": "24h"}

_CATS = ("photo", "video", "doc", "music", "voice", "story", "other")
_KINDS = ("private", "group", "channel", "story")
_SAVE_TYPES = ("video", "image", "apk", "audio", "doc", "other")
_FEATS = ("f1", "f3", "f5", "f6")
_CACHE_FEATS = ("f1", "f3")

# FileLoader 媒体目录类型 -> 分类（CacheControlActivity.loadDialogEntities / 用量计算的映射）
_DIR_TYPES = (0, 2, 1, 3, 5, 6, 4)          # 同一目录被多个类型共用时，前面的优先（缓存目录最后）
_DIR_CAT = {0: "photo", 1: "voice", 2: "video", 3: "doc", 4: "other", 5: "doc", 6: "story"}
_PUBLIC_DIRS = (100, 101)                   # 保存到相册的公共目录：永远不扫
_SKIP_SUFFIX = (".temp", ".temp.gz", ".pt", ".iv", ".preload", ".key")
_SKIP_DIRS = ("drafts",)
_AYU_DIR = "Saved Attachments"

_EXT_TYPE = {}
for _t, _es in (("video", "mp4 mkv mov webm avi 3gp m4v wmv flv ts"),
                ("image", "jpg jpeg png gif webp heic heif bmp tif tiff svg"),
                ("apk", "apk apks xapk apkm"),
                ("audio", "mp3 m4a ogg oga opus flac wav aac wma amr mid midi"),
                ("doc", "pdf doc docx xls xlsx ppt pptx txt rtf odt ods odp csv md epub fb2 djvu zip rar 7z tar gz bz2 xz json xml html htm")):
    for _e in _es.split():
        _EXT_TYPE[_e] = _t

_RE_ID = re.compile(r"(?<![\w.])-?\d{6,}(?![\w.])")
_RE_AT = re.compile(r"@[A-Za-z][A-Za-z0-9_]{3,}")
_RE_INT = re.compile(r"[0-9]{1,7}")
_RE_DUR = re.compile(r"([0-9]{1,6})([hHdD]?)")

_ICON_MAIN = "msg_clearcache"
_CAT_IC = {"photo": "msg_photos", "video": "msg_video", "doc": "msg_filehq", "music": "msg_media", "voice": "msg_media",
           "story": "msg_stories_save", "other": "msg_list"}
_KIND_IC = {"private": "msg_contacts", "group": "msg_groups", "channel": "msg_channel", "story": "msg_stories_save"}
_LANGS = ["中文", "Русский", "English", "فارسی"]
_LANG_CODES = ["zh", "ru", "en", "fa"]
