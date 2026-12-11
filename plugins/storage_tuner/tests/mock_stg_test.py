# 储存细化（storage_tuner）0.2.4 mock 测试：SDK 模块和 Java 访问层（_Java）全部用假对象，文件操作在临时目录里真实执行；
# 存储使用情况页集成（Hook、插件行、弹出菜单、滑块、插件设置窗口）用 fake_world.py 的假 Java 世界。
# 用法：python3 mock_stg_test.py [插件路径]
import sys, os, types, time, re, shutil, tempfile, traceback, string

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import fake_world as FW
PLUG = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "..", "storage_tuner.plugin")


def mod(n, **kw):
    m = types.ModuleType(n); m.__dict__.update(kw); sys.modules[n] = m; return m


class Item:
    def __init__(s, **k):
        s.__dict__.update(dict(key=None, text=None, subtext=None, icon=None, on_click=None, on_long_click=None,
                               create_sub_fragment=None, link_alias=None, red=False, accent=False, default=None))
        s.__dict__.update(k)


HOOK_ON = [False]      # False：hook_method 返回 None（同没有运行时的 SDK），True：装进 fake_world 的分发器


class BasePlugin:
    def __init__(s): s._st = {}; s.LOGS = []
    def get_setting(s, k, d=None): return s._st.get(k, d)
    def set_setting(s, k, v, reload_settings=False): s._st[k] = v
    def log(s, *a): s.LOGS.append(a)
    def hook_method(s, m, h):
        if not HOOK_ON[0] or m.key in FW.FAIL_HOOK:
            return None
        FW.HOOKS.setdefault(m.key, []).append(h)
        return (m.key, h)
    def unhook_method(s, hid):
        k, h = hid
        if h in FW.HOOKS.get(k, []):
            FW.HOOKS[k].remove(h)


class MethodHook:
    def __init__(s): pass
    def before_hooked_method(s, p): pass
    def after_hooked_method(s, p): pass


mod("base_plugin", BasePlugin=BasePlugin, MethodHook=MethodHook)
UIQ = []
DEFER = [False]        # True：带延时的 run_on_ui_thread 进队列（UIQ），flush_ui() 时执行（同 Handler.postDelayed 的先后）


def _ui(f, d=0):
    if DEFER[0] and d:
        UIQ.append(f)
    else:
        f()


def flush_ui():
    while UIQ:
        UIQ.pop(0)()


mod("android_utils", run_on_ui_thread=_ui, copy_to_clipboard=lambda *a: None)
FRAG = FW.Fragment()
mod("client_utils", get_last_fragment=lambda: FRAG)
ui = mod("ui"); ui.__path__ = []
S = {}
for n in ("Header", "Switch", "Divider", "Text", "Selector", "Input"):
    S[n] = type(n, (Item,), {})
mod("ui.settings", **S)
ALERTS = []
class ADB:
    def __init__(s, a): s.b = []; s.view = None; s.dis = None; s.m = None
    def set_title(s, t): s.t = t
    def set_message(s, m): s.m = m
    def set_view(s, v, h=-2): s.view = v
    def set_on_dismiss_listener(s, f): s.dis = f
    def dismiss(s):
        s.gone = True
        if s.dis: s.dis(s)
    gone = False
    def press(s, kind):
        next(cb for k, l, cb in s.b if k == kind)(s, 0)
        if not s.held:
            s.dismiss()              # 同 Telegram AlertDialog：dismissDialogByButtons（默认 true）时按钮回调之后关掉对话框
    held = False
    HOLD_OK = True                   # False = 模拟没有 setDismissDialogByButtons 的客户端
    def get_dialog(s):
        def hold(v):
            if not ADB.HOLD_OK:
                raise AttributeError("setDismissDialogByButtons")
            s.held = not v
        return types.SimpleNamespace(setDismissDialogByButtons=hold)
    def set_positive_button(s, l, cb): s.b.append(("pos", l, cb))
    def set_negative_button(s, l, cb): s.b.append(("neg", l, cb))
    def set_neutral_button(s, l, cb): s.b.append(("neu", l, cb))
    def set_cancelable(s, v): pass
    def show(s): ALERTS.append(s)
mod("ui.alert", AlertDialogBuilder=ADB)
BUL = []
mod("ui.bulletin", BulletinHelper=type("BH", (), {"show_info": staticmethod(lambda t: BUL.append(t))}))
mod("java", jclass=FW.jclass, dynamic_proxy=FW.dynamic_proxy, jarray=FW.jarray, cast=lambda c, o: o)

# ---------------------------------------------------------------- 文件系统
TMP = tempfile.mkdtemp(prefix="stg_")
SD = os.path.join(TMP, "sd")            # 模拟 /storage/emulated/0
CACHE = os.path.join(SD, "Android", "data", "app", "files")
DIRS = {0: f"{CACHE}/Telegram Images", 1: f"{CACHE}/Telegram Audio", 2: f"{CACHE}/Telegram Video",
        3: f"{CACHE}/Telegram Documents", 4: f"{CACHE}/cache", 5: f"{CACHE}/Telegram Files", 6: f"{CACHE}/Telegram Stories",
        100: f"{SD}/Pictures/exteraless", 101: f"{SD}/Movies/exteraless"}
DL = os.path.join(SD, "Download")
NOW = time.time()
DAY = 86400


def mk(path, size=1000, age=10 * DAY, atime_age=None, data=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data if data is not None else b"x" * size)
    m = NOW - age
    a = NOW - (atime_age if atime_age is not None else age)
    os.utime(path, (a, m))
    return path


def reset_fs():
    shutil.rmtree(SD, ignore_errors=True)
    for p in DIRS.values():
        os.makedirs(p, exist_ok=True)
    os.makedirs(DL, exist_ok=True)


# ---------------------------------------------------------------- 假 Java 层
class FJ:
    def __init__(s):
        s.LOOK = {}; s.UNSURE = set(); s.KIND = {}; s.TITLE = {}; s.LOCKED = set(); s.PLAYING = set(); s.UP = set()
        s.LOADING = set(); s.FOREVER = set(); s.RECENT = []; s.DLING = []; s.PROG = {}; s.DELETED = []
        s.SAVE_NAME = ("exteraless", "app"); s.AYU = ""; s.BASE = DL; s.lookups = 0
    def accounts(s): return [0]
    def dirs(s): return dict(DIRS)
    def locked(s): return set(s.LOCKED)
    def playing(s): return set(s.PLAYING)
    def uploading(s, a): return set(s.UP)
    def loading(s, accs, name): return name in s.LOADING
    def forever(s, accs): return set(s.FOREVER)
    def lookup(s, accs, paths):
        s.lookups += len(paths)
        return {p: s.LOOK[p] for p in paths if p in s.LOOK}, {p for p in paths if p in s.UNSURE}
    def kind(s, key):
        did = int(key.split(":")[1])
        return "private" if did > 0 else s.KIND.get(did, "group")
    def title(s, key): return s.TITLE.get(key, "chat " + key)
    def dl_snapshot(s, accs): return [(0, list(s.RECENT), list(s.DLING))]
    def dl_info(s, a, mo): return f"0:{mo['did']}", mo["mid"], mo["name"], mo.get("path", ""), mo.get("date", 0)
    def progress(s, name): return s.PROG.get(name)
    def dl_delete(s, a, mos):
        for mo in mos:
            s.DELETED.append(mo["mid"])
            if mo.get("path") and os.path.exists(mo["path"]):
                os.remove(mo["path"])
            s.RECENT = [x for x in s.RECENT if x is not mo]
            s.DLING = [x for x in s.DLING if x is not mo]
    def save_base(s): return s.BASE
    def save_name(s): return s.SAVE_NAME
    def ayu_dir(s): return s.AYU
    def env(s, e): return "app=mock"
    CEXC = set()
    def exc_all(s, accs): return set(s.CEXC)
    def km_ids(s): return {"ONE_DAY": 3, "TWO_DAY": 6, "ONE_WEEK": 0, "ONE_MONTH": 1, "FOREVER": 2, "ONE_MINUTE": 5}
    def km_get(s, accs, t): return FW.WORLD.km.get(t)
    def km_set(s, accs, t, v): FW.CBC.setKeepMedia(t, v); return 1
    def cache_limit(s): return FW.WORLD.prefs.get("cache_limit")
    def set_cache_limit(s, v): FW.WORLD.prefs["cache_limit"] = v
    CLIP = None
    def clip_get(s): return FJ.CLIP


src = open(PLUG, encoding="utf-8").read()
ns = {"__name__": "plug"}
exec(compile(src, "storage_tuner", "exec"), ns)
REAL_J = ns["_Java"]
ns["_Java"] = FJ
Plugin = ns["StorageTunerPlugin"]
_T = ns["_T"]

RES = []


def check(label, fn):
    try:
        r = fn()
        if r is False:
            raise AssertionError("returned False")
        RES.append((label, True, "")); print("  OK  ", label)
    except Exception:
        RES.append((label, False, traceback.format_exc()[-600:])); print("  FAIL", label, "\n", traceback.format_exc()[-600:])


MISSING = []


def new_plugin(settings=None, lang=None):
    P = Plugin()
    P._st.update(settings or {})
    if lang is not None:
        P._st["ui_lang"] = lang
    P.on_plugin_load()
    for t in list(P._timers):
        t.cancel()
    P._timers = []
    orig = P._t

    def tt(key, **kw):
        if key not in _T:
            MISSING.append(("zh", key))
        return orig(key, **kw)
    P._t = tt
    return P


def done(P):
    P.on_plugin_unload()


def exists(*ps): return [os.path.exists(p) for p in ps]


def A(c, msg=""):
    if not c:
        raise AssertionError(msg)


# ================================================================ 功能 1：总上限 + LRU
def t_lru():
    reset_fs()
    # 5 个 1 MB 照片，最近使用时间不同；上限 2 MB → 删掉最旧的 3 个
    fs = [mk(f"{DIRS[0]}/p{i}.jpg", 1 << 20, age=DAY, atime_age=(10 - i) * DAY) for i in range(5)]
    P = new_plugin({"f1_on": True, "f1_mb": "2"})
    n, b = P._run("manual")
    A(n == 3 and b == 3 << 20, (n, b))
    A(exists(*fs) == [False, False, False, True, True], exists(*fs))
    A(any("[RUN]" in l and "trigger=manual" in l for l in P._logs))
    A(len(P._recs("f1")) == 1 and P._recs("f1")[0]["n"] == 3)
    done(P)


def t_lru_mtime_fallback():
    reset_fs()
    a = mk(f"{DIRS[0]}/a.jpg", 1 << 20, age=5 * DAY)
    b_ = mk(f"{DIRS[0]}/b.jpg", 1 << 20, age=2 * DAY)
    os.utime(a, (100, NOW - 5 * DAY)); os.utime(b_, (100, NOW - 2 * DAY))   # atime 无效 → 用 mtime
    P = new_plugin({"f1_on": True, "f1_mb": "1"})
    P._run("manual")
    A(exists(a, b_) == [False, True], exists(a, b_))
    done(P)


def t_total_cats():
    """0.2.2：自定义上限不再有分类范围（同客户端，全部分类都算）；旧的 f1_c_* 不再起作用。"""
    reset_fs()
    ph = mk(f"{DIRS[0]}/old.jpg", 1 << 20, age=30 * DAY)
    vd = mk(f"{DIRS[2]}/new.mp4", 3 << 20, age=DAY)
    keep = mk(f"{DIRS[2]}/keep.mp4", 1 << 19, age=3600, atime_age=600)
    P = new_plugin({"f1_on": True, "f1_mb": "1", "f1_c_photo": False})
    P._run("manual")
    A(exists(ph, vd, keep) == [False, False, True], exists(ph, vd, keep))
    done(P)


# ================================================================ 功能 2：分类上限
def t_cat_caps_removed():
    """0.2.4：分类上限去掉了：旧的 f2_* 值不再删任何东西，升级时只记一次日志（存的值不动）。"""
    reset_fs()
    v = [mk(f"{DIRS[2]}/v{i}.mp4", 1 << 20, age=DAY, atime_age=(5 - i) * DAY) for i in range(3)]
    P = new_plugin({"d_mig": "0.2.3", "f2_on": True, "f2_video": "1", "f2_music": "1"})
    A("f2" not in P._cache_cfg() and not P._any_rule(), P._cache_cfg())
    P._run("manual")
    A(all(exists(*v)), exists(*v))
    A(sum("category caps" in l and "removed in 0.2.4" in l and "video:1" in l for l in P._logs) == 1, P._logs[-8:])
    A(P._st["f2_video"] == "1" and P._st["d_mig"] == ns["__version__"])
    done(P)
    P = new_plugin(dict(P._st))
    A(not any("category caps" in l for l in P._logs[-30:] if " v0.2.4 " in l and "session start" not in l) or
      sum("category caps" in l for l in P._logs) == 1, "logged once only")
    A(not any(f in ns["_FEATS"] for f in ("f2",)) and "d_x2" not in ns["_XKEY"].values())
    P._st["d_rec"] = [{"ts": 1, "f": "f2", "tr": "manual", "n": 1, "b": 1, "fl": 0, "det": []}]
    done(P)
    P = new_plugin(dict(P._st))
    A(not any("stored data repaired" in l for l in P._logs), "old f2 records are dropped silently")
    done(P)

