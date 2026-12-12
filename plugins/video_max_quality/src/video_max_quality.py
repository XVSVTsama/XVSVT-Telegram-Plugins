"""
媒体传输增强 0.4.7 by @XVSVT（依据 exteraless b6659fcb8）
视频原画发送；进度显示速度/剩余时间；后台防取消/降级，可选唤醒锁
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
__description__ = "视频最高画质发送；进度显示速度/剩余时间；离开聊天不中断下载。"
__author__ = "@XVSVT"
__version__ = "0.4.7"
__min_version__ = "11.12.0"
# messages.send 仅因类名 SendMessagesHelper
__permissions__ = ["hooks", "messages.send"]

import json, math, threading, time, traceback

from base_plugin import BasePlugin, MethodHook
from android_utils import copy_to_clipboard, run_on_ui_thread
from hook_utils import get_private_field, set_private_field
from client_utils import get_last_fragment
from ui.alert import AlertDialogBuilder
from ui.settings import Divider, Header, Switch, Text
from java import jclass, jfloat, jint

_P = "org.telegram."
class _Hk(MethodHook):
    def __init__(self, p, tag, b=None, a=None):
        super().__init__(); self.p, self.tag, self.b, self.a = p, tag, b, a
    def before_hooked_method(self, prm): self._run(self.b, prm, "before")
    def after_hooked_method(self, prm): self._run(self.a, prm, "after")
    def _run(self, f, prm, w):
        if f:
            try: f(prm)
            except Exception: self.p._err(self.tag, w)
def _size(b):
    b = float(b)
    for u in ("B", "KB", "MB", "GB"):
        if b < 1024 or u == "GB": return f"{b:.0f} {u}" if u in ("B", "KB") else f"{b:.1f} {u}"
        b /= 1024
def _eta(s):
    s = max(1, int(round(s)))
    if s < 60: return f"{s}秒"
    m, s = divmod(s, 60)
    if m < 60: return f"{m}分" if m >= 10 or not s else f"{m}分{s}秒"
    h, m = divmod(m, 60)
    return f"{h}时{m}分" if h < 24 else f"{h // 24}天{h % 24}时"
class _St:
    __slots__ = ("t0", "b0", "t", "b", "bps", "tot", "ms", "n")
    def __init__(self, now, b, tot):
        self.t0 = self.t = now; self.b0 = self.b = b
        self.bps, self.tot, self.ms, self.n = 0.0, tot, -1, 0
    def upd(self, now, b, tot):
        if tot > 0: self.tot = tot
        if b < self.b or now - self.t > 15:
            self.t0 = self.t = now; self.b0 = self.b = b; self.bps = 0.0
            return "reset"
        dt, db = now - self.t, b - self.b
        if dt >= 0.25:
            inst = db / dt; self.bps = inst if self.bps <= 0 else 0.3 * inst + 0.7 * self.bps
            self.t, self.b = now, b
        elif db > 0 and self.bps <= 0 and now - self.t0 >= 0.35: self.bps = (b - self.b0) / (now - self.t0)
        return ""
class VideoMaxQuality(BasePlugin):
    def on_plugin_load(self):
        self._lk = threading.Lock()
        try: self._l = [x for x in (self.get_setting("log", "") or "").split("\x1e") if x][-400:]
        except Exception: self._l = []
        self._dirty, self._timer, self._hks, self._hst = False, None, [], {}
        self._st, self._cell, self._prio_seen = {}, {}, set()
        self._wl, self._poll, self._last_n = None, False, -1; self._cnt = dict(video=0, label=0, cancel=0, prio=0)
        self._log("INFO", "SYS", "loaded"); self._install()
        if self._on("wake", False): self._start_poll()
    def on_plugin_unload(self):
        self._poll = False
        self._wake(False, "unload")
        for h in self._hks:
            try: self.unhook_method(h)
            except Exception: pass
        self._hks = []
        self._log("INFO", "SYS", "unload " + self._sum()); self._flush()
    def _on(self, k, d=True): return bool(self.get_setting(k, d))
    def _method(self, cn, name, n):
        for m in jclass(_P + cn).getClass().getDeclaredMethods():
            if str(m.getName()) == name and len(m.getParameterTypes()) == n: return m
        raise RuntimeError(f"no {cn}.{name}/{n}")
    def _install(self):
        for tag, cn, mn, n, b, a in (
            ("video", "messenger.SendMessagesHelper", "createCompressionSettings", 2, None, self._a_video),
            ("label", "ui.Cells.ChatMessageCell", "createLoadingProgressLayout", 2, None, self._a_label),
            ("cancel", "ui.Cells.ChatMessageCell", "cancelLoading", 1, self._b_cancel, None),
            ("prio", "messenger.FileLoader", "changePriority", 7, self._b_prio, None)):
            try:
                h = self.hook_method(self._method(cn, mn, n), _Hk(self, tag, b, a))
                if h is None: raise RuntimeError("hook None")
                self._hks.append(h); self._hst[tag] = True
                self._log("INFO", "HOOK", f"{tag} ok")
            except Exception:
                self._hst[tag] = False; self._log("ERROR", "HOOK", f"{tag} fail\n" + traceback.format_exc())
    def _a_video(self, prm):
        if not self._on("video"): return
        vi = prm.getResult()
        if vi is None: return self._log("INFO", "VIDEO", "null, skip")
        path = str(prm.args[0]); ow, oh = int(vi.originalWidth), int(vi.originalHeight)
        rw, rh, rb = int(vi.resultWidth), int(vi.resultHeight), int(vi.bitrate)
        head = f"{ow}x{oh}->{rw}x{rh} @{rb // 1000}k"
        if ow <= 0 or oh <= 0: return self._log("WARN", "VIDEO", head + " bad size")
        if rw == ow and rh == oh and int(vi.estimatedSize) >= 1048576000: return self._log("INFO", "VIDEO", head + " >=1GB, skip")
        M = jclass(_P + "messenger.MediaController")
        ob = int(M.getVideoBitrate(path))
        if ob <= 0: return self._log("WARN", "VIDEO", head + " no bitrate")
        mx = max(ow, oh)
        if mx <= 3840: nw, nh, nb = ow, oh, ob
        else:
            k = 3840 / mx
            nw, nh = round(ow * k / 2) * 2, round(oh * k / 2) * 2; nw, nh = nw - nw % 4, nh - nh % 4
            nb = int(M.makeVideoBitrate(oh, ow, ob, nh, nw))
        if (nw, nh, nb) == (rw, rh, rb): return self._log("INFO", "VIDEO", head + " max")
        old = int(vi.estimatedSize)
        try:
            d = float(vi.estimatedDuration) / 8000.0
            est = old + d * (int(M.extractRealEncoderBitrate(nw, nh, nb, False)) - int(M.extractRealEncoderBitrate(rw, rh, rb, False)))
            vi.estimatedSize = max(1, int(est))
        except Exception: pass
        vi.resultWidth, vi.resultHeight, vi.bitrate = nw, nh, nb
        self._cnt["video"] += 1
        self._log("INFO", "VIDEO", head + f" -> {nw}x{nh} @{nb // 1000}k {_size(old)}->{_size(vi.estimatedSize)}")
    def _a_label(self, prm):
        if not self._on("eta"): return
        loaded, total = int(prm.args[0]), int(prm.args[1])
        if total <= 0: return
        cell = prm.thisObject
        doc = get_private_field(cell, "documentAttach")
        if doc is None: return
        FL = jclass(_P + "messenger.FileLoader")
        if int(doc.id) == 0:
            mo = cell.getMessageObject(); key = f"up{mo.getId() if mo else id(cell)}"
        else: key = str(FL.getAttachFileName(doc))
        cid = id(cell); lay = get_private_field(cell, "loadingProgressLayout")
        last = self._cell.get(cid)
        if last and last[0] == key and last[1] == loaded and lay is not None and id(lay) == last[2]: return
        st = self._st.get(key)
        if st is None and loaded >= total: return
        now, ev = time.monotonic(), ""
        if st is None:
            st = self._st[key] = _St(now, loaded, total)
            name = str(FL.getDocumentFileName(doc) or key)
            self._log("INFO", "ETA", f"track {name} {_size(total)}")
            if len(self._st) > 128:
                for k, _ in sorted(self._st.items(), key=lambda kv: kv[1].t)[:64]: self._st.pop(k, None)
        elif st.b != loaded: ev = st.upd(now, loaded, total)
        if ev: self._log("INFO", "ETA", f"{key} reset")
        paint = jclass(_P + "ui.ActionBar.Theme").chat_infoPaint
        if paint is None: return
        pct = min(100, int(loaded * 100 / total)); parts = [f"{pct}%"]
        if self._on("eta_speed") and st.bps > 0: parts.append(_size(st.bps) + "/s")
        if self._on("eta_time"):
            parts.append("完成" if loaded >= total else "剩 " + _eta((total - loaded) / st.bps) if st.bps > 1 else "计算中")
        cands = [" · ".join(parts)] + ([f"{parts[0]} · {parts[2]}"] if len(parts) == 3 else []) + [parts[0]]
        dp = jclass(_P + "messenger.AndroidUtilities").dp; bg = int(get_private_field(cell, "backgroundWidth") or 0)
        mw = max(int(get_private_field(cell, "infoWidth") or 0), int(get_private_field(cell, "docTitleWidth") or 0), bg - dp(68) if bg > dp(100) else dp(160))
        if bg > dp(68): mw = min(mw, bg - dp(48))
        mw = max(dp(72), mw)
        txt = next((c for c in cands if float(paint.measureText(c)) <= mw), cands[-1])
        txt = jclass("android.text.TextUtils").ellipsize(txt, paint, float(mw), jclass("android.text.TextUtils$TruncateAt").END)
        w = max(dp(16), min(mw + dp(4), int(math.ceil(float(paint.measureText(str(txt))))) + dp(2)))
        nl = jclass("android.text.StaticLayout")(txt, paint, jint(w), jclass("android.text.Layout$Alignment").ALIGN_NORMAL, jfloat(1.0), jfloat(0.0), False)
        set_private_field(cell, "loadingProgressLayout", nl); self._cell[cid] = (key, loaded, id(nl))
        if len(self._cell) > 256: self._cell.clear()
        st.n += 1; self._cnt["label"] += 1; ms = pct // 25
        if ms != st.ms or loaded >= total:
            st.ms = ms
            avg = (loaded - st.b0) / max(0.1, now - st.t0) if loaded >= total else st.bps
            self._log("INFO", "ETA", f"{key} {txt} x{st.n}" + (f" avg {_size(avg)}/s" if loaded >= total else ""))
            if loaded >= total: self._st.pop(key, None)
    def _skip_doc(self, doc):
        M = jclass(_P + "messenger.MessageObject")
        return M.isStickerDocument(doc) or M.isAnimatedStickerDocument(doc, True) or M.isGifDocument(doc) or M.isRoundVideoDocument(doc)
    def _b_cancel(self, prm):
        if not self._on("keep"): return
        mo = prm.args[0]
        if mo is None: return
        if mo.mediaExists or mo.putInDownloadsStore or bool(mo.loadingCancelled): return
        if jclass(_P + "messenger.DownloadController").getInstance(int(mo.currentAccount)).isDownloading(mo.messageOwner.id): return
        if jclass(_P + "ui.PhotoViewer").getInstance().isVisible(): return
        doc = mo.getDocument()
        if doc is None or self._skip_doc(doc): return
        prm.setResult(None); self._cnt["cancel"] += 1
        name = str(jclass(_P + "messenger.FileLoader").getDocumentFileName(doc) or doc.id)
        self._log("INFO", "KEEP", f"block cancel {name}")
    def _b_prio(self, prm):
        if not self._on("keep") or int(prm.args[0]) != 0: return
        doc = prm.args[1]
        if doc is None or self._skip_doc(doc): return
        prm.setResult(None); self._cnt["prio"] += 1
        k = int(doc.id)
        if k not in self._prio_seen:
            if len(self._prio_seen) > 500: self._prio_seen.clear()
            self._prio_seen.add(k); name = str(jclass(_P + "messenger.FileLoader").getDocumentFileName(doc) or k)
            self._log("INFO", "KEEP", f"block prio {name}")
    def _start_poll(self):
        if self._poll: return
        self._poll = True; self._log("INFO", "WAKE", "poll start")
        run_on_ui_thread(self._tick)
    def _tick(self):
        if not self._poll: return
        try:
            n = self._active()
            if n != self._last_n: self._last_n = n; self._log("INFO", "WAKE", f"tasks={n}")
            self._wake(n > 0, f"tasks={n}")
        except Exception: self._err("wake", "tick")
        run_on_ui_thread(self._tick, 10000)
    def _active(self):
        UC, FL = jclass(_P + "messenger.UserConfig"), jclass(_P + "messenger.FileLoader")
        lst, n = jclass("java.util.ArrayList")(), 0
        for a in range(int(UC.MAX_ACCOUNT_COUNT)):
            if UC.getInstance(a).isClientActivated():
                FL.getInstance(a).getCurrentLoadingFiles(lst); n += int(lst.size())
        return n
    def _wake(self, on, why):
        try:
            if on and self._wl is None:
                ctx = jclass(_P + "messenger.ApplicationLoader").applicationContext
                PM = jclass("android.os.PowerManager")
                wl = ctx.getSystemService("power").newWakeLock(PM.PARTIAL_WAKE_LOCK, "mte:download")
                wl.setReferenceCounted(False); wl.acquire(30 * 60 * 1000); self._wl = wl
                self._log("INFO", "WAKE", f"lock on {why}")
            elif on and self._wl is not None: self._wl.acquire(30 * 60 * 1000)
            elif not on and self._wl is not None:
                if self._wl.isHeld(): self._wl.release()
                self._wl = None
                self._log("INFO", "WAKE", f"lock off {why}")
        except Exception: self._err("wake", "acquire/release")
    def _err(self, tag, where): self._log("ERROR", tag.upper(), f"{where} err\n" + traceback.format_exc())
    def _log(self, lv, mod, msg):
        if lv != "ERROR" and not self._on("dev_log"): return
        line = time.strftime("%m-%d %H:%M:%S") + f" {lv} v{__version__} [{mod}] {msg}"
        with self._lk:
            self._l.append(line[:3000]); del self._l[:-400]; self._dirty = True
            if self._timer is None:
                self._timer = threading.Timer(10.0, self._flush); self._timer.daemon = True; self._timer.start()
    def _flush(self):
        with self._lk:
            self._timer = None
            if not self._dirty: return
            self._dirty = False; data = "\x1e".join(self._l)
        try: self.set_setting("log", data)
        except Exception: pass
    def _sum(self):
        c = self._cnt; return f"video={c['video']} label={c['label']} cancel={c['cancel']} prio={c['prio']}"
    def _hook_line(self):
        names = {"video": "画质", "label": "进度", "cancel": "取消", "prio": "降级"}
        return " ".join(f"{names[k]}{'✓' if self._hst.get(k) else '✗'}" for k in names)
    def _report(self):
        with self._lk: ls = list(self._l)
        return "\n".join([f"=== 媒体传输增强 v{__version__} ===", time.strftime("%Y-%m-%d %H:%M:%S"), "Hook：" + self._hook_line(), self._sum(), f"唤醒锁：{'持有' if self._wl is not None else '未持有'}", " ".join(f"{k}={self._on(k, k != 'wake')}" for k in self._KEYS), f"日志 {len(ls)} 条：", ""] + ls)
    def _cb(self, k):
        def f(v):
            self._log("INFO", "SET", f"{k}={v}")
            if k == "wake":
                if v: self._start_poll()
                else: self._poll = False; self._wake(False, "switch off")
        return f
    def _sw(self, k, t, sub, d=True): return Switch(key=k, text=t, subtext=sub, default=d, on_change=self._cb(k))

    _KEYS = ("video", "eta", "eta_speed", "eta_time", "keep", "wake", "dev_log")
    def _cfg_export(self, *a):
        d = {k: self._on(k, k != "wake") for k in self._KEYS}
        copy_to_clipboard(json.dumps({"plugin": __id__, "version": __version__, "settings": d}, sort_keys=True))
        self._log("INFO", "SET", f"exported count={len(d)}")
    def _cfg_import(self, *a):
        try:
            ctx = jclass(_P + "messenger.ApplicationLoader").applicationContext
            clip = ctx.getSystemService("clipboard").getPrimaryClip()
            txt = str(clip.getItemAt(0).coerceToText(ctx)) if clip is not None and int(clip.getItemCount()) else ""
            data = json.loads(txt)
            d = data["settings"]
            if set(data) - {"plugin", "version", "settings"} or data.get("plugin") != __id__ or not d or set(d) - set(self._KEYS) or not all(type(v) is bool for v in d.values()): raise ValueError
        except Exception:
            return self._log("WARN", "SET", "import rejected")
        def apply():
            for k, v in d.items(): self.set_setting(k, v)
            if d.get("wake"): self._start_poll()
            elif "wake" in d: self._poll = False; self._wake(False, "import")
            self._log("INFO", "SET", f"imported count={len(d)}")
        try:
            f = get_last_fragment()
            b = AlertDialogBuilder(f.getParentActivity() if f is not None else None)
            b.set_title("导入设置"); b.set_message(f"导入 {len(d)} 项设置？")
            b.set_positive_button("导入", lambda *x: apply())
            b.set_negative_button("取消", lambda *x: self._log("INFO", "SET", f"import cancel count={len(d)}"))
            b.show()
        except Exception:
            self._log("WARN", "SET", "import failed")
    def _copy(self, *a): self._log("INFO", "SET", "copy"); copy_to_clipboard(self._report())
    def _clear(self, *a):
        with self._lk: self._l = []; self._dirty = True
        self._log("INFO", "SET", "clear")
        self._flush()
    def _log_page(self):
        with self._lk: ls = list(self._l)[-120:]
        items = [Header(text=f"日志 v{__version__}")]
        for i, l in enumerate(reversed(ls)):
            h = l.split("\n", 1)[0]
            items.append(Text(text=h[15:], subtext=h[:14], link_alias=f"l{i}_{hash(l) & 0xffff}", on_click=lambda *a, s=l: copy_to_clipboard(s)))
        if not ls: items.append(Divider(text="暂无日志"))
        items += [Divider(), Text(text="复制报告", icon="msg_copy", on_click=self._copy),
                  Text(text="清空日志", icon="msg_delete", red=True, on_click=self._clear)]
        return items
    def create_settings(self):
        with self._lk: n = len(self._l)
        st = self._hook_line(); return [
        Text(text="Hook", subtext=st, link_alias=f"hs{hash(st) & 0xffff}"),
        Header(text="画质"),
        self._sw("video", "最高画质", "原分辨率原码率（超4K缩到4K）"),
        Header(text="进度"),
        self._sw("eta", "进度详情", "百分比/速度/剩余"),
        self._sw("eta_speed", "速度", "如 2.1 MB/s"),
        self._sw("eta_time", "剩余时间", "按最近速度估"),
        Header(text="后台"),
        self._sw("keep", "离开不中断下载", "拦截自动取消/降级"),
        self._sw("wake", "阻止休眠", "持有唤醒锁，更耗电", False),
        Divider(text="日志出现 block 才说明起了作用。"),
        Header(text="备份"),
        Text(text="导出设置", subtext="复制 JSON", icon="msg_copy", on_click=self._cfg_export),
        Text(text="导入设置", subtext="从剪贴板导入", icon="msg_download", on_click=self._cfg_import),
        Header(text="日志"),
        self._sw("dev_log", "记录日志", "关后只记错误"),
        Text(text="日志", subtext=f"{n} 条", link_alias=f"lv{n}", create_sub_fragment=self._log_page),
        ]
