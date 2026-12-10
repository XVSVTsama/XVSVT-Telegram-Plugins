# 储存细化 0.2.2–0.2.4 mock 测试用的假 Java 世界：按 exteraless / Nagram XF 的 CacheControlActivity、KeepMediaPopupView、
# CacheByChatsController、RecyclerListView、SlideChooseView 源码结构模拟（字段名、方法签名、updateRows 的建表顺序都照抄），
# 并带一个最小的 Xposed 风格分发器：方法被 hook 后，调用时依次执行 before → 原方法（未 setResult 时）→ after。
import types

HOOKS = {}            # method key -> [handler]
CALLS = []            # (what, ...) 调用记录
INLINED = set()       # 这里的 method key 模拟「被编译器内联」：调用时不走 Hook
FAIL_HOOK = set()     # hook_method 对这些 method key 返回 None
WORLD = types.SimpleNamespace()


def reset():
    HOOKS.clear(); CALLS.clear(); INLINED.clear(); FAIL_HOOK.clear(); PROXY_LOG.clear()
    WORLD.prefs = {"cache_limit": 2147483647}
    WORLD.km = {0: 2, 1: 1, 2: 0, 3: 6}          # 客户端默认：私聊永久、群 1 月、频道 1 周、动态 2 天
    WORLD.fragments = []
    WORLD.popups = []         # 0.2.4：AlertsCreator.createSimplePopup 显示过的弹出菜单（PopLayout）
    WORLD.locale = {1: "KeepMediaInfoPart text", 2: "MaxCacheSizeInfo text", 3: "Max cache size", 4: "No limit",
                    5: "StorageUsageInfo text"}



class Param:
    def __init__(s, this, args):
        s.thisObject, s.args, s._r, s._set = this, list(args), None, False

    def getResult(s):
        return s._r

    def setResult(s, v):
        s._r, s._set = v, True


def call(key, this, args, orig):
    hs = [] if key in INLINED else list(HOOKS.get(key, []))
    p = Param(this, args)
    for h in hs:
        h.before_hooked_method(p)
    if not p._set:
        p._r = orig(*p.args)
    for h in hs:
        h.after_hooked_method(p)
    return p._r


# ---------------------------------------------------------------- 反射
class PT:
    def __init__(s, n): s.n = n
    def getSimpleName(s): return s.n


class FMethod:
    def __init__(s, cls, name, pts, fn=None):
        s.cls, s.name, s.pts, s.fn = cls, name, pts, fn
        s.key = f"{cls.name}.{name}({','.join(pts)})"
    def getName(s): return s.name
    def getParameterTypes(s): return [PT(p) for p in s.pts]
    def setAccessible(s, v): pass
    def invoke(s, obj, *a):
        CALLS.append(("invoke", s.key))
        return s.fn(obj, *a)


class FField:
    def __init__(s, name): s.name = name
    def setAccessible(s, v): pass
    def get(s, obj): return getattr(obj, s.name)
    def set(s, obj, v): setattr(obj, s.name, p2j(v))
    def setInt(s, obj, v): setattr(obj, s.name, int(v))


class FClass:
    def __init__(s, name, methods=(), fields=(), inner=(), sup=None):
        s.name, s.methods, s.fields, s.inner, s.sup = name, list(methods), set(fields), list(inner), sup
    def getDeclaredMethods(s): return list(s.methods)
    def getDeclaredField(s, n):
        if n in s.fields:
            return FField(n)
        raise RuntimeError("NoSuchFieldException " + n)
    def getSuperclass(s): return s.sup
    def getDeclaredClasses(s): return list(s.inner)
    def getSimpleName(s): return s.name.rsplit(".", 1)[-1].rsplit("$", 1)[-1]
    def getName(s): return s.name
    def method(s, name):
        return [m for m in s.methods if m.name == name][-1]     # 有重载时取最后一个（updateRows(boolean)）


class JList(list):
    def add(s, *a):
        if len(a) == 1:
            s.append(a[0])
        else:
            s.insert(a[0], a[1])
        return True
    def get(s, i): return s[i]
    def size(s): return len(s)


# ---------------------------------------------------------------- CacheControlActivity
VT = dict(TEXT=0, INFO=1, HEADER=3, KEEP=7, PAGER=8, CHART=9, SECTION=11, CLEAR=13, MAX=14)
CCA_N = "org.telegram.ui.CacheControlActivity"