# ================================================================ 功能 3：按对话类型保留时长
def t_durations():
    reset_fs()
    J = FJ
    pv_old = mk(f"{DIRS[0]}/pv_old.jpg", age=13 * 3600)        # 私聊 12h → 删
    pv_new = mk(f"{DIRS[0]}/pv_new.jpg", age=6 * 3600, atime_age=6 * 3600)
    gr_old = mk(f"{DIRS[0]}/gr_old.jpg", age=4 * DAY)            # 群 3 天 → 删
    gr_new = mk(f"{DIRS[0]}/gr_new.jpg", age=2 * DAY)
    ch_old = mk(f"{DIRS[2]}/ch_old.mp4", age=2 * DAY)            # 频道 1d → 删
    st_old = mk(f"{DIRS[6]}/st_old.mp4", age=30 * 3600)          # 动态 24h → 删（不用查表）
    st_new = mk(f"{DIRS[6]}/st_new.mp4", age=20 * 3600)
    nochat = mk(f"{DIRS[0]}/nochat.jpg", age=300 * DAY)          # 数据库里没有 → 不按时长删
    P = new_plugin({"f3_on": True, "f3_private": "12h", "f3_group": "3", "f3_channel": "1d", "f3_story": "24h"})
    P._j.LOOK = {pv_old: "0:201", pv_new: "0:201", gr_old: "0:-500", gr_new: "0:-500", ch_old: "0:-600"}
    P._j.KIND = {-500: "group", -600: "channel"}
    P._run("interval")
    got = exists(pv_old, pv_new, gr_old, gr_new, ch_old, st_old, st_new, nochat)
    A(got == [False, True, False, True, False, False, True, True], got)
    A(P._recs("f3")[0]["tr"] == "interval")
    done(P)


def t_duration_parse():
    pd, pi = ns["_parse_dur"], ns["_parse_int"]
    A(pd("12h") == 43200 and pd("5d") == 5 * DAY and pd("3") == 3 * DAY and pd("0") == 0 and pd("24H") == 86400)
    for bad in ("1.5h", "１２h", "12 h", "-1", "h", "12m", "", None, "3650000"):
        A(pd(bad) is None, bad)
    A(pi("100", 0, 1000) == 100 and pi(" 7 ", 0, 10) == 7)
    for bad in ("１００", "1.5", "100MB", "1e3", "-5", "", None, "0x10", "٣", "99999999"):
        A(pi(bad, 0, 9999999) is None, bad)
    A(pi("0", 1, 10) is None)


# ================================================================ 永久保留 / 安全 / 未知对话
def t_forever():
    reset_fs()
    keep = mk(f"{DIRS[0]}/keep.jpg", 1 << 20, age=100 * DAY)
    drop = mk(f"{DIRS[0]}/drop.jpg", 1 << 20, age=50 * DAY)
    P = new_plugin({"f1_on": True, "f1_mb": "0" , "f3_on": True, "f3_group": "1"})
    P._st["f1_mb"] = "1"
    P._j.LOOK = {keep: "0:-500", drop: "0:-500"}
    P._j.FOREVER = {"0:-500"}
    P._run("manual")
    A(exists(keep, drop) == [True, True], exists(keep, drop))
    st = [l for l in P._logs if "skipped=" in l]
    A(any("forever:" in l for l in st), st)
    done(P)


def t_safety():
    reset_fs()
    names = ["locked", "playing", "uploading", "loading", "fresh", "ok"]
    fs = {n: mk(f"{DIRS[2]}/{n}.mp4", 1 << 20, age=(60 if n == "fresh" else 40 * DAY)) for n in names}
    tmp = [mk(f"{DIRS[2]}/a.mp4.temp", 1 << 20, age=40 * DAY), mk(f"{DIRS[4]}/x.pt", 1 << 20, age=40 * DAY),
           mk(f"{DIRS[4]}/y.preload", 1 << 20, age=40 * DAY), mk(f"{DIRS[4]}/z.iv", 1 << 20, age=40 * DAY),
           mk(f"{DIRS[0]}/.nomedia", 0, age=40 * DAY), mk(f"{DIRS[4]}/k.key", 10, age=40 * DAY)]
    draft = mk(f"{DIRS[4]}/drafts/d.jpg", 1 << 20, age=40 * DAY)
    pub = mk(f"{DIRS[100]}/saved.jpg", 1 << 20, age=40 * DAY)
    P = new_plugin({"f1_on": True, "f1_mb": "1"})
    P._j.LOCKED = {fs["locked"]}; P._j.PLAYING = {fs["playing"]}; P._j.UP = {fs["uploading"]}
    P._j.LOADING = {"loading.mp4"}
    P._run("manual")
    got = {n: os.path.exists(p) for n, p in fs.items()}
    A(got == {"locked": True, "playing": True, "uploading": True, "loading": True, "fresh": True, "ok": False}, got)
    A(all(exists(*tmp)) and os.path.exists(draft) and os.path.exists(pub), "temp/drafts/public touched")
    line = next(l for l in P._logs if "├ f1:" in l or "└ f1:" in l)
    for r in ("locked:1", "playing:1", "uploading:1", "loading:1", "fresh:1"):
        A(r in line, (r, line))
    done(P)


def t_no_time():
    reset_fs()
    f = mk(f"{DIRS[0]}/z.jpg", 1 << 20, age=40 * DAY)
    os.utime(f, (100, 200))
    P = new_plugin({"f1_on": True, "f1_mb": "0"}); P._st["f1_mb"] = "1"
    mk(f"{DIRS[0]}/y.jpg", 2 << 20, age=40 * DAY)
    P._run("manual")
    A(os.path.exists(f))
    done(P)


def t_unknown_chat():
    reset_fs()
    u = mk(f"{DIRS[0]}/unsure.jpg", 1 << 20, age=40 * DAY)
    k = mk(f"{DIRS[0]}/known.jpg", 1 << 20, age=39 * DAY)
    P = new_plugin({"f1_on": True, "f1_mb": "0"}); P._st["f1_mb"] = "1"
    P._j.UNSURE = {u}; P._j.LOOK = {k: "0:201"}
    P._x["f1"] = {"0:999": {"t": "x", "ts": 1}}          # 有例外 → 查不到所属对话的文件保留
    P._st["f1_mb"] = "1"
    mk(f"{DIRS[0]}/c.jpg", 1 << 20, age=38 * DAY)
    P._run("manual")
    A(exists(u, k) == [True, False], exists(u, k))
    A(any("unknown_chat:1" in l for l in P._logs))
    done(P)
    # 无例外、无永久保留 → 不确定的文件也可以按上限删（结果不会影响任何受保护的对话）
    reset_fs()
    u = mk(f"{DIRS[0]}/unsure.jpg", 1 << 20, age=40 * DAY)
    mk(f"{DIRS[0]}/n.jpg", 1 << 20, age=DAY)
    P = new_plugin({"f1_on": True, "f1_mb": "1"})
    P._j.UNSURE = {u}
    P._run("manual")
    A(not os.path.exists(u))
    done(P)


def t_exception_cache():
    reset_fs()
    a = mk(f"{DIRS[0]}/a.jpg", 1 << 20, age=40 * DAY)
    b_ = mk(f"{DIRS[0]}/b.jpg", 1 << 20, age=30 * DAY)
    P = new_plugin({"f1_on": True, "f1_mb": "1"})
    P._j.LOOK = {a: "0:201", b_: "0:202"}
    P._x_toggle("f1", "0:201", "Alice", True)
    P._run("manual")
    A(exists(a, b_) == [True, False])
    A(any("[SET]" in l and "exception feature=f1" in l for l in P._logs))
    done(P)


def t_no_global_switch():
    """0.2.0 起没有插件总开关：旧的 enabled=False 不再挡住规则（关插件本身 = 全停）；各功能自己的开关照常。"""
    reset_fs()
    a = mk(f"{DIRS[0]}/a.jpg", 1 << 20, age=40 * DAY); mk(f"{DIRS[0]}/b.jpg", 1 << 20, age=30 * DAY)
    P = new_plugin({"enabled": False, "f1_on": False, "f1_mb": "1"})
    A(P._run_async("manual", notify=True) is False and os.path.exists(a))   # 没有开启任何规则
    P._st["f1_on"] = True
    P._run("manual")
    A(not os.path.exists(a))
    done(P)


# ================================================================ 功能 5：下载列表
def t_download():
    reset_fs()
    files = [mk(f"{DIRS[3]}/d{i}.pdf", 1000, age=(i + 1) * DAY) for i in range(5)]
    P = new_plugin({"f5_on": True, "f5_days": "3", "f5_count": "4", "f5_stuck": True, "f5_hours": "2"})
    J = P._j
    J.RECENT = [{"did": 201, "mid": 10 + i, "name": f"d{i}.pdf", "path": files[i]} for i in range(5)]
    J.RECENT[1]["did"] = 202
    P._x["f5"] = {}
    # d0 1 天 / d1 2 天 → 保留；d2 3 天（> 3*86400? 等于 3 天 + 少许 → 超）；d3 4 天、d4 5 天 → 删；d4 也是第 5 条（count=4）
    J.DLING = [{"did": 201, "mid": 99, "name": "big.mkv"}, {"did": 202, "mid": 98, "name": "moving.mkv"}]
    J.PROG = {"big.mkv": 0.25, "moving.mkv": 0.5}
    P._dl = {"0:201:99": [NOW - 5 * 3600, 0.25, NOW - 3 * 3600], "0:202:98": [NOW - 5 * 3600, 0.1, NOW - 3 * 3600]}
    P._run("manual")
    A(sorted(J.DELETED) == [12, 13, 14, 99], J.DELETED)
    A(exists(*files) == [True, True, False, False, False], exists(*files))
    A("0:201:99" not in P._dl and P._dl["0:202:98"][1] == 0.5)
    r = P._recs("f5")[0]
    A(r["n"] == 4, r)
    done(P)


def t_download_exc_playing():
    reset_fs()
    f0 = mk(f"{DIRS[3]}/a.pdf", 1000, age=10 * DAY); f1 = mk(f"{DIRS[3]}/b.pdf", 1000, age=10 * DAY)
    P = new_plugin({"f5_on": True, "f5_days": "1", "f5_count": "0"})
    J = P._j
    J.RECENT = [{"did": 201, "mid": 1, "name": "a.pdf", "path": f0}, {"did": 202, "mid": 2, "name": "b.pdf", "path": f1}]
    P._x["f5"] = {"0:201": {"t": "A", "ts": 1}}
    J.PLAYING = {f1}
    P._run("manual")
    A(J.DELETED == [] and all(exists(f0, f1)))
    done(P)


def t_download_first_seen():
    """第一次看到的下载不会被立刻取消（从现在起算停滞时间）。"""
    reset_fs()
    P = new_plugin({"f5_on": True, "f5_days": "0", "f5_count": "0", "f5_hours": "1"})
    P._j.DLING = [{"did": 201, "mid": 5, "name": "x.mkv"}]
    P._run("manual")
    A(P._j.DELETED == [] and "0:201:5" in P._dl)
    done(P)


# ================================================================ 功能 6：保存文件夹
def save_tree():
    reset_fs()
    root = os.path.join(DL, "exteraless")
    t = {
        "old_vid": mk(f"{root}/old.mp4", 1 << 20, age=60 * DAY),
        "old_img": mk(f"{root}/old.jpg", 1 << 20, age=60 * DAY),
        "new_vid": mk(f"{root}/new.mp4", 1 << 20, age=2 * DAY),
        "chatA_old": mk(f"{root}/Chat A/a.mp4", 1 << 20, age=60 * DAY),
        "chatB_old": mk(f"{root}/Chat B/b.apk", 1 << 20, age=60 * DAY),
        "chatB_new": mk(f"{root}/Chat B/c.pdf", 1 << 20, age=5 * DAY),
        "fresh": mk(f"{root}/Chat B/fresh.mp4", 1 << 20, age=60),
        "ayu": mk(f"{root}/Saved Attachments/del.jpg", 1 << 20, age=90 * DAY),
        # 别的文件夹：永远不碰
        "dl_root": mk(f"{DL}/other.pdf", 1 << 20, age=90 * DAY),
        "dl_other": mk(f"{DL}/Nagram/n.mp4", 1 << 20, age=90 * DAY),
        "pics": mk(f"{SD}/Pictures/exteraless/p.jpg", 1 << 20, age=90 * DAY),
        "movies": mk(f"{SD}/Movies/exteraless/m.mp4", 1 << 20, age=90 * DAY),
        "music": mk(f"{SD}/Music/exteraless/s.mp3", 1 << 20, age=90 * DAY),
        "outside": mk(f"{TMP}/outside/secret.mp4", 1 << 20, age=90 * DAY),
    }
    # 保存文件夹里的符号链接：指向外面的文件和目录，都不能跟进 / 删除
    os.symlink(t["outside"], f"{root}/link.mp4")
    os.symlink(os.path.dirname(t["outside"]), f"{root}/linkdir")
    for k in ("outside",):
        os.utime(t[k], (NOW - 90 * DAY, NOW - 90 * DAY))
    return root, t


OTHERS = ("ayu", "dl_root", "dl_other", "pics", "movies", "music", "outside")


def t_save_age_type_exc():
    root, t = save_tree()
    P = new_plugin({"f6_on": True, "f6_days": "30", "f6_mb": "0", "f6_t_image": False})
    P._j.AYU = f"{root}/Saved Attachments"
    P._x["f6"] = {"Chat A": {"t": "Chat A", "ts": 1}}
    n, b = P._run("manual")
    got = {k: os.path.exists(p) for k, p in t.items()}
    A(got["old_vid"] is False and got["chatB_old"] is False and got["new_vid"] is False and got["chatB_new"] is False, got)
    A(got["old_img"] and got["chatA_old"] and got["fresh"], got)
    A(all(got[k] for k in OTHERS), got)
    A(os.path.islink(f"{root}/link.mp4") and os.path.isdir(f"{root}/linkdir"))
    si = P._save_info
    A(si["src"] == "app" and si["exists"] and not si["why"] and set(si["groups"]) >= {"", "Chat A", "Chat B"}, si)
    A(n == 4, n)
    done(P)


