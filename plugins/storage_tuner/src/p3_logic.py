

# ---------------------------------------------------------------- 纯逻辑（不碰 Java，mock 测试直接调用）

def _fmt_b(n):
    n = float(max(0, n or 0))
    for u in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return f"{n:.0f} {u}" if u == "B" else f"{n:.1f} {u}"
        n /= 1024
    return f"{n:.1f} TB"


def _last_use(st):
    """同 Utilities.getLastUsageFileTime（jni.c）：atime 有效（> 316000000）用 atime，否则用 mtime。"""
    a = int(st.st_atime)
    return a if a > 316000000 else int(st.st_mtime)


def _cat_of(dt, name):
    """缓存分类：文档 / 文件目录里的 .mp3 .m4a 算音乐（同 CacheControlActivity.fillDialogsEntitiesRecursive）。"""
    if dt in (3, 5) and name.lower().endswith((".mp3", ".m4a")):
        return "music"
    return _DIR_CAT.get(dt, "other")


def _skip_name(name):
    n = name.lower()
    return n == ".nomedia" or n.endswith(_SKIP_SUFFIX)


def _save_type(name):
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    return _EXT_TYPE.get(ext, "other")


def _parse_int(v, lo, hi):
    """只收半角整数（全角数字、小数、单位都拒绝）；返回 int 或 None。"""
    s = str(v if v is not None else "").strip()
    if not _RE_INT.fullmatch(s):
        return None
    n = int(s)
    return n if lo <= n <= hi else None


def _parse_dur(v):
    """保留时长：'3' = 3 天，'12h' = 12 小时，'5d' = 5 天，'0' = 不限。返回秒数或 None（非法）。"""
    s = str(v if v is not None else "").strip()
    m = _RE_DUR.fullmatch(s)
    if not m:
        return None
    n, u = int(m.group(1)), m.group(2).lower()
    if n == 0:
        return 0
    if u == "h":
        return n * 3600 if n <= 87600 else None
    return n * 86400 if n <= 3650 else None


class _F:
    """一个文件：路径、大小、最近使用时间、mtime、分类（缓存分类或保存文件夹类型）、所在子文件夹。"""
    __slots__ = ("p", "s", "u", "m", "c", "g")

    def __init__(self, p, s, u, m, c, g=""):
        self.p, self.s, self.u, self.m, self.c, self.g = p, s, u, m, c, g


def _yield_every(state, n=_YIELD):
    state[0] += 1
    if state[0] % n == 0:
        _sleep(0.004)


def _scan_tree(root, cat_fn, out, reg, stop, cnt, grp=None, depth=0):
    """os.scandir 递归扫描：跳过 .nomedia、下载临时文件、drafts、已登记的其他目录（防止重复计）和符号链接。"""
    if depth > 12 or (stop is not None and stop()):
        return
    try:
        it = os.scandir(root)
    except Exception:
        return
    with it:
        for e in it:
            try:
                if e.is_symlink():
                    continue
                if e.is_dir(follow_symlinks=False):
                    if e.name in _SKIP_DIRS:
                        continue
                    rp = os.path.realpath(e.path)
                    if rp in reg:
                        continue
                    g = grp if grp is not None or depth > 0 else e.name
                    _scan_tree(e.path, cat_fn, out, reg, stop, cnt, g, depth + 1)
                    continue
                if _skip_name(e.name):
                    continue
                st = e.stat(follow_symlinks=False)
                out.append(_F(e.path, int(st.st_size), _last_use(st), int(st.st_mtime), cat_fn(e.name),
                              grp if grp is not None else ""))
                _yield_every(cnt)
            except Exception:
                continue


def _scan_cache(dirs, stop=None):
    """dirs: {媒体目录类型: 路径}（含 100/101 公共目录，只用来排除）。返回 ([_F], {分类: [字节, 个数]}, 扫过的目录)。"""
    reg, order = set(), []
    for t in _PUBLIC_DIRS:
        if dirs.get(t):
            reg.add(os.path.realpath(dirs[t]))
    pub = set(reg)
    for t in _DIR_TYPES:
        p = dirs.get(t)
        if not p:
            continue
        rp = os.path.realpath(p)
        if rp in reg:
            continue
        reg.add(rp)
        order.append((t, p))
    files, cnt = [], [0]
    for t, p in order:
        _scan_tree(p, (lambda dt: lambda name: _cat_of(dt, name))(t), files, reg - {os.path.realpath(p)} | pub, stop, cnt,
                   grp="", depth=0)
    use = {c: [0, 0] for c in _CATS}
    for f in files:
        u = use.setdefault(f.c, [0, 0])
        u[0] += f.s
        u[1] += 1
    return files, use, [p for _t, p in order]