class ItemInner:
    def __init__(s, vt, a=None, ent=None, *more):
        s.viewType, s.selectable = vt, True
        s.keepMediaType, s.headerName, s.text, s.entities = -1, None, None, None
        if isinstance(a, int) and ent is None and not more:
            s.keepMediaType = a
        else:
            s.headerName, s.entities = a, ent

    @staticmethod
    def asInfo(text):
        def orig(t):
            it = ItemInner(VT["INFO"]); it.text = t
            return it
        return call(II_CLS.method("asInfo").key, None, [text], orig)

    @staticmethod
    def getClass():
        return II_CLS

    def __repr__(s):
        return f"<{s.viewType}:{s.headerName or s.text or s.keepMediaType}>"


class Holder:
    def __init__(s, vt, view, pos=0): s.vt, s.itemView, s.pos = vt, view, pos
    def getItemViewType(s): return s.vt
    def getAdapterPosition(s): return s.pos


class Cell:
    def getWidth(s): return 100
    def getHeight(s): return 48
    def __init__(s, *a): s.text = s.value = None; s.tag = None; s.lst = None; s.checked = False; s.kw = {}; s.vis = 0
    def setTextAndValue(s, t, v, *a): s.text, s.value = str(t), (None if v is None else str(v))
    def setTextAndValueAndColorfulIcon(s, t, v, *a): s.text, s.value = str(t), str(v)
    def setValue(s, v, anim): s.value = str(v)
    def setSubtitle(s, v): s.kw["sub"] = v
    def setTag(s, t): s.tag = t
    def getTag(s): return s.tag
    def findViewWithTag(s, t): return next((v for v in s.__dict__.get("kids", []) if v.tag == t), None)
    def addView(s, v, *a): s.__dict__.setdefault("kids", []).append(v)
    def setVisibility(s, v): s.vis = v
    def getVisibility(s): return s.vis
    def setChecked(s, c, *a): s.checked = bool(c)
    def setColors(s, *a): pass
    def setClickable(s, *a): pass
    def setFocusable(s, *a): pass
    def setOnClickListener(s, l): s.lst = p2j(l)
    def click(s): s.lst.onClick(s)
    def __getattr__(s, n):
        if n.startswith("__"):
            raise AttributeError(n)
        def f(*a):
            CALLS.append(("cell", n, a))
            if n in ("setTextAndCheck", "setTextAndValueAndCheck"):
                s.text, s.checked = str(a[0]), bool(a[2] if n == "setTextAndValueAndCheck" else a[1])
            elif n in ("setText", "setTextAndIcon", "setTextAndValueAndIcon"):
                s.text = str(a[0])
                if n == "setTextAndValueAndIcon":
                    s.value = str(a[1])
            elif n == "setVisibility":
                s.vis = a[0]
            elif n == "setChecked":
                s.checked = bool(a[0])
            elif n == "setSubtext":
                s.kw["sub"] = str(a[0])
            elif n == "isChecked":
                return s.checked
        return f


class SlideChooseView(Cell):
    """同 SlideChooseView.java：setOptions(selected, options...)；触摸时先给 OnTouchListener，再由 onTouchEvent 处理：
    UP 时如果停的档位变了就 setOption → callback.onOptionSelected，最后 callback.onTouchEnd()；CANCEL 不选档位。"""
    def __init__(s, *a):
        super().__init__(); s.callback = None; s.opts = None; s.optionsStr = None; s.selectedIndex = 0; s.touch = None
    def setOptions(s, i, vals):
        s.optionsStr, s.selectedIndex = list(vals), int(i)
        s.opts = (i, list(vals)); CALLS.append(("slider_opts", i, list(vals)))
    def getSelectedIndex(s): return s.selectedIndex
    def setOnTouchListener(s, l): s.touch = p2j(l) if l is not None else None
    def isAttachedToWindow(s): return True
    def getClass(s): return FClass("org.telegram.ui.Components.SlideChooseView")
    def _ev(s, a):
        if s.touch is not None:
            r = s.touch.onTouch(s, MotionEvent(a))
            assert r is False, "touch listener must not consume"
    def drag_to(s, i):
        """按住拖到第 i 档（MOVE 期间 setOption），还没抬手。"""
        s._ev(0); s._ev(2)
        if i != s.selectedIndex:
            s.selectedIndex = i
            s.callback.onOptionSelected(i)
        s._ev(2)
    def release(s):
        s._ev(1); s.callback.onTouchEnd()
    def tap(s, i):
        s._ev(0); s._ev(1)
        if i != s.selectedIndex:
            s.selectedIndex = i
            s.callback.onOptionSelected(i)
        s.callback.onTouchEnd()
    def scroll_away(s):
        s._ev(0); s._ev(3); s.callback.onTouchEnd()
    def a11y(s, i):
        s.selectedIndex = i; s.callback.onOptionSelected(i)