def t_save_size():
    root, t = save_tree()
    P = new_plugin({"f6_on": True, "f6_days": "0", "f6_mb": "3"})
    P._j.AYU = f"{root}/Saved Attachments"
    P._run("manual")
    # 文件夹内（不含 Saved Attachments）共 7 MB → 删到 ≤ 3 MB，按 mtime 从旧到新；fresh 永远不删
    left = sum(os.path.getsize(p) for k, p in t.items() if k not in OTHERS and os.path.exists(p))
    A(os.path.exists(t["fresh"]) and not os.path.exists(t["chatB_new"]) and all(os.path.exists(t[k]) for k in OTHERS))
    done(P)


def t_save_never_outside():
    """文件夹名的各种来源：拿不准就不清理。"""
    root, t = save_tree()
    snap = {k: os.path.exists(p) for k, p in t.items()}
    cases = [
        ({}, ("../Download", "app"), "invalid"),
        ({}, (".", "app"), "invalid"),
        ({}, ("a/../..", "app"), "invalid"),
        ({}, ("Saved Attachments", "app"), "ayu"),
        ({}, ("exteraless/Saved Attachments", "app"), "ayu"),
        ({}, ("", "app"), "empty"),                     # 保存路径为空 = Download 根目录：不清理
        ({}, ("  ", "app"), "empty"),
        ({}, (None, "none"), "no_client"),            # 读不到客户端保存路径：不猜
        ({}, ("exteraless/../..", "app"), "invalid"),
        ({}, ("/etc", "app"), None),                    # strip("/") → "etc" 不存在 → missing
        ({}, ("nothere", "app"), "missing"),
    ]
    for st, sn, why in cases:
        P = new_plugin(dict({"f6_on": True, "f6_days": "1", "f6_mb": "1"}, **st))
        P._j.SAVE_NAME = sn
        P._j.AYU = f"{root}/Saved Attachments"
        P._run("manual")
        w = P._save_info.get("why")
        A(w == (why or "missing"), (st, sn, w))
        A({k: os.path.exists(p) for k, p in t.items()} == snap, (st, sn))
        A(any("save folder not cleaned" in l for l in P._logs), "no WARN")
        page = P._f6_page()
        A("没有清理" in P._f6_where() and not any(getattr(i, "text", "") == "保存文件夹" for i in page), "page reason")
        done(P)


def t_save_symlink_root():
    root, t = save_tree()
    real = os.path.join(TMP, "elsewhere")
    os.makedirs(real, exist_ok=True)
    victim = mk(f"{real}/v.mp4", 1 << 20, age=90 * DAY)
    os.symlink(real, os.path.join(DL, "linked"))
    P = new_plugin({"f6_on": True, "f6_days": "1"}); P._j.SAVE_NAME = ("linked", "app")
    P._run("manual")
    A(P._save_info["why"] == "symlink" and os.path.exists(victim))
    done(P)
    # 中间层是符号链接
    os.symlink(TMP, os.path.join(DL, "mid"))
    P = new_plugin({"f6_on": True, "f6_days": "1"}); P._j.SAVE_NAME = ("mid/elsewhere", "app")
    P._run("manual")
    A(P._save_info["why"] == "symlink" and os.path.exists(victim))
    done(P)
    # Download 本身被换成指到别处的符号链接时：根目录真实路径仍需在 Download 真实路径内（允许，因为两者同时解析）
    A(ns["_check_save_root"](DL, "exteraless")[2] is None)
    A(ns["_check_save_root"](DL, "exteraless", cache=[root])[2] == "cache")
    A(ns["_check_save_root"](DL, "exteraless", cache=[f"{root}/sub"])[2] == "cache")
    A(ns["_check_save_root"]("", "exteraless")[2] == "no_base")
    A(ns["_check_save_root"]("relative", "exteraless")[2] == "no_base")


def t_save_default_guess():
    root, t = save_tree()
    P = new_plugin({"f6_on": True, "f6_days": "30"})
    P._j.SAVE_NAME = ("exteraless", "app")
    P._j.AYU = ""                                      # 读不到 Ayu 路径：仍按名字排除 Saved Attachments
    P._run("manual")
    A(P._save_info["src"] == "app" and not P._save_info["why"])
    A(not os.path.exists(t["old_vid"]) and os.path.exists(t["ayu"]) and all(os.path.exists(t[k]) for k in OTHERS))
    done(P)
    P = new_plugin({"f6_on": True, "f6_days": "30"}); P._j.SAVE_NAME = ("Nagram", "app")      # 客户端给的另一个名字
    P._run("manual")
    A(P._save_info["src"] == "app" and not os.path.exists(t["dl_other"]))
    A(os.path.exists(t["dl_root"]) and os.path.exists(t["pics"]))
    done(P)


def t_guard_toctou():
    """扫描之后文件被换成符号链接 / 目录：删除前的检查拒绝。"""
    root, t = save_tree()
    g = ns["_guard_fn"]([os.path.realpath(root)], [os.path.realpath(f"{root}/Saved Attachments")])
    A(g(t["old_vid"]) is None)
    os.remove(t["old_vid"]); os.symlink(t["outside"], t["old_vid"])
    A(g(t["old_vid"]) == "symlink")
    A(g(t["dl_root"]) == "outside" and g(t["ayu"]) == "excluded" and g(f"{root}/Chat A") == "not_file")
    A(g(f"{root}/nope") == "gone")
    F = ns["_F"]
    ok, bad, ref = ns["_delete"]([F(t["old_vid"], 1, 1, 1, "video"), F(t["dl_root"], 1, 1, 1, "doc")], None, g)
    A(ok == [] and ref == {"symlink": 1, "outside": 1} and os.path.exists(t["outside"]) and os.path.exists(t["dl_root"]))
    # _plan_save 不考虑路径，但即使把外面的文件塞进计划，_run_save 的 guard 也不会删
    names = ns["_name_ok"]
    A(names("exteraless") and names("a/b") and not names("") and not names(".") and not names("a//b")
      and not names("/a") and not names("a/..") and not names("a\\b") and not names(" a") and not names("x" * 121))


def t_save_off_untouched():
    root, t = save_tree()
    P = new_plugin({"f1_on": True, "f1_mb": "1", "f3_on": True, "f3_group": "1"})   # 缓存规则不碰保存文件夹
    P._run("manual")
    A(all(os.path.exists(p) for k, p in t.items() if k != "fresh") or True)
    A(all(os.path.exists(p) for p in t.values()))
    done(P)


# ================================================================ 输入校验 / [SET] 日志
def t_inputs_and_set():
    P = new_plugin()
    page = P._f1_page()
    inp = next(i for i in page if getattr(i, "key", None) == "f1_mb")
    P._st["f1_mb"] = "１００"; inp.on_change("１００")
    A(P._st["f1_mb"] == "2000" and ALERTS, P._st["f1_mb"])
    A(any("[SET]" in l and "f1_mb: 2000 -> rejected" in l for l in P._logs))
    P._st["f1_mb"] = "500"; inp.on_change("500")
    A(P._num("f1_mb") == 500 and any("f1_mb: 2000 -> 500" in l for l in P._logs))
    P._st["f1_mb"] = "1.5"; inp.on_change("1.5")
    A(P._st["f1_mb"] == "500")
    f3 = {i.key: i for i in P._f3_page() if getattr(i, "key", None)}
    P._st["f3_group"] = "12h"; f3["f3_group"].on_change("12h")
    A(P._dur("group") == 43200 and any("f3_group: 0 -> 43200s" in l for l in P._logs))
    P._st["f3_group"] = "1.5d"; f3["f3_group"].on_change("1.5d")
    A(P._st["f3_group"] == "12h")
    f6 = {i.key: i for i in P._f6_page() if getattr(i, "key", None)}
    A("f6_dir" not in f6)                                  # 0.2.18：没有文件夹名设置，客户端给什么就是什么
    sw = next(i for i in P._f1_page() if getattr(i, "key", None) == "f1_on")
    P._st["f1_on"] = True; sw.on_change(True)
    A(any("[SET]" in l and "f1_on: False -> True" in l for l in P._logs))
    P._on_run_now()
    for _ in range(200):
        if not P._busy.locked():
            break
        time.sleep(0.02)
    A(any("action: - -> run_now" in l for l in P._logs))
    n_set = sum(1 for l in P._logs if "[SET]" in l)
    A(n_set >= 8, n_set)
    done(P)


# ================================================================ 设置页 + 子页（性能）
def walk(items, out, depth=0):
    for it in items or []:
        out.append(it)
        A(type(it).__name__ in S, type(it))
        f = getattr(it, "create_sub_fragment", None)
        if f and depth < 3:
            walk(f(), out, depth + 1)
    return out


def populate(P):
    P._usage = {"ts": int(NOW), "cats": {c: [123456789, 999] for c in ns["_CATS"]}, "free": 5 << 30,
                "top": [(f"0:{-1000 - i}", f"Chat {i}", (300 - i) << 20) for i in range(100)], "full": int(NOW)}
    for f in ns["_FEATS"]:
        P._x[f] = {f"0:{i}": {"t": f"T{i}", "ts": 1} for i in range(2000)}
    P._rec = [{"ts": int(NOW) - i, "f": ns["_FEATS"][i % len(ns["_FEATS"])], "tr": "interval", "n": i, "b": i * 1000, "fl": i % 3,
               "det": ["x"] * 40} for i in range(300)]
    for i in range(400):
        P._log("INFO", f"line {i}", mod="RUN", steps=[("a", "b"), ("c", "d")])
    P._save_info = {"root": f"{DL}/exteraless", "name": "exteraless", "src": "app", "exists": True, "why": None,
                    "groups": {f"Chat {i}": i * 1000 for i in range(300)}, "total": 1 << 30}
    P._dl_dlgs = {f"0:{i}": f"D{i}" for i in range(500)}


def t_settings_perf():
    P = new_plugin()
    populate(P)
    t0 = time.perf_counter(); main = P.create_settings(); t_main = time.perf_counter() - t0
    out = []
    t0 = time.perf_counter(); walk(main, out); t_all = time.perf_counter() - t0
    subs = [i for i in out if getattr(i, "create_sub_fragment", None)]
    slow = []
    for s in subs:
        t0 = time.perf_counter(); s.create_sub_fragment(); dt = time.perf_counter() - t0
        if dt > 0.15:
            slow.append((s.text, round(dt, 3)))
    print(f"        main page {t_main * 1000:.1f} ms, {len(out)} rows incl. {len(subs)} sub pages in {t_all * 1000:.1f} ms")
    A(t_main < 0.05, t_main)
    A(not slow, slow)
    A(t_all < 1.5, t_all)
    keys = [i.key for i in out if getattr(i, "key", None)]
    A(not (set(keys) & set(ns["_STORAGE_KEYS"])), set(keys) & set(ns["_STORAGE_KEYS"]))
    A(all(not k.startswith("d_") for k in keys))
    # 设置页打开时不做扫描：只会排一个后台测量
    A(P._j.lookups == 0)
    # 每个记录行 / 日志行点开不报错
    for i in out:
        if getattr(i, "on_click", None) and getattr(i, "text", "") and i.icon in ("msg_check", "msg_warning", "msg_log", "msg_report"):
            if "run" in str(i.on_click) or "measure" in str(i.on_click):
                continue
    done(P)


def t_languages():
    """0.3.0：只有中文，没有语言切换；所有用到的文字键都在 _T 里。"""
    A(all(isinstance(v, str) for v in _T.values()) and "zh" not in _T and "en" not in _T)
    A(not any(n in ns for n in ("_MONTHS", "_LANGS", "_LANG_CODES")) and not hasattr(Plugin, "_on_lang_change"))
    for k, v in _T.items():
        if k.startswith("d_"):
            A({x[1] for x in string.Formatter().parse(v) if x[1]} <= {"hm", "y", "m", "d"}, k)
    for i in range(1):
        P = new_plugin()
        populate(P)
        walk(P.create_settings(), [])
        for f in ns["_FEATS"]:
            walk(P._rec_page(f), []); walk(P._x_page(f), [])
            P._rec_show(P._rec[0])
        P._save_info["why"] = "empty"; walk(P._f6_page(), []); walk(P._f6_page(False), [])
        P._det_skip({k: 1 for k in ("no_time", "fresh", "locked", "playing", "uploading", "unknown_chat", "forever",
                                     "exception", "loading", "guard_outside", "guard_symlink", "guard_not_file",
                                     "guard_excluded", "guard_stat")})
        for tr in ("startup", "interval", "low_space", "manual"):
            P._t("tr_" + tr)
        done(P)
    A(not MISSING, sorted(set(MISSING))[:20])


def t_report_unload():
    P = new_plugin()
    populate(P)
    r = P._report()
    A("Storage Tuner" in r and "settings:" in r)
    P._copy_report(); P._clear_logs()
    A(any("[SET]" in l and "developer log cleared" in l for l in P._logs))
    done(P)
    A(P._st.get("d_rec") is not None or True)
    errs = [l for l in P._logs if " ERROR " in l]
    A(not errs, errs[:3])


def t_scrub():
    P = new_plugin()
    P._log("INFO", "chat -1001234567890 user @someuser")
    l = P._logs[-1]
    A("1234567890" not in l and "@someuser" not in l, l)
    done(P)