def _plan_cache(files, cfg, now, prot, meta):
    """功能 1、3 的删除计划（0.2.4 去掉了分类上限）。cfg = {"f3": {kind: 秒} | None, "f1": (字节, {cat}) | None}
    prot(feat, f, m) -> 跳过原因或 None；meta([_F]) -> {path: (对话 key, 对话类型)}（分批、按需调用）。
    顺序：先按保留时长（3），再总上限（1）；总上限按前面删完之后的大小算。
    返回 ({feat: [_F]}, {feat: {原因: 个数}})。"""
    alive = {f.p: f for f in files}
    plan = {k: [] for k in _CACHE_FEATS}
    skip = {k: {} for k in _CACHE_FEATS}
    M = {}

    def note(feat, r):
        skip[feat][r] = skip[feat].get(r, 0) + 1

    def resolve(fs):
        need = [f for f in fs if f.p not in M]
        if need:
            got = meta(need) or {}
            for f in need:
                M[f.p] = got.get(f.p)

    lim = cfg.get("f3")
    if lim and any(lim.values()):
        mn = min(v for v in lim.values() if v)
        cand = sorted((f for f in files if f.u < now - mn), key=lambda f: f.u)
        for i in range(0, len(cand), _BATCH):
            chunk = cand[i:i + _BATCH]
            resolve(chunk)
            for f in chunk:
                m = M.get(f.p)
                kind = "story" if f.c == "story" else (m[1] if isinstance(m, tuple) else None)
                sec = lim.get(kind, 0) if kind else 0
                if not sec or f.u >= now - sec:
                    continue
                r = prot("f3", f, m)
                if r:
                    note("f3", r)
                    continue
                plan["f3"].append(f)
                alive.pop(f.p, None)

    def shrink(feat, pool, total, cap):
        fs = sorted(pool, key=lambda f: f.u)
        i = 0
        while total > cap and i < len(fs):
            chunk = fs[i:i + _BATCH]
            resolve(chunk)
            for f in chunk:
                if total <= cap:
                    break
                r = prot(feat, f, M.get(f.p))
                if r:
                    note(feat, r)
                    continue
                plan[feat].append(f)
                alive.pop(f.p, None)
                total -= f.s
            i += _BATCH
        return total

    tc = cfg.get("f1")
    if tc and tc[0] > 0:
        cap, cats = tc
        tot = sum(f.s for f in alive.values())
        if tot > cap:
            shrink("f1", [f for f in alive.values() if f.c in cats], tot, cap)
    return plan, skip


def _plan_dl(recent, downloading, cfg, now, state, exc, playing):
    """功能 5。recent: [{k, dk, idx, ts, size, path}]（idx 0 = 最新，同客户端列表顺序）；
    downloading: [{k, dk, prog}]；cfg = {days, count, stuck, sec}；state = {k: [首次, 进度, 最近变化]}。
    返回 (要移除的 recent, 要取消的 downloading, 新 state, {原因: 个数})。"""
    rm, cancel, skip, new = [], [], {}, {}
    days, count = cfg.get("days") or 0, cfg.get("count") or 0
    for it in recent:
        old = days and it["ts"] and it["ts"] < now - days * 86400
        over = count and it["idx"] >= count
        if not (old or over):
            continue
        if it["dk"] in exc:
            skip["exception"] = skip.get("exception", 0) + 1
            continue
        if it.get("path") and it["path"] in playing:
            skip["playing"] = skip.get("playing", 0) + 1
            continue
        rm.append(it)
    for it in downloading:
        st = state.get(it["k"])
        p = it.get("prog")
        if not isinstance(st, list) or len(st) != 3:
            st = [now, p, now]
        elif p != st[1]:
            st = [st[0], p, now]
        new[it["k"]] = st
        if cfg.get("stuck") and cfg.get("sec") and now - st[2] >= cfg["sec"]:
            if it["dk"] in exc:
                skip["exception"] = skip.get("exception", 0) + 1
                continue
            cancel.append(it)
    return rm, cancel, new, skip


def _plan_save(files, cfg, now, exc, playing):
    """功能 6。files: [_F]（c = 文件类型，g = 子文件夹，"" = 文件夹本身）；cfg = {types}。"""
    total = sum(f.s for f in files)
    out, skip = [], {}
    elig = []
    for f in files:
        if f.c not in cfg["types"]:
            continue
        if f.g in exc:
            skip["exception"] = skip.get("exception", 0) + 1
            continue
        if now - f.m < _FRESH_SEC:
            skip["fresh"] = skip.get("fresh", 0) + 1
            continue
        if f.p in playing:
            skip["playing"] = skip.get("playing", 0) + 1
            continue
        elig.append(f)
    out = sorted(elig, key=lambda f: f.m)   # 0.2.12：开着就在清理时机全部删除（仍跳过例外、5 分钟内写入、播放中）
    return out, skip


def _name_ok(name):
    """保存文件夹名（相对 Download 的路径）：非空、不以 / 开头、每一层都非空且不是 . / ..、不含 \\0 和反斜杠、最长 120。"""
    if not isinstance(name, str) or not name or len(name) > 120 or name.startswith("/") or "\0" in name or "\\" in name:
        return False
    return all(c not in ("", ".", "..") and c.strip() == c for c in name.split("/"))