class MotionEvent:
    def __init__(s, a): s.a = a
    def getAction(s): return s.a


class ClientSliderCb:
    def __init__(s, options): s.options = options
    def onOptionSelected(s, i): WORLD.prefs["cache_limit"] = s.options[i]     # 同 Java：越界时 IndexOutOfBounds
    def onTouchEnd(s): pass


class ListAdapter:
    def __init__(s, act): s.this_0 = act; s.notified = 0
    def notifyDataSetChanged(s): s.notified += 1
    def setItems(s, old, new): CALLS.append(("setItems", len(old), len(new)))

    def onBindViewHolder(s, holder, pos):
        def orig(h, p):
            item = s.this_0.itemInners.get(p)
            if h.getItemViewType() == VT["KEEP"]:
                t = item.keepMediaType
                vals = WORLD.km
                if t not in vals:
                    raise IndexError("keepMediaByTypes[%d]" % t)   # 同 Java：未知类型会越界崩溃
                h.itemView.setTextAndValueAndColorfulIcon(["Private", "Groups", "Channels", "Stories"][t],
                                                          f"km{vals[t]}", True, 1, 2, 3, True)
        return call(LA_CLS.method("onBindViewHolder").key, s, [holder, pos], orig)

    def isEnabled(s, holder):
        def orig(h):
            return h.getItemViewType() in (VT["KEEP"], VT["SECTION"])
        return call(LA_CLS.method("isEnabled").key, s, [holder], orig)

    def onCreateViewHolder(s, parent, vt):
        def orig(p, v):
            if v == VT["MAX"]:
                sc = SlideChooseView()
                opts = [5, 16, 32, 2147483647]
                sc.callback = ClientSliderCb(opts)
                cur = WORLD.prefs.get("cache_limit", 2147483647)
                sc.setOptions(opts.index(cur) if cur in opts else len(opts) - 1, ["5 GB", "16 GB", "32 GB", "No limit"])
                return Holder(v, sc)
            return Holder(v, Cell())
        return call(LA_CLS.method("onCreateViewHolder").key, s, [parent, vt], orig)


# ListAdapter 的外部类引用字段名是 this$0（Python 里不能这样命名，FField 读 this_0）
class _OuterField(FField):
    def get(s, obj): return obj.this_0


class LAClass(FClass):
    def getDeclaredField(s, n):
        if n == "this$0":
            return _OuterField(n)
        return super().getDeclaredField(n)


class ClientClick:
    """客户端 CacheControlActivity 里的列表点击 lambda（只模拟 keepMediaType >= 0 的分支）。"""
    def __init__(s, act): s.act = act; s.clicked = []
    def onItemClick(s, view, pos, x, y):
        item = s.act.itemInners.get(pos)
        s.clicked.append(pos)
        if item.keepMediaType >= 0:
            pop = KeepMediaPopupView(s.act)
            pop.update(item.keepMediaType)
            pop.window = Window()
            s.act.last_popup = pop
    def hasDoubleTap(s, v, p): return False
    def onDoubleTap(s, v, p, x, y): pass


class ListView:
    def __init__(s, act):
        s.act = act; s.onItemClickListenerExtended = ClientClick(act); s.children = []; s.attached = True
    def isAttachedToWindow(s): return s.attached
    def getChildCount(s): return len(s._vis())
    def getChildAt(s, i): return s.children[i]
    def click(s, pos): s.onItemClickListenerExtended.onItemClick(Cell(), pos, 10.0, 20.0)
    def getAdapter(s): return s.act.listAdapter
    def getChildViewHolder(s, h): return h
    def _vis(s):
        CALLS.append(("rebindRows",))
        if s.act is not None and s.act.listAdapter is not None and not s.children:
            s.act.bound = s.act.bind_all()
        return s.children