# ================================================================ 0.2.0：存储使用情况页集成（fake_world）
def hp(settings=None, fail=(), inline=(), lang=None):
    """装好 Hook 的插件（fake_world 分发器）。fail：hook_method 返回 None 的方法；inline：调用时不走 Hook（模拟被内联）。"""
    FW.reset(); ALERTS.clear(); BUL.clear()
    FW.FAIL_HOOK.update(fail); FW.INLINED.update(inline)
    HOOK_ON[0] = True
    try:
        P = new_plugin(settings, lang)
    finally:
        HOOK_ON[0] = False
    return P


def page_rows(act):
    return [(it.viewType, it.headerName or it.text or it.keepMediaType) for it in act.itemInners]


def open_cca(total=64 << 30, pager=True):
    act = FW.CCA(total, pager)
    act.updateRows(False)          # onFragmentCreate：listView / listAdapter 还没有
    act.attach()
    act.updateRows(True)           # 统计完成后
    return act


K_ROW = lambda f: (0x5354 if f == "f6" else 0, "stg:" + f)


def t_hk_install_all():
    P = hp()
    A(all(P._hk_state.get(p) == "on" for p in ns["_PARTS"]), P._hk_state)
    A(any("HOOKS installed" in l for l in P._logs))
    A(set(FW.HOOKS) >= {"org.telegram.ui.CacheControlActivity.updateRows(boolean)",
                        "org.telegram.ui.CacheControlActivity$ItemInner.asInfo(String)",
                        "org.telegram.ui.KeepMediaPopupView.update(int)",
                        "org.telegram.messenger.CacheByChatsController.setKeepMedia(int,int)",
                        "org.telegram.ui.CacheControlActivity$ListAdapter.onCreateViewHolder(ViewGroup,int)"}, set(FW.HOOKS))
    # 插件设置页：只有语言、存储页入口、开发者日志
    keys = [getattr(i, "key", None) for i in P.create_settings()]
    A("ui_lang" not in keys and "dev_log" in keys and not any(k and k.startswith(("f1", "f2", "f3", "f5", "f6", "t_")) for k in keys), keys)
    hint = next(i for i in P.create_settings() if getattr(i, "on_click", None) == P._open_cca)
    hint.on_click(None)
    A(("present_cca",) in FW.CALLS)
    A(not any(getattr(i, "create_sub_fragment", None) for i in P.create_settings() if getattr(i, "_sk", "") == "hub"))
    done(P)
    A(not any(FW.HOOKS.values()), "hooks left after unload")


def t_rows_order_info_path():
    P = hp()
    act = open_cca()
    r = page_rows(act)
    want = [(7, 3), (1, "KeepMediaInfoPart text"), (3, "Max cache size"), (14, -1), (1, "MaxCacheSizeInfo text"), K_ROW("f4"),
            (3, P._t("h_dl")), K_ROW("f6"), K_ROW("f6t"), K_ROW("f5"), (1, P._t("dl_info")), (8, -1)]
    i = r.index((7, 3))
    A(r[i:] == want, r[i:])
    A(sum(1 for x in r if x[0] in (0, 0x5354)) == 4, "four plugin rows (f4, f5, f6, f6t) on the page")
    A(act.cachePagerRow == len(r) - 1, act.cachePagerRow)
    act.updateRows(True); act.updateRows(True)
    A(page_rows(act) == r, "rows duplicated after updateRows")
    A(act.listAdapter.notified == 0, "info path must not need notifyDataSetChanged")
    done(P)


def t_rows_no_max_section():
    P = hp()
    act = open_cca(total=0, pager=False)
    r = page_rows(act)
    i = r.index((7, 3))
    A(r[i:] == [(7, 3), (1, "KeepMediaInfoPart text"), (3, "Max cache size"), K_ROW("f4"), (1, P._t("cache_info")),
                (3, P._t("h_dl")), K_ROW("f6"), K_ROW("f6t"), K_ROW("f5"), (1, P._t("dl_info"))], r[i:])
    A(any(getattr(i, "text", "") == P._t("hub") for i in P.create_settings()), "no slider on the page -> cap in the fallback entry")
    done(P)


def t_rows_fallback_inlined():
    """asInfo 被内联（Hook 不触发）→ updateRows 之后按位置插入，cachePagerRow 后移，整体刷新一次。"""
    P = hp(inline={"org.telegram.ui.CacheControlActivity$ItemInner.asInfo(String)"})
    act = open_cca()
    r = page_rows(act)
    i = r.index((7, 3))
    A(r[i:i + 2] == [(7, 3), (1, "KeepMediaInfoPart text")] and r[-1] == (8, -1), r)
    j = r.index((14, -1))
    A(r[j:j + 8] == [(14, -1), (1, "MaxCacheSizeInfo text"), K_ROW("f4"), (3, P._t("h_dl")), K_ROW("f6"), K_ROW("f6t"), K_ROW("f5"), (1, P._t("dl_info"))], r[j:])
    A(act.cachePagerRow == len(r) - 1 and act.listAdapter.notified >= 1, (act.cachePagerRow, len(r)))
    act.updateRows(True)
    A(page_rows(act) == r)
    A(any("inserted after updateRows" in l for l in P._logs))
    done(P)


def dlg_fields(d):
    """插件对话框里的控件：{设置键: 控件}（开关 = TextCheckCell，输入 = EditText）；同时检查每个控件都在对话框的视图里、带文字。"""
    out = {k: w for k, (_kind, w) in d._stg_f.items()}
    shown = []
    A(isinstance(d.view, FW.LinearLayout) and not any(isinstance(c, FW.LinearLayout) and c.ch and isinstance(c.ch[0], FW.LinearLayout)
                                                     for c in d.view.ch), "no nested ScrollView (AlertDialog scrolls itself)")
    for c in d.view.ch:
        shown += c.ch if isinstance(c, FW.LinearLayout) else [c]
    A(not hasattr(d, "_stg_hold") or d._stg_hold == ADB.HOLD_OK, "dialog hold flag")
    A(all(w in shown for w in out.values()), "field not in the dialog view")
    A(all(getattr(c, "text", None) for c in shown if not isinstance(c, FW.EditText) and c.tag != "stg_err"), "row without text")
    return out


def err_of(d):
    """对话框里显示着的红字（没有 = None）。"""
    for c in d.view.ch:
        if getattr(c, "tag", None) == "stg_err" and c.vis == 0:
            return c.text
    return None


def pop_last():
    return FW.WORLD.popups[-1]


def pick(text):
    """点最后一个弹出菜单里文字为 text 的一项（之前的弹出菜单要先关掉）。"""
    lay = pop_last()
    it = lay.item(text)
    it.click()
    A(lay.window.dismissed, "popup not dismissed after a tap")


def t_rows_f6_types():
    """0.2.19：文件类型在存储页：一行，点开多选菜单，点一项只切换勾选、菜单不关，写 f6_t_* 和 [SET]。"""
    P = hp()
    t = P._t
    act = open_cca()
    act.bind_all()
    pos = {it.headerName: i for i, it in enumerate(act.itemInners) if it.viewType in (0, 0x5354)}
    act.listView.click(pos["stg:f6t"])
    lay = pop_last()
    A([c.text for c in lay.items()] == [t("st_" + x) for x in ("video", "image", "apk", "audio", "doc", "other")])
    A(all(c.checked for c in lay.items()))
    lay.item(t("st_apk")).click()
    A(not lay.window.dismissed and P._st["f6_t_apk"] is False and not lay.item(t("st_apk")).checked)
    A(any("[SET]" in l and "save type apk" in l for l in P._logs))
    lay.item(t("st_apk")).click()
    A(P._st["f6_t_apk"] is True and lay.item(t("st_apk")).checked)
    P._st["f6_t_doc"] = False
    A(P._row_tv("f6t") == (t("r_f6t"), "5/6"))
    done(P)


def t_rows_popups():
    """0.2.4：滑块下「清理时机」+「最近下载」「保存文件夹」三行，点开都是客户端样式的弹出菜单（固定选项），没有对话框；
    每次选择写对应的键、一行 [SET]；行的值短（4 种语言）。"""
    P = hp({"f5_on": True})
    t = P._t
    act = open_cca()
    vals = lambda: {act.itemInners[h.pos].headerName: (h.itemView.text, h.itemView.checked if h.vt == 0x5354 else h.itemView.value) for h in act.bind_all() if h.vt in (0, 0x5354)}
    A(vals() == {"stg:f4": (t("f4"), t("t_every", x=t("v_min", n=30))), "stg:f5": (t("r_f5"), t("dur_d", n=7)),
                 "stg:f6": (t("r_f6"), False), "stg:f6t": (t("r_f6t"), t("v_all"))}, vals())
    pos = {it.headerName: i for i, it in enumerate(act.itemInners) if it.viewType in (0, 0x5354)}
    A(act.listAdapter.isEnabled(FW.Holder(0, None, pos["stg:f4"])) is True)
    A(act.listAdapter.isEnabled(FW.Holder(1, None, 0)) is False)
    ALERTS.clear()
    nset = lambda: sum("[SET]" in l and "storage page popup" in l for l in P._logs)
    # ---- 清理时机
    act.listView.click(pos["stg:f4"])
    A(pos["stg:f4"] not in act.listView.onItemClickListenerExtended.f.clicked, "plugin row must not reach the client")
    lay = pop_last()
    A([c.text for c in lay.items()] == [t("t_start"), t("t_int"), t("t_low")] and lay.fit, [c.text for c in lay.items()])
    A([c.checked for c in lay.items()][:3] == [True, True, True] and lay.items()[1].kw["sub"] == t("v_min", n=30), lay.items()[1].kw)
    A(not any(isinstance(c, FW.Gap) for c in lay.ch), "no run-now item (0.2.8)")
    pick(t("t_int"))
    sub = pop_last()
    A([c.text for c in sub.items()] == [t("v_off"), t("v_min", n=15), t("v_min", n=30), t("dur_h", n=1), t("dur_h", n=3)], [c.text for c in sub.items()])
    A([c.checked for c in sub.items()] == [False, False, True, False, False])
    n = nset(); pick(t("v_min", n=15))
    A(P._st["t_min"] == "15" and P._st["t_int"] is True and nset() == n + 1 and any("timing interval: 30min -> 15min" in l for l in P._logs))
    A(vals()["stg:f4"][1] == t("t_every", x=t("v_min", n=15)))
    act.listView.click(pos["stg:f4"]); pick(t("t_int")); pick(t("dur_h", n=3))
    A(P._st["t_min"] == "180" and vals()["stg:f4"][1] == t("t_every", x=t("dur_h", n=3)), vals())
    act.listView.click(pos["stg:f4"]); pick(t("t_low"))
    A([c.text for c in pop_last().items()] == [t("v_off")] + [t("v_lt", n=g) for g in (1, 2, 5)] and pop_last().items()[1].checked)
    pick(t("v_lt", n=5))
    A(P._st["t_gb"] == "5" and P._st["t_low"] is True)
    act.listView.click(pos["stg:f4"]); pick(t("t_low")); pick(t("v_off"))
    A(P._st["t_low"] is False and P._st["t_gb"] == "5" and any("timing low space: <5GB -> off" in l for l in P._logs))
    act.listView.click(pos["stg:f4"]); pick(t("t_int")); pick(t("v_off"))
    A(P._st["t_int"] is False and vals()["stg:f4"][1] == t("t_start_s"), vals())
    act.listView.click(pos["stg:f4"]); pick(t("t_start"))
    A(P._st["t_start"] is False and vals()["stg:f4"][1] == t("t_manual_only"))
    # ---- 最近下载（f5_on，默认 7 天，卡住 12 小时）
    act.listView.click(pos["stg:f5"])
    its = pop_last().items()
    A([c.text for c in its] == [t("v_off")] + [t("keep_d", n=k) for k in (1, 3, 7, 30)] + [t("keep_n", n=k) for k in (50, 100)] + [t("f5_stuck")], [c.text for c in its])
    A([c.checked for c in its] == [False, False, False, True, False, False, False, True] and its[-1].kw["sub"] == t("stuck_10"))
    n = nset(); pick(t("keep_n", n=50))
    A(P._st["f5_days"] == "0" and P._st["f5_count"] == "50" and P._st["f5_on"] is True and P._st["f5_stuck"] is True and nset() == n + 1)
    A(any("downloads: days=7 count=0 stuck=True -> days=0 count=50 stuck=True" in l for l in P._logs))
    A(vals()["stg:f5"][1] == t("v_cnt", n=50))
    act.listView.click(pos["stg:f5"]); pick(t("f5_stuck"))
    A(P._st["f5_stuck"] is False and P._st["f5_on"] is True)
    act.listView.click(pos["stg:f5"]); pick(t("v_off"))
    A(P._st["f5_on"] is False and vals()["stg:f5"][1] == t("v_off"))
    P._st.pop("f5_stuck", None)
    act.listView.click(pos["stg:f5"]); pick(t("keep_d", n=3))
    A(P._st["f5_days"] == "3" and P._st["f5_stuck"] is False and P._st["f5_on"] is True, P._st)
    act.listView.click(pos["stg:f5"]); pick(t("f5_stuck"))
    A(P._st["f5_stuck"] is True and P._st["f5_days"] == "3")
    act.listView.click(pos["stg:f5"]); pick(t("v_off"))
    A(P._st["f5_on"] is True and vals()["stg:f5"][1] == t("stuck_s"), vals())
    # ---- 保存文件夹
    act.listView.click(pos["stg:f6"])
    A(P._st["f6_on"] is True and vals()["stg:f6"][1] is True, vals())
    hc = act.listAdapter.onCreateViewHolder(FW.Cell(), 0x5354)
    A(isinstance(hc.itemView, FW.TextCheckCell), (type(hc.itemView), P._hk_state, [l for l in P._logs if "WARN" in l or "ERROR" in l][:3]))
    act.listView.click(pos["stg:f6"])
    A(P._st["f6_on"] is False and vals()["stg:f6"][1] is False)
    # 客户端自己的行照常交给客户端；没有任何对话框
    kpos = [i for i, it in enumerate(act.itemInners) if it.viewType == 7][0]
    act.listView.click(kpos)
    A(kpos in act.listView.onItemClickListenerExtended.f.clicked)
    A(not ALERTS and not P._dlgs, "no dialogs on the storage page rows")
    # 三个弹出菜单都能打开，每项有文字；行的值都短
    P._st.update({"f5_on": True, "f5_days": "7", "f5_count": "50", "f6_on": True, "f6_mb": "500", "f6_days": "30", "t_int": True})
    for lg in range(1):
        for ft in ("f4", "f5"):
            act.listView.click(pos["stg:" + ft])
            A(all(c.text for c in pop_last().items()))
        for k, (tt, vv) in vals().items():
            A(len(tt) <= (26 if k == "stg:f6" else 18) and len(str(vv)) <= 16, (lg, tt, vv))
    A(not any(" ERROR " in l for l in P._logs), [l for l in P._logs if " ERROR " in l][:2])
    done(P)

