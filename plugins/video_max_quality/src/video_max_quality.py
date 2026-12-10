"""
媒体传输增强 0.4.6 by @XVSVT（依据 exteraless b6659fcb8）
1 视频：相册直接发送用原分辨率原码率（>3840 缩到 3840）
2 进度：显示速度和剩余时间
3 后台：拦截文件的自动取消和降优先级；可选唤醒锁
致谢（2、3 改写自）：
- Download Speed & ETA 1.0.0（download_eta）作者 @Nedomyzekant（https://t.me/Nedomyzekant），仓库 https://github.com/Nedomyzekant/extera-plugins ，MIT 许可（声明见文末）
- Don't kill the download! [fixed] 1.10（shareui_dkta_fixed）@itNotMax（https://t.me/itNotMax，频道 https://t.me/MaxExteraPlugins），原版 @shareui；无许可证，已获作者同意发布改写版

Download Speed & ETA 许可声明：

MIT License

Copyright (c) 2026 Nedomyzekant

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
"""
__id__ = "video_max_quality"
__name__ = "媒体传输增强 Media Transfer Enhancer"
__description__ = "视频直接发送用最高画质；下载显示速度和剩余时间；离开聊天不中断文件下载。"
__author__ = "@XVSVT"
__version__ = "0.4.6"
__min_version__ = "11.12.0"
# messages.send：仅因 Hook 的类名 SendMessagesHelper，插件不发消息
__permissions__ = ["hooks", "messages.send"]

import math
import threading
import time
import traceback

from base_plugin import BasePlugin, MethodHook
from android_utils import copy_to_clipboard, run_on_ui_thread
from hook_utils import get_private_field, set_private_field
from ui.settings import Divider, Header, Switch, Text
from java import jclass, jfloat, jint

_P = "org.telegram."
_LOG_MAX = 400


class _Hk(MethodHook):
    def __init__(self, p, tag, before=None, after=None):
        super().__init__()
        self.p, self.tag, self.b, self.a = p, tag, before, after

    def before_hooked_method(self, prm):
        if self.b:
            try:
                self.b(prm)
            except Exception:
                self.p._err(self.tag, "before")

    def after_hooked_method(self, prm):
        if self.a:
            try:
                self.a(prm)
            except Exception:
                self.p._err(self.tag, "after")


def _size(b):
    b = float(b)
    for u in ("B", "KB", "MB", "GB"):
        if b < 1024 or u == "GB":
            return f"{b:.0f} {u}" if u in ("B", "KB") else f"{b:.1f} {u}"
        b /= 1024


def _eta(s):
    s = max(1, int(round(s)))
    if s < 60:
        return f"{s}秒"
    m, s = divmod(s, 60)
    if m < 60:
        return f"{m}分" if m >= 10 or not s else f"{m}分{s}秒"
    h, m = divmod(m, 60)
    return f"{h}时{m}分" if h < 24 else f"{h // 24}天{h % 24}时"


class _St:
    __slots__ = ("t0", "b0", "t", "b", "bps", "tot", "ms", "n")

    def __init__(self, now, b, tot):
        self.t0 = self.t = now
        self.b0 = self.b = b
        self.bps, self.tot, self.ms, self.n = 0.0, tot, -1, 0

    def upd(self, now, b, tot):
        if tot > 0:
            self.tot = tot
        if b < self.b or now - self.t > 15:
            self.t0 = self.t = now
            self.b0 = self.b = b
            self.bps = 0.0
            return "reset"
        dt, db = now - self.t, b - self.b
        if dt >= 0.25:
            inst = db / dt
            self.bps = inst if self.bps <= 0 else 0.3 * inst + 0.7 * self.bps
            self.t, self.b = now, b
        elif db > 0 and self.bps <= 0 and now - self.t0 >= 0.35:
            self.bps = (b - self.b0) / (now - self.t0)
        return ""