class CCA:
    def __init__(s, total=64 << 30, pager=True):
        s.itemInners, s.oldItems = JList(), JList()
        s.totalDeviceSize, s.cachePagerRow, s.pager = total, -1, pager
        s.listView = s.listAdapter = None
        s.last_popup = None
        WORLD.fragments.append(s)

    def attach(s):
        s.listView, s.listAdapter = ListView(s), ListAdapter(s)

    def updateRows(s, animated=True):
        return call(CCA_CLS.method("updateRows").key, s, [animated], s._impl)

    def _impl(s, animated):
        s.oldItems.clear(); s.oldItems.extend(s.itemInners)
        L = s.itemInners
        L.clear()
        L.add(ItemInner(VT["CHART"], None, None))
        L.add(ItemInner(VT["CLEAR"], None, None))
        L.add(ItemInner.asInfo(WORLD.locale[5]))
        L.add(ItemInner(VT["HEADER"], "Auto-delete", None))
        for t in range(4):
            L.add(ItemInner(VT["KEEP"], t))
        L.add(ItemInner.asInfo(WORLD.locale[1]))
        if s.totalDeviceSize > 0:
            L.add(ItemInner(VT["HEADER"], WORLD.locale[3], None))
            L.add(ItemInner(VT["MAX"]))
            L.add(ItemInner.asInfo(WORLD.locale[2]))
        s.cachePagerRow = -1
        if s.pager:
            s.cachePagerRow = L.size()
            L.add(ItemInner(VT["PAGER"], None, None))
        if s.listAdapter is not None:
            if animated:
                s.listAdapter.setItems(s.oldItems, L)
            else:
                s.listAdapter.notifyDataSetChanged()

    def bind_all(s):
        out = []
        for i, it in enumerate(s.itemInners):
            h = Holder(it.viewType, Cell(), i)
            s.listAdapter.onBindViewHolder(h, i)
            out.append(h)
        return out


# ---------------------------------------------------------------- KeepMediaPopupView / CacheByChatsController
class LinearLayout:
    def __init__(s, *a): s.ch = []
    def getChildCount(s): return len(s.ch)
    def getChildAt(s, i): return s.ch[i]
    def indexOfChild(s, v): return s.ch.index(v) if v in s.ch else -1
    def removeView(s, v): s.ch.remove(v)
    def addView(s, v, i=None, *a):
        if isinstance(i, int):
            s.ch.insert(i, v)
        else:
            s.ch.append(v)
    def removeAllViews(s): s.ch = []
    def setOrientation(s, o): pass
    def setPadding(s, *a): pass
    def setGravity(s, g): pass
    def setLayoutParams(s, lp): s.lp = lp
    def setVisibility(s, v): s.vis = v
    def getContext(s): return "ctx"


class PopLayout(LinearLayout):
    """0.2.4：插件自己的弹出菜单（ActionBarPopupWindowLayout）。"""
    def __init__(s, *a): super().__init__(); s.window = None; s.fit = False
    @property
    def linearLayout(s): return s
    def setFitItems(s, v): s.fit = bool(v)
    def setParentWindow(s, w): s.window = w
    def measure(s, a, b): assert a == b == 1000 * 2 + 1
    def getMeasuredWidth(s): return 80
    def items(s): return [c for c in s.ch if isinstance(c, SubItem)]
    def item(s, text): return next(c for c in s.items() if c.text == text)


class Gap:
    pass


def _simple_popup(act, lay, view, x, y):
    assert view is not None and isinstance(x, float) and isinstance(y, float), (view, x, y)
    w = Window(); lay.window = w; lay.anchor = (x, y); WORLD.popups.append(lay)
    CALLS.append(("popup", len(lay.items())))
    return w


class SeekBar:
    def __init__(s): s.dragging = False; s.colors = None
    def isDragging(s): return s.dragging
    def setInnerColor(s, i): s.colors = (i, (s.colors or (0, 0))[1])
    def setOuterColor(s, o): s.colors = ((s.colors or (0, 0))[0], o)


class _TV:
    color = None
    def setTextColor(s, c): s.color = c


class SlideIntChooseView(Cell):
    """同 Cells/SlideIntChooseView.java：set(value, Options, whenChanged)；拖动时每变一格调一次 whenChanged.run(value)。"""
    def __init__(s, *a): super().__init__(); s.seekBarView = SeekBar(); s.valueText = _TV(); s.value = s.opts = s.cb = None; s.sets = 0
    def set(s, v, o, cb):
        s.value, s.opts, s.cb = int(v), o, p2j(cb); s.sets += 1
        A = (o.ts.run(o.lo), o.ts.run(s.value), o.ts.run(o.hi))
        assert all(isinstance(x, str) for x in A), A
    def label(s): return s.opts.ts.run(s.value)
    def drag(s, *vals, release=True):
        s.seekBarView.dragging = True
        for v in vals:
            v = max(s.opts.lo, min(s.opts.hi, v))
            if v != s.value:
                s.value = v; s.cb.run(v)
        if release:
            s.seekBarView.dragging = False