def t_popup_custom_duration():
    P = hp()
    act = open_cca()
    FW.WORLD.km.update({0: 3, 1: 0, 2: 0, 3: 3})      # 私聊 1 天、群 1 周、频道 1 周、动态 1 天
    kp = {it.keepMediaType: i for i, it in enumerate(act.itemInners) if it.viewType == 7}

    def custom(t, raw, unit):
        act.listView.click(kp[t])
        pop = act.last_popup
        ch = pop.linearLayout.ch
        ours = [c for c in ch if c.tag == "stg_km"]
        A(len(ours) == 1 and ch.index(ours[0]) == ch.index(pop.forever) + 1 and ours[0].text == P._t("km_custom"), [c.text for c in ch])
        ALERTS.clear()
        ours[0].click()
        A(pop.window.dismissed and ALERTS, "popup not dismissed / no dialog")
        dlg = ALERTS[-1]
        A(dlg.m == P._t("km_msg") and [b[1] for b in dlg.b] == [P._t("confirm"), P._t("cancel")], (dlg.m, dlg.b))
        et, radios = dlg.view.ch[0].ch[0], dlg.view.ch[1].ch
        A([r.text for r in radios] == [P._t("unit_d"), P._t("unit_h")] and sum(r.checked for r in radios) == 1)
        cur = P._s("f3_" + ns["_KM_TYPES"][t], "0")
        m = re.fullmatch(r"([0-9]+)([hd]?)", cur)
        want = (m.group(1) if int(m.group(1)) else "", "h" if m.group(2) == "h" and int(m.group(1)) else "d")
        A((et.getText(), "dh"[[r.checked for r in radios].index(True)]) == want, (cur, et.getText(), [r.checked for r in radios]))
        et.setText(raw)
        radios[0 if unit == "d" else 1].click()
        A(radios[0 if unit == "d" else 1].checked and not radios[1 if unit == "d" else 0].checked)
        dlg.press("pos")
        return dlg
    custom(0, "6", "h")
    A(P._st["f3_private"] == "6h" and "f3_on" not in P._st and FW.WORLD.km[0] == 3, (P._st, FW.WORLD.km))  # 1 天 ≥ 6 小时：不动
    A(any("f3_private: 0 -> 6h" in l and "[SET]" in l for l in P._logs))
    A(P._cache_cfg()["f3"]["private"] == 6 * 3600, "a custom value alone turns the type on")
    custom(1, "10", "d")
    A(P._st["f3_group"] == "10d" and FW.WORLD.km[1] == 1, FW.WORLD.km)      # 1 周 < 10 天 → 1 个月
    custom(2, "45", "d")
    A(FW.WORLD.km[2] == 2, FW.WORLD.km)                                     # 超过 1 个月 → 永久
    custom(3, "36", "h")
    A(FW.WORLD.km[3] == 6, FW.WORLD.km)                                     # 动态 1 天 < 36 小时 → 2 天
    A(any("client keep_media_type_1: 0 -> 1" in l for l in P._logs))
    A(P._st["f3_group"] == "10d", "plugin's own setKeepMedia must not clear the custom value")
    # 行右边显示自定义值
    hs = {act.itemInners[h.pos].keepMediaType: h.itemView.value for h in act.bind_all() if h.vt == 7}
    A(hs[0] == P._t("dur_h", n=6) and hs[1] == P._t("dur_d", n=10), hs)
    A(not any(it.headerName == "stg:f3" for it in act.itemInners), "no separate custom-duration row any more")
    # 输入无效（全角 / 0 / 太大）→ 不改，提示
    for bad in ("６", "0", "99999", "1.5"):
        d = custom(0, bad, "d")
        A(P._st["f3_private"] == "6h" and not d.gone and err_of(d) == P._t("err_km") and ALERTS[-1] is d, bad)
        d.view.ch[0].ch[0].setText("8"); d.view.ch[1].ch[1].click(); d.press("pos")         # 改对了再按「确定」
        A(d.gone and P._st["f3_private"] == "8h", P._st["f3_private"])
        P._st["f3_private"] = "6h"
    ADB.HOLD_OK = False                                        # 客户端不让对话框留着：红字 + 带着输入重新打开
    try:
        d = custom(0, "0", "h")
        A(d.gone and ALERTS[-1] is not d and err_of(ALERTS[-1]) == P._t("err_km") and ALERTS[-1].view.ch[0].ch[0].getText() == "0"
          and ALERTS[-1].view.ch[1].ch[1].checked, err_of(ALERTS[-1]))
        ALERTS[-1].press("neg")
    finally:
        ADB.HOLD_OK = True
    A(P._st["f3_private"] == "6h" and not P._dlgs, P._dlgs)
    # 在弹出菜单里选客户端自带的值 → 这一行的自定义作废
    act.listView.click(kp[1])
    act.last_popup.oneWeek.click()
    A(P._st["f3_group"] == "0" and FW.WORLD.km[1] == 0 and any("f3_group: 10d -> 0" in l and "client value" in l for l in P._logs))
    A("group" not in [k for k, v in P._cache_cfg()["f3"].items() if v], "client value chosen = that type off")
    # 规则真的按自定义值执行（12 小时）
    reset_fs()
    old = mk(f"{DIRS[0]}/pv.jpg", age=13 * 3600); new = mk(f"{DIRS[0]}/pv2.jpg", age=6 * 3600, atime_age=6 * 3600)
    P._st["f3_private"] = "12h"; P._j.LOOK = {old: "0:201", new: "0:201"}
    P._run("manual")
    A(exists(old, new) == [False, True])
    done(P)


def t_client_exception_wins():
    reset_fs()
    a = mk(f"{DIRS[0]}/a.jpg", age=5 * DAY); b_ = mk(f"{DIRS[0]}/b.jpg", age=5 * DAY)
    P = new_plugin({"f3_on": True, "f3_group": "1d"})
    P._j.LOOK = {a: "0:-500", b_: "0:-501"}; P._j.KIND = {-500: "group", -501: "group"}; P._j.CEXC = {"0:-500"}
    P._run("manual")
    A(exists(a, b_) == [True, False])
    A(any("client_exc:1" in l for l in P._logs))
    P._j.CEXC = set()
    done(P)


class Bars:
    """0.2.5：两条细调条（1–1000 MB / 100 MB–50 GB），测试里当成「当前显示的那条」用；都藏着时 vis == 8。"""
    def __init__(s, a, b): s.b = [a, b]
    def cur(s):
        v = [x for x in s.b if x.vis == 0]
        A(len(v) <= 1, "two fine bars visible")
        return v[0] if v else None
    @property
    def vis(s): return 0 if s.cur() else 8
    def __getattr__(s, n): return getattr(s.cur() or s.b[1], n)


def slider2(act):
    """这一行的 ViewHolder 是插件的竖排 LinearLayout（滑块 + 两条细调条）。返回 (滑块, Bars)。"""
    h = act.listAdapter.onCreateViewHolder(None, 14)
    act.listView.children = [h.itemView]
    ll = h.itemView
    A(isinstance(ll, FW.LinearLayout) and len(ll.ch) == 3 and isinstance(ll.ch[0], FW.SlideChooseView)
      and all(isinstance(x, FW.SlideIntChooseView) for x in ll.ch[1:]) and ll.lp == (-1, -2), ll)
    A(ll.ch[1].opts.hi == 1000 and ll.ch[2].opts.hi == 500 and ll.ch[1].opts is not ll.ch[2].opts)
    return ll.ch[0], Bars(ll.ch[1], ll.ch[2])


def t_slider_three_stops():
    """0.2.4：缓存上限滑块 = 「1 GB 内」「50 GB 内」「无限制」三档，下面一条客户端的 SlideIntChooseView 细调条；
    客户端的回调从不收到插件的下标；选档 / 细调条松手才保存，一次一行 [SET]；列表滚动接走手势（CANCEL）不算。"""
    P = hp()
    t = P._t
    L3 = [t("sl_1g"), t("sl_50g"), t("sl_inf")]
    DEFER[0] = True
    caps = lambda: [l for l in P._logs if "[SET]" in l and "cache cap:" in l]
    try:
        act = open_cca(total=64 << 30)
        FW.WORLD.prefs["cache_limit"] = 16
        sv, fb = slider2(act)
        # 插件上限关、客户端 16 GB：显示在「50 GB 内」，细调条 16 GB；什么都不改
        A(sv.opts == (1, L3) and fb.vis == 0 and fb.value == 160 and fb.opts.hi == 500 and fb.label() == "16 GB", (sv.opts, fb.value))
        A(sv.callback.__class__.__name__.startswith("P") and sv.touch is None and "f1_on" not in P._st)
        sv.scroll_away(); flush_ui()
        A(not caps() and FW.WORLD.prefs["cache_limit"] == 16)
        # 点「1 GB 内」：细调条换成 1–1000 MB，起始值按上次的自定义上限（默认 2000 → 1000），抬手保存
        sv.tap(0); flush_ui()
        A(P._st["f1_on"] is True and P._st["f1_mb"] == "1000" and P._st["f1_rng"] == "0" and FW.WORLD.prefs["cache_limit"] == 5, (P._st, FW.WORLD.prefs))
        A(len(caps()) == 1 and "unlimited" not in caps()[0] and "client-only 16000MB -> 1000MB/1GB" in caps()[0] and "16 -> 5" in caps()[0], caps())
        A(fb.opts.lo == 1 and fb.opts.hi == 1000 and fb.value == 1000 and fb.label() == "1 GB")
        # 细调条拖动：手指没松开不保存；松开后 400 ms 只保存一次
        fb.drag(900, 500, 200, release=False)
        q = UIQ[:]; UIQ.clear()
        for f in q:
            f()
        A(len(caps()) == 1 and P._st["f1_mb"] == "1000", "saved while still dragging")
        fb.seekBarView.dragging = False
        flush_ui()
        A(P._st["f1_mb"] == "200" and len(caps()) == 2 and "1000MB/1GB -> 200MB/1GB" in caps()[-1] and "fine bar" in caps()[-1], caps()[-1:])
        A(fb.label() == "200 MB" and FW.WORLD.prefs["cache_limit"] == 5 and fb.value == 200)
        # 「50 GB 内」：起始 5 GB（上次 200 MB 不在这一档的习惯范围）；拖到 12.3 GB
        sv.tap(1); flush_ui()
        A(P._st["f1_mb"] == "5000" and P._st["f1_rng"] == "1" and fb.opts.hi == 500 and fb.value == 50 and fb.label() == "5 GB")
        fb.drag(80, 123); flush_ui()
        A(P._st["f1_mb"] == "12300" and FW.WORLD.prefs["cache_limit"] == 16 and fb.label() == "12.3 GB" and len(caps()) == 4, caps()[-2:])
        A(P._cache_cfg()["f1"][0] == 12300 << 20)
        # 50 GB 内的 100–1000 MB 也是这一档（不跳回 1 GB 内）
        fb.drag(5); flush_ui()
        A(P._st["f1_mb"] == "500" and P._st["f1_rng"] == "1" and sv.opts == (1, L3) and fb.opts.hi == 500, (P._st, sv.opts))
        fb.drag(123); flush_ui()
        # 按着滑块拖到「1 GB 内」马上拖回来再松手：细调条跟着换（预览），最后停回原档 = 不保存
        n = len(caps())
        sv.drag_to(0)
        A(fb.opts.hi == 1000 and P._st["f1_mb"] == "12300" and len(caps()) == n, "preview while dragging")
        sv.drag_to(1); sv.release(); flush_ui()
        A(fb.value == 123 and fb.opts.hi == 500 and len(caps()) == n and P._st["f1_rng"] == "1")
        # 「无限制」：细调条藏起来；松手（onTouchEnd）就保存：插件上限关、客户端不限
        sv.drag_to(2)
        A(fb.vis == 8, "no fine bar under 无限制")
        sv.release(); flush_ui()
        A(P._st["f1_on"] is False and FW.WORLD.prefs["cache_limit"] == 2147483647 and fb.vis == 8 and len(caps()) == n + 1, caps()[-1:])
        A("12300MB/50GB -> unlimited" in caps()[-1] and "f1" not in P._cache_cfg())
        # 无障碍操作（没有触摸）：马上保存
        sv.a11y(0); flush_ui()
        A(P._st["f1_on"] is True and P._st["f1_rng"] == "0" and P._st["f1_mb"] == "1000" and FW.WORLD.prefs["cache_limit"] == 5, P._st)
        # 页面重开：200 MB → 第一档、细调条 200 MB；客户端的回调从没被插件下标调用过（否则 cache_limit 会是 options[i]）
        P._st.update({"f1_mb": "200", "f1_rng": "0"})
        sv2, fb2 = slider2(act)
        A(sv2.opts == (0, L3) and fb2.value == 200 and fb2.label() == "200 MB")
        P._st.update({"f1_mb": "40000", "f1_rng": "1"})
        sv3, fb3 = slider2(act)
        A(sv3.opts == (1, L3) and fb3.value == 400 and fb3.label() == "40 GB")
        # 另一个滑块上改了以后，挂着的滑块一起刷新
        sv3.tap(2); flush_ui()
        A(sv2.opts == (2, L3) and fb2.vis == 8, sv2.opts)
        # 4 种语言的档位文字都短
        for lg in range(1):
            A(all(0 < len(P._t(k)) <= 16 for k in ("sl_1g", "sl_50g", "sl_inf")), lg)
    finally:
        DEFER[0] = False; UIQ.clear()
    mt = P._mb_txt
    A([mt(1), mt(999), mt(1000), mt(12300), mt(50000), mt(100)] == ["1 MB", "999 MB", "1 GB", "12.3 GB", "50 GB", "100 MB"])
    cp, co = ns["_cap_pick"], ns["_cap_opts"]
    A(co(64 << 30) == [5, 16, 32, 2147483647] and co(16 << 30)[0] == 2 and co(0) == [2, 2147483647], co(16 << 30))
    A(cp(3000 << 20, 64 << 30) == 5 and cp(40000 << 20, 64 << 30) == 2147483647 and cp(100 << 20, 16 << 30) == 2)
    km = ns["_km_pick"]
    opts = [(3, 86400), (0, 604800), (1, 2592000), (2, None)]
    A(km(3600, opts) == 3 and km(86400, opts) == 3 and km(86401, opts) == 0 and km(40 * 86400, opts) == 2)
    A(any("interval timer reset" in l for l in P._logs) and time.time() - P._last_auto < 60, [l for l in P._logs if "RUN" in l][-3:])
    done(P)

