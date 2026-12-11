

# ---------------------------------------------------------------- 存储数据的读取与修复

def _ld_list(v, limit, item_ok):
    if not isinstance(v, (list, tuple)):
        return [], (0 if v in (None, "", [], {}) else 1)
    out = [x for x in v if item_ok(x)]
    bad = len(v) - len(out)
    if len(out) > limit:
        out = out[-limit:]
    return out, bad


def _ld_lines(v):
    out, bad = _ld_list(v, _LOG_LIMIT, lambda x: isinstance(x, str))
    return [l[:_LINE_CHARS + 20] for l in out], bad


def _rec_ok(r):
    return (isinstance(r, dict) and r.get("f") in _FEATS and isinstance(r.get("ts"), (int, float))
            and isinstance(r.get("n", 0), int) and isinstance(r.get("b", 0), int))


def _ld_rec(v):
    if isinstance(v, list):       # 0.2.4：分类上限（f2）去掉了，它的旧记录直接丢掉（不算损坏）
        v = [r for r in v if not (isinstance(r, dict) and r.get("f") == "f2")]
    out, bad = _ld_list(v, _REC_LIMIT, _rec_ok)
    for r in out:
        if not isinstance(r.get("det"), list):
            r["det"] = []
        r["det"] = [str(x)[:200] for x in r["det"]][:_REC_DET]
    return out, bad


def _ld_exc(v):
    if not isinstance(v, dict):
        return {}, (0 if v in (None, "", [], {}) else 1)
    out = {str(k): dict(t=str((x or {}).get("t", ""))[:_TITLE_CHARS], ts=int((x or {}).get("ts", 0) or 0))
           for k, x in v.items() if isinstance(x, dict)}
    bad = len(v) - len(out)
    while len(out) > _EXC_LIMIT:
        out.pop(next(iter(out)))
    return out, bad


def _ld_dl(v):
    if not isinstance(v, dict):
        return {}, (0 if v in (None, "", [], {}) else 1)
    out = {str(k): x for k, x in v.items() if isinstance(x, list) and len(x) == 3}
    return out, len(v) - len(out)


def _ld_use(v):
    if not isinstance(v, dict) or not isinstance(v.get("cats"), dict):
        return None, (0 if v in (None, "", [], {}) else 1)
    return {"ts": int(v.get("ts", 0) or 0), "cats": {c: [int(x[0]), int(x[1])] for c, x in v["cats"].items()
                                                     if c in _CATS and isinstance(x, list) and len(x) == 2},
            "free": int(v.get("free", -1) or -1), "top": [], "full": 0}, 0


def _ld_strs(v):
    return _ld_list(v, 500, lambda x: isinstance(x, str))