class Window:
    def __init__(s): s.dismissed = False
    def dismiss(s): s.dismissed = True


class SubItem(Cell):
    def __init__(s, text): super().__init__(); s.text = str(text); s.ricon = 0
    def setRightIcon(s, r): s.ricon = r; s.checked = True
    def getRightIcon(s): return types.SimpleNamespace(setColorFilter=lambda *a: None, setScaleX=lambda v: None, setScaleY=lambda v: None,
                                                     setVisibility=lambda v: setattr(s, "checked", v == 0))


class KeepMediaPopupView:
    def __init__(s, act):
        s.linearLayout = LinearLayout(); s.window = None; s.currentType = -1
        s.items = {}
        for n, v in (("oneDay", 3), ("twoDay", 6), ("oneWeek", 0), ("oneMonth", 1), ("forever", 2), ("delete", 4)):
            it = SubItem(n)
            it.setOnClickListener(types.SimpleNamespace(onClick=(lambda vv: lambda view: s._choose(vv))(v)))
            setattr(s, n, it); s.items[n] = it
            s.linearLayout.addView(it)
        s.linearLayout.addView(SubItem("description"))

    def _choose(s, v):
        if s.window: s.window.dismiss()
        CBC.setKeepMedia(s.currentType, v)

    def update(s, t):
        def orig(tt):
            s.currentType = tt
        return call(KMPV_CLS.method("update").key, s, [t], orig)


class CBC:
    @staticmethod
    def setKeepMedia(t, v):
        def orig(tt, vv):
            WORLD.km[tt] = vv
        return call(CBC_CLS.method("setKeepMedia").key, None, [t, v], orig)


class ActionBarMenuItem:
    @staticmethod
    def addItem(pop, icon, text, check, rp):
        it = SubItem(text); it.check = check
        pop.linearLayout.addView(it)
        return it

    @staticmethod
    def addColoredGap(lay, rp):
        lay.addView(Gap())


# ---------------------------------------------------------------- 类表
II_CLS = FClass(CCA_N + "$ItemInner", fields=("headerName", "keepMediaType", "text"))
II_CLS.methods = [FMethod(II_CLS, "asInfo", ["String"])]
LA_CLS = LAClass(CCA_N + "$ListAdapter")
LA_CLS.methods = [FMethod(LA_CLS, "onBindViewHolder", ["ViewHolder", "int"]), FMethod(LA_CLS, "isEnabled", ["ViewHolder"]),
                  FMethod(LA_CLS, "onCreateViewHolder", ["ViewGroup", "int"]), FMethod(LA_CLS, "getItemCount", [])]
CCA_CLS = FClass(CCA_N, fields=("itemInners", "listView", "listAdapter", "totalDeviceSize", "cachePagerRow"),
                 inner=[II_CLS, LA_CLS])
CCA_CLS.methods = [FMethod(CCA_CLS, "updateRows", []), FMethod(CCA_CLS, "updateRows", ["boolean"], lambda o, a: o.updateRows(a))]
LAYOUT_CLS = FClass("org.telegram.ui.ActionBar.ActionBarPopupWindow$ActionBarPopupWindowLayout", fields=("linearLayout", "window"))
KMPV_CLS = FClass("org.telegram.ui.KeepMediaPopupView", fields=("forever", "oneDay"), sup=LAYOUT_CLS)
KMPV_CLS.methods = [FMethod(KMPV_CLS, "update", ["int"]), FMethod(KMPV_CLS, "updateForDialog", ["boolean"])]
CBC_CLS = FClass("org.telegram.messenger.CacheByChatsController")
CBC_CLS.methods = [FMethod(CBC_CLS, "setKeepMedia", ["int", "int"]), FMethod(CBC_CLS, "getKeepMedia", ["int"])]
RLV_CLS = FClass("org.telegram.ui.Components.RecyclerListView", fields=("onItemClickListenerExtended",))
SCV_CLS = FClass("org.telegram.ui.Components.SlideChooseView", fields=("callback", "optionsStr"))
SIC_CLS = FClass("org.telegram.ui.Cells.SlideIntChooseView", fields=("seekBarView", "valueText"))