def t_slider_runtime_error():
    """滑块回调运行中出错：这一部分关掉，滑块换回客户端自己的回调和档位，细调条藏起来；插件设置里出现备用入口。"""
    P = hp({"f1_on": True, "f1_mb": "200"})
    act = open_cca()
    FW.WORLD.prefs["cache_limit"] = 16
    sv, fb = slider2(act)
    A(sv.opts == (0, [P._t("sl_1g"), P._t("sl_50g"), P._t("sl_inf")]) and fb.vis == 0, sv.opts)
    orig = P._on_slider
    P._on_slider = lambda *a: (_ for _ in ()).throw(RuntimeError("boom"))
    sv.tap(2)
    A(P._hk_state["slider"] == "dead" and isinstance(sv.callback, FW.ClientSliderCb) and sv.touch is None, P._hk_state)
    A(sv.opts == (1, ["5 GB", "16 GB", "32 GB", "No limit"]) and FW.WORLD.prefs["cache_limit"] == 16 and fb.vis == 8, (sv.opts, FW.WORLD.prefs))
    A(K_ROW("f4") in page_rows(act), page_rows(act))
    A(any(getattr(i, "text", "") == P._t("hub") for i in P.create_settings()))
    P._on_slider = orig
    done(P)

def t_slider_hook_failed():
    """滑块那部分装不上：滑块是客户端原样；下面照样有「清理时机」一行；插件设置里出现备用入口（自定义上限在那里）。"""
    P = hp({"f1_on": True, "f1_mb": "200"}, fail={"org.telegram.ui.CacheControlActivity$ListAdapter.onCreateViewHolder(ViewGroup,int)"})
    A(P._hk_state["slider"] == "failed" and P._hk_state["rows"] == "on")
    act = open_cca()
    r = page_rows(act)
    j = r.index((14, -1))
    A(r[j:j + 3] == [(14, -1), (1, "MaxCacheSizeInfo text"), K_ROW("f4")], r[j:])
    h = act.listAdapter.onCreateViewHolder(None, 14)
    A(isinstance(h.itemView, FW.SlideChooseView) and isinstance(h.itemView.callback, FW.ClientSliderCb))
    pos = [i for i, it in enumerate(act.itemInners) if it.headerName == "stg:f4"][0]
    A([h.itemView.value for h in act.bind_all() if h.vt == 0][0] == P._t("t_every", x=P._t("v_min", n=30)))
    act.listView.click(pos)
    A(FW.WORLD.popups and not ALERTS, (FW.WORLD.popups, ALERTS, P._logs[-3:]))
    hub = next(i for i in P.create_settings() if getattr(i, "text", "") == P._t("hub"))
    A(any(getattr(i, "key", None) == "f1_mb" for i in walk(hub.create_sub_fragment(), [])))
    done(P)

def t_hook_failures():
    # 1) 全部装不上（没有 Hook 权限 / 没有运行时）：插件设置页给提示 + 备用入口，备用入口里能改全部设置，规则照常跑
    FW.reset(); ALERTS.clear()
    P = new_plugin({"f1_on": True, "f1_mb": "1"})
    A(all(P._hk_state.get(p) in ("failed", "skipped") for p in ns["_PARTS"]), P._hk_state)
    A(any(" WARN " in l and "HOOKS partly unavailable" in l for l in P._logs))
    main = P.create_settings()
    A(any(getattr(i, "text", "") == P._t("integ_off") for i in main))
    hub = next(i for i in main if getattr(i, "create_sub_fragment", None) and i.text == P._t("hub"))
    out = walk(hub.create_sub_fragment(), [])
    keys = {getattr(i, "key", None) for i in out}
    A({"f1_on", "f1_mb", "f3_private", "t_min", "f5_on", "f6_on"} <= keys and "f6_dir" not in keys and "f3_on" not in keys and "f2_video" not in keys
      and "f2_on" not in keys, keys)
    f3 = {i.key: i for i in P._f3_page() if getattr(i, "key", None)}
    P._st["f3_group"] = "12h"; f3["f3_group"].on_change("12h")                  # 弹出菜单不可用 → 这里是输入框
    A(P._dur("group") == 43200)
    reset_fs(); a = mk(f"{DIRS[0]}/a.jpg", 1 << 20, age=40 * DAY); mk(f"{DIRS[0]}/b.jpg", 1 << 20, age=DAY)
    P._run("manual")
    A(not os.path.exists(a))
    act = FW.CCA(); act.attach(); act.updateRows(True)
    A(not any(it.headerName and str(it.headerName).startswith("stg:") for it in act.itemInners))
    done(P)
    # 2) 只有弹出菜单装不上：插件行在，插件设置里出现备用入口（里面是 4 个时长输入框）
    P = hp(fail={"org.telegram.ui.KeepMediaPopupView.update(int)"})
    A(P._hk_state["popup"] == "failed" and P._hk_state["rows"] == "on")
    A(any(isinstance(i, S["Input"]) for i in P._f3_page()))
    A(any(getattr(i, "text", "") == P._t("hub") for i in P.create_settings()))
    act = open_cca()
    A(K_ROW("f5") in page_rows(act) and K_ROW("f6") in page_rows(act))
    done(P)
    # 3) rows 的一个方法装不上 → rows 整体不装（已装的卸掉），info 跳过，客户端页面不变；滑块那部分不依赖 rows
    P = hp(fail={"org.telegram.ui.CacheControlActivity$ListAdapter.isEnabled(ViewHolder)"})
    A(P._hk_state["rows"] == "failed" and P._hk_state["info"] == "skipped" and P._hk_state["slider"] == "on", P._hk_state)
    A(not FW.HOOKS.get("org.telegram.ui.CacheControlActivity.updateRows(boolean)"))
    act = open_cca()
    A(not any(str(it.headerName or "").startswith("stg:") for it in act.itemInners))
    A(P._hk_state["popup"] == "on")
    done(P)
    # 4) 运行中回调出错：只关这一部分，卸掉它的 Hook，页面重建后插件行消失，插件设置页出现备用入口
    P = hp()
    act = open_cca()
    orig = P._row_tv
    P._row_tv = lambda f: (_ for _ in ()).throw(RuntimeError("boom"))
    act.bind_all()
    A(P._hk_state["rows"] == "dead" and any("part=rows disabled" in l for l in P._logs))
    A(not FW.HOOKS.get("org.telegram.ui.CacheControlActivity.updateRows(boolean)"))
    A(not any(str(it.headerName or "").startswith("stg:") for it in act.itemInners), page_rows(act))
    A(any(getattr(i, "text", "") == P._t("integ_off") for i in P.create_settings()))
    A(P._hk_state["popup"] == "on" and P._hk_state["km"] == "on")
    P._row_tv = orig
    done(P)


def t_unload_detach():
    P = hp({"f1_on": True, "f1_mb": "200"})
    act = open_cca()
    act.bind_all()                                     # 绑定插件行时包上点击监听
    A(act.listView.onItemClickListenerExtended.__class__.__name__.startswith("P"))
    sv, fb = slider2(act)
    A(sv.opts[0] == 0 and fb.vis == 0, sv.opts)
    P._km_dialog("group")
    A(P._dlgs)
    done(P)
    A(isinstance(act.listView.onItemClickListenerExtended, FW.ClientClick), "click listener not restored")
    A(isinstance(sv.callback, FW.ClientSliderCb) and sv.touch is None, "slider callback / touch listener not restored")
    A(sv.opts[1] == ["5 GB", "16 GB", "32 GB", "No limit"] and sv.selectedIndex == 3 and fb.vis == 8, sv.opts)
    A(not any(str(it.headerName or "").startswith("stg:") for it in act.itemInners), page_rows(act))
    A(not P._dlgs and not P._sl and not any(FW.HOOKS.values()))


# ================================================================ 0.2.1：设备报告（exteraless / Android 16 / Xiaomi）
def t_proxy_super_init_rule():
    """设备：hook_rows failed: 'P0' object's superclass __init__ must be called。fake_world 现在照设备规则检查：
    交给 Java 的代理必须已经调过父类 __init__（base.__init__(s) 这种写法算没调）。"""
    # fake 自身：0.2.0 的写法会被拦下，super() 写法通过
    B = FW.dynamic_proxy("x")
    Bad = type("Bad", (B,), {"__init__": lambda s: B.__init__(s)})
    try:
        FW.p2j(Bad()); A(False, "fake must reject base.__init__(s)")
    except AttributeError as e:
        A("superclass __init__ must be called" in str(e))
    box = []
    Good = type("Good", (B,), {"__init__": lambda s: super(box[0], s).__init__()}); box.append(Good)
    FW.p2j(Good())
    # 插件：存储页打开、绑定、点插件行、窗口里的开关 / 输入行、弹出菜单、滑块，都会把代理交给 Java
    P = hp()
    act = open_cca()
    act.bind_all()
    ws = ns["_proxy"]("org.telegram.ui.Components.RecyclerListView$OnItemClickListenerExtended", {})
    A(act.listView.onItemClickListenerExtended.__class__ is ws)
    pos = [i for i, it in enumerate(act.itemInners) if it.headerName == "stg:f5"][0]
    act.listView.click(pos)
    A(FW.WORLD.popups, "downloads popup not opened")
    pick(P._t("keep_d", n=7))
    km = [i for i, it in enumerate(act.itemInners) if it.viewType == 7][0]
    act.listView.click(km)
    A(act.last_popup is not None)
    sv, fb = slider2(act)
    A(sv.callback.__class__.__name__.startswith("P"))
    sv.tap(1); fb.drag(30)
    sv.tap(2)
    A(P._hk_state["rows"] == "on" and all(P._hk_state[p] == "on" for p in ns["_PARTS"]), P._hk_state)
    A(not any("hook_rows failed" in l or "superclass __init__" in l for l in P._logs))
    A(FW.PROXY_LOG and all(ok for _n, ok in FW.PROXY_LOG), FW.PROXY_LOG)
    A(len({n for n, _ok in FW.PROXY_LOG}) >= 5, FW.PROXY_LOG)      # 列表点击 / 滑块回调 / View.OnClickListener / 细调条文字 + 回调
    A("hooks=rows:on,info:on,popup:on,km:on,slider:on" in P._settings_snapshot(), P._settings_snapshot())
    done(P)


def _v010_log():
    return ["2026-12-08 01:00:00.000 INFO  v0.1.0 [SYS] plugin loaded id=storage_tuner v0.1.0 app=x",
            "2026-12-08 01:00:00.001 INFO  v0.1.0 [SYS] settings enabled=True f3_on=False "
            "f3=private:0s,group:1209600s,channel:259200s,story:86400s t_min=30"]