class VideoMaxQuality(BasePlugin):
    # 生命周期
    def on_plugin_load(self):
        self._lk = threading.Lock()
        try:
            raw = self.get_setting("log", "") or ""
            self._l = [x for x in raw.split("\x1e") if x][-_LOG_MAX:]
        except Exception:
            self._l = []
        self._dirty, self._timer = False, None
        self._hks, self._hst = [], {}
        self._st, self._cell = {}, {}
        self._prio_seen = set()
        self._wl, self._poll, self._last_n = None, False, -1
        self._cnt = {"video": 0, "label": 0, "cancel": 0, "prio": 0}
        self._log("INFO", "SYS", f"加载 v{__version__}")
        self._install()
        if self._on("wake", False):
            self._start_poll()

    def on_plugin_unload(self):
        self._poll = False
        self._wake(False, "插件卸载")
        for h in self._hks:
            try:
                self.unhook_method(h)
            except Exception:
                pass
        self._hks = []
        self._log("INFO", "SYS", "卸载，累计：" + self._sum())
        self._flush()

    def _on(self, k, d=True):
        return bool(self.get_setting(k, d))

    # Hook 安装
    def _method(self, cn, name, n):
        for m in jclass(_P + cn).getClass().getDeclaredMethods():
            if str(m.getName()) == name and len(m.getParameterTypes()) == n:
                return m
        raise RuntimeError(f"找不到 {cn}.{name}（{n} 个参数）")

    def _install(self):
        for tag, cn, mn, n, b, a in (
            ("video", "messenger.SendMessagesHelper", "createCompressionSettings", 2, None, self._a_video),
            ("label", "ui.Cells.ChatMessageCell", "createLoadingProgressLayout", 2, None, self._a_label),
            ("cancel", "ui.Cells.ChatMessageCell", "cancelLoading", 1, self._b_cancel, None),
            ("prio", "messenger.FileLoader", "changePriority", 7, self._b_prio, None),
        ):
            try:
                h = self.hook_method(self._method(cn, mn, n), _Hk(self, tag, b, a))
                if h is None:
                    raise RuntimeError("hook_method 返回 None")
                self._hks.append(h)
                self._hst[tag] = True
                self._log("INFO", "HOOK", f"[{tag}] 已安装 {cn.rsplit('.', 1)[-1]}.{mn}")
            except Exception:
                self._hst[tag] = False
                self._log("ERROR", "HOOK", f"[{tag}] 安装失败\n" + traceback.format_exc())

    # 1 视频画质
    def _a_video(self, prm):
        if not self._on("video"):
            return
        vi = prm.getResult()
        if vi is None:
            return self._log("INFO", "VIDEO", "客户端返回 null（编码不支持，会按文件发送），不处理")
        path = str(prm.args[0])
        ow, oh = int(vi.originalWidth), int(vi.originalHeight)
        rw, rh, rb = int(vi.resultWidth), int(vi.resultHeight), int(vi.bitrate)
        head = f"原始 {ow}x{oh}，客户端打算 {rw}x{rh} @{rb // 1000} kbps"
        if ow <= 0 or oh <= 0:
            return self._log("WARN", "VIDEO", head + " → 尺寸无效，不处理")
        if rw == ow and rh == oh and int(vi.estimatedSize) >= 1048576000:
            return self._log("INFO", "VIDEO", head + " → ≥1000 MB 客户端不压缩，不处理")
        M = jclass(_P + "messenger.MediaController")
        ob = int(M.getVideoBitrate(path))
        if ob <= 0:
            return self._log("WARN", "VIDEO", head + " → 读不到原码率，保持客户端结果")
        mx = max(ow, oh)
        if mx <= 3840:
            nw, nh, nb = ow, oh, ob
        else:
            k = 3840 / mx
            nw, nh = round(ow * k / 2) * 2, round(oh * k / 2) * 2
            nw, nh = nw - nw % 4, nh - nh % 4
            nb = int(M.makeVideoBitrate(oh, ow, ob, nh, nw))
        if (nw, nh, nb) == (rw, rh, rb):
            return self._log("INFO", "VIDEO", head + " → 已是最高，未改")
        old = int(vi.estimatedSize)
        try:
            d = float(vi.estimatedDuration) / 8000.0
            est = old + d * (int(M.extractRealEncoderBitrate(nw, nh, nb, False)) - int(M.extractRealEncoderBitrate(rw, rh, rb, False)))
            vi.estimatedSize = max(1, int(est))
        except Exception:
            pass
        vi.resultWidth, vi.resultHeight, vi.bitrate = nw, nh, nb
        self._cnt["video"] += 1
        self._log("INFO", "VIDEO", head + f" → ✓ 改为 {nw}x{nh} @{nb // 1000} kbps，预计 {_size(old)} → {_size(vi.estimatedSize)}")

    # 2 下载进度
    def _a_label(self, prm):
        if not self._on("eta"):
            return
        loaded, total = int(prm.args[0]), int(prm.args[1])
        if total <= 0:
            return
        cell = prm.thisObject
        doc = get_private_field(cell, "documentAttach")
        if doc is None:
            return
        FL = jclass(_P + "messenger.FileLoader")
        if int(doc.id) == 0:
            mo = cell.getMessageObject()
            key = f"up{mo.getId() if mo else id(cell)}"
        else:
            key = str(FL.getAttachFileName(doc))
        cid = id(cell)
        lay = get_private_field(cell, "loadingProgressLayout")
        last = self._cell.get(cid)
        if last and last[0] == key and last[1] == loaded and lay is not None and id(lay) == last[2]:
            return
        st = self._st.get(key)
        if st is None and loaded >= total:
            return
        now = time.monotonic()
        ev = ""
        if st is None:
            st = self._st[key] = _St(now, loaded, total)
            name = str(FL.getDocumentFileName(doc) or key)
            self._log("INFO", "ETA", f"开始跟踪 {name}（{key}），{_size(loaded)} / {_size(total)}")
            if len(self._st) > 128:
                for k, _ in sorted(self._st.items(), key=lambda kv: kv[1].t)[:64]:
                    self._st.pop(k, None)
        elif st.b != loaded:
            ev = st.upd(now, loaded, total)
        if ev:
            self._log("INFO", "ETA", f"{key} 进度回退或停顿超过 15 秒，重新计速")
        paint = jclass(_P + "ui.ActionBar.Theme").chat_infoPaint
        if paint is None:
            return
        pct = min(100, int(loaded * 100 / total))
        parts = [f"{pct}%"]
        if self._on("eta_speed") and st.bps > 0:
            parts.append(_size(st.bps) + "/s")
        if self._on("eta_time"):
            if loaded >= total:
                parts.append("完成")
            elif st.bps > 1:
                parts.append("剩 " + _eta((total - loaded) / st.bps))
            else:
                parts.append("计算中")
        cands = [" · ".join(parts)]
        if len(parts) == 3:
            cands.append(f"{parts[0]} · {parts[2]}")
        cands.append(parts[0])
        dp = jclass(_P + "messenger.AndroidUtilities").dp
        bg = int(get_private_field(cell, "backgroundWidth") or 0)
        mw = max(int(get_private_field(cell, "infoWidth") or 0), int(get_private_field(cell, "docTitleWidth") or 0),
                 bg - dp(68) if bg > dp(100) else dp(160))
        if bg > dp(68):
            mw = min(mw, bg - dp(48))
        mw = max(dp(72), mw)
        txt = next((c for c in cands if float(paint.measureText(c)) <= mw), cands[-1])
        TU = jclass("android.text.TextUtils")
        txt = TU.ellipsize(txt, paint, float(mw), jclass("android.text.TextUtils$TruncateAt").END)
        w = max(dp(16), min(mw + dp(4), int(math.ceil(float(paint.measureText(str(txt))))) + dp(2)))
        orig = "插件上次的" if last and lay is not None and id(lay) == last[2] else str(lay.getText()) if lay is not None else "无"
        nl = jclass("android.text.StaticLayout")(txt, paint, jint(w), jclass("android.text.Layout$Alignment").ALIGN_NORMAL,
                                                jfloat(1.0), jfloat(0.0), False)
        set_private_field(cell, "loadingProgressLayout", nl)
        self._cell[cid] = (key, loaded, id(nl))
        if len(self._cell) > 256:
            self._cell.clear()
        st.n += 1
        self._cnt["label"] += 1
        ms = pct // 25
        if ms != st.ms or loaded >= total:
            st.ms = ms
            avg = (loaded - st.b0) / max(0.1, now - st.t0) if loaded >= total else st.bps
            self._log("INFO", "ETA", f"✓ {key} 显示「{txt}」（客户端原文「{orig}」），已替换 {st.n} 次"
                      + (f"，平均 {_size(avg)}/s" if loaded >= total else ""))
            if loaded >= total:
                self._st.pop(key, None)

    # 3 后台下载
    def _skip_doc(self, doc):
        MO = jclass(_P + "messenger.MessageObject")
        return (MO.isStickerDocument(doc) or MO.isAnimatedStickerDocument(doc, True)
                or MO.isGifDocument(doc) or MO.isRoundVideoDocument(doc))

    def _b_cancel(self, prm):
        if not self._on("keep"):
            return
        mo = prm.args[0]
        if mo is None:
            return
        # 同客户端 cancelLoading 的判断
        if mo.mediaExists or mo.putInDownloadsStore or bool(mo.loadingCancelled):
            return
        if jclass(_P + "messenger.DownloadController").getInstance(int(mo.currentAccount)).isDownloading(mo.messageOwner.id):
            return
        if jclass(_P + "ui.PhotoViewer").getInstance().isVisible():
            return
        doc = mo.getDocument()
        if doc is None or self._skip_doc(doc):
            return
        prm.setResult(None)
        self._cnt["cancel"] += 1
        name = str(jclass(_P + "messenger.FileLoader").getDocumentFileName(doc) or doc.id)
        self._log("INFO", "KEEP", f"✓ 拦截自动取消：{name}（消息 {mo.getId()}，客户端本会取消）")

    def _b_prio(self, prm):
        if not self._on("keep") or int(prm.args[0]) != 0:
            return
        doc = prm.args[1]
        if doc is None or self._skip_doc(doc):
            return
        prm.setResult(None)
        self._cnt["prio"] += 1
        k = int(doc.id)
        if k not in self._prio_seen:
            if len(self._prio_seen) > 500:
                self._prio_seen.clear()
            self._prio_seen.add(k)
            name = str(jclass(_P + "messenger.FileLoader").getDocumentFileName(doc) or k)
            self._log("INFO", "KEEP", f"✓ 拦截降为低优先级：{name}")

    # 唤醒锁
    def _start_poll(self):
        if self._poll:
            return
        self._poll = True
        self._log("INFO", "WAKE", "开始检查下载任务（每 10 秒）")
        run_on_ui_thread(self._tick)

    def _tick(self):
        if not self._poll:
            return
        try:
            n = self._active()
            if n != self._last_n:
                self._last_n = n
                self._log("INFO", "WAKE", f"检查：下载任务 {n} 个")
            self._wake(n > 0, f"下载任务 {n} 个")
        except Exception:
            self._err("wake", "tick")
        run_on_ui_thread(self._tick, 10000)

    def _active(self):
        UC = jclass(_P + "messenger.UserConfig")
        FL = jclass(_P + "messenger.FileLoader")
        lst, n = jclass("java.util.ArrayList")(), 0
        for a in range(int(UC.MAX_ACCOUNT_COUNT)):
            if UC.getInstance(a).isClientActivated():
                FL.getInstance(a).getCurrentLoadingFiles(lst)
                n += int(lst.size())
        return n

    def _wake(self, on, why):
        try:
            if on and self._wl is None:
                ctx = jclass(_P + "messenger.ApplicationLoader").applicationContext
                PM = jclass("android.os.PowerManager")
                wl = ctx.getSystemService("power").newWakeLock(PM.PARTIAL_WAKE_LOCK, "mte:download")
                wl.setReferenceCounted(False)
                wl.acquire(30 * 60 * 1000)
                self._wl = wl
                self._log("INFO", "WAKE", f"✓ 持有唤醒锁（{why}，最长 30 分钟）")
            elif on and self._wl is not None:
                self._wl.acquire(30 * 60 * 1000)
            elif not on and self._wl is not None:
                if self._wl.isHeld():
                    self._wl.release()
                self._wl = None
                self._log("INFO", "WAKE", f"释放唤醒锁（{why}）")
        except Exception:
            self._err("wake", "acquire/release")

    # 日志
    def _err(self, tag, where):
        self._log("ERROR", tag.upper(), f"{where} 出错\n" + traceback.format_exc())

    def _log(self, lv, mod, msg):
        if lv != "ERROR" and not self._on("dev_log"):
            return
        line = time.strftime("%m-%d %H:%M:%S") + f" {lv} [{mod}] {msg}"
        with self._lk:
            self._l.append(line[:3000])
            del self._l[:-_LOG_MAX]
            self._dirty = True
            if self._timer is None:
                self._timer = threading.Timer(10.0, self._flush)
                self._timer.daemon = True
                self._timer.start()

    def _flush(self):
        with self._lk:
            self._timer = None
            if not self._dirty:
                return
            self._dirty = False
            data = "\x1e".join(self._l)
        try:
            self.set_setting("log", data)
        except Exception:
            pass

    def _sum(self):
        c = self._cnt
        return f"画质改写 {c['video']} 次，进度替换 {c['label']} 次，拦截取消 {c['cancel']} 次，拦截降优先级 {c['prio']} 次"

    def _hook_line(self):
        names = {"video": "视频画质", "label": "下载进度", "cancel": "拦截取消", "prio": "拦截降级"}
        return "，".join(f"{names[k]}{'✓' if self._hst.get(k) else '✗'}" for k in names)

    def _report(self):
        with self._lk:
            ls = list(self._l)
        keys = ("video", "eta", "eta_speed", "eta_time", "keep", "wake", "dev_log")
        return "\n".join([f"=== 媒体传输增强 v{__version__} 报告 ===", time.strftime("时间：%Y-%m-%d %H:%M:%S"),
                          "Hook：" + self._hook_line(), "本次加载以来：" + self._sum(),
                          f"唤醒锁：{'持有' if self._wl is not None else '未持有'}",
                          "设置：" + " ".join(f"{k}={self._on(k, k != 'wake')}" for k in keys),
                          f"日志 {len(ls)} 条：", ""] + ls)

    # 设置页
    def _cb(self, k):
        def f(v):
            self._log("INFO", "SET", f"{k} = {v}")
            if k == "wake":
                if v:
                    self._start_poll()
                else:
                    self._poll = False
                    self._wake(False, "关闭开关")
        return f

    def _sw(self, k, t, sub, d=True):
        return Switch(key=k, text=t, subtext=sub, default=d, on_change=self._cb(k))

    def _copy(self, *a):
        self._log("INFO", "SET", "复制报告")
        copy_to_clipboard(self._report())

    def _clear(self, *a):
        with self._lk:
            self._l = []
            self._dirty = True
        self._log("INFO", "SET", "清空日志")
        self._flush()

    def _log_page(self):
        with self._lk:
            ls = list(self._l)[-120:]
        items = [Header(text=f"开发者日志 v{__version__}（最新在上，点按复制该条）")]
        for i, l in enumerate(reversed(ls)):
            h = l.split("\n", 1)[0]
            items.append(Text(text=h[15:], subtext=h[:14], link_alias=f"l{i}_{hash(l) & 0xffff}",
                              on_click=lambda *a, s=l: copy_to_clipboard(s)))
        if not ls:
            items.append(Divider(text="暂无日志"))
        items += [Divider(), Text(text="复制完整报告", icon="msg_copy", on_click=self._copy),
                  Text(text="清空日志", icon="msg_delete", red=True, on_click=self._clear)]
        return items

    def create_settings(self):
        with self._lk:
            n = len(self._l)
        st = self._hook_line()
        return [
            Text(text="Hook 状态", subtext=st, link_alias=f"hs{hash(st) & 0xffff}"),
            Header(text="视频画质"),
            self._sw("video", "直接发送用最高画质", "相册里直接点发送：原分辨率、原码率（超过 4K 缩到 4K）。预览页不管"),
            Header(text="传输进度"),
            self._sw("eta", "显示进度详情", "下载和上传时气泡里的进度文字换成百分比、速度、剩余时间"),
            self._sw("eta_speed", "显示速度", "如 2.1 MB/s"),
            self._sw("eta_time", "显示剩余时间", "按最近速度估算"),
            Header(text="后台下载"),
            self._sw("keep", "离开聊天不中断下载", "拦截消息离开屏幕时对文件的自动取消和降优先级。你自己点的暂停/取消不受影响"),
            self._sw("wake", "下载时阻止休眠", "有下载任务时持有唤醒锁，会更耗电", False),
            Divider(text="客户端本来就不会取消你点过下载的文件和自动下载中的文件；日志里出现「✓ 拦截」才说明插件这次真的起了作用。"),
            Header(text="开发者日志"),
            self._sw("dev_log", "记录开发者日志", "关闭后只记错误"),
            Text(text="查看日志", subtext=f"{n} 条", link_alias=f"lv{n}", create_sub_fragment=self._log_page),
        ]