class _Static:
    def __init__(s, cls, **kw):
        s._cls = cls; s.__dict__.update(kw)
    def getClass(s): return s._cls
    def __call__(s, *a): return s.ctor(*a)


class Theme:
    key_dialogTextBlack = 1; key_dialogTextHint = 2; key_text_RedRegular = 3
    key_windowBackgroundWhiteBlueIcon = 4; key_windowBackgroundWhiteBlueText4 = 5
    key_switchTrack = 6; key_switchTrackChecked = 7; key_windowBackgroundWhiteBlueText = 8; key_windowBackgroundWhite = 9
    @staticmethod
    def getColor(k): return k
    @staticmethod
    def getSelectorDrawable(b): return None


class EditText(Cell):
    def __init__(s, *a): super().__init__(); s.t = ""
    def setText(s, t): s.t = str(t)
    def getText(s): return s.t


def _upd_visible(lv):
    a = lv.act
    CALLS.append(("updateVisibleRows",))
    if a is not None and a.listAdapter is not None:
        a.bound = a.bind_all()


CLASSES = {
    CCA_N: _Static(CCA_CLS, ctor=lambda: CALLS.append(("present_cca",)) or "CCA"),
    CCA_N + "$ItemInner": _Static(II_CLS, ctor=ItemInner, asInfo=ItemInner.asInfo),
    "org.telegram.ui.KeepMediaPopupView": _Static(KMPV_CLS),
    "org.telegram.messenger.CacheByChatsController": _Static(CBC_CLS, KEEP_MEDIA_ONE_DAY=3, KEEP_MEDIA_TWO_DAY=6,
                                                             KEEP_MEDIA_ONE_WEEK=0, KEEP_MEDIA_ONE_MONTH=1,
                                                             KEEP_MEDIA_FOREVER=2, KEEP_MEDIA_ONE_MINUTE=5),
    "org.telegram.ui.Components.RecyclerListView": _Static(RLV_CLS),
    "org.telegram.ui.Components.SlideChooseView": _Static(SCV_CLS),
    "org.telegram.ui.ActionBar.ActionBarPopupWindow$ActionBarPopupWindowLayout": _Static(LAYOUT_CLS, ctor=lambda ctx, rp: PopLayout()),
    "org.telegram.ui.Components.AlertsCreator": types.SimpleNamespace(createSimplePopup=_simple_popup),
    "org.telegram.ui.Cells.SlideIntChooseView": _Static(SIC_CLS, ctor=lambda ctx, rp: SlideIntChooseView()),
    "org.telegram.ui.Cells.SlideIntChooseView$Options": types.SimpleNamespace(
        make=lambda st, lo, hi, ts: types.SimpleNamespace(lo=lo, hi=hi, ts=p2j(ts))),
    "androidx.recyclerview.widget.RecyclerView$LayoutParams": lambda *a: a,
    "org.telegram.ui.ActionBar.ActionBarMenuItem": ActionBarMenuItem,
    "org.telegram.messenger.LocaleController": types.SimpleNamespace(getString=lambda i: WORLD.locale.get(i, ""), isRTL=False),
    "org.telegram.ui.Cells.TextCheckCell": lambda *a: TextCheckCell(),
    "org.telegram.ui.Components.RecyclerListView$Holder": lambda v: Holder(0x5354 if isinstance(v, TextCheckCell) else 14, v),
    "org.telegram.ui.Components.LayoutHelper": types.SimpleNamespace(createFrame=lambda *a: a),
    "org.telegram.messenger.R$string": types.SimpleNamespace(KeepMediaInfoPart=1, MaxCacheSizeInfo=2, MaxCacheSize=3,
                                                             NoLimit=4, StorageUsageInfo=5),
    "org.telegram.messenger.AndroidUtilities": types.SimpleNamespace(dp=lambda x: x, updateVisibleRows=_upd_visible),
    "org.telegram.ui.ActionBar.Theme": Theme,
    "java.lang.System": types.SimpleNamespace(identityHashCode=lambda o: id(o)),
    "java.lang.String": str,
    "android.widget.LinearLayout": LinearLayout,
    "android.widget.LinearLayout$LayoutParams": lambda *a: a,
    "android.widget.FrameLayout": LinearLayout,
    "android.widget.ScrollView": LinearLayout,
    "android.widget.TextView": Cell,
    "android.widget.EditText": EditText,
    "android.view.View": Cell,
    "android.view.View$MeasureSpec": types.SimpleNamespace(AT_MOST=1, makeMeasureSpec=lambda v, m: v * 2 + m),
    "android.graphics.PorterDuff$Mode": types.SimpleNamespace(MULTIPLY=5),
}