def _real_in(rp, root_real):
    return rp != root_real and rp.startswith(root_real.rstrip("/") + "/")


def _check_save_root(base, name, ayu="", cache=()):
    """功能 6 的根目录：只能是 Download/<name>（真实路径在 Download 里面、不是 Download 本身），
    路径上任何一层都不能是符号链接，不能是 / 落在「Saved Attachments」或客户端缓存目录里，且必须已存在。
    返回 (root, 真实路径, None) 或 ("", "", 拒绝原因)。"""
    if not base or not base.startswith("/") or not os.path.isdir(base):
        return "", "", "no_base"
    if not _name_ok(name):
        return "", "", "invalid"
    comps = name.split("/")
    if _AYU_DIR in comps:
        return "", "", "ayu"
    root, cur = os.path.join(base, *comps), base
    for c in comps:
        cur = os.path.join(cur, c)
        if os.path.islink(cur):
            return "", "", "symlink"
    if not os.path.isdir(root):
        return "", "", "missing"
    br, rr = os.path.realpath(base), os.path.realpath(root)
    if not _real_in(rr, br):
        return "", "", "outside"
    if ayu:
        ar = os.path.realpath(ayu)
        if rr == ar or _real_in(rr, ar):
            return "", "", "ayu"
    for p in cache or ():
        if p:
            pr = os.path.realpath(p)
            if rr == pr or _real_in(rr, pr) or _real_in(pr, rr):
                return "", "", "cache"
    return root, rr, None


def _guard_fn(roots_real, excl_real=()):
    """删除前最后一道检查（删除时再查一次，防止扫描后被换成符号链接）：
    不是符号链接、是普通文件、真实路径在 roots_real 之一里面、不在 excl_real 任何一个里面。返回拒绝原因或 None。"""
    roots = [r for r in roots_real if r]
    excl = [e for e in excl_real if e]

    def guard(p):
        try:
            st = os.lstat(p)
        except FileNotFoundError:
            return "gone"
        except Exception:
            return "stat"
        if _st.S_ISLNK(st.st_mode):
            return "symlink"
        if not _st.S_ISREG(st.st_mode):
            return "not_file"
        rp = os.path.realpath(p)
        if not any(_real_in(rp, r) for r in roots):
            return "outside"
        if any(rp == e or _real_in(rp, e) for e in excl):
            return "excluded"
        return None
    return guard


def _delete(files, stop=None, guard=None):
    """逐个删除；guard(path) 返回原因时不删（记入 refused）。返回 (成功的 [_F], 失败的 [(_F, 原因)], {拒绝原因: 个数})。"""
    ok, bad, cnt, refused = [], [], [0], {}
    for f in files:
        if stop is not None and stop():
            break
        if guard is not None:
            r = guard(f.p)
            if r == "gone":
                continue
            if r:
                refused[r] = refused.get(r, 0) + 1
                continue
        try:
            os.remove(f.p)
            ok.append(f)
        except FileNotFoundError:
            continue
        except Exception as e:
            bad.append((f, getattr(e, "errno", None) or type(e).__name__))
        _yield_every(cnt, 100)
    return ok, bad, refused


# ---------------------------------------------------------------- 0.2.0：和客户端自己的设置对齐（纯逻辑）

_INT_MAX = 2147483647


def _km_pick(sec, opts):
    """自定义保留时长 sec（秒）→ 客户端该行应设成的值：opts = [(客户端值, 秒数 | None=永久)]，按时长从短到长。
    选「不比自定义更早删除」的最短一个（秒数 >= sec），都不够就选永久。"""
    for v, s in opts:
        if s is None or s >= sec:
            return v
    return opts[-1][0]


def _cap_opts(total_dev):
    """同 CacheControlActivity 的缓存上限滑块（单位 GB，_INT_MAX = 不限）。"""
    gb = int(max(0, total_dev or 0) // 1024 // 1024) / 1000.0
    out = []
    if gb <= 17:
        out.append(2)
    if gb > 5:
        out.append(5)
    if gb > 16:
        out.append(16)
    if gb > 32:
        out.append(32)
    out.append(_INT_MAX)
    return out


def _cap_bytes(v):
    """客户端 cache_limit → 字节（AutoDeleteMediaTask：1 = 300 MB，其余 GB × 1000 MB）；不限返回 None。"""
    if v is None or v >= _INT_MAX:
        return None
    return 300 << 20 if v == 1 else int(v) * 1000 * (1 << 20)


def _cap_pick(cap_b, total_dev):
    """自定义上限 cap_b（字节）→ 滑块上不小于它的最小一档；没有就「不限」。"""
    for v in _cap_opts(total_dev):
        b = _cap_bytes(v)
        if b is None or b >= cap_b:
            return v
    return _INT_MAX


def _parse_km(raw, unit):
    """自定义时长输入框：半角整数 + 单位（h / d）→ 存储值（"6h" / "3d"）或 None。"""
    n = _parse_int(raw, 1, 87600 if unit == "h" else 3650)
    return None if n is None else f"{n}{unit}"