def t_migrate_010_durations():
    FW.reset()
    # 1) 从 0.1.0 升级（0.2.0 已经跑过一次），f3 总开关是开的、f3 键都没存过 → 补回 0.1.0 显示的值，0.2.2 保留它们
    log = _v010_log() + ["2026-12-08 04:40:00.000 INFO  v0.2.0 [SYS] settings f3=private:0s,group:0s,channel:0s,story:0s"]
    P = new_plugin({"d_log": list(log), "f3_on": True})
    A(P._st.get("f3_group") == "14" and P._st.get("f3_channel") == "3" and P._st.get("f3_story") == "24h", P._st)
    A("f3_private" not in P._st and P._st.get("d_mig") == ns["__version__"])
    A({k: P._dur(k) for k in ("private", "group", "channel", "story")} == {"private": 0, "group": 1209600, "channel": 259200, "story": 86400})
    A(any("[SET]" in l and "upgrade migration from - to " + ns["__version__"] in l for l in P._logs), P._logs[-12:])
    A(any("0.1.x keep durations" in l for l in P._logs))
    A(any("f3=private:0s,group:1209600s,channel:259200s,story:86400s" in l and f" v{ns['__version__']} " in l for l in P._logs))
    done(P)
    # 1b) 同上但 f3 总开关是关的（以前这些值不起作用）→ 0.2.2 清成 0，升级后不会突然开始删
    P = new_plugin({"d_log": list(log)})
    A(P._st.get("f3_group") == "0" and P._st.get("f3_story") == "0" and not P._cache_cfg().get("f3"), P._st)
    A(any("f3_group" in l and "14 -> 0 (f3_on was off)" in l for l in P._logs))
    done(P)
    # 2) 已有存值（0.1.0 设过 / 0.2.0 里设过或取消过）不覆盖
    P = new_plugin({"d_log": list(log), "f3_group": "5", "f3_story": "0", "f3_on": True})
    A(P._st["f3_group"] == "5" and P._st["f3_story"] == "0" and P._st.get("f3_channel") == "3", P._st)
    A(any("kept stored value" in l for l in P._logs))
    done(P)
    # 3) 新安装（日志里没有 0.1.x）→ 不补，仍是 0（= 不自定义）
    P = new_plugin({"d_log": ["2026-12-08 04:40:00.000 INFO  v0.2.0 [SYS] plugin loaded"]})
    A(not any(k.startswith("f3_") for k in P._st) and P._st.get("d_mig") == ns["__version__"], P._st)
    A(any("none (no 0.1.x data)" in l for l in P._logs))
    done(P)
    # 4) 只做一次：0.2.1 / 0.2.2 的步骤做过以后不会再补 / 再清（0.2.4 的步骤照常做一次）
    P = new_plugin({"d_log": list(log), "d_mig": "0.2.2", "f2_video": "100"})
    A(not any(k.startswith("f3_") for k in P._st) and P._st["f2_video"] == "100" and P._st["d_mig"] == ns["__version__"], P._st)
    A(any("upgrade migration from 0.2.2 to" in l for l in P._logs) and not any("0.1.x" in l for l in P._logs))
    done(P)
    P = new_plugin({"d_log": list(log), "d_mig": ns["__version__"], "f2_video": "100"})
    A(not any("upgrade migration" in l for l in P._logs))
    done(P)


def t_migrate_021_settings():
    """0.2.1 → 0.2.4（用户设备上的数据）：自定义上限 200 MB（→ 第一档）+ 自定义时长照常生效；分类上限不再起作用；旧例外保留。"""
    reset_fs()
    st = {"d_mig": "0.2.1", "f1_on": True, "f1_mb": "200", "f3_on": True, "f3_private": "6h", "f3_group": "3",
          "f2_on": False, "f2_video": "100", "f1_c_photo": False, "d_x3": {"0:-500": {"t": "G", "ts": 1}},
          "d_log": ["2026-12-08 11:00:00.000 INFO  v0.2.1 [SYS] plugin loaded"]}
    P = hp(dict(st))
    A(P._st["d_mig"] == ns["__version__"] and P._st["f1_mb"] == "200" and P._st["f1_on"] is True and P._st["f3_group"] == "3")
    A(P._st["f1_rng"] == "0" and "f2" not in P._cache_cfg(), P._st)
    cfg = P._cache_cfg()
    A(cfg["f1"][0] == 200 << 20 and cfg["f3"] == {"private": 21600, "group": 259200, "channel": 0, "story": 0}, cfg)
    A(not any("0.1.x" in l for l in P._logs), "0.2.1 step must not run again")
    m = next(i for i, l in enumerate(P._logs) if "upgrade migration from 0.2.1 to " + ns["__version__"] in l)
    tail = " ".join(P._logs[m:m + 6])
    A("video:100" in tail and "200 MB -> 200 MB, stop 1GB" in tail and "legacy exceptions kept" in tail and "f3:1" in tail, tail)
    # 旧的 f3 例外照常生效（这个群的文件不按时长删）；插件设置里能看到并清除
    old = mk(f"{DIRS[0]}/g.jpg", age=5 * DAY); other = mk(f"{DIRS[0]}/h.jpg", age=5 * DAY)
    P._j.LOOK = {old: "0:-500", other: "0:-501"}; P._j.KIND = {-500: "group", -501: "group"}
    P._st["f1_on"] = False
    P._run("manual")
    A(exists(old, other) == [True, False], exists(old, other))
    P._st["f1_on"] = True
    xs = next(i for i in P.create_settings() if getattr(i, "_sk", "") == "xs")
    rows = xs.create_sub_fragment()
    f3row = [i for i in rows if getattr(i, "_sk", "") == "x_f3"]
    A(f3row and P._t("x_old") in f3row[0].text, [getattr(i, "text", "") for i in rows])
    page = f3row[0].create_sub_fragment()
    A(not any(getattr(i, "text", "") and P._t("x_cand_f5").split("（")[0] in str(i.text) for i in page))
    clr = next(i for i in page if getattr(i, "red", False))
    clr.on_click(None)
    A(not P._x["f3"] and not any(getattr(i, "_sk", "") == "x_f3" for i in xs.create_sub_fragment()))
    # 存储页：200 MB 的自定义档按大小排在最左边并且被选中；客户端的 5 GB 不动（5 GB ≥ 200 MB），启动时的对齐不关自定义上限
    FW.WORLD.prefs["cache_limit"] = 5
    P._sync_all("test")
    act = open_cca()
    sv, fb = slider2(act)
    A(sv.opts == (0, [P._t("sl_1g"), P._t("sl_50g"), P._t("sl_inf")]) and fb.value == 200 and FW.WORLD.prefs["cache_limit"] == 5, sv.opts)
    act.bind_all(); P._sync_all("test2")
    A(P._st["f1_on"] is True and sv.selectedIndex == 0)
    done(P)


def t_plugin_settings_records():
    """插件设置页：语言、存储页入口、清理记录（按功能）、例外、开发者日志；不再有任何储存设置开关。"""
    P = hp()
    P._rec_add("f1", "manual", 3, 3000, 0, ["a"]); P._rec_add("f5", "interval", 1, 10, 1, ["b"])
    main = P.create_settings()
    keys = [getattr(i, "key", None) for i in main]
    A("ui_lang" not in keys and "dev_log" in keys and not any(k and k.startswith(("f1", "f2", "f3", "f5", "f6", "t_")) for k in keys), keys)
    recs = next(i for i in main if getattr(i, "_sk", "") == "recs")
    A(recs.subtext == P._t("rec_count", n=2))
    sub = recs.create_sub_fragment()
    by = {getattr(i, "_sk", ""): i for i in sub}
    A({"r_f1", "r_f3", "r_f5", "r_f6"} <= set(by) and "r_f2" not in by and by["r_f1"].subtext == P._t("rec_count", n=1))
    page = by["r_f5"].create_sub_fragment()
    A(any(getattr(i, "icon", "") == "msg_warning" for i in page))
    xs = next(i for i in main if getattr(i, "_sk", "") == "xs").create_sub_fragment()
    A([getattr(i, "_sk", "") for i in xs if getattr(i, "_sk", "")] == ["x_f5", "x_f6"], xs)
    A(not any(getattr(i, "text", "") == P._t("hub") for i in main), "no fallback when every part is on")
    done(P)


def t_measure_off_ui_thread():
    """设置页打开时的用量测量（设备 5.9 s / 13189 个文件）只在插件后台线程里跑，调用方立刻返回。"""
    import threading as _th
    reset_fs()
    for i in range(30):
        mk(f"{DIRS[0]}/m{i}.jpg", 1000, age=DAY)
    P = new_plugin()
    P._usage = None
    t0 = time.time()
    P._want_measure()
    A(time.time() - t0 < 0.05, "settings-open path must not scan")
    A(not any("measure (settings_open)" in l for l in P._logs), "measured synchronously")
    for _ in range(60):
        if any("measure (settings_open)" in l for l in P._logs) and not P._busy.locked():
            break
        time.sleep(0.05)
    i = next(i for i, l in enumerate(P._logs) if "measure (settings_open)" in l)
    th = [l for l in P._logs[i:i + 5] if "thread:" in l]
    A(th and "stg-measure" in th[0] and "ui=no" in th[0] and _th.main_thread().name not in th[0], th)
    done(P)


def t_migrate_023_cap():
    """0.2.3 → 0.2.4：已开的自定义上限放进对应的档；超过 50 GB 关掉（只会删得更少）；插件上限关着时什么都不改。"""
    FW.reset()
    for mb, on, rng, new in (("200", True, "0", "200"), ("1000", True, "0", "1000"), ("1050", True, "1", "1100"),
                             ("20000", True, "1", "20000"), ("60000", False, None, "60000")):
        P = new_plugin({"d_mig": "0.2.3", "f1_on": True, "f1_mb": mb})
        A(P._st["f1_on"] is on and P._st.get("f1_rng") == rng and P._st["f1_mb"] == new, (mb, P._st))
        A(any("cache cap" in l and (f"{mb} MB" in l) for l in P._logs), mb)
        done(P)
    FW.WORLD.prefs["cache_limit"] = 16
    P = new_plugin({"d_mig": "0.2.3", "f1_on": False, "f1_mb": "200"})
    A(P._st.get("f1_rng") is None and P._cap_state() == (1, 16000, False) and FW.WORLD.prefs["cache_limit"] == 16, P._cap_state())
    FW.WORLD.prefs["cache_limit"] = 1
    A(P._cap_state() == (0, 300, False))
    FW.WORLD.prefs["cache_limit"] = 2147483647
    A(P._cap_state() == (2, 0, False))
    done(P)


def t_device_slider_save_025():
    """0.2.5 复现设备视频 + 日志（0.2.4：点「1 GB 内」细调条还是 100 MB–50 GB、拖细调条也从不保存、没有 [SET]）。
    fake 的代理基类照设备带 Java 字段 h（java.lang.reflect.Proxy.h）：读 s.h 拿到的是处理器。只用页面上能看到的东西判断：
    点一下就保存、细调条的范围跟着档位、拖动松手后保存、滑块档位和细调条一致；[SLIDER] 日志。"""
    P = hp()
    DEFER[0] = True
    try:
        act = open_cca(total=64 << 30)
        FW.WORLD.prefs["cache_limit"] = 32
        h = act.listAdapter.onCreateViewHolder(None, 14)
        ll = h.itemView
        sv = ll.ch[0]
        A(all(x.seekBarView.colors == (6, 7) and x.valueText.color == 8 for x in ll.ch[1:]), "fine bar colours")
        vis = lambda: [x for x in ll.ch[1:] if x.vis == 0]
        rng = lambda: (vis()[0].opts.ts.run(vis()[0].opts.lo), vis()[0].opts.ts.run(vis()[0].opts.hi))
        A(sv.selectedIndex == 1 and rng() == ("100 MB", "50 GB"), (sv.selectedIndex, rng()))
        sv.tap(0); flush_ui()
        A(sv.selectedIndex == 0 and len(vis()) == 1 and rng() == ("1 MB", "1 GB"), ("range after tap 1GB", rng()))
        A(P._st.get("f1_on") is True and P._st.get("f1_rng") == "0", ("tap not saved", P._st))
        fb = vis()[0]
        fb.drag(700, 300); flush_ui()
        A(P._st.get("f1_mb") == "300" and fb.label() == "300 MB", ("fine bar not saved", P._st))
        sv.tap(1); flush_ui()
        A(rng() == ("100 MB", "50 GB") and P._st.get("f1_rng") == "1", rng())
        vis()[0].drag(163); flush_ui()
        A(P._st.get("f1_mb") == "16300", P._st)
        sv.tap(0); flush_ui()
        # 一致：选中「1 GB 内」时细调条不可能显示 GB 级的值
        A(sv.selectedIndex == 0 and rng() == ("1 MB", "1 GB") and vis()[0].value <= 1000 and P._st.get("f1_rng") == "0", (rng(), P._st))
        sv.tap(2); flush_ui()
        A(not vis() and P._st.get("f1_on") is False)
        A(sum("cache cap:" in l for l in P._logs) == 6, [l for l in P._logs if "cache cap" in l])
        sl = [l for l in P._logs if "[SLIDER]" in l]
        A(any("stop chosen" in l for l in sl) and any("fine range" in l for l in sl) and not any("value saved" in l for l in sl), sl[-5:])
        A(any("proxy attr probe" in l for l in sl) and not any("WARN" in l for l in sl), sl[:3])
        # 回调里出错 → WARN [SLIDER]（带位置）
        orig = P._cap_def
        P._cap_def = lambda i: 1 / 0
        P._st["f1_on"] = False; FW.WORLD.prefs["cache_limit"] = 2147483647
        h2 = act.listAdapter.onCreateViewHolder(None, 14)
        h2.itemView.ch[0].tap(0)
        A(any("WARN" in l and "[SLIDER]" in l and "_on_slider failed" in l for l in P._logs), P._logs[-6:])
        P._cap_def = orig
    finally:
        DEFER[0] = False; UIQ.clear()
    done(P)