class _Drawables:
    def __getattr__(s, n):
        if n.startswith("__"):
            raise AttributeError(n)
        return 100 if n.startswith("msg_") else 0


CLASSES["org.telegram.messenger.R$drawable"] = _Drawables()
class TextCheckCell(Cell):
    pass


class RadioColorCell(Cell):
    def setTextAndValue(s, t, v, *a): s.text, s.checked = str(t), bool(v)
    def setChecked(s, v, anim): s.checked = bool(v)
    def isChecked(s): return s.checked


CLASSES["org.telegram.ui.Cells.RadioColorCell"] = RadioColorCell
CLASSES["org.telegram.ui.Components.SeekBarView"] = types.SimpleNamespace(name="SeekBarView")
for _c in ("HeaderCell", "TextInfoPrivacyCell", "TextDetailSettingsCell", "TextCell"):
    CLASSES["org.telegram.ui.Cells." + _c] = Cell


IFACES = ("android.view.View$OnClickListener", "org.telegram.ui.Components.RecyclerListView$OnItemClickListenerExtended",
          "org.telegram.ui.Components.SlideChooseView$Callback", "android.view.View$OnTouchListener",
          "org.telegram.messenger.Utilities$Callback", "org.telegram.messenger.Utilities$CallbackReturn")


def jclass(name):
    if name in CLASSES:
        return CLASSES[name]
    if name in IFACES:
        return types.SimpleNamespace(name=name)
    raise RuntimeError("no fake class " + name)


# ---------------------------------------------------------------- dynamic_proxy（0.2.1：照设备上的规则）
# 设备（exteraless，Chaquopy）：代理对象的 Java 端在代理基类的 __init__ 里建出来；子类自己写了 __init__ 却没有先
# super().__init__()，这个对象一交给 Java（p2j：Field.set、setOnClickListener、回调参数……）就报
# AttributeError: '<类>' object's superclass __init__ must be called before using it as a Java object。
# 0.2.0 设备报错的写法 base.__init__(s)（经过 Java 类的类属性查找取 __init__）在这里也按「没初始化」处理：
# 元类把类属性 __init__ 换成什么都不做的桩；super(...).__init__() 走 MRO 的 __dict__，才是真正的初始化。
PROXY_LOG = []        # (类名, 是否已初始化) 每次交给 Java 的代理


class _ProxyMeta(type):
    def __getattribute__(cls, name):
        if name == "__init__":
            return lambda *a, **k: None
        return type.__getattribute__(cls, name)


class PyInvocationHandler:
    pass


def dynamic_proxy(iface):
    class Base(metaclass=_ProxyMeta):
        _stg_proxy = True

        def __init__(s, *a):
            if a:
                raise TypeError("dynamic proxy __init__ takes no Java constructor arguments")
            object.__setattr__(s, "_chaquopy_this", object())

        @property
        def h(s):
            """0.2.5：设备上代理对象是 java.lang.reflect.Proxy，它的 Java 字段 h（InvocationHandler）是类上的成员，
            先于实例 __dict__ 被找到：s.h 读到的永远是处理器，不是插件自己存的值（0.2.4 滑块全部静默失效的原因）。"""
            return PyInvocationHandler()
    Base._iface = iface
    return Base


def p2j(v):
    """交给 Java 之前的检查（Chaquopy p2j）：没调父类 __init__ 的代理 → 和设备同样的 AttributeError。"""
    if getattr(type(v), "_stg_proxy", False):
        ok = "_chaquopy_this" in getattr(v, "__dict__", {})
        PROXY_LOG.append((type(v).__name__, ok))
        if not ok:
            raise AttributeError(f"'{type(v).__name__}' object's superclass __init__ must be called before using it as a Java object")
    return v


def jarray(t):
    return lambda v: list(v)


class Fragment:
    def getParentActivity(s): return "ctx"
    def presentFragment(s, f): CALLS.append(("presentFragment", f))


reset()