class StorageTunerPlugin(_Integ, BasePlugin):

    # ============================================================ settings access（生成设置页期间 1 秒短缓存）

    _MEMO_TYPES = (bool, int, float, str, type(None))

    def get_setting(self, key, default=None):
        m = self.__dict__.get("_memo")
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
        return super().set_setting(key, value, reload_settings)

    def _b(self, key, default):
        try:
            return bool(self.get_setting(key, default))
        except Exception:
            return default

    def _s(self, key, default):
        try:
            v = self.get_setting(key, default)
            return default if v is None else str(v)
        except Exception:
            return default

    # ============================================================ lifecycle

    def on_plugin_load(self):
        self._alive = True
        self._t0 = time.time()
        self._memo = None
        self._memo_until = 0.0
        self._exteraless = hasattr(self, "_exteraless_bridge_available")
        self._j = _Java()
        self._j.exl = self._exteraless
        self._lock = threading.RLock()
        self._persist_lock = threading.Lock()
        self._busy = threading.Lock()           # 同一时间只做一件后台工作（清理或测量）
        self._persist_pending = False
        self._persist_timer = None
        self._rec_pending = False
        self._rec_timer = None
        self._timers = []
        self._repairs = []
        self._seen = {}
        self._anon_cache = {}
        self._job = ""                          # 正在做的后台工作（报告 / 设置页用）
        self._last_run = 0.0
        self._last_auto = time.time()           # 定时清理从加载时起算（启动时清理另算）
        self._last_low_chk = 0.0
        self._last_stuck = 0.0
        self._last_low_run = 0.0
        self._last_sum = ""                     # 最近一次执行的结果摘要（设置页）
        self._settings_t = 0.0
        self._dirs = {}
        self._dl_dlgs = {}                      # 下载列表里出现过的对话 {dk: 标题}（例外页候选，内存）
        self._save_info = {}                    # 最近一次扫描保存文件夹：{root, name, src, groups: {子文件夹: 字节}, total}
        self._titles = {}
        self._last_inputs = {}             # 输入框键 -> 上次接受的值（拒绝时写回）
        self._stop_t = (0.0, False)
        self._stats = {"runs": 0, "deleted": 0, "freed": 0, "failed": 0, "measures": 0}
        # 0.2.0 存储使用情况页集成
        self._jcc, self._ff, self._rc = {}, {}, {}  # Java Class / Field / 资源 id 缓存
        self._hk, self._hk_state, self._hk_why = {}, {}, {}
        self._cca_cur = self._cca_last = None
        self._cca_ins = self._in_info = self._km_self = False
        self._s_keep = self._s_max = ""
        self._wrapped = {}                      # 包过点击监听的列表 {identityHashCode(包装): (listView, 原监听)}
        self._dlgs = []                         # 打开着的插件对话框（卸载时关掉）
        self._sl = {}                           # 包过的缓存上限滑块 {identityHashCode: (view, 原回调, 客户端档位文字, 包装, 触摸监听)}
        self._no_max = False
        self._pxs = []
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
        self._logs_dirty = False
        self._rec_dirty = False
        self._logs = self._load(_LOG_KEY, [], _ld_lines)
        self._rec = self._load(_REC_KEY, [], _ld_rec)
        self._dl = self._load(_DL_KEY, {}, _ld_dl)
        self._tipx = self._load(_TIPX_KEY, [], _ld_strs)
        self._usage = self._load(_USE_KEY, None, _ld_use)
        self._x = {f: self._load(k, {}, _ld_exc) for f, k in _XKEY.items()}
        self._log("INFO", f"plugin loaded id={__id__} v{__version__} {self._j.env(self._exteraless)}")
        try:
            self._migrate()
        except Exception as e:
            self._err("migrate", e, mod="SET")
        self._log("INFO", f"settings {self._settings_snapshot()}")
        if self._repairs:
            self._log("WARN", "stored data repaired on load", steps=[("dropped", r) for r in self._repairs])
        try:
            self._hk_install()
        except Exception as e:
            self._err("hook_install", e, mod="HOOK")
        self._later(5.0, lambda: run_on_ui_thread(lambda: self._sync_all("load")))
        if self._b("t_start", True):
            self._later(_START_DELAY, lambda: self._run_async("startup"))
        self._later(_TICK_SEC, self._tick)

    def _migrate(self):
        """升级迁移，每步只做一次（d_mig = 做过的最新一步的版本号）。
        0.2.1：0.1.x → 0.2.x 保留时长的默认值从 14 天 / 3 天 / 24 小时变成了 0；确实用过 0.1.x（持久化日志里还有
          「… v0.1.x …」的行）时，没有存值的行补回 0.1.0 的默认值。已有存值一律不动。
        0.2.2：去掉了「插件自定义时长」的总开关（设了值 = 开启）；总开关关着时存着的值以前不起作用，清成 0（旧值写进日志）。
        0.2.4：缓存上限滑块换成三档（1 GB 内 / 50 GB 内 / 无限制）+ 细调条：已开的自定义上限 ≤ 1000 MB → 第一档；
          1001–50000 MB → 第二档（向上取整到 100 MB，不会比原来删得更多）；超过 50000 MB（细调条到不了）→ 关掉插件上限
          （只会删得更少）。插件上限关着时什么都不改（滑块按客户端自己的 cache_limit 显示）。分类上限去掉了：旧值不再起作用，
          只记一次日志（存的值不删）。"""
        try:
            mig = self.get_setting(_MIG_KEY, None)
        except Exception:
            return
        if mig == __version__:
            return
        steps = []
        if mig is None:
            with self._lock:
                seen = any(" v0.1." in l for l in self._logs)
            for k in _KINDS if seen else ():
                key, v = "f3_" + k, _DUR_010[k]
                if self.get_setting(key, None) is not None:
                    steps.append((k, "kept stored value"))
                elif _parse_dur(v):
                    self.set_setting(key, v)
                    steps.append((k, f"restored {v} ({_parse_dur(v)}s)"))
            steps.append(("0.2.1", "0.1.x keep durations" if seen else "none (no 0.1.x data)"))
        if mig in (None, "0.2.1") and self.get_setting("f3_on", None) is not True:
            for key in ["f3_" + k for k in _KINDS]:
                v = self.get_setting(key, None)
                if v is not None and str(v).strip() not in ("", "0"):
                    self.set_setting(key, "0")
                    steps.append((key, f"{v} -> 0 (f3_on was off)"))
        if self.get_setting("f1_on", None) is True:
            mb = _parse_int(self._s("f1_mb", "2000"), 1, 9999999) or 2000
            if mb > 50000:
                self.set_setting("f1_on", False)
                steps.append(("cache cap", f"{mb} MB is above the 50 GB range -> plugin cap off (client limit unchanged)"))
            else:
                r, new = ("0", mb) if mb <= 1000 else ("1", -(-mb // 100) * 100)
                self.set_setting("f1_rng", r)
                if new != mb:
                    self.set_setting("f1_mb", str(new))
                steps.append(("cache cap", f"{mb} MB -> {new} MB, stop {('1GB', '50GB')[int(r)]}"))
        f2 = [f"{c}:{self.get_setting('f2_' + c)}" for c in _CATS if str(self.get_setting("f2_" + c, "0") or "0").strip() not in ("", "0")]
        if f2:
            steps.append(("category caps", "removed in 0.2.4; ignored " + ",".join(f2)))
        x = {f: len(self._x.get(f) or ()) for f in _CACHE_FEATS}
        if any(x.values()):
            steps.append(("legacy exceptions kept", ",".join(f"{f}:{n}" for f, n in x.items())))
        self.set_setting(_MIG_KEY, __version__)
        self._log("INFO", f"upgrade migration from {mig or '-'} to {__version__}", mod="SET", steps=steps)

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
            self._rec_dirty = True
            self._rec_schedule()
        return out

    def on_plugin_unload(self):
        self._log("INFO", "plugin unloading", mod="SYS")
        self._alive = False
        self._hk_remove("unload")
        try:
            run_on_ui_thread(self._cca_detach)
        except Exception:
            pass
        for t in [self._persist_timer, self._rec_timer] + list(self._timers):
            try:
                if t is not None:
                    t.cancel()
            except Exception:
                pass
        self._timers = []
        self._persist_now(final=True)
        self._rec_flush(final=True)

    def _later(self, sec, fn):
        """后台定时器：到点后在定时器线程里执行 fn（fn 自己决定要不要切到 UI 线程）；卸载时统一取消。"""
        def go():
            try:
                self._timers.remove(t)
            except Exception:
                pass
            if self._alive:
                try:
                    fn()
                except Exception as e:
                    self._err("timer", e)
        t = threading.Timer(sec, go)
        t.daemon = True
        self._timers.append(t)
        t.start()
        return t

    # ============================================================ 基础

    def _on(self):
        """0.2.0 起没有插件总开关（设置都在客户端的存储页里）；关掉插件本身即全部停止。"""
        return True

    def _t(self, key, **kw):
        s = _T.get(key, key)
        return s.format(**kw) if kw else s

    _NUM = {  # 键: (默认, 最小, 最大)
        "f1_mb": ("2000", 1, 50000), "t_min": ("30", 1, 10080), "t_gb": ("1", 1, 4096),
        "f5_days": ("7", 0, 3650), "f5_count": ("0", 0, 100000),
        
    }
    _DUR_DEF = {"private": "0", "group": "0", "channel": "0", "story": "0"}   # 0 = 没有自定义（用客户端的值）

    def _num(self, key):
        d, lo, hi = self._NUM.get(key, ("0", 0, 9999999))
        v = _parse_int(self._s(key, d), lo, hi)
        return v if v is not None else int(d)

    def _dur(self, kind):
        v = _parse_dur(self._s("f3_" + kind, self._DUR_DEF[kind]))
        return v if v is not None else (_parse_dur(self._DUR_DEF[kind]) or 0)

    def _settings_snapshot(self):
        sw = (("f1_on", False), ("t_start", True), ("t_int", True),
              ("t_low", True), ("f5_on", False), ("f5_stuck", True), ("f6_on", False), ("dev_log", True))
        parts = [f"{k}={self._b(k, d)}" for k, d in sw]
        parts.append("f1_mb=%d f1_rng=%s" % (self._num("f1_mb"), self._s("f1_rng", "-")))
        parts.append("f3=" + ",".join(f"{k}:{self._dur(k)}s" for k in _KINDS))
        parts.append(" ".join(f"{k}={self._num(k)}" for k in ("t_min", "t_gb", "f5_days", "f5_count")))
        parts.append("f6_types=" + ",".join(t for t in _SAVE_TYPES if self._b("f6_t_" + t, True)))
        parts.append("hooks=" + ",".join(f"{p}:{self._hk_state.get(p, '-')}" for p in _PARTS))
        parts.append("exc=" + ",".join(f"{f}:{len(x)}" for f, x in self._x.items()) + f" records={len(self._rec)}")
        return " ".join(parts)

    # ============================================================ 定时与触发

    def _tick(self):
        """每 60 秒一次（定时器线程，纯 Python）：到间隔就清理；每 5 分钟看一次剩余空间。"""
        if not self._alive:
            return
        self._later(_TICK_SEC, self._tick)
        if not self._on():
            return
        now = time.time()
        if self._b("f5_on", False) and self._b("f5_stuck", True) and now - self._last_stuck >= _STUCK_CHK:
            self._last_stuck = now
            self._stuck_async()
        if self._b("t_int", True) and now - self._last_auto >= self._num("t_min") * 60:
            self._last_auto = now
            self._run_async("interval")
            return
        if self._b("t_low", True) and now - self._last_low_chk >= _LOW_CHECK_SEC:
            self._last_low_chk = now
            if not self._dirs:
                self._dirs = self._j.dirs()
            path = self._dirs.get(4) or next(iter(self._dirs.values()), "")
            if not path:
                return
            free = _free_bytes(path)
            lim = self._num("t_gb") * 1024 ** 3
            if 0 <= free < lim and now - self._last_low_run >= _LOW_GAP_SEC:
                self._last_low_run = now
                self._log("INFO", f"free space {_fmt_b(free)} < {_fmt_b(lim)}: running rules", mod="RUN")
                self._run_async("low_space")

    def _any_rule(self):
        return bool(self._cache_cfg()) or self._b("f5_on", False) or self._b("f6_on", False)

    def _run_async(self, trig, notify=False):
        """在插件自己的线程里跑一遍规则。已在跑：自动触发直接跳过，手动触发提示正在执行。"""
        if not self._alive:
            return False
        if not self._on():
            if notify:
                self._bulletin(self._t("run_off"))
            return False
        if not self._any_rule():
            if notify:
                self._bulletin(self._t("run_none"))
            self._log_once("norule", "DEBUG", f"trigger={trig}: no rule enabled, nothing to do", mod="RUN")
            return False
        if not self._busy.acquire(False):
            if notify:
                self._bulletin(self._t("run_busy"))
            self._log("DEBUG", f"trigger={trig} skipped: {self._job or 'busy'}", mod="RUN")
            return False

        def work():
            try:
                self._job = "run:" + trig
                res = self._run(trig)
                if res[0]:
                    self._cca_reload()
                if notify:
                    self._bulletin(self._t("run_done", n=res[0], size=_fmt_b(res[1])))
            except Exception as e:
                self._err("run", e, mod="RUN")
            finally:
                self._job = ""
                self._busy.release()
                self._after_bg()
        th = threading.Thread(target=work, name="stg-run", daemon=True)
        th.start()
        return True

    def _stuck_async(self):
        """0.2.9：只看下载中的文件，卡住 10 分钟就取消；忙时跳过，下次再查。"""
        if not self._alive or not self._busy.acquire(False):
            return

        def work():
            try:
                self._job = "stuck"
                n, b, st = self._run_dl(self._j.accounts(), "stuck", None, stuck_only=True)
                if n:
                    self._cca_reload()
                    self._log("INFO", f"stuck check: {st}", mod="RUN")
            except Exception as e:
                self._err("stuck", e, mod="RUN")
            finally:
                self._job = ""
                self._busy.release()
        threading.Thread(target=work, name="stg-stuck", daemon=True).start()

    def _measure_async(self, why, notify=False):
        if not self._alive or not self._busy.acquire(False):
            if notify:
                self._bulletin(self._t("run_busy"))
            return False

        def work():
            try:
                self._job = "measure"
                self._measure(why)
                if notify:
                    self._bulletin(self._t("meas_done"))
            except Exception as e:
                self._err("measure", e, mod="MEAS")
            finally:
                self._job = ""
                self._busy.release()
                self._after_bg()
        threading.Thread(target=work, name="stg-measure", daemon=True).start()
        return True

    def _after_bg(self):
        """后台工作结束：设置页最近 5 分钟打开过才刷新一次（不会循环：刚测完的用量不会再触发测量）。"""
        if self._alive and time.time() - self._settings_t < 300:
            self._ui_refresh("bg_done")

    def _stop(self):
        """删除 / 扫描途中的中止条件：插件卸载，或总开关被关掉（每秒最多读一次设置）。"""
        if not self._alive:
            return True
        t, v = self._stop_t
        now = time.time()
        if now - t > 1.0:
            v = not self._on()
            self._stop_t = (now, v)
        return v

    # ============================================================ 执行

    def _ctx(self, accs):
        """一次执行里共用的保护信息：锁定、播放、上传、客户端永久保留。"""
        return {"locked": self._j.locked(), "playing": self._j.playing(), "up": self._j.uploading(accs),
                "forever": self._j.forever(accs), "cexc": self._j.exc_all(accs), "accs": accs}

    def _meta_fn(self, accs, stats):
        """给 _plan_cache 的按需查表：{path: (对话 key, 类型) | None（数据库里没有）| "?"（查不到，按不确定处理）}。"""
        def meta(fs):
            out = {}
            for i in range(0, len(fs), _BATCH):
                if not self._alive:
                    break
                chunk = [f.p for f in fs[i:i + _BATCH]]
                got, unsure = self._j.lookup(accs, chunk)
                stats["lookups"] = stats.get("lookups", 0) + len(chunk)
                for p in chunk:
                    if p in unsure:
                        out[p] = "?"
                        continue
                    k = got.get(p)
                    out[p] = (k, self._kind(k)) if k else None
                _sleep(0.02)
            return out
        return meta

    def _kind(self, key):
        c = self.__dict__.setdefault("_kind_c", {})
        v = c.get(key, 0)
        if v == 0:
            v = c[key] = self._j.kind(key)
            if len(c) > 5000:
                c.clear()
        return v

    def _prot_fn(self, ctx, now):
        locked, playing, up, forever = ctx["locked"], ctx["playing"], ctx["up"], ctx["forever"]
        cexc = ctx.get("cexc") or ()
        accs = ctx["accs"]

        def prot(feat, f, m):
            if f.u <= 316000000:
                return "no_time"
            if now - f.m < _FRESH_SEC:
                return "fresh"
            if f.p in locked:
                return "locked"
            if f.p in playing:
                return "playing"
            if f.p in up:
                return "uploading"
            exc = self._x.get(feat) or {}
            if m == "?":
                if forever or exc:
                    return "unknown_chat"
            elif m:
                if m[0] in forever:
                    return "forever"
                if feat == "f3" and m[0] in cexc:
                    return "client_exc"
                if m[0] in exc:
                    return "exception"
            if self._j.loading(accs, os.path.basename(f.p)):
                return "loading"
            return None
        return prot

    def _cache_cfg(self):
        """保留时长设了值就生效（没有单独的开关）；缓存上限由滑块的前两档开（f1_on）。0.2.4 去掉了分类上限。"""
        cfg = {}
        lim = {k: self._dur(k) for k in _KINDS}
        if any(lim.values()):
            cfg["f3"] = lim
        if self._b("f1_on", False):
            cfg["f1"] = (self._num("f1_mb") << 20, set(_CATS))
        return cfg

    def _run(self, trig):
        t0 = time.time()
        tid = self._tid("r")
        self._last_run = t0
        if trig != "startup":
            self._last_auto = t0
        accs = self._j.accounts()
        self._dirs = self._j.dirs()
        steps = [("accounts", len(accs)), ("dirs", ",".join(str(t) for t in sorted(self._dirs)) or "-")]
        tot_n = tot_b = 0
        cfg = self._cache_cfg()
        ctx = None
        if cfg:
            ctx = self._ctx(accs)
            files, use, scanned = _scan_cache(self._dirs, self._stop)
            now = time.time()
            stats = {}
            plan, skip = _plan_cache(files, cfg, now, self._prot_fn(ctx, now), self._meta_fn(accs, stats))
            steps.append(("scan", f"files={len(files)} total={_fmt_b(sum(f.s for f in files))} dirs={len(scanned)} "
                                  f"lookups={stats.get('lookups', 0)} forever_chats={len(ctx['forever'])}"))
            guard = _guard_fn([os.path.realpath(p) for p in scanned],
                              [os.path.realpath(self._dirs[t]) for t in _PUBLIC_DIRS if self._dirs.get(t)])
            for feat in _CACHE_FEATS:
                if feat not in cfg:
                    continue
                ok, bad, refused = _delete(plan[feat], self._stop, guard)
                for r, c in refused.items():
                    skip[feat]["guard_" + r] = skip[feat].get("guard_" + r, 0) + c
                n, b = len(ok), sum(f.s for f in ok)
                tot_n += n
                tot_b += b
                for f in ok:
                    u = use.get(f.c)
                    if u:
                        u[0] -= f.s
                        u[1] -= 1
                by = {}
                for f in ok:
                    x = by.setdefault(f.c, [0, 0])
                    x[0] += 1
                    x[1] += f.s
                steps.append((feat, f"deleted={n} freed={_fmt_b(b)} failed={len(bad)} skipped={self._fmt_skip(skip[feat])}"
                                    + (f" errors={self._fmt_err(bad)}" if bad else "")))
                if ok or bad:
                    det = [self._t("rd_cat", cat=self._t("c_" + c), n=v[0], size=_fmt_b(v[1])) for c, v in by.items()]
                    det += self._det_skip(skip[feat]) + self._det_fail(bad) + self._det_files(ok)
                    self._rec_add(feat, trig, n, b, len(bad), det)
            self._set_usage(use, ctx_free=self._dirs.get(4))
        if self._b("f5_on", False):
            n, b, st = self._run_dl(accs, trig, ctx)
            tot_n += n
            tot_b += b
            steps.append(("f5", st))
        if self._b("f6_on", False):
            n, b, st = self._run_save(trig, ctx)
            tot_n += n
            tot_b += b
            steps.append(("f6", st))
        self._stats["runs"] += 1
        self._stats["deleted"] += tot_n
        self._stats["freed"] += tot_b
        dt = time.time() - t0
        self._last_sum = self._t("last_run", time=self._fmt_ts(t0), trig=self._t("tr_" + trig), n=tot_n, size=_fmt_b(tot_b))
        steps.append(("result", f"deleted={tot_n} freed={_fmt_b(tot_b)} in {dt:.1f}s"))
        self._log("INFO", f"run trigger={trig}", mod="RUN", steps=steps, tid=tid)
        return tot_n, tot_b

    def _fmt_skip(self, sk):
        return ",".join(f"{k}:{v}" for k, v in sorted(sk.items())) or "0"

    def _fmt_err(self, bad):
        c = {}
        for _f, e in bad:
            c[str(e)] = c.get(str(e), 0) + 1
        return ",".join(f"{k}:{v}" for k, v in c.items())

    def _det_skip(self, sk):
        return [self._t("rd_skip", why=self._t("sk_" + k) if ("sk_" + k) in _T else k, n=v) for k, v in sorted(sk.items())]

    def _det_fail(self, bad):
        out = []
        if bad:
            out.append(self._t("rd_failed", n=len(bad)))
            out += ["  ✗ " + os.path.basename(f.p) + f" ({e})" for f, e in bad[:15]]
        return out

    def _det_files(self, ok):
        if not ok:
            return []
        lim = max(0, _REC_DET - 20)
        out = [self._t("rd_files")] + ["  · " + os.path.basename(f.p) + " · " + _fmt_b(f.s) for f in ok[:lim]]
        if len(ok) > lim:
            out.append(self._t("rd_more", n=len(ok) - lim))
        return out

    def _ui_call(self, fn, timeout=8.0):
        """在 UI 线程执行 fn 并等待结果（后台线程用）。超时返回 None。"""
        box, ev = [None], threading.Event()

        def go():
            try:
                box[0] = fn()
            except Exception as e:
                self._err("ui_call", e)
            finally:
                ev.set()
        run_on_ui_thread(go)
        ev.wait(timeout)
        return box[0]

    def _run_dl(self, accs, trig, ctx, stuck_only=False):
        """功能 5：UI 线程取快照 → 后台算 → UI 线程调客户端的 deleteRecentFiles。"""
        snap = self._ui_call(lambda: self._j.dl_snapshot(accs))
        if snap is None:
            return 0, 0, "snapshot unavailable"
        now = time.time()
        playing = ctx["playing"] if ctx else self._j.playing()
        recent, dling, mos = [], [], {}
        for a, rec, dl in snap:
            for idx, mo in enumerate(() if stuck_only else rec):
                try:
                    dk, mid, name, path, date = self._j.dl_info(a, mo)
                except Exception:
                    continue
                ts, size = date, 0
                try:
                    st = os.stat(path) if path else None
                    if st is not None:
                        ts, size = int(st.st_mtime), int(st.st_size)
                except Exception:
                    pass
                k = f"{dk}:{mid}"
                mos[k] = (a, mo)
                recent.append({"k": k, "dk": dk, "idx": idx, "ts": ts, "size": size, "path": path, "name": name})
                self._dl_note(dk)
            for mo in dl:
                try:
                    dk, mid, name, path, date = self._j.dl_info(a, mo)
                except Exception:
                    continue
                k = f"{dk}:{mid}"
                mos[k] = (a, mo)
                dling.append({"k": k, "dk": dk, "prog": self._j.progress(name), "name": name, "path": path, "size": 0})
                self._dl_note(dk)
        cfg = {"days": 0 if stuck_only else self._num("f5_days"), "count": 0 if stuck_only else self._num("f5_count"),
               "stuck": self._b("f5_stuck", True), "sec": _STUCK_SEC}
        rm, cancel, state, skip = _plan_dl(recent, dling, cfg, now, self._dl, self._x["f5"], playing)
        with self._lock:
            if state != self._dl:
                self._dl = dict(list(state.items())[-_DL_STATE_LIMIT:])
                self._rec_dirty = True
        if self._rec_dirty:
            self._rec_schedule()
        todo = rm + cancel
        if todo:
            by_acc = {}
            for it in todo:
                a, mo = mos[it["k"]]
                by_acc.setdefault(a, []).append(mo)
            done = self._ui_call(lambda: [self._j.dl_delete(a, l) for a, l in by_acc.items()] and True)
            if not done:
                return 0, 0, f"delete call failed items={len(todo)}"
            for it in cancel:
                self._dl.pop(it["k"], None)
        b = sum(it["size"] for it in rm)
        st = (f"recent={len(recent)} downloading={len(dling)} removed={len(rm)} cancelled={len(cancel)} "
              f"freed~{_fmt_b(b)} skipped={self._fmt_skip(skip)}")
        if todo:
            det = []
            if rm:
                det.append(self._t("rd_dl_rm", n=len(rm)))
                det += ["  · " + (it["name"] or os.path.basename(it["path"]) or "?") + " · " + _fmt_b(it["size"]) for it in rm[:20]]
            if cancel:
                det.append(self._t("rd_dl_cancel", n=len(cancel)))
                det += ["  · " + (it["name"] or "?") for it in cancel[:10]]
            det += self._det_skip(skip)
            self._rec_add("f5", trig, len(todo), b, 0, det)
        return len(todo), b, st

    def _dl_note(self, dk):
        if dk not in self._dl_dlgs:
            self._dl_dlgs[dk] = self._title(dk)
            if len(self._dl_dlgs) > 500:
                self._dl_dlgs.pop(next(iter(self._dl_dlgs)))

    def _save_root(self):
        """功能 6 的根目录。来源：手动填写 > 客户端常量 APP_NAME > 按包名的默认名（只有文件夹已存在才用）。
        任何一步拿不准（名字为空 = Download 根目录、非法、符号链接、不在 Download 里、不存在、是 Ayu 附件或缓存目录）都返回空，不清理。
        返回 (root, 真实路径, 名字, 来源, 拒绝原因)。"""
        base = self._j.save_base()
        name, src = self._j.save_name()
        if name is None:
            return "", "", "", src, "no_client"
        name = name.strip().strip("/")
        if not name:
            return "", "", "", src, "empty"
        if not self._dirs:
            self._dirs = self._j.dirs()
        root, real, why = _check_save_root(base, name, self._j.ayu_dir(), list(self._dirs.values()))
        return root, real, name, src, why

    def _run_save(self, trig, ctx):
        root, real, name, src, why = self._save_root()
        info = {"root": root or (name or ""), "name": name, "src": src, "groups": {}, "total": 0, "ts": int(time.time()),
                "exists": bool(root), "why": why}
        self._save_info = info
        if why:
            self._log_once("save_refused:%s:%s" % (src, why), "WARN", f"save folder not cleaned: source={src} reason={why}", mod="SAVE")
            return 0, 0, f"refused source={src} reason={why}"
        reg = set()
        ayu = self._j.ayu_dir()
        for p in [os.path.join(root, _AYU_DIR), ayu] + list(self._dirs.values()):
            if p:
                reg.add(os.path.realpath(p))
        files = []
        _scan_tree(root, _save_type, files, reg, self._stop, [0], grp=None, depth=0)
        for f in files:
            info["groups"][f.g] = info["groups"].get(f.g, 0) + f.s
        info["total"] = sum(f.s for f in files)
        cfg = {"types": {t for t in _SAVE_TYPES if self._b("f6_t_" + t, True)}}
        playing = ctx["playing"] if ctx else self._j.playing()
        out, skip = _plan_save(files, cfg, time.time(), self._x["f6"], playing)
        ok, bad, refused = _delete(out, self._stop, _guard_fn([real], sorted(reg)))
        for r, c in refused.items():
            skip["guard_" + r] = skip.get("guard_" + r, 0) + c
        b = sum(f.s for f in ok)
        for f in ok:
            info["groups"][f.g] = info["groups"].get(f.g, 0) - f.s
        info["total"] -= b
        self._stats["failed"] += len(bad)
        st = (f"files={len(files)} total={_fmt_b(info['total'] + b)} source={src} depth={name.count('/') + 1} deleted={len(ok)} freed={_fmt_b(b)} "
              f"failed={len(bad)} skipped={self._fmt_skip(skip)}" + (f" errors={self._fmt_err(bad)}" if bad else ""))
        if ok or bad:
            by = {}
            for f in ok:
                x = by.setdefault(f.c, [0, 0])
                x[0] += 1
                x[1] += f.s
            det = [self._t("rd_cat", cat=self._t("st_" + c), n=v[0], size=_fmt_b(v[1])) for c, v in by.items()]
            if bad:
                det.append(self._t("rd_scoped"))
            det += self._det_skip(skip) + self._det_fail(bad) + self._det_files(ok)
            self._rec_add("f6", trig, len(ok), b, len(bad), det)
        if bad:
            self._log("WARN", f"save folder: {len(bad)} file(s) could not be deleted", mod="SAVE",
                      steps=[("errors", self._fmt_err(bad)), ("hint", "Android 11+ scoped storage: files the app did not create")])
        return len(ok), b, st

    # ============================================================ 用量（后台测量，设置页只读缓存）

    def _set_usage(self, use, ctx_free=None, top=None):
        with self._lock:
            u = dict(self._usage or {})
            u["cats"] = {c: [max(0, v[0]), max(0, v[1])] for c, v in use.items()}
            u["ts"] = int(time.time())
            p = ctx_free or self._dirs.get(4) or ""
            u["free"] = _free_bytes(p) if p else -1
            if top is not None:
                u["top"] = top
                u["full"] = u["ts"]
            u.setdefault("top", [])
            u.setdefault("full", 0)
            self._usage = u
            self._rec_dirty = True
        self._rec_schedule()

    def _measure(self, why):
        t0 = time.time()
        accs = self._j.accounts()
        self._dirs = self._j.dirs()
        files, use, scanned = _scan_cache(self._dirs, self._stop)
        stats = {}
        meta = self._meta_fn(accs, stats)
        per = {}
        for i in range(0, len(files), _BATCH):
            if not self._alive:
                return
            chunk = files[i:i + _BATCH]
            m = meta(chunk)
            for f in chunk:
                x = m.get(f.p)
                if x and x != "?":
                    per[x[0]] = per.get(x[0], 0) + f.s
        top = sorted(per.items(), key=lambda kv: -kv[1])[:_TOP_N]
        top = [(k, self._title(k), b) for k, b in top]
        forever = self._j.forever(accs)
        self._forever_n = len(forever)
        self._forever = forever
        self._set_usage(use, top=top)
        self._stats["measures"] += 1
        self._log("INFO", f"measure ({why})", mod="MEAS", steps=[
            ("files", f"{len(files)} total={_fmt_b(sum(f.s for f in files))} dirs={len(scanned)}"),
            ("chats", f"{len(per)} with cache, forever_kept={len(forever)}"),
            ("time", f"{time.time() - t0:.1f}s lookups={stats.get('lookups', 0)}"),
            ("thread", f"{threading.current_thread().name} ui={'yes' if self._on_ui() else 'no'}")])

    def _on_ui(self):
        """当前是不是 Android 主线程（日志用）；读不到时返回 False。"""
        try:
            L = jclass("android.os.Looper")
            me, main = L.myLooper(), L.getMainLooper()
            return me is not None and main is not None and bool(me.equals(main))
        except Exception:
            return False

    def _title(self, key):
        v = self._titles.get(key)
        if v is None:
            v = self._titles[key] = self._j.title(key)[:_TITLE_CHARS]
            if len(self._titles) > 3000:
                self._titles.clear()
        return v

    def _usage_total(self):
        u = self._usage or {}
        return sum(v[0] for v in (u.get("cats") or {}).values())

    def _want_measure(self):
        """设置页打开时调用：只看时间戳，过期才在后台测（不在这里做任何扫描）。"""
        self._settings_t = time.time()
        u = self._usage or {}
        if time.time() - (u.get("full") or 0) > _MEASURE_TTL and not self._busy.locked():
            self._later(0.3, lambda: self._measure_async("settings_open"))

    # ============================================================ 日志（同 Visual Privacy 0.1.5）

    def _err(self, stage, e, mod=None):
        tb = traceback.format_exc().rstrip()
        self._log("ERROR", f"{stage} failed", mod=mod or "SYS", steps=[("error", f"{type(e).__name__}: {e}")]
                  + [("trace", l.strip()) for l in tb.splitlines()[1:-1][-6:]])

    def _tid(self, prefix):
        self._tid_n = getattr(self, "_tid_n", 0) + 1
        return f"{prefix}{self._tid_n}"

    def _log_once(self, dkey, level, msg, mod=None):
        if dkey in self._seen:
            return
        self._seen[dkey] = 1
        if len(self._seen) > _SEEN_LIMIT:
            self._seen.clear()
        self._log(level, msg, mod=mod)

    def _log(self, level, msg, force=False, mod=None, steps=None, tid=None):
        """一条日志 = 标题行 + 分支行（├ / └）。格式：日期 时间 级别 v版本 [模块] #编号 内容。
        模块：RUN=执行 SAVE=保存文件夹 MEAS=用量测量 SET=设置 REC=记录 HOOK=存储页集成 SLIDER=缓存上限滑块 UI=插件窗口 SYS=插件"""
        if not force and not self._b("dev_log", True):
            return
        mod = mod or "SYS"
        now = time.time()
        stamp = f"{time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(now))}.{int(now * 1000) % 1000:03d} {level:<5}"
        head = str(msg).split("\n")
        lines = [f"{stamp} v{__version__} [{mod}]{' #' + tid if tid else ''} {head[0]}"]
        for extra in head[1:]:
            lines.append(f"{stamp}   │ {extra}")
        steps = [st for st in (steps or []) if st]
        for i, st in enumerate(steps):
            label, text = st if isinstance(st, tuple) else ("", st)
            lines.append(f"{stamp}   {'└' if i == len(steps) - 1 else '├'} {str(label) + ':' if label != '' else ''} {text}".rstrip())
        lines = [self._scrub(l) for l in lines]
        for line in lines:
            try:
                self.log(line)
            except Exception:
                pass
        with self._lock:
            self._logs.extend(lines)
            if len(self._logs) > _LOG_LIMIT:
                self._logs = self._logs[-_LOG_LIMIT:]
            total = sum(len(l) for l in self._logs)
            if total > _LOG_CHARS:
                cut = 0
                while cut < len(self._logs) and total > _LOG_CHARS * 0.8:
                    total -= len(self._logs[cut])
                    cut += 1
                self._logs = self._logs[cut:]
            self._logs_dirty = True
        self._schedule_persist()

    def _anon(self, m):
        raw = m.group(0)
        hit = self._anon_cache.get(raw)
        if hit is None:
            h = hmac.new(self._salt, raw.lstrip("-").encode(), hashlib.sha256).hexdigest()[:6]
            hit = ("-" if raw.startswith("-") else "") + "x" + h
            if len(self._anon_cache) > _ANON_LIMIT:
                self._anon_cache.clear()
            self._anon_cache[raw] = hit
        return hit

    def _scrub(self, line):
        """长数字（对话 / 用户 id）换成本机稳定的匿名编号，@用户名换成 @***，单行截断。"""
        try:
            line = str(line)
            head, body = line[:24], line[24:]
            body = _RE_AT.sub("@***", _RE_ID.sub(self._anon, body))
            line = head + body
            return line[:_LINE_CHARS] + " …(truncated)" if len(line) > _LINE_CHARS else line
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
        for line in list(self._logs):
            if out and self._is_cont(line):
                out[-1].append(line)
            else:
                out.append([line])
        return out

    def _schedule_persist(self):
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
            if self._logs_dirty:
                self._logs_dirty = False
                with self._lock:
                    data = list(self._logs)
                try:
                    self.set_setting(_LOG_KEY, data)
                except Exception:
                    self._logs_dirty = True

    def _report(self):
        u = self._usage or {}
        head = [
            "Storage Tuner - developer report",
            f"generated={time.strftime('%Y-%m-%d %H:%M:%S %z')} plugin=v{__version__}",
            f"env: {self._j.env(self._exteraless)}",
            f"settings: {self._settings_snapshot()}",
            f"job={self._job or '-'} dirs={sorted(self._dirs)} usage_total={_fmt_b(self._usage_total())} "
            f"usage_age={int(time.time() - (u.get('ts') or 0))}s top_chats={len(u.get('top') or [])} "
            f"save_folder={'source=' + str(self._save_info.get('src')) + ' exists=' + str(self._save_info.get('exists')) if self._save_info else '-'} "
            f"dl_tracked={len(self._dl)} stats={self._stats} uptime={int(time.time() - self._t0)}s",
            "hooks: " + " ".join(f"{p}={self._hk_state.get(p, '-')}" for p in _PARTS)
            + "".join(f" [{p}: {w}]" for p, w in self._hk_why.items()) + f" -> {self._hk_effect()}",
            "legend: <time> <level> v<plugin version> [module] #id title, then branch lines (├ step, └ result)",
            "modules: RUN=rule run  MEAS=usage measure  SAVE=save folder  SET=settings  REC=records  HOOK=storage page  UI=windows  SYS=plugin",
            "-" * 60,
        ]
        return "\n".join(head + list(self._logs))

    # ============================================================ 记录（带脏标记，10 秒合并写入）

    def _rec_add(self, feat, trig, n, b, fl, det):
        with self._lock:
            self._rec.append({"ts": int(time.time()), "f": feat, "tr": trig, "n": int(n), "b": int(b), "fl": int(fl),
                              "det": [str(x)[:200] for x in det][:_REC_DET]})
            if len(self._rec) > _REC_LIMIT:
                self._rec = self._rec[-_REC_LIMIT:]
            self._rec_dirty = True
        self._rec_schedule()

    def _rec_schedule(self):
        if self._rec_pending or not self.__dict__.get("_alive"):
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
                rec = [dict(r, det=list(r.get("det") or [])) for r in self._rec]
                dl = {k: list(v) for k, v in self._dl.items()}
                use = dict(self._usage or {}) if self._usage else None
                tipx = list(self._tipx)
            try:
                self.set_setting(_REC_KEY, rec)
                self.set_setting(_DL_KEY, dl)
                self.set_setting(_TIPX_KEY, tipx)
                if use:
                    self.set_setting(_USE_KEY, {"ts": use.get("ts", 0), "cats": use.get("cats", {}), "free": use.get("free", -1)})
            except Exception:
                self._rec_dirty = True

    def _fmt_ts(self, ts):
        if not ts:
            return "-"
        lt, now = time.localtime(ts), time.localtime(time.time())
        hm = time.strftime("%H:%M", lt)
        kw = dict(hm=hm, y=lt.tm_year, m=lt.tm_mon, d=lt.tm_mday)
        if (lt.tm_year, lt.tm_yday) == (now.tm_year, now.tm_yday):
            return self._t("d_today", **kw)
        return self._t("d_md" if lt.tm_year == now.tm_year else "d_ymd", **kw)

    def _recs(self, feat):
        with self._lock:
            return [r for r in self._rec if r.get("f") == feat]

    def _rec_page(self, feat):
        t = self._t
        rows = list(reversed(self._recs(feat)))
        items = [Divider(text=t("rec_intro"))]
        items.append(Header(text=t("rec_head", n=len(rows))))
        if not rows:
            items.append(Divider(text=t("rec_empty")))
            return items
        for r in rows[:_REC_SHOW]:
            sub = t("tr_" + r.get("tr", "manual")) + (" · " + t("rec_fail", n=r["fl"]) if r.get("fl") else "")
            items.append(Text(text=t("rec_row", time=self._fmt_ts(r["ts"]), n=r["n"], size=_fmt_b(r["b"])), subtext=sub,
                              icon="msg_warning" if r.get("fl") else "msg_check",
                              on_click=(lambda x: (lambda *a: self._rec_show(x)))(r)))
        if len(rows) > _REC_SHOW:
            items.append(Divider(text=t("rec_more", n=_REC_SHOW)))
        items.append(Text(text=t("rec_clear", n=len(rows)), red=True, icon="msg_delete",
                          on_click=lambda *a: self._rec_clear(feat)))
        return items

    def _rec_show(self, r):
        t = self._t
        head = [t("rd_head", feat=t(r["f"]), time=self._fmt_ts(r["ts"]), trig=t("tr_" + r.get("tr", "manual"))),
                t("rd_sum", n=r["n"], size=_fmt_b(r["b"]), fl=r.get("fl", 0)), ""]
        msg = "\n".join(head + list(r.get("det") or []))
        run_on_ui_thread(lambda: self._show_alert(t("rd_title"), msg, [("pos", t("copy"), lambda: copy_to_clipboard(msg))]))

    def _rec_clear(self, feat):
        with self._lock:
            n = len([r for r in self._rec if r.get("f") == feat])
            self._rec = [r for r in self._rec if r.get("f") != feat]
            self._rec_dirty = True
        self._rec_flush(final=True)
        self._set_log(f"{_REC_KEY}[{feat}]", f"{n} records", "0", "cleared by user")
        self._ui_refresh("rec_clear")
        self._bulletin(self._t("rec_cleared"))

    # ============================================================ 例外

    def _xck(self, feat, k):
        """例外开关的控件键（不与数据键 d_x* 重名）。"""
        return "xs_%s_%08x" % (feat, zlib.crc32(k.encode("utf-8")) & 0xffffffff)

    def _x_toggle(self, feat, k, title, value):
        store = self._x[feat]
        if bool(value):
            store.pop(k, None)
            store[k] = {"t": str(title or "")[:_TITLE_CHARS], "ts": int(time.time())}
            while len(store) > _EXC_LIMIT:
                store.pop(next(iter(store)))
        else:
            store.pop(k, None)
        self.set_setting(_XKEY[feat], dict(store))
        self._set_log(self._xck(feat, k), not bool(value), bool(value), f"exception feature={feat} total={len(store)}")
        self._ui_refresh("exception", from_switch=True)

    def _x_switch(self, feat, k, title, sub):
        return Switch(key=self._xck(feat, k), text=title or self._t("x_unknown"), default=k in self._x[feat], subtext=sub,
                      on_change=lambda v=None, *a: self._x_toggle(feat, k, title, v))

    def _x_clear(self, feat):
        n = len(self._x[feat])
        for k in list(self._x[feat]):
            try:
                self.set_setting(self._xck(feat, k), False)
            except Exception:
                pass
        self._x[feat] = {}
        self.set_setting(_XKEY[feat], {})
        self._set_log(_XKEY[feat], n, 0, "all exceptions cleared")
        self._ui_refresh("x_clear")
        self._bulletin(self._t("x_cleared"))

    def _x_rows(self, feat):
        """候选行：(key, 标题, 副标题)。下载来自下载列表，保存文件夹来自子文件夹。"""
        if feat == "f5":
            return [(k, v, None) for k, v in self._dl_dlgs.items()]
        groups = (self._save_info or {}).get("groups") or {}
        return [(g, g or self._t("x_root"), _fmt_b(b)) for g, b in sorted(groups.items(), key=lambda kv: -kv[1])]

    def _x_page(self, feat):
        """f5 / f6：插件自己的例外。f1-f3（0.2.1 及更早加的）：只能查看和清除，新的例外用客户端的「添加例外」。"""
        t = self._t
        old = feat in _CACHE_FEATS
        items = [Divider(text=t("x_intro_old" if old else "x_intro_" + feat))]
        store = self._x[feat]
        if store:
            items.append(Header(text=t("x_sel", n=len(store))))
            for k, v in reversed(list(store.items())[-_EXC_SHOW:]):
                items.append(self._x_switch(feat, k, v.get("t") or (k if feat == "f6" else ""), None))
        if not old:
            rows = [r for r in self._x_rows(feat) if r[0] not in store]
            items.append(Header(text=t("x_cand_" + feat, n=len(rows))))
            if not rows:
                items.append(Divider(text=t("x_none_" + feat)))
            for k, title, sub in rows[:_EXC_SHOW]:
                items.append(self._x_switch(feat, k, title, sub))
        if store:
            items.append(Text(text=t("x_clear", n=len(store)), red=True, icon="msg_delete",
                              on_click=lambda *a: self._x_clear(feat)))
        return items

    # ============================================================ 设置页回调

    def _set_log(self, key, old, new, extra="", force=False):
        self._log("INFO", f"{key}: {old} -> {new}" + (f" ({extra})" if extra else ""), mod="SET", force=force)

    def _switch_cb(self, key, pre=None, post=None):
        def cb(value=None, *a):
            self._memo = None
            if pre:
                pre(value)
            try:
                new = bool(value) if value is not None else self._b(key, False)
            except Exception:
                new = value
            self._set_log(key, (not new) if isinstance(new, bool) else "?", new, force=key == "dev_log")
            if post:
                post(new)
            self._ui_refresh(key, from_switch=True)
        return cb

    def _input_cb(self, key, parse, shown, post=None):
        """数字输入：客户端已经写入新值；不合法就写回旧值并弹窗。shown(v) 把合法值转成日志文字。"""
        def cb(value=None, *a):
            self._memo = None
            old = self._last_inputs.get(key)
            raw = str(value if value is not None else "").strip()
            v = parse(raw)
            if v is None:
                back = old if old is not None else self._input_default(key)
                self.set_setting(key, back, reload_settings=True)
                self._set_log(key, back, "rejected", f"input_len={len(raw)}")
                run_on_ui_thread(lambda: self._show_alert(self._t("err_title"), self._t("err_" + self._input_kind(key)),
                                                          [("pos", self._t("ok"), lambda: None)]))
                return
            if raw != str(value):
                self.set_setting(key, raw)
            self._last_inputs[key] = raw
            self._set_log(key, old if old is not None else "?", shown(v))
            if post:
                post(v)
            self._ui_refresh(key)
        return cb

    def _input_kind(self, key):
        return "dur" if key.startswith("f3_") else "num"

    def _input_default(self, key):
        if key.startswith("f3_"):
            return self._DUR_DEF[key[3:]]
        return self._NUM.get(key, ("",))[0]

    def _num_input(self, key, text, sub, icon="msg_edit", post=None):
        d, lo, hi = self._NUM[key] if key in self._NUM else ("0", 0, 9999999)
        self._last_inputs.setdefault(key, self._s(key, d))
        return Input(key=key, text=text, default=d, subtext=sub, icon=icon,
                     on_change=self._input_cb(key, lambda s: (s if _parse_int(s, lo, hi) is not None else None), str, post))

    def _on_run_now(self, *a):
        self._set_log("action", "-", "run_now")
        self._run_async("manual", notify=True)

    def _bulletin(self, text):
        def go():
            try:
                from ui.bulletin import BulletinHelper
                BulletinHelper.show_info(text)
            except Exception:
                pass
        try:
            run_on_ui_thread(go)
        except Exception:
            pass

    def _show_alert(self, title, message, buttons=None, view=None, on_dismiss=None, hold=False):
        """hold=True：按钮按下后对话框不自动关（AlertDialog.setDismissDialogByButtons(false)），按钮函数返回 False = 留着；
        成功时 b._stg_hold = True。客户端不支持时照常自动关（b._stg_hold = False），调用方自己重新打开。"""
        try:
            fragment = get_last_fragment()
            activity = fragment.getParentActivity() if fragment is not None else None
            b = AlertDialogBuilder(activity)
            b.set_title(title)
            if message:
                b.set_message(message)
            if view is not None:
                b.set_view(view)
            if on_dismiss is not None:
                b.set_on_dismiss_listener(lambda *a: self._safe(on_dismiss))
            b._stg_hold = False

            def mk(f):
                def cb(*a):
                    if f() is not False and b._stg_hold:
                        b.dismiss()
                return cb
            for kind, label, fn in buttons or ():
                cb = mk(fn)
                if kind == "pos":
                    b.set_positive_button(label, cb)
                elif kind == "neg":
                    b.set_negative_button(label, cb)
                else:
                    b.set_neutral_button(label, cb)
            try:
                b.set_cancelable(True)
            except Exception:
                pass
            b.show()
            if hold:
                try:
                    b.get_dialog().setDismissDialogByButtons(False)
                    b._stg_hold = True
                except Exception:
                    pass
            return b
        except Exception as e:
            self._err("alert", e)

    def _show_line(self, line):
        def do_copy():
            copy_to_clipboard(line)
            self._bulletin(self._t("log_line_copied"))
        shown = "\n".join((l.split(" ", 1)[1] if l[:4].isdigit() and " " in l else l) for l in line.split("\n"))
        run_on_ui_thread(lambda: self._show_alert(self._t("h_log_entry"), shown, [("pos", self._t("copy"), do_copy)]))

    def _copy_report(self, *args):
        copy_to_clipboard(self._report())
        self._bulletin(self._t("log_copied"))

    # ============================================================ 0.3.0 导出 / 导入设置（剪贴板 JSON）

    _EXP_BOOL = {"f1_on": False, "t_start": True, "t_int": True, "t_low": True, "f5_on": False, "f5_stuck": True,
                 "f6_on": False, "dev_log": True, **{"f6_t_" + _x: True for _x in _SAVE_TYPES}}
    _EXP_FMT = 1

    def _exp_keys(self):
        """插件设置键 -> 校验函数（值 -> bool）。数字一律是半角整数字符串（同输入框存的值）。"""
        out = {k: (lambda v: isinstance(v, bool)) for k in self._EXP_BOOL}
        for k, (_d, lo, hi) in self._NUM.items():
            out[k] = (lambda lo, hi: lambda v: isinstance(v, str) and _parse_int(v, lo, hi) is not None and v == v.strip())(lo, hi)
        out["f1_rng"] = lambda v: v in ("", "0", "1")
        for k in _KINDS:
            out["f3_" + k] = lambda v: isinstance(v, str) and v == v.strip() and _parse_dur(v) is not None
        return out

    def _exp_client_ok(self):
        """插件会改的客户端储存设置（SharedConfig）：keep_media_type_0..3（CacheByChatsController.setKeepMedia）和 cache_limit。"""
        ok = set(self._j.km_ids().values())
        out = {f"keep_media_type_{t}": (lambda v: type(v) is int and v in ok) for t in range(4)}
        out["cache_limit"] = lambda v: type(v) is int and v in (1, 2, 5, 16, 32, _INT_MAX)
        return out

    def _exp_data(self):
        st = {k: self._b(k, d) for k, d in self._EXP_BOOL.items()}
        for k in self._NUM:
            st[k] = str(self._num(k))
        st["f1_rng"] = self._s("f1_rng", "") if self._s("f1_rng", "") in ("0", "1") else ""
        for k in _KINDS:
            v = self._s("f3_" + k, self._DUR_DEF[k]).strip()
            st["f3_" + k] = v if _parse_dur(v) is not None else self._DUR_DEF[k]
        accs, cl = self._j.accounts(), {}
        for t in range(4):
            v = self._j.km_get(accs, t)
            if v is not None:
                cl[f"keep_media_type_{t}"] = int(v)
        v = self._j.cache_limit()
        if v is not None:
            cl["cache_limit"] = int(v)
        xs = {f: {k: dict(x) for k, x in self._x[f].items()} for f in _FEATS}
        return {"plugin": __id__, "version": __version__, "format": self._EXP_FMT, "settings": st, "client": cl, "exceptions": xs}

    @staticmethod
    def _exp_n(d):
        return len(d.get("settings") or {}), len(d.get("client") or {}), len(d.get("exceptions") or {})

    def _export(self, *a):
        try:
            d = self._exp_data()
            txt = json.dumps(d, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
            copy_to_clipboard(txt)
        except Exception as e:
            self._log("ERROR", f"settings export failed: {type(e).__name__}", mod="EXPORT", force=True)
            self._bulletin(self._t("imp_bad", why=type(e).__name__))
            return
        n = self._exp_n(d)
        self._log("INFO", f"settings export ok v{__version__}: keys={sum(n)} (plugin={n[0]} client={n[1]} "
                          f"exception_lists={n[2]}) bytes={len(txt.encode('utf-8'))}", mod="EXPORT", force=True)
        self._bulletin(self._t("exp_ok", n=sum(n)))

    def _imp_check(self, raw):
        """校验剪贴板文字。返回 (数据, None) 或 (None, (原因代码, 提示))；只认这个插件 id 和已知的键，类型和取值都要对。"""
        t = self._t
        if raw is None or not str(raw).strip():
            return None, ("empty", t("ib_empty"))
        if len(raw) > 400000:
            return None, ("too_long", t("ib_big"))
        try:
            d = json.loads(raw)
        except Exception:
            return None, ("invalid_json", t("ib_json"))
        if not isinstance(d, dict) or d.get("plugin") != __id__:
            return None, ("wrong_plugin_id", t("ib_id"))
        if d.get("format") != self._EXP_FMT or not isinstance(d.get("version"), str):
            return None, ("bad_format", t("ib_fmt"))
        for k in d:
            if k not in ("plugin", "version", "format", "settings", "client", "exceptions"):
                return None, ("unknown_key", t("ib_key", k=str(k)[:40]))
        for sec, rules in (("settings", self._exp_keys()), ("client", self._exp_client_ok())):
            v = d.get(sec, {})
            if not isinstance(v, dict):
                return None, ("bad_type", t("ib_type", k=sec))
            for k, x in v.items():
                if k not in rules:
                    return None, ("unknown_key", t("ib_key", k=str(k)[:40]))
                if not rules[k](x):
                    return None, ("bad_type", t("ib_type", k=k))
        xs = d.get("exceptions", {})
        if not isinstance(xs, dict):
            return None, ("bad_type", t("ib_type", k="exceptions"))
        for f, store in xs.items():
            if f not in _FEATS:
                return None, ("unknown_key", t("ib_key", k=str(f)[:40]))
            ok = isinstance(store, dict) and len(store) <= _EXC_LIMIT and all(
                isinstance(k, str) and 0 < len(k) <= 200 and isinstance(x, dict) and set(x) <= {"t", "ts"}
                and isinstance(x.get("t", ""), str) and type(x.get("ts", 0)) is int for k, x in store.items())
            if not ok:
                return None, ("bad_type", t("ib_type", k="exceptions." + f))
        if not sum(self._exp_n(d)):
            return None, ("nothing", t("ib_none"))
        return d, None

    def _import(self, *a):
        try:
            raw = self._j.clip_get()
        except Exception as e:
            raw = None
            self._log("WARN", f"clipboard read failed: {type(e).__name__}", mod="IMPORT", force=True)
        d, bad = self._imp_check(raw)
        if bad:
            self._log("WARN", f"settings import rejected v{__version__}: {bad[0]} (input_len={len(raw or '')})",
                      mod="IMPORT", force=True)
            run_on_ui_thread(lambda: self._show_alert(self._t("imp"), self._t("imp_bad", why=bad[1]),
                                                      [("pos", self._t("ok"), lambda: None)]))
            return
        n = self._exp_n(d)
        msg = self._t("imp_q", n=sum(n), v=d["version"], a=n[0], b=n[1], c=n[2])

        def no():
            self._log("INFO", f"settings import cancelled by user (keys={sum(n)})", mod="IMPORT", force=True)
        run_on_ui_thread(lambda: self._show_alert(self._t("imp"), msg, [("neg", self._t("cancel"), no),
                                                                      ("pos", self._t("imp_go"), lambda: self._imp_apply(d))]))

    def _imp_apply(self, d):
        """确认后才写：插件设置 → 例外 → 客户端储存设置（同 _km_sync / _cap_set 用的 _Java.km_set / set_cache_limit），
        最后按插件规则再对齐一次客户端（_km_sync / _cap_after，只会调大），刷新存储页和设置页。"""
        n, ch = self._exp_n(d), 0
        try:
            for k, v in d.get("settings", {}).items():
                if self.get_setting(k, None) != v:
                    ch += 1
                self.set_setting(k, v)
                if not isinstance(v, bool):
                    self._last_inputs[k] = v
            for f, store in d.get("exceptions", {}).items():
                self._x[f] = _ld_exc(store)[0]
                self.set_setting(_XKEY[f], dict(self._x[f]))
            accs, cl = self._j.accounts(), d.get("client", {})
            for t in range(4):
                v = cl.get(f"keep_media_type_{t}")
                if v is not None and v != self._j.km_get(accs, t):
                    self._km_self = True
                    try:
                        self._j.km_set(accs, t, v)
                    finally:
                        self._km_self = False
                    ch += 1
            v = cl.get("cache_limit")
            if v is not None and v != self._j.cache_limit():
                self._j.set_cache_limit(v)
                ch += 1
            self._memo = None
            for k in _KINDS:
                self._km_sync(k)
            self._cap_after()
        except Exception as e:
            self._log("ERROR", f"settings import failed v{__version__}: {type(e).__name__} (keys={sum(n)})", mod="IMPORT", force=True)
            self._bulletin(self._t("imp_bad", why=type(e).__name__))
            return
        self._log("INFO", f"settings import ok v{__version__} (from v{d['version'][:20]}): keys={sum(n)} (plugin={n[0]} "
                          f"client={n[1]} exception_lists={n[2]}) changed={ch}", mod="IMPORT", force=True)
        self._bulletin(self._t("imp_ok", n=sum(n)))

    def _clear_logs(self, *args):
        with self._lock:
            n = len(self._logs)
            self._logs = []
            self._logs_dirty = False
        self._seen = {}
        self.set_setting(_LOG_KEY, [])
        self._set_log(_LOG_KEY, f"{n} lines", "0", "developer log cleared by user")
        self._ui_refresh("log_clear")
        self._bulletin(self._t("log_cleared"))

    # ============================================================ 设置页

    def create_settings(self):
        self._memo = {}
        self._memo_until = time.time() + 1.0
        self.__dict__.setdefault("_last_inputs", {})
        self._want_measure()
        return self._fix_rows(self._build_settings())

    def _fix_rows(self, items):
        """exteraless：带副标题的 Text 给随内容变化的 link_alias（副标题变了才重绘）；子页入口给只跟标题有关的固定 key。"""
        for it in items or []:
            try:
                sub = getattr(it, "subtext", None)
                if isinstance(it, Text) and sub and not getattr(it, "link_alias", None) and \
                        (self._exteraless or not getattr(it, "on_long_click", None)):
                    raw = f"{it.text}\0{sub}\0{getattr(it, 'icon', '')}\0{getattr(it, 'red', False)}"
                    it.link_alias = "r%08x" % (zlib.crc32(raw.encode("utf-8")) & 0xffffffff)
                f = getattr(it, "create_sub_fragment", None)
                if f is not None and isinstance(it, Text) and self._exteraless and not getattr(it, "key", None):
                    raw = f"{getattr(it, '_sk', it.text)}\0{getattr(it, 'icon', '')}"
                    it.key = "stg_sub_%08x" % (zlib.crc32(raw.encode("utf-8")) & 0xffffffff)
                if f is not None and not getattr(f, "_stg_fixed", False):
                    g = (lambda fn: (lambda: self._sub(fn)))(f)
                    g._stg_fixed = True
                    it.create_sub_fragment = g
            except Exception:
                pass
        return items

    def _sub(self, fn):
        self._memo = {}
        self._memo_until = time.time() + 1.0
        self._settings_t = time.time()
        return self._fix_rows(fn())

    def _ui_refresh(self, why="", from_switch=False):
        """合并 150ms 内的多次请求：重画打开着的插件设置窗口、重绑存储使用情况页的可见行，再让插件设置页重建
        （exteraless 拨开关后自己会重建，那一步跳过）。"""
        if self.__dict__.get("_ui_refresh_pending"):
            return
        self._ui_refresh_pending = True

        def go():
            self._ui_refresh_pending = False
            if not self._alive:
                return
            self._cca_refresh()
            if from_switch and self._exteraless:
                return
            try:
                self._ui_rev = self.__dict__.get("_ui_rev", 0) + 1
                self.set_setting("ui_rev", self._ui_rev, reload_settings=True)
            except Exception as e:
                self._err("ui_refresh", e, mod="SET")
        try:
            run_on_ui_thread(go, 150)
        except Exception:
            go()

    def _onoff(self, key, extra=""):
        t = self._t
        if not self._b(key, False):
            return t("off")
        return t("on") + (" · " + extra if extra else "")

    def _sub_text(self, text, sub, icon, fn, sk=None):
        it = Text(text=text, subtext=sub, icon=icon, create_sub_fragment=fn)
        if sk:
            it._sk = sk
        return it

    def _cap_sync_ui(self, *a):
        run_on_ui_thread(lambda: self._safe(self._cap_after))

    # ------------------------------------------------------------ 备用入口（存储页接不进去时）的各页

    def _f1_page(self):
        t = self._t
        return [Switch(key="f1_on", text=t("f1_on"), default=False, subtext=t("f1_on_sub"), icon=_ICON_MAIN,
                       on_change=self._switch_cb("f1_on", post=self._cap_sync_ui)),
                self._num_input("f1_mb", t("f1_mb"), t("f1_mb_sub", now=_fmt_b(self._usage_total()) if self._usage else "?"),
                                post=self._cap_sync_ui),
                Divider(text=t("f1_intro"))]

    def _f3_page(self):
        """自定义时长平时在客户端那 4 行的弹出菜单里设（「自定义…」）；备用入口里是 4 个输入框。"""
        t = self._t
        items = [Header(text=t("h_durs"))]
        for k in _KINDS:
            key = "f3_" + k
            sec = self._dur(k)
            self._last_inputs.setdefault(key, self._s(key, self._DUR_DEF[k]))
            items.append(Input(key=key, text=t("k_" + k), default=self._DUR_DEF[k],
                               subtext=t("f3_sub", cur=self._dur_txt(sec) if sec else t("f3_none")), icon=_KIND_IC[k],
                               on_change=self._input_cb(key, _parse_dur, lambda v: f"{v}s",
                                                        post=(lambda kk: lambda v: run_on_ui_thread(
                                                            lambda: self._safe(self._km_sync, kk)))(k))))
        return items + [Divider(text=t("f3_fmt")), Divider(text=t("f3_intro"))]

    def _dur_txt(self, sec):
        if not sec:
            return self._t("dur_off")
        if sec % 86400 == 0:
            return self._t("dur_d", n=sec // 86400)
        return self._t("dur_h", n=sec // 3600)

    def _f4_page(self):
        t = self._t
        u = self._usage or {}
        free = u.get("free", -1)
        return [Switch(key="t_start", text=t("t_start"), default=True, subtext=t("t_start_sub"), icon="msg_recent",
                       on_change=self._switch_cb("t_start")),
                Switch(key="t_int", text=t("t_int"), default=True, subtext=t("t_int_sub", n=self._num("t_min")),
                       icon="msg_recent", on_change=self._switch_cb("t_int")),
                self._num_input("t_min", t("t_min"), None),
                Switch(key="t_low", text=t("t_low"), default=True,
                       subtext=t("t_low_sub", n=self._num("t_gb"), free=_fmt_b(free) if free >= 0 else "?"),
                       icon="msg_warning", on_change=self._switch_cb("t_low")),
                self._num_input("t_gb", t("t_gb"), None),
                Divider(text=t("safety"))]

    def _f5_page(self):
        t = self._t
        return [Switch(key="f5_on", text=t("f5_on"), default=False, subtext=t("f5_on_sub"), icon="msg_download",
                       on_change=self._switch_cb("f5_on")),
                Divider(), Header(text=t("h_recent")),
                self._num_input("f5_days", t("f5_days"), None),
                self._num_input("f5_count", t("f5_count"), None),
                Divider(), Header(text=t("h_dling")),
                Switch(key="f5_stuck", text=t("f5_stuck"), default=True, subtext=t("f5_stuck_sub"), icon="msg_clear",
                       on_change=self._switch_cb("f5_stuck")),
                Divider(text=t("f5_intro"))]

    def _f6_where(self):
        t = self._t
        si = self._save_info or {}
        if si.get("why"):
            why = si["why"]
            where = t("f6_refused", why=t("why_" + why) if ("why_" + why) in _T else why)
            if si.get("name"):
                where += " · " + si["name"] + " (" + t("src_" + si.get("src", "default")) + ")"
        elif si.get("root"):
            where = t("f6_where", path=si["root"].split("/0/", 1)[-1], src=t("src_" + si.get("src", "default")))
            if not si.get("exists"):
                where += " · " + t("f6_missing")
            elif si.get("total") is not None:
                where += " · " + _fmt_b(si.get("total", 0))
        else:
            where = t("f6_where_unknown")
        return where

    def _f6_page(self, full=True):
        """full=False：插件设置页里的「保存文件夹：文件类型」（开关 / 大小 / 天数在存储页的弹出菜单里）。"""
        t = self._t
        items = [Switch(key="f6_on", text=t("f6_on"), default=False, subtext=t("f6_on_sub"), icon="msg_folders",
                        on_change=self._switch_cb("f6_on")), Divider(text=self._f6_where())] if full else []
        items += [Header(text=t("h_types"))]
        ic = {"video": "msg_video", "image": "msg_photos", "apk": "msg_download", "audio": "msg_media", "doc": "msg_filehq",
              "other": "msg_list"}
        for ty in _SAVE_TYPES:
            items.append(Switch(key="f6_t_" + ty, text=t("st_" + ty), default=True, icon=ic[ty],
                                on_change=self._switch_cb("f6_t_" + ty)))
        return items + [Divider(text=t("f6_intro"))]

    def _hub_page(self):
        """备用入口（存储使用情况页、弹出菜单「自定义…」或滑块「自定义」档接不进去时）：全部储存设置都在这里，清理照常进行。"""
        t = self._t
        f3 = " / ".join(f"{t('k_' + k)} {self._dur_txt(self._dur(k))}" for k in _KINDS if self._dur(k)) or t("off")
        return [Header(text=t("h_rules_main")),
                self._sub_text(t("f3"), f3, "msg_autodelete", self._f3_page, sk="f3"),
                self._sub_text(t("r_f1"), self._onoff("f1_on", f"{self._num('f1_mb')} MB"), _ICON_MAIN, self._f1_page, sk="f1"),
                self._sub_text(t("f4"), self._f4_short(), "msg_recent", self._f4_page, sk="f4"),
                self._sub_text(t("f5"), self._onoff("f5_on"), "msg_download", self._f5_page, sk="f5"),
                self._sub_text(t("f6"), self._onoff("f6_on"), "msg_folders", self._f6_page, sk="f6"),
                Divider(text=t("safety"))]

    def _integ_why(self):
        bad = [p for p in ("rows", "popup", "slider") if self._hk_state.get(p) != "on"]
        why = " / ".join(self._hk_why.get(p) or f"{p}:{self._hk_state.get(p, '-')}" for p in bad)
        if "ermission" in why:
            return self._t("why_perm")
        return self._t("why_hook", m=why[:90])

    def _integ_ok(self):
        return not self._no_max and all(self._hk_state.get(p) == "on" for p in ("rows", "popup", "slider"))

    def _recs_page(self):
        t = self._t
        return [Divider(text=t("rec_intro"))] + [
            self._sub_text(t(f), t("rec_count", n=len(self._recs(f))), "msg_list", (lambda ff: lambda: self._rec_page(ff))(f),
                           sk="r_" + f) for f in _FEATS]

    def _xs_page(self):
        t = self._t
        fs = ["f5", "f6"] + [f for f in _CACHE_FEATS if self._x.get(f)]
        return [Divider(text=t("x_intro_main"))] + [
            self._sub_text(t(f) + (" · " + t("x_old") if f in _CACHE_FEATS else ""), t("x_count", n=len(self._x[f])), "msg_block",
                           (lambda ff: lambda: self._x_page(ff))(f), sk="x_" + f) for f in fs]

    def _build_settings(self):
        """插件自己的设置页：界面语言、存储页入口、清理记录、例外、开发者日志；储存设置在客户端「存储使用情况」页。
        接不进存储页（或弹出菜单 / 滑块）时多一行提示和备用入口。"""
        t = self._t
        items = [Header(text=t("h_general")),
                 Text(text=t("hint_row"), subtext=t("hint_sub"), icon=_ICON_MAIN, on_click=self._open_cca),
                 Text(text=t("exp"), subtext=t("exp_sub"), icon="msg_copy", on_click=self._export),
                 Text(text=t("imp"), subtext=t("imp_sub"), icon="msg_download", on_click=self._import)]
        if not self._integ_ok():
            items += [Text(text=t("integ_off"), subtext=t("integ_off_sub", why=self._integ_why()), icon="msg_warning"),
                      self._sub_text(t("hub"), t("hub_sub"), "msg_settings", self._hub_page, sk="hub")]
        return items + [
            self._sub_text(t("rec_title"), t("rec_count", n=len(self._rec)), "msg_list", self._recs_page, sk="recs"),
            self._sub_text(t("x_title"), t("x_count", n=sum(len(x) for x in self._x.values())), "msg_block", self._xs_page, sk="xs"),
            Divider(),
            Header(text=t("h_log")),
            Switch(key="dev_log", text=t("log_on"), default=True, subtext=t("log_on_sub"), icon="msg_log",
                   on_change=self._switch_cb("dev_log", pre=lambda v: self._schedule_persist())),
            self._sub_text(t("log_view"), t("log_count", n=len(self._log_entries())), "msg_stats", self._log_items, sk="log"),
            Divider(text=t("footer")),
        ]

    def _log_items(self):
        t = self._t
        entries = self._log_entries()
        e = sum(1 for en in entries if self._head(en[0])[2] == "ERROR")
        w = sum(1 for en in entries if self._head(en[0])[2] == "WARN")
        items = [Header(text=t("lvl_all", n=len(entries), e=e, w=w) + f" · v{__version__}"),
                 Text(text=t("log_copy"), subtext=t("log_copy_sub"), icon="msg_copy", on_click=self._copy_report),
                 Text(text=t("log_clear"), red=True, icon="msg_delete", on_click=self._clear_logs)]
        if not self._b("dev_log", True):
            items.append(Divider(text=t("log_off_note")))
        items.append(Header(text=t("log_recent")))
        if not entries:
            items.append(Divider(text=t("log_empty")))
            return items
        icons = {"ERROR": "msg_report", "WARN": "msg_warning", "INFO": "msg_check", "DEBUG": "msg_log"}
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