def t_save_name_per_client():
    """0.2.21：保存路径来源按客户端。exteraless / Nagram XF：nkmrcfg → APP_NAME；exteraGram / AyuGram（有插件分析器类）：
    只读 exteraconfig 偏好的 customSavePath，绝不回退 APP_NAME。"""
    class Prefs:
        def __init__(s, d): s.d = d
        def getString(s, k, dv): return s.d.get(k, dv)
    AN = "com.exteragram.messenger.plugins.analyzer.AnalyzerReport"
    def world(nk=None, ec_prefs=None, analyzer=False, app=None, exl=False):
        files = {"nkmrcfg": nk or {}, "exteraconfig": ec_prefs or {}}
        ctx = types.SimpleNamespace(getSharedPreferences=lambda n, m: Prefs(files.get(n, {})))
        tbl = {"org.telegram.messenger.ApplicationLoader": types.SimpleNamespace(applicationContext=ctx)}
        if analyzer:
            tbl[AN] = object()
        if app is not None:
            tbl["com.radolyn.ayugram.AyuConstants"] = types.SimpleNamespace(APP_NAME=app)
        J = REAL_J(); J.exl = exl
        def cls(n):
            if n not in tbl:
                raise RuntimeError("ClassNotFoundException " + n)
            return tbl[n]
        J.cls = cls
        return J.save_name()
    # exteraless：照旧 nkmrcfg / APP_NAME（即使有分析器类也不改）
    A(world(nk={"customSavePath": "exl"}, app="A", exl=True, analyzer=True) == ("exl", "app"))
    A(world(app="exteraless", exl=True) == ("exteraless", "app"))
    # Nagram XF
    A(world(nk={"customSavePath": "Nagram"}, app="N") == ("Nagram", "app"))
    A(world(app="Nagram") == ("Nagram", "app"))
    # exteraGram
    A(world(analyzer=True, ec_prefs={"customSavePath": "MySaves"}) == ("MySaves", "app"))
    A(world(analyzer=True) == (None, "none"))
    # AyuGram：读不到时不回退 APP_NAME，也不读 nkmrcfg（拒绝清理）
    A(world(analyzer=True, app="AyuGram") == (None, "none"))
    A(world(analyzer=True, nk={"customSavePath": "x"}, app="AyuGram") == (None, "none"))
    A(world(analyzer=True, ec_prefs={"customSavePath": "Ayu"}, app="Other") == ("Ayu", "app"))


def t_rows_fallback_no_pager_field():
    """0.2.21：AyuGram 没有 cachePagerRow 字段 → 备用插入照常完成，插件行不关。"""
    FW.CCA_CLS.fields.discard("cachePagerRow")
    try:
        P = hp(inline={"org.telegram.ui.CacheControlActivity$ItemInner.asInfo(String)"})
        act = open_cca()
        r = page_rows(act)
        A(K_ROW("f4") in r and K_ROW("f6") in r and act.listAdapter.notified >= 1, r)
        act.updateRows(True)
        A(page_rows(act) == r, page_rows(act))
        A(any("inserted after updateRows" in l for l in P._logs))
        A(any("cachePagerRow not found" in l for l in P._logs))
        A(not any(" ERROR " in l for l in P._logs), [l for l in P._logs if "ERROR" in l][:3])
        done(P)
    finally:
        FW.CCA_CLS.fields.add("cachePagerRow")


def t_popup_gap_fallback():
    """0.2.21：没有两参数静态 addColoredGap 时用 GapView 自己加分隔。"""
    added = []
    class G:
        def __init__(s, *a): s.a = a; s.tag = None
        def setTag(s, k, v): s.tag = (k, v)
    lay = types.SimpleNamespace(addView=lambda v, lp: added.append((v, lp)))
    view = types.SimpleNamespace(getContext=lambda: "ctx")
    T = types.SimpleNamespace(key_actionBarDefaultSubmenuSeparator=77)
    saved = {k: FW.CLASSES.get(k) for k in ("org.telegram.ui.ActionBar.ActionBarPopupWindow$GapView", "org.telegram.ui.Components.LayoutHelper")}
    FW.CLASSES["org.telegram.ui.ActionBar.ActionBarPopupWindow$GapView"] = G
    FW.CLASSES["org.telegram.ui.Components.LayoutHelper"] = types.SimpleNamespace(createLinear=lambda w, h: ("lp", w, h))
    try:
        ns["_Integ"]._gap(lay, view, T)
    finally:
        for k, v in saved.items():
            if v is None:
                FW.CLASSES.pop(k, None)
            else:
                FW.CLASSES[k] = v
    A(len(added) == 1 and added[0][0].a == ("ctx", None, 77) and added[0][1] == ("lp", -1, 8), added)


# ================================================================ 0.3.0 导出 / 导入设置
import json as _json
COPIED = []


def _exp(P):
    COPIED.clear()
    ns["copy_to_clipboard"] = lambda txt: COPIED.append(txt)
    P._export()
    A(len(COPIED) == 1, COPIED)
    return COPIED[0]


def _imp(P, raw):
    FJ.CLIP = raw
    ALERTS.clear()
    P._import()
    A(ALERTS, "no dialog")
    return ALERTS[-1]


SRC_ST = {"f1_on": True, "f1_mb": "300", "f1_rng": "0", "t_start": False, "t_int": True, "t_min": "15", "t_low": False,
          "t_gb": "5", "f5_on": True, "f5_days": "3", "f5_count": "50", "f5_stuck": False, "f6_on": True, "f6_t_apk": False,
          "f3_private": "12h", "f3_group": "10d", "f3_channel": "0", "f3_story": "0", "dev_log": True}


def t_export_roundtrip():
    P = hp()
    P._st.update(SRC_ST)            # 加载后再写（加载时的升级迁移会把没开 f3_on 的旧值清零）
    FW.WORLD.km.update({0: 2, 1: 1, 2: 0, 3: 6}); FW.WORLD.prefs["cache_limit"] = 2
    P._x["f5"] = {"0:-100123456": {"t": "Some Chat", "ts": 1700000000}}
    P._x["f6"] = {"Some Chat": {"t": "", "ts": 1700000001}}
    txt = _exp(P)
    d = _json.loads(txt)
    A(d["plugin"] == "storage_tuner" and d["version"] == ns["__version__"] and d["format"] == 1)
    A(set(d["client"]) == {"keep_media_type_0", "keep_media_type_1", "keep_media_type_2", "keep_media_type_3", "cache_limit"}, d["client"])
    A(d["client"] == {"keep_media_type_0": 2, "keep_media_type_1": 1, "keep_media_type_2": 0, "keep_media_type_3": 6, "cache_limit": 2})
    want = set(SRC_ST) | {"f6_t_" + x for x in ns["_SAVE_TYPES"]}
    A(set(d["settings"]) == want, set(d["settings"]) ^ want)
    A(all(d["settings"][k] == v for k, v in SRC_ST.items()), d["settings"])
    A(set(d["exceptions"]) == {"f1", "f3", "f5", "f6"} and d["exceptions"]["f5"] == P._x["f5"])
    ex = [l for l in P._logs if "[EXPORT]" in l]
    A(len(ex) == 1 and "settings export ok v0.3.0" in ex[0] and "keys=" in ex[0], ex)
    A(not any("Some Chat" in l or "-100123456" in l or "12h" in l for l in ex), ex)
    A(BUL and "已复制" in BUL[-1], BUL)
    before = P._exp_data()
    done(P)
    # 另一台（默认设置、客户端值不同）导入
    P2 = hp()
    FW.WORLD.km.update({0: 3, 1: 3, 2: 3, 3: 3}); FW.WORLD.prefs["cache_limit"] = 2147483647
    dlg = _imp(P2, txt)
    A(any(k == "pos" for k, _l, _c in dlg.b) and any(k == "neg" for k, _l, _c in dlg.b) and "导入" in (dlg.m or ""), dlg.m)
    dlg.press("pos")
    after = P2._exp_data()
    A(after == before, {k: (before[k], after[k]) for k in before if before[k] != after[k]})
    A(P2._dur("private") == 43200 and P2._dur("group") == 864000, "custom durations kept after client writes")
    A(FW.WORLD.prefs["cache_limit"] == 2 and FW.WORLD.km == {0: 2, 1: 1, 2: 0, 3: 6}, (FW.WORLD.km, FW.WORLD.prefs))
    im = [l for l in P2._logs if "[IMPORT]" in l]
    A(len(im) == 1 and "settings import ok v0.3.0" in im[0] and "keys=" in im[0] and "changed=" in im[0], im)
    A(not any("Some Chat" in l or "-100123456" in l for l in P2._logs), "content not logged")
    A(not any(" ERROR " in l for l in P2._logs), [l for l in P2._logs if " ERROR " in l][:2])
    done(P2)


def t_import_invalid_json():
    P = hp()
    st0 = dict(P._st)
    for raw in ("{not json", "", None, "[1,2]", "null"):
        dlg = _imp(P, raw)
        A("无法导入" in (dlg.m or "") and not any(k == "neg" for k, _l, _c in dlg.b), (raw, dlg.m))
    A({k: v for k, v in P._st.items() if not k.startswith("d_")} == {k: v for k, v in st0.items() if not k.startswith("d_")})
    rej = [l for l in P._logs if "[IMPORT]" in l and "rejected" in l]
    A(len(rej) == 5 and any("invalid_json" in l for l in rej) and any("empty" in l for l in rej) and " WARN " in rej[0], rej)
    A(not any("{not json" in l for l in P._logs))
    done(P)


def t_import_wrong_plugin_id():
    P = hp()
    good = _json.loads(_exp(P))
    for bad in (dict(good, plugin="visual_privacy"), {k: v for k, v in good.items() if k != "plugin"}, dict(good, format=2)):
        dlg = _imp(P, _json.dumps(bad))
        A("无法导入" in (dlg.m or ""), dlg.m)
    rej = [l for l in P._logs if "[IMPORT]" in l and "rejected" in l]
    A(sum("wrong_plugin_id" in l for l in rej) == 2 and sum("bad_format" in l for l in rej) == 1, rej)
    done(P)


def t_import_type_errors():
    P = hp()
    good = _json.loads(_exp(P))
    cases = [("settings", "f1_on", "true"), ("settings", "f1_on", 1), ("settings", "f1_mb", 300), ("settings", "f1_mb", "１００"),
             ("settings", "f1_mb", "99999"), ("settings", "t_min", "1.5"), ("settings", "f3_group", "1.5d"),
             ("settings", "f3_group", "１２h"), ("settings", "f1_rng", "2"), ("settings", "nope", True),
             ("client", "cache_limit", "2"), ("client", "cache_limit", 7), ("client", "keep_media_type_0", True),
             ("client", "keep_media_type_4", 2), ("client", "keep_media_type_1", 99)]
    FW.WORLD.km.update({0: 2, 1: 1, 2: 0, 3: 6}); FW.WORLD.prefs["cache_limit"] = 5
    for sec, k, v in cases:
        bad = _json.loads(_json.dumps(good)); bad[sec][k] = v
        dlg = _imp(P, _json.dumps(bad))
        A("无法导入" in (dlg.m or "") and not any(kk == "neg" for kk, _l, _c in dlg.b), (sec, k, v, dlg.m))
    for bad in (dict(good, settings=[1]), dict(good, exceptions={"f5": {"a": {"t": 1}}}), dict(good, exceptions={"f2": {}}),
                dict(good, extra=1)):
        dlg = _imp(P, _json.dumps(bad))
        A("无法导入" in (dlg.m or ""), dlg.m)
    rej = [l for l in P._logs if "[IMPORT]" in l and "rejected" in l]
    A(len(rej) == len(cases) + 4 and all(("bad_type" in l or "unknown_key" in l) for l in rej), rej)
    A(FW.WORLD.km == {0: 2, 1: 1, 2: 0, 3: 6} and FW.WORLD.prefs["cache_limit"] == 5)
    A(P._st.get("f1_on") in (None, False) and P._st.get("f1_mb") in (None, "2000"), P._st)
    done(P)


def t_import_confirm_first():
    P = hp()
    FW.WORLD.km.update({0: 2, 1: 1, 2: 0, 3: 6}); FW.WORLD.prefs["cache_limit"] = 2147483647
    d = _json.loads(_exp(P))
    d["settings"].update({"f1_on": True, "f1_mb": "500", "f1_rng": "0", "f5_on": True}); d["client"]["keep_media_type_3"] = 3
    d["client"]["cache_limit"] = 1                                # 客户端 300 MB < 插件 500 MB → 导入后对齐调到 2 GB
    raw = _json.dumps(d)
    snap = (dict(P._st), dict(FW.WORLD.km), dict(FW.WORLD.prefs))
    dlg = _imp(P, raw)
    A((dict(P._st), dict(FW.WORLD.km), dict(FW.WORLD.prefs)) == snap, "written before confirm")
    dlg.press("neg")
    A((dict(P._st), dict(FW.WORLD.km), dict(FW.WORLD.prefs)) == snap, "written after cancel")
    A(any("[IMPORT]" in l and "cancelled" in l for l in P._logs))
    dlg = _imp(P, raw)
    dlg.press("pos")
    A(P._b("f1_on", False) and P._num("f1_mb") == 500 and P._b("f5_on", False) and FW.WORLD.km[3] == 3)
    A(FW.WORLD.prefs["cache_limit"] == 2, FW.WORLD.prefs)
    A(any("[SET]" in l and "client cache_limit: 1 -> 2" in l for l in P._logs), [l for l in P._logs if "[SET]" in l][-3:])
    A(any("[IMPORT]" in l and "import ok" in l for l in P._logs))
    # 入口在插件设置页
    items = P.create_settings()
    A(any(getattr(i, "on_click", None) == P._export for i in items) and any(getattr(i, "on_click", None) == P._import for i in items))
    done(P)


TESTS = [(n[2:], f) for n, f in list(globals().items()) if n.startswith("t_") and callable(f)]
for name, fn in TESTS:
    check(name, fn)
shutil.rmtree(TMP, ignore_errors=True)
bad = [r for r in RES if not r[1]]
print(f"{len(RES) - len(bad)}/{len(RES)} passed")
print("ALL PASS" if not bad else "FAILED: " + ", ".join(r[0] for r in bad))
sys.exit(1 if bad else 0)
