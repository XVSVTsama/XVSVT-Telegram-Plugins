

# ---------------------------------------------------------------- 0.2.0：接入客户端「存储使用情况」页（CacheControlActivity）
# 插件行 = VIEW_TYPE_TEXT_SETTINGS 的 ItemInner（headerName = "stg:<功能>"）。选这个类型是因为客户端自己绑定它时什么都不做
# （position 永远不等于 migrateOldFolderRow = -1）、点击时也什么都不做（entities = null、keepMediaType = -1），
# 所以即使某个 Hook 中途失效，客户端也不会因为插件行崩溃，最坏只是一行空白。

_CCA = "org.telegram.ui.CacheControlActivity"
_KMPV = "org.telegram.ui.KeepMediaPopupView"
_VT_TEXT, _VT_INFO, _VT_HEADER, _VT_KEEP, _VT_PAGER, _VT_MAX = 0, 1, 3, 7, 8, 14
_VT_CHK = 0x5354  # 0.2.15：插件自己的开关行类型，ViewHolder 是客户端的 TextCheckCell
_ROW_TAG = "stg:"
_SCV = "org.telegram.ui.Components.SlideChooseView"
_KM_TYPES = {0: "private", 1: "group", 2: "channel", 3: "story"}
_PARTS = ("rows", "info", "popup", "km", "slider", "chk")


class _H(MethodHook):
    """所有 Hook 共用一个类：part = 属于哪一部分；回调出错只关掉这一部分（本次会话）。"""

    def __init__(self, plugin, part, before=None, after=None):
        super().__init__()
        self._p, self._part, self._bf, self._af = plugin, part, before, after

    def before_hooked_method(self, param):
        p = self._p
        if self._bf is not None and p._hk_ok(self._part):
            try:
                self._bf(param)
            except Exception as e:
                p._hk_err(self._part, e)

    def after_hooked_method(self, param):
        p = self._p
        if self._af is not None and p._hk_ok(self._part):
            try:
                self._af(param)
            except Exception as e:
                p._hk_err(self._part, e)


_PX = {}


def _proxy(iface, methods):
    """dynamic_proxy 类按接口缓存一次。methods：{方法名: fn(self, *args)}。
    0.2.1：__init__ 第一件事是 super(类, self).__init__()（同客户端 elyx_runtime/facade.gen 的写法）。0.2.0 写的是
    base.__init__(s)：在设备上（Chaquopy 的 Java 类属性查找 + exteraless 的类属性补丁）这样取到的不是代理基类真正的
    __init__，Java 代理对象没建出来，交给 Java（Field.set / setOnClickListener）时报
    "superclass __init__ must be called before using it as a Java object"。super() 直接按 MRO 的 __dict__ 找，不经过这些。
    属性写进 __dict__（不经过代理的 __setattr__）。"""
    c = _PX.get(iface)
    if c is None:
        base = dynamic_proxy(jclass(iface))
        box = []

        def init(s, f, **kw):
            super(box[0], s).__init__()
            s.__dict__["f"] = f
            s.__dict__.update(kw)
        ns = {"__init__": init}
        for name, fn in methods.items():
            ns[name] = fn
        c = type("P" + str(len(_PX)), (base,), ns)
        box.append(c)
        _PX[iface] = c
    return c


def _d(s, n):
    """0.2.5：代理自己的属性一律从 __dict__ 读（同客户端 elyx_runtime/facade.gen）。0.2.4 用 s.h 读滑块编号：
    设备上代理对象是 java.lang.reflect.Proxy，它有 Java 字段 h（InvocationHandler），类上的 Java 成员先于实例 __dict__
    被找到 → s.h 不是插件存的编号 → 找不到滑块，选档 / 细调条的保存全部静默跳过（视频 + 日志里没有任何 [SET]）。"""
    return s.__dict__[n]


def _click_proxy(fn):
    return _proxy("android.view.View$OnClickListener", {"onClick": lambda s, v: _d(s, "f")(v)})(fn)


def _lc_click(s, view, pos, x, y):
    """包装后的列表点击：插件行由插件处理，其余原样交给客户端（插件已卸载 / 出错时也交给客户端）。"""
    p = _d(s, "p")
    try:
        if p._alive and p._rows_ok() and p._row_click(_d(s, "a"), pos, view, x, y):
            return
    except Exception as e:
        p._hk_err("rows", e)
    _d(s, "f").onItemClick(view, pos, x, y)


def _sl_cb(s, fn, *a):
    """滑块 / 细调条回调的公共外壳：出错 → WARN [SLIDER]（带出错位置），然后按原规则关掉滑块这部分。"""
    p = _d(s, "p")
    try:
        if p._alive and p._hk_ok("slider"):
            getattr(p, fn)(_d(s, "sid"), *a)
    except Exception as e:
        try:
            p._log("WARN", f"{fn} failed: {type(e).__name__}: {e}"[:200], mod="SLIDER",
                   steps=[("trace", l.strip()) for l in traceback.format_exc().splitlines()[-4:-1]])
        except Exception:
            pass
        p._hk_err("slider", e)


def _fb_txt(s, v):
    """细调条的文字（Java 直接调用：这里绝不能抛异常）。"""
    try:
        return _d(s, "p")._mb_txt(int(v) * _d(s, "k"))
    except Exception:
        return str(v)


_LC_M = {"onItemClick": _lc_click, "hasDoubleTap": lambda s, v, pos: bool(_d(s, "f").hasDoubleTap(v, pos)),
         "onDoubleTap": lambda s, v, pos, x, y: _d(s, "f").onDoubleTap(v, pos, x, y)}
_SC_M = {"onOptionSelected": lambda s, i: _sl_cb(s, "_on_slider", int(i)), "onTouchEnd": lambda s: _sl_cb(s, "_sl_end")}
_FT_M = {"run": _fb_txt}
_FC_M = {"run": lambda s, v: _sl_cb(s, "_fb_change", _d(s, "r"), int(v))}
_UT = "org.telegram.messenger.Utilities$"
_SIC = "org.telegram.ui.Cells.SlideIntChooseView"


class _Integ:
    """存储使用情况页的 Hook、插件行、自定义时长弹出项、和客户端设置对齐，以及插件自己的设置窗口。"""

    # ============================================================ 反射工具

    def _jc(self, name):
        """java.lang.Class（Chaquopy：jclass(...).getClass() 就是 Foo.class；内部类先在外部类的 getDeclaredClasses 里找）。"""
        c = self._jcc.get(name)
        if c is None:
            if "$" in name:
                outer, simple = name.rsplit("$", 1)
                try:
                    for k in self._jc(outer).getDeclaredClasses():
                        if str(k.getSimpleName()) == simple:
                            c = k
                            break
                except Exception:
                    c = None
            if c is None:
                c = jclass(name).getClass()
            self._jcc[name] = c
        return c

    def _fld(self, cname, name):
        k = (cname, name)
        f = self._ff.get(k)
        if f is None:
            c = self._jc(cname)
            while c is not None:
                try:
                    f = c.getDeclaredField(name)
                    break
                except Exception:
                    c = c.getSuperclass()
            if f is None:
                raise RuntimeError(f"field {cname}.{name} not found")
            f.setAccessible(True)
            self._ff[k] = f
        return f

    def _get(self, obj, cname, name):
        return self._fld(cname, name).get(obj)

    def _meth(self, cname, name, ptypes):
        for m in self._jc(cname).getDeclaredMethods():
            if str(m.getName()) != name:
                continue
            ps = [str(x.getSimpleName()) for x in m.getParameterTypes()]
            if ps == list(ptypes):
                try:
                    m.setAccessible(True)
                except Exception:
                    pass
                return m
        raise RuntimeError(f"{cname.rsplit('.', 1)[-1]}.{name}({', '.join(ptypes)}) not found")

    def _res(self, kind, name):
        k = (kind, name)
        v = self._rc.get(k)
        if v is None:
            try:
                v = int(getattr(jclass("org.telegram.messenger.R$" + kind), name))
            except Exception:
                v = 0
            self._rc[k] = v
        return v

    def _icon(self, *names):
        for n in names:
            if n:
                r = self._res("drawable", n)
                if r:
                    return r
        return 0

    def _lstr(self, name):
        try:
            return str(jclass("org.telegram.messenger.LocaleController").getString(self._res("string", name)))
        except Exception:
            return ""

    # ============================================================ Hook 安装 / 卸载 / 出错

    def _hk_plan(self):
        LA, II = _CCA + "$ListAdapter", _CCA + "$ItemInner"
        return (
            ("rows", ((_CCA, "updateRows", ("boolean",), self._on_rows_b, self._on_rows_a),
                      (LA, "onBindViewHolder", ("ViewHolder", "int"), None, self._on_bind_a),
                      (LA, "isEnabled", ("ViewHolder",), None, self._on_enabled_a))),
            ("info", ((II, "asInfo", ("String",), None, self._on_info_a),)),
            ("chk", ((LA, "onCreateViewHolder", ("ViewGroup", "int"), self._on_create_b, None),)),
            ("popup", ((_KMPV, "update", ("int",), None, self._on_popup_a),)),
            ("km", (("org.telegram.messenger.CacheByChatsController", "setKeepMedia", ("int", "int"), self._on_km_b, None),)),
            ("slider", ((LA, "onCreateViewHolder", ("ViewGroup", "int"), None, self._on_create_a),)),
        )

    def _hk_install(self):
        """每一部分单独安装：一部分装不上只记 WARN、关掉这一部分；info / slider 依赖 rows。"""
        tid = self._tid("h")
        steps = []
        for part, targets in self._hk_plan():
            if part in ("info", "chk") and "rows" not in self._hk:
                self._hk_state[part] = "skipped"
                steps.append((part, "skipped (needs rows)"))
                continue
            got = []
            try:
                for cname, mname, pt, bf, af in targets:
                    m = self._meth(cname, mname, pt)
                    h = self.hook_method(m, _H(self, part, bf, af))
                    if h is None:
                        raise RuntimeError(f"hook_method returned None for {mname}")
                    got.append(h)
                self._hk[part] = got
                self._hk_state[part] = "on"
                steps.append((part, " + ".join(f"{c.rsplit('.', 1)[-1]}.{m}({','.join(p)})" for c, m, p, _b, _a in targets)))
            except Exception as e:
                for h in got:
                    try:
                        self.unhook_method(h)
                    except Exception:
                        pass
                self._hk_state[part] = "failed"
                self._hk_why[part] = f"{type(e).__name__}: {e}"[:160]
                steps.append((part, "FAILED " + self._hk_why[part]))
        bad = [p for p in _PARTS if self._hk_state.get(p) != "on"]
        self._log("WARN" if bad else "INFO", "HOOKS " + ("partly unavailable: " + ",".join(bad) if bad else "installed"),
                  mod="HOOK", tid=tid, steps=steps + [("effect", self._hk_effect())])

    def _hk_effect(self):
        st = self._hk_state
        out = []
        if st.get("rows") != "on":
            out.append("storage page rows off -> plugin settings show the fallback entry")
        elif st.get("info") != "on":
            out.append("rows inserted after updateRows (no list animation)")
        if st.get("popup") != "on":
            out.append("no 'custom' item in keep-media popup -> durations in the fallback entry")
        if st.get("km") != "on":
            out.append("choosing a client keep-media value does not clear the custom one")
        if st.get("slider") != "on":
            out.append("cache-size slider unchanged -> custom cap in the fallback entry")
        if st.get("rows") == "on" and st.get("chk") != "on":
            out.append("save folder row shown as a text row")
        return "; ".join(out) or "all parts active"

    def _hk_ok(self, part):
        return self._alive and self._hk_state.get(part) == "on"

    def _hk_err(self, part, e):
        """回调出错：本次会话关掉这一部分并卸掉它的 Hook（其它部分照常）；rows 出错时让页面重建，去掉插件行。"""
        if self._hk_state.get(part) != "on":
            return
        self._hk_state[part] = "dead"
        self._hk_why[part] = f"{type(e).__name__}: {e}"[:160]
        self._err(f"hook_{part}", e, mod="HOOK")
        self._log("WARN", f"HOOK part={part} disabled for this session after a callback error", mod="HOOK",
                  steps=[("effect", self._hk_effect())])
        hs = self._hk.pop(part, [])
        if part == "rows":
            if self._hk_state.get("info") == "on":
                self._hk_state["info"] = "skipped"
                hs += self._hk.pop("info", [])

        def go():
            for h in hs:
                try:
                    self.unhook_method(h)
                except Exception:
                    pass
            if part == "slider":
                self._sl_restore()
            if part in ("rows", "slider"):
                self._cca_rebuild()
        run_on_ui_thread(go)

    def _hk_remove(self, why):
        n = 0
        for part, hs in list(self._hk.items()):
            for h in hs:
                try:
                    self.unhook_method(h)
                    n += 1
                except Exception as e:
                    self._err(f"unhook_{part}", e, mod="HOOK")
        self._hk = {}
        for p in _PARTS:
            if self._hk_state.get(p) == "on":
                self._hk_state[p] = "off"
        if n:
            self._log("INFO", f"HOOKS removed why={why} count={n}", mod="HOOK")

    def _rows_ok(self):
        return self._hk_state.get("rows") == "on"

    # ============================================================ 插件行：插入（updateRows 期间）

    def _II(self):
        return jclass(_CCA + "$ItemInner")

    def _mk_row(self, feat):
        chk = feat == "f6" and self._hk_state.get("chk") == "on"  # 装不上就退回文字行（值显示开启/关闭）
        return self._II()(_VT_CHK if chk else _VT_TEXT, _ROW_TAG + feat, None)

    def _on_create_b(self, param):
        """开关行：直接用客户端的 TextCheckCell（和客户端设置页的开关行同一个控件）。"""
        if int(param.args[1]) != _VT_CHK:
            return
        c = jclass("org.telegram.ui.Cells.TextCheckCell")(param.args[0].getContext())
        c.setLayoutParams(jclass("androidx.recyclerview.widget.RecyclerView$LayoutParams")(-1, -2))
        param.setResult(jclass("org.telegram.ui.Components.RecyclerListView$Holder")(c))

    def _mk_hdr(self, text):
        return self._II()(_VT_HEADER, text, None)

    def _mk_info(self, text):
        self._in_info = True
        try:
            return self._II().asInfo(text)
        finally:
            self._in_info = False

    def _on_rows_b(self, param):
        self._cca_cur = param.thisObject
        self._cca_last = param.thisObject
        self._cca_ins = False
        self._s_keep = self._lstr("KeepMediaInfoPart")
        self._s_max = self._lstr("MaxCacheSizeInfo")

    def _cap_rows(self):
        """「清理时机」一行（0.2.5：放在客户端缓存上限说明文字的后面，说明属于滑块）。"""
        return [self._mk_row("f4")]

    def _tail(self, has_max):
        """「下载与保存文件夹」一节（「最近下载」「保存文件夹」两行）；客户端没有缓存上限一节时，先补一节插件自己的
        （只有「清理时机」；上限在插件设置的备用入口里）。"""
        out = []
        self._no_max = not has_max
        if not has_max:
            out += [self._mk_hdr(self._lstr("MaxCacheSize") or self._t("r_f1")), self._mk_row("f4"), self._mk_info(self._t("cache_info"))]
        return out + [self._mk_hdr(self._t("h_dl")), self._mk_row("f6"), self._mk_row("f6t"), self._mk_row("f5"), self._mk_info(self._t("dl_info"))]

    def _on_info_a(self, param):
        """ItemInner.asInfo(text) 在 updateRows 里被调用时，按说明文字找位置：说明行要加进列表之前，先把插件行加进去。
        需要在说明行后面再加东西时，把客户端的说明行也先加进去，返回值换成插件最后一行说明（客户端接着把它加进列表）。"""
        act = self._cca_cur
        if act is None or self._in_info:
            return
        txt = str(param.args[0] or "")
        if txt and txt == self._s_keep:
            if int(self._get(act, _CCA, "totalDeviceSize") or 0) > 0:
                return
            pre, post = [], self._tail(False)
        elif txt and txt == self._s_max:
            pre, post = [], self._cap_rows() + self._tail(True)
        else:
            return
        lst = self._get(act, _CCA, "itemInners")
        for it in pre:
            lst.add(it)
        lst.add(param.getResult())
        for it in post[:-1]:
            lst.add(it)
        param.setResult(post[-1])
        self._cca_ins = True

    def _row_feat(self, item):
        try:
            h = self._get(item, _CCA + "$ItemInner", "headerName")
        except Exception:
            return None
        h = str(h) if h is not None else ""
        return h[len(_ROW_TAG):] if h.startswith(_ROW_TAG) else None

    def _on_rows_a(self, param):
        """asInfo 没被调用（例如被编译器内联）时的备用插入：按位置插入后整体刷新一次列表。"""
        act = param.thisObject
        self._cca_cur = None
        if self._cca_ins:
            return
        lst = self._get(act, _CCA, "itemInners")
        items = [lst.get(i) for i in range(int(lst.size()))]
        if any(int(it.viewType) == _VT_TEXT and self._row_feat(it) for it in items):
            return
        vt = [int(it.viewType) for it in items]
        KMT = _CCA + "$ItemInner"
        ins = []
        try:
            st = next(i for i, it in enumerate(items) if vt[i] == _VT_KEEP and int(self._get(it, KMT, "keepMediaType")) == 3)
        except StopIteration:
            return
        if _VT_MAX in vt:
            mx = vt.index(_VT_MAX)
            ins.append((min(mx + 2, len(items)), self._cap_rows() + self._tail(True)))
        else:
            ins.append((min(st + 2, len(items)), self._tail(False)))
        for pos, rows in sorted(ins, key=lambda x: -x[0]):
            for r in reversed(rows):
                lst.add(pos, r)
        if _VT_PAGER in vt:
            try:
                self._fld(_CCA, "cachePagerRow").setInt(act, int(vt.index(_VT_PAGER) + sum(len(r) for _p, r in ins)))
            except Exception:   # AyuGram 没有 cachePagerRow：只跳过这一步，插件行照常
                self._log_once("no_pager_row", "INFO", "cachePagerRow not found, pager row index left to the client", mod="HOOK")
        ad = self._get(act, _CCA, "listAdapter")
        if ad is not None:
            ad.notifyDataSetChanged()
        self._log_once("rows_fallback", "INFO", "storage page rows inserted after updateRows (asInfo hook not called)", mod="HOOK")

    # ============================================================ 插件行：绑定 / 可点 / 点击

    def _outer(self, adapter):
        try:
            return self._get(adapter, _CCA + "$ListAdapter", "this$0")
        except Exception:
            return self._cca_last

    def _item_at(self, act, pos):
        lst = self._get(act, _CCA, "itemInners")
        return lst.get(int(pos)) if 0 <= int(pos) < int(lst.size()) else None

    def _on_bind_a(self, param):
        holder, pos = param.args[0], param.args[1]
        vt = int(holder.getItemViewType())
        if vt not in (_VT_TEXT, _VT_KEEP, _VT_CHK):
            return
        act = self._outer(param.thisObject)
        self._cca_last = act
        item = self._item_at(act, pos)
        if item is None:
            return
        cell = holder.itemView
        if vt == _VT_CHK:
            self._click_wrap(act)
            nxt = self._item_at(act, int(pos) + 1)
            holder.itemView.setTextAndCheck(self._t("r_f6"), bool(self._b("f6_on", False)), bool(nxt is not None and self._row_feat(nxt)))
            return
        if vt == _VT_TEXT:
            feat = self._row_feat(item)
            if not feat:
                return
            self._click_wrap(act)
            text, value = self._row_tv(feat)
            nxt = self._item_at(act, int(pos) + 1)
            cell.setTextAndValue(text, value, bool(nxt is not None and self._row_feat(nxt)))
            return
        t = int(self._get(item, _CCA + "$ItemInner", "keepMediaType"))
        kind = _KM_TYPES.get(t)
        if kind and self._dur(kind):
            cell.setValue(self._dur_txt(self._dur(kind)), False)

    def _on_enabled_a(self, param):
        holder = param.args[0]
        if int(holder.getItemViewType()) not in (_VT_TEXT, _VT_CHK):
            return
        item = self._item_at(self._outer(param.thisObject), holder.getAdapterPosition())
        if item is not None and self._row_feat(item):
            param.setResult(True)

    def _click_wrap(self, act):
        """把页面列表的点击监听换成插件的包装：插件行由插件处理，其余原样交给客户端。每个页面只包一次。"""
        lv = self._get(act, _CCA, "listView")
        if lv is None:
            return
        f = self._fld("org.telegram.ui.Components.RecyclerListView", "onItemClickListenerExtended")
        cur = f.get(lv)
        hid = int(jclass("java.lang.System").identityHashCode(cur)) if cur is not None else 0
        if cur is None or hid in self._wrapped:
            return
        px = _proxy("org.telegram.ui.Components.RecyclerListView$OnItemClickListenerExtended", _LC_M)(cur, p=self, a=act)
        f.set(lv, px)
        self._wrapped[int(jclass("java.lang.System").identityHashCode(px))] = (lv, cur)
        if len(self._wrapped) > 20:
            self._wrapped.pop(next(iter(self._wrapped)))

    def _row_click(self, act, pos, view=None, x=0, y=0):
        item = self._item_at(act, pos)
        if item is None or int(item.viewType) not in (_VT_TEXT, _VT_CHK):
            return False
        feat = self._row_feat(item)
        if not feat:
            return False
        if feat == "f6":
            on = not self._b("f6_on", False)
            try:
                view.setChecked(on)  # 和客户端设置页一样：点按当场拨动
            except Exception:
                pass
            self._apply("save folder", {"f6_on": on}, not on, on)
            return True
        self._set_log("open", "-", feat, "storage page row")
        run_on_ui_thread(lambda: self._safe(self._row_pop, act, feat, view, x, y))
        return True

    def _row_tv(self, feat):
        """行的文字和值（值要短：4 种语言都一行放得下）。"""
        t, n = self._t, self._num
        if feat == "f4":
            return t("f4"), self._f4_short()
        if feat == "f6":
            return t("r_f6"), t("v_on") if self._b("f6_on", False) else t("v_off")
        if feat == "f6t":
            k = sum(self._b("f6_t_" + x, True) for x in _SAVE_TYPES)
            return t("r_f6t"), t("v_all") if k == len(_SAVE_TYPES) else f"{k}/{len(_SAVE_TYPES)}"
        if not self._b("f5_on", False):
            return t("r_f5"), t("v_off")
        v = " · ".join(x for x in (n("f5_days") and t("dur_d", n=n("f5_days")), n("f5_count") and t("v_cnt", n=n("f5_count"))) if x)
        return t("r_f5"), v or (self._b("f5_stuck", True) and t("stuck_s")) or t("on")

    def _int_txt(self, m):
        return self._t("dur_h", n=m // 60) if m >= 60 and m % 60 == 0 else self._t("v_min", n=m)

    def _f4_short(self):
        t = self._t
        if self._b("t_int", True):
            return t("t_every", x=self._int_txt(self._num("t_min")))
        if self._b("t_start", True):
            return t("t_start_s")
        if self._b("t_low", True):
            return t("t_low_s", n=self._num("t_gb"))
        return t("t_manual_only")

    @staticmethod
    def _mb_txt(mb):
        if mb < 1000:
            return f"{mb} MB"
        return f"{mb / 1000:.1f}".rstrip("0").rstrip(".") + " GB"

    # ------------------------------------------------------------ 0.2.4：插件行的弹出菜单（同客户端保留时长行的弹出菜单）

    @staticmethod
    def _gap(lay, view, T):
        G = jclass("org.telegram.ui.ActionBar.ActionBarPopupWindow$GapView")
        try:
            g = G(view.getContext(), None, T.key_actionBarDefaultSubmenuSeparator)
        except Exception:
            g = G(view.getContext(), None)
        try:
            g.setTag(jclass("org.telegram.messenger.R$id").fit_width_tag, jclass("java.lang.Integer").valueOf(1))
        except Exception:
            pass
        lay.addView(g, jclass("org.telegram.ui.Components.LayoutHelper").createLinear(-1, 8))

    def _pop(self, act, view, x, y, items):
        """items：(文字, 勾选 True/False/None, 点按后的函数, 副文字) 或 None（分隔）。0.2.6：同客户端 KeepMediaPopupView
        （ActionBarPopupWindowLayout + setFitItems + addItem，分隔 = addColoredGap），勾选 = 右侧 msg_text_check（同 ItemOptions.putCheck），
        弹出位置靠右、对着这一行的值。"""
        lay = jclass("org.telegram.ui.ActionBar.ActionBarPopupWindow$ActionBarPopupWindowLayout")(view.getContext(), None)
        try:
            lay.setFitItems(True)
        except Exception:
            pass
        AMI = jclass("org.telegram.ui.ActionBar.ActionBarMenuItem")
        T = jclass("org.telegram.ui.ActionBar.Theme")
        ck = self._icon("msg_text_check")
        box = []

        def mk(fn, c, multi):
            def go(v):
                if multi:  # 0.2.19：多选项（文件类型）点按只切换勾选，菜单不关
                    try:
                        c.getRightIcon().setVisibility(0 if fn() else 4)
                    except Exception as e:
                        self._err("ui_click", e, mod="UI")
                    return
                try:
                    box[0].dismiss()
                except Exception:
                    pass
                self._safe(fn)
            return go
        for it in items:
            if it is None:
                try:
                    AMI.addColoredGap(lay, None)
                except Exception:   # exteraGram / AyuGram 没有这个两参数静态方法：照它的实例版自己加 GapView
                    try:
                        self._gap(lay, view, T)
                    except Exception:
                        pass
                continue
            text, chk, fn, sub = it
            multi = sub == "\0"
            sub = None if multi else sub
            c = AMI.addItem(lay, 0, text, chk is not None and not ck, None)
            if chk or (multi and ck):
                if ck:
                    try:
                        c.setRightIcon(ck)
                        ri = c.getRightIcon()
                        ri.setColorFilter(T.getColor(T.key_windowBackgroundWhiteBlueIcon), jclass("android.graphics.PorterDuff$Mode").MULTIPLY)
                        ri.setScaleX(.85)
                        ri.setScaleY(.85)
                        if not chk:
                            ri.setVisibility(4)
                    except Exception:
                        pass
                else:
                    c.setChecked(True)
            if sub:
                c.setSubtext(sub)
                try:  # 0.2.11：客户端按带图标给副标题留 43dp，这里没有图标，跟标题左右对齐
                    tv, sv = c.getTextView(), c.subtextView
                    sv.setPadding(tv.getPaddingLeft(), 0, tv.getPaddingRight(), 0)
                except Exception:
                    pass
            px = _click_proxy(mk(fn, c, multi))
            self._keep(px)
            c.setOnClickListener(px)
        try:
            M = jclass("android.view.View$MeasureSpec")
            d = jclass("org.telegram.messenger.AndroidUtilities").dp(1000)
            lay.measure(M.makeMeasureSpec(d, M.AT_MOST), M.makeMeasureSpec(d, M.AT_MOST))
            x = max(lay.getMeasuredWidth() / 2, view.getWidth() - lay.getMeasuredWidth() / 2)
            y = view.getHeight() / 2
        except Exception:
            pass
        w = jclass("org.telegram.ui.Components.AlertsCreator").createSimplePopup(act, lay, view, float(x), float(y))
        box.append(w)
        try:
            lay.setParentWindow(w)
        except Exception:
            pass

    def _apply(self, label, kv, old, new):
        """弹出菜单选了一项：写入这些键，一行 [SET]（没变就不记）。"""
        for k, v in kv.items():
            self.set_setting(k, v)
            self._last_inputs[k] = v
        if old != new:
            self._set_log(label, old, new, "storage page popup")
        self._ui_refresh("popup")

    def _row_pop(self, act, feat, view, x, y):
        t, n, b = self._t, self._num, self._b
        P = lambda items: self._pop(act, view, x, y, items)
        off = t("v_off")
        if feat == "f4":
            st = b("t_start", True)
            im = n("t_min") if b("t_int", True) else 0
            gb = n("t_gb") if b("t_low", True) else 0
            si = lambda m: self._apply("timing interval", {"t_int": m > 0, "t_min": str(m or n("t_min"))},
                                       f"{im}min" if im else "off", f"{m}min" if m else "off")
            sl = lambda g: self._apply("timing low space", {"t_low": g > 0, "t_gb": str(g or n("t_gb"))},
                                       f"<{gb}GB" if gb else "off", f"<{g}GB" if g else "off")
            P([(t("t_start"), st, lambda: self._apply("timing startup", {"t_start": not st}, st, not st), None),
               (t("t_int"), im > 0, lambda: P([(self._int_txt(m) if m else off, m == im, (lambda mm: lambda: si(mm))(m), None)
                                                for m in (0, 15, 30, 60, 180)]), self._int_txt(im) if im else off),
               (t("t_low"), gb > 0, lambda: P([(t("v_lt", n=g) if g else off, g == gb, (lambda gg: lambda: sl(gg))(g), None)
                                                for g in (0, 1, 2, 5)]), t("v_lt", n=gb) if gb else off)])
        elif feat == "f6t":
            def tg(ty):
                def f():
                    v = not self._b("f6_t_" + ty, True)
                    self._apply("save type " + ty, {"f6_t_" + ty: v}, not v, v)
                    return v
                return f
            P([(t("st_" + ty), self._b("f6_t_" + ty, True), tg(ty), "\0") for ty in _SAVE_TYPES])
        elif feat == "f5":
            on = b("f5_on", False)
            d, c = (n("f5_days"), n("f5_count")) if on else (0, 0)
            h = bool(on and b("f5_stuck", True))

            def w(d2, c2, h2):
                kv = {"f5_days": str(d2), "f5_count": str(c2), "f5_stuck": h2, "f5_on": bool(d2 or c2 or h2)}
                self._apply("downloads", kv, f"days={d} count={c} stuck={h}", f"days={d2} count={c2} stuck={h2}")
            P([(off, not (d or c), lambda: w(0, 0, h), None)]
              + [(t("keep_d", n=k), d == k and not c, (lambda kk: lambda: w(kk, 0, h))(k), None) for k in (1, 3, 7, 30)]
              + [(t("keep_n", n=k), c == k and not d, (lambda kk: lambda: w(0, kk, h))(k), None) for k in (50, 100)]
              + [None, (t("f5_stuck"), h, lambda: w(d, c, not h), t("stuck_10"))])

    # ============================================================ 刷新存储使用情况页

    def _cca_lv(self):
        act = self._cca_last
        if act is None:
            return None, None
        try:
            lv = self._get(act, _CCA, "listView")
            if lv is not None and lv.isAttachedToWindow():
                return act, lv
        except Exception:
            pass
        return None, None

    def _cca_refresh(self):
        """UI 线程：重绑可见行（插件行、自定义时长的值）。"""
        act, lv = self._cca_lv()
        if lv is not None:
            try:
                # 0.2.14：只重绑文字行和保留时长行；整页 updateVisibleRows 会重绑图表/分页行，列表跳动
                ad = lv.getAdapter()
                for i in range(int(lv.getChildCount())):
                    h = lv.getChildViewHolder(lv.getChildAt(i))
                    p = int(h.getAdapterPosition()) if h is not None else -1
                    if p >= 0 and int(h.getItemViewType()) in (_VT_TEXT, _VT_KEEP, _VT_CHK):
                        ad.onBindViewHolder(h, p)
            except Exception as e:
                self._log_once("cca_refresh", "WARN", f"storage page refresh failed: {type(e).__name__}", mod="UI")

    def _cca_reload(self):
        """0.2.17：插件删了文件、存储使用情况页正开着：让页面按客户端自己的流程重新统计（图表、各类大小、清空缓存按钮）。"""
        def go():
            act, lv = self._cca_lv()
            if act is not None:
                try:
                    self._meth(_CCA, "onFragmentCreate", ()).invoke(act)
                except Exception as e:
                    self._log_once("cca_reload", "WARN", f"storage page reload failed: {type(e).__name__}", mod="UI")
        run_on_ui_thread(go)

    def _cca_rebuild(self):
        """UI 线程：让页面重建列表（插件行出错 / 卸载时把插件行去掉）。"""
        act, lv = self._cca_lv()
        if act is None:
            return
        try:
            self._meth(_CCA, "updateRows", ("boolean",)).invoke(act, False)
        except Exception as e:
            self._log_once("cca_rebuild", "WARN", f"storage page rebuild failed: {type(e).__name__}", mod="UI")

    def _cca_detach(self):
        """卸载：点击监听换回客户端原来的，重建列表去掉插件行，关掉插件窗口。"""
        f = None
        try:
            f = self._fld("org.telegram.ui.Components.RecyclerListView", "onItemClickListenerExtended")
        except Exception:
            pass
        for _k, (lv, orig) in list(self._wrapped.items()):
            try:
                if f is not None:
                    f.set(lv, orig)
            except Exception:
                pass
        self._wrapped = {}
        self._sl_restore()
        self._cca_rebuild()
        for d in list(self._dlgs):
            try:
                d.dismiss()
            except Exception:
                pass
        self._dlgs = []

    # ============================================================ 「自动删除已缓存媒体」弹出菜单：自定义…

    def _on_popup_a(self, param):
        t = int(param.args[0])
        kind = _KM_TYPES.get(t)
        if not kind:
            return
        pop = param.thisObject
        LAY = "org.telegram.ui.ActionBar.ActionBarPopupWindow$ActionBarPopupWindowLayout"
        ll = self._get(pop, LAY, "linearLayout")
        for i in range(int(ll.getChildCount())):
            if str(ll.getChildAt(i).getTag()) == "stg_km":
                return
        cur = self._dur(kind)
        text = self._t("km_custom")
        item = jclass("org.telegram.ui.ActionBar.ActionBarMenuItem").addItem(
            pop, self._icon("msg_customize", "msg_edit", "msg_autodelete"), text, False, None)
        item.setTag("stg_km")
        try:
            fv = self._get(pop, _KMPV, "forever")
            idx = int(ll.indexOfChild(fv))
        except Exception:
            idx = -1
        if idx >= 0:
            ll.removeView(item)
            ll.addView(item, idx + 1)

        def click(v):
            try:
                w = self._get(pop, LAY, "window")
                if w is not None:
                    w.dismiss()
            except Exception:
                pass
            self._km_dialog(kind)
        px = _click_proxy(click)
        self._keep(px)
        item.setOnClickListener(px)

    def _keep(self, px):
        self._pxs.append(px)
        if len(self._pxs) > 200:
            del self._pxs[:100]

    def _km_dialog(self, kind, raw=None, unit=None, bad=None):
        """0.2.3：输入框（带着当前的自定义值）+ 单位（天 / 小时，二选一，默认当前值的单位，没有就是天）+ 取消 / 确定。
        输入无效：对话框不关，输入框下面显示红字（客户端不让对话框留着时，带着输入的内容和红字重新打开）。"""
        t = self._t
        act = self._activity()
        if act is None:
            return
        if raw is None:
            m = _RE_DUR.fullmatch(self._s("f3_" + kind, "0").strip())
            raw = m.group(1) if m and int(m.group(1)) else ""
            unit = "h" if m and int(m.group(1)) and m.group(2).lower() == "h" else "d"
        Th = jclass("org.telegram.ui.ActionBar.Theme")
        dp = jclass("org.telegram.messenger.AndroidUtilities").dp
        LL = jclass("android.widget.LinearLayout")
        ll = LL(act)
        ll.setOrientation(1)
        et = jclass("android.widget.EditText")(act)
        et.setInputType(2)
        et.setSingleLine(True)
        et.setText(raw)
        et.setHint("7")
        try:
            et.setTextColor(Th.getColor(Th.key_dialogTextBlack))
            et.setHintTextColor(Th.getColor(Th.key_dialogTextHint))
        except Exception:
            pass
        box = jclass("android.widget.FrameLayout")(act)
        box.setPadding(int(dp(24)), 0, int(dp(24)), 0)
        box.addView(et)
        ll.addView(box)
        row = LL(act)
        row.setOrientation(0)
        row.setPadding(int(dp(6)), 0, int(dp(6)), 0)
        u, px = [unit], []

        def pick(x):
            u[0] = x
            for k, c in cells:
                self._radio_set(c, k == x)
        cells = []
        for k in ("d", "h"):
            c = self._radio(act, t("unit_" + k), k == unit)
            p = _click_proxy((lambda kk: lambda v: pick(kk))(k))
            px.append(p)
            c.setOnClickListener(p)
            row.addView(c, jclass("android.widget.LinearLayout$LayoutParams")(0, -2, 1.0))
            cells.append((k, c))
        ll.addView(row)
        err = self._err_view(act)
        ll.addView(err)
        held = []

        def ok():
            r = str(et.getText())
            if self._km_input(kind, r, u[0]):
                return True
            if held and held[0]._stg_hold:
                self._form_err(ll, err, None, et, t("err_km"))
                return False
            run_on_ui_thread(lambda: self._safe(self._km_dialog, kind, r, u[0], True))
            return False
        def gone():
            if held and held[0] in self._dlgs:
                self._dlgs.remove(held[0])
        d = self._show_alert(t("km_title", kind=t("k_" + kind)), t("km_msg"),
                             [("pos", t("confirm"), ok), ("neg", t("cancel"), lambda: None)], view=ll, on_dismiss=gone, hold=True)
        if d is not None:
            d._stg_px = px
            held.append(d)
            self._dlgs.append(d)
            if bad:
                self._form_err(ll, err, None, et, t("err_km"))

    def _radio(self, act, text, on):
        """单选行：客户端的 RadioColorCell（对话框里的样子）；没有这个类时用 Android 的 RadioButton。"""
        try:
            c = jclass("org.telegram.ui.Cells.RadioColorCell")(act)
            c.setTextAndValue(text, bool(on))
        except Exception:
            c = jclass("android.widget.RadioButton")(act)
            c.setText(text)
            c.setChecked(bool(on))
        return c

    def _radio_set(self, c, on):
        try:
            c.setChecked(bool(on), True)
        except Exception:
            c.setChecked(bool(on))

    def _err_view(self, act):
        """输入有误时显示的红字（平时隐藏）。"""
        Th = jclass("org.telegram.ui.ActionBar.Theme")
        dp = jclass("org.telegram.messenger.AndroidUtilities").dp
        e = jclass("android.widget.TextView")(act)
        e.setTag("stg_err")
        e.setTextSize(1, 13.0)
        e.setPadding(int(dp(24)), int(dp(2)), int(dp(24)), int(dp(6)))
        try:
            e.setTextColor(Th.getColor(Th.key_text_RedRegular))
        except Exception:
            pass
        e.setVisibility(8)
        return e

    def _form_err(self, ll, err, row, w, msg):
        """红字放到出错那一项下面，输入框拿到焦点（对话框滚到那里）。"""
        err.setText(msg)
        err.setVisibility(0)
        if row is not None:
            ll.removeView(err)
            ll.addView(err, int(ll.indexOfChild(row)) + 1)
        try:
            if w is not None:
                w.requestFocus()
            jclass("org.telegram.messenger.AndroidUtilities").shakeViewSpring(row if row is not None else w, 4.0)
        except Exception:
            pass

    def _km_input(self, kind, raw, unit):
        """保存自定义时长；输入无效返回 False（什么都不写）。"""
        key = "f3_" + kind
        old = self._s(key, "0")
        new = _parse_km(str(raw or "").strip(), unit)
        if new is None:
            self._set_log(key, old, "rejected", f"input_len={len(str(raw or ''))} unit={unit} (storage page)")
            return False
        if new != old:
            self.set_setting(key, new)
            self._last_inputs[key] = new
            self._set_log(key, old, new, f"{_parse_dur(new)}s from storage page popup")
        self._km_sync(kind)
        self._ui_refresh("km_input")
        return True

    def _on_km_b(self, param):
        """客户端弹出菜单里选了自带的值：这一行的自定义时长作废（插件自己改客户端值时不算）。"""
        if self._km_self:
            return
        kind = _KM_TYPES.get(int(param.args[0]))
        if not kind or not self._dur(kind):
            return
        key = "f3_" + kind
        old = self._s(key, "0")
        self.set_setting(key, "0")
        self._last_inputs[key] = "0"
        self._set_log(key, old, "0", f"client value {int(param.args[1])} chosen in storage page")
        self._ui_refresh("km_client")

    # ============================================================ 和客户端设置对齐

    def _km_opts(self, t):
        ids = self._j.km_ids()
        mid = ("TWO_DAY", 172800) if t == 3 else ("ONE_MONTH", 2592000)
        seq = [("ONE_DAY", 86400)] + ([mid, ("ONE_WEEK", 604800)] if t == 3 else [("ONE_WEEK", 604800), mid])
        return [(ids[n], s) for n, s in seq] + [(ids["FOREVER"], None)]

    def _km_secs(self, v):
        ids = self._j.km_ids()
        m = {ids["ONE_DAY"]: 86400, ids["TWO_DAY"]: 172800, ids["ONE_WEEK"]: 604800, ids["ONE_MONTH"]: 2592000,
             ids["ONE_MINUTE"]: 60}
        return m.get(v)

    def _km_sync(self, kind):
        """自定义时长 → 客户端这一行只在会比自定义更早删除时才调大（调成不更早删除的最短一档，否则永久）。"""
        sec = self._dur(kind)
        if not sec:
            return
        t = _KINDS.index(kind)
        accs = self._j.accounts()
        cur = self._j.km_get(accs, t)
        if cur is None:
            return
        cs = self._km_secs(cur)
        if cs is None or cs >= sec:
            return
        new = _km_pick(sec, self._km_opts(t))
        self._km_self = True
        try:
            n = self._j.km_set(accs, t, new)
        finally:
            self._km_self = False
        self._set_log(f"client keep_media_type_{t}", cur, new, f"custom {sec}s; client must not delete earlier; accounts={n}")

    def _dev_total(self):
        act = self._cca_last
        if act is not None:
            try:
                v = int(self._get(act, _CCA, "totalDeviceSize") or 0)
                if v > 0:
                    return v
            except Exception:
                pass
        p = (self._dirs or {}).get(4) or ""
        try:
            st = os.statvfs(p)
            return int(st.f_blocks) * int(st.f_frsize)
        except Exception:
            return 0

    def _cap_sync(self):
        """自定义上限 → 客户端滑块只在比它小（会更早删除）时才调到不小于它的最小一档，否则不动。"""
        if not self._b("f1_on", False):
            return
        cap = self._num("f1_mb") << 20
        cur = self._j.cache_limit()
        if cur is None:
            return
        cb = _cap_bytes(cur)
        if cb is None or cb >= cap:
            return
        total = self._dev_total()
        new = _cap_pick(cap, total)
        self._j.set_cache_limit(new)
        self._set_log("client cache_limit", cur, new, f"custom cap {cap >> 20} MB; client must not delete earlier")

    # ------------------------------------------------------------ 0.2.4 缓存上限滑块：三档 + 细调条

    def _cap_state(self):
        """(档位 0=1 GB 内 / 1=50 GB 内 / 2=无限制, MB, 是不是插件上限)。插件上限关着时按客户端自己的 cache_limit 显示
        （1 = 300 MB → 第 0 档；2/5/16/32 GB → 第 1 档；不限 → 第 2 档），不改任何东西。"""
        if self._b("f1_on", False):
            mb = self._num("f1_mb")
            return (0 if mb <= 1000 and self._s("f1_rng", "") != "1" else 1), mb, True
        cl = self._j.cache_limit()
        if cl is None or cl >= _INT_MAX:
            return 2, 0, False
        return (0, 300, False) if cl == 1 else (1, min(int(cl) * 1000, 50000), False)

    def _cap_def(self, i):
        """换到另一档时细调条的起始值（按上次的自定义上限）。"""
        mb = self._num("f1_mb")
        if i == 0:
            return max(1, min(1000, mb))
        return min(50000, -(-mb // 100) * 100) if mb > 1000 else 5000

    def _cap_txt(self):
        s, mb, pl = self._cap_state()
        return f"{mb}MB/{('1GB', '50GB')[s]}" if pl else ("unlimited" if s == 2 else f"client-only {mb}MB")

    def _cap_set(self, i, mb, why):
        """选定一档 / 细调条松手：i=2 → 插件上限关、客户端不限；否则插件上限 = mb，客户端 cache_limit = 不小于它的最小一档
        （客户端不会比插件更早删）。只记一行 [SET]。"""
        old, cur = self._cap_txt(), self._j.cache_limit()
        if i >= 2:
            if self._b("f1_on", False):
                self.set_setting("f1_on", False)
            cl = _INT_MAX
        else:
            for k, v in (("f1_on", True), ("f1_mb", str(int(mb))), ("f1_rng", str(i))):
                self.set_setting(k, v)
            cl = _cap_pick(int(mb) << 20, self._dev_total())
        if cur is not None and cur != cl:
            self._j.set_cache_limit(cl)
        new = self._cap_txt()
        if old != new or cur != cl:
            self._set_log("cache cap", old, new, f"{why}; client cache_limit {cur} -> {cl}")
        if old != new:  # 0.2.16（用户定）：上限一变立刻按新上限清理一次，定时清理从 0 重新计时
            self._last_auto = time.time()
            self._log("INFO", "cache cap changed: running rules now, interval timer reset", mod="RUN")
            self._cap_run(0)
        self._sl_all()
        self._ui_refresh("cap")

    def _cap_run(self, n):
        """正在清理/查卡住下载时，每 5 秒再试，最多 1 分钟（新上限不用等下一个间隔）。"""
        if not self._run_async("cap_change") and self._job and n < 12:
            self._later(5, lambda: self._cap_run(n + 1))

    def _on_create_a(self, param):
        """缓存上限滑块创建后（客户端已经 setCallback + setOptions）：回调换成插件的，档位换成三档；滑块和两条客户端的
        SlideIntChooseView（细调条：1–1000 MB / 100 MB–50 GB）一起放进竖排 LinearLayout，作为这一行新的 ViewHolder。
        0.2.5：两条细调条各自只 set 一次自己的 Options（不同档用不同的条，换档 = 换显示的条），之后只改值。"""
        if int(param.args[1]) != _VT_MAX:
            return
        h = param.getResult()
        v = h.itemView if h is not None else None
        if v is None:
            return
        f = self._fld(_SCV, "callback")
        orig = f.get(v)
        base = [str(x) for x in (self._get(v, _SCV, "optionsStr") or ())]
        if orig is None or not base:
            return
        act = self._outer(param.thisObject)
        if act is not None:
            self._cca_last = act
        ctx = v.getContext()
        LP = jclass("android.widget.LinearLayout$LayoutParams")
        ll = jclass("android.widget.LinearLayout")(ctx)
        ll.setOrientation(1)
        try:
            ll.setLayoutParams(jclass("androidx.recyclerview.widget.RecyclerView$LayoutParams")(-1, -2))
        except Exception:
            pass
        ll.addView(v, LP(-1, -2))
        sid = int(jclass("java.lang.System").identityHashCode(v))
        px = _proxy(_SCV + "$Callback", _SC_M)(orig, p=self, sid=sid)
        e = {"v": v, "o": orig, "b": base, "sid": sid, "px": [px], "fb": [], "op": [], "cb": [], "val": [1000, 5000],
             "r": None, "g": 0, "tg": 0, "n": 0}
        for r, k, hi in ((0, 1, 1000), (1, 100, 500)):
            fb = jclass(_SIC)(ctx, None)
            tp = _proxy(_UT + "CallbackReturn", _FT_M)(None, p=self, k=k)
            cp = _proxy(_UT + "Callback", _FC_M)(None, p=self, sid=sid, r=r)
            op = jclass(_SIC + "$Options").make(0, 1, hi, tp)
            fb.set(1, op, cp)
            fb.setVisibility(8)
            self._fb_style(fb)
            lp = LP(-1, -2)
            try:
                lp.setMargins(0, jclass("org.telegram.messenger.AndroidUtilities").dp(-16), 0, 0)
            except Exception:
                pass
            ll.addView(fb, lp)
            e["fb"].append(fb)
            e["op"].append(op)
            e["cb"].append(cp)
            e["px"] += [tp, cp]
        self._sl[sid] = e
        while len(self._sl) > 8:
            self._sl.pop(next(iter(self._sl)))
        f.set(v, px)
        try:
            px.__dict__["h"] = 1
            self._log_once("sl_probe", "DEBUG", f"proxy attr probe: h -> {type(getattr(px, 'h', None)).__name__}", mod="SLIDER")
        except Exception:
            pass
        self._sl_set(e)
        param.setResult(jclass("org.telegram.ui.Components.RecyclerListView$Holder")(ll))

    def _fb_style(self, fb):
        """0.2.6：细调条同 SlideChooseView 的颜色（key_switchTrackChecked / key_switchTrack），当前值用 BlueText。"""
        T = jclass("org.telegram.ui.ActionBar.Theme")
        try:
            sb, a, b = self._get(fb, _SIC, "seekBarView"), T.getColor(T.key_switchTrack), T.getColor(T.key_switchTrackChecked)
            try:
                sb.setInnerColor(a); sb.setOuterColor(b)
            except Exception:
                _SB = "org.telegram.ui.Components.SeekBarView"
                self._get(sb, _SB, "innerPaint1").setColor(a); self._get(sb, _SB, "outerPaint1").setColor(b); sb.invalidate()
        except Exception as e:
            self._log_once("fb_c", "WARN", f"fine bar colours: {e}", mod="SLIDER")
        try:
            self._get(fb, _SIC, "valueText").setTextColor(T.getColor(T.key_windowBackgroundWhiteBlueText))
        except Exception as e:
            self._log_once("fb_t", "WARN", f"fine bar value colour: {e}", mod="SLIDER")

    def _sl_restore(self):
        """UI 线程：滑块换回客户端自己的回调和档位，细调条藏起来（卸载 / 滑块这部分出错时）。"""
        for e in list(self._sl.values()):
            try:
                v = e["v"]
                self._fld(_SCV, "callback").set(v, e["o"])
                opts, cur = _cap_opts(self._dev_total()), self._j.cache_limit()
                n = len(e["b"])
                v.setOptions(opts.index(cur) if len(opts) == n and cur in opts else n - 1, jarray(jclass("java.lang.String"))(e["b"]))
                for fb in e["fb"]:
                    fb.setVisibility(8)
            except Exception:
                pass
        self._sl = {}

    def _sl_set(self, e):
        """按现在保存的设置摆好三档和细调条。"""
        st = self._cap_state()
        t = self._t
        e["v"].setOptions(st[0], jarray(jclass("java.lang.String"))([t("sl_1g"), t("sl_50g"), t("sl_inf")]))
        self._fb_show(e, st[0], st)

    def _fb_show(self, e, i, st=None):
        """显示第 i 档的细调条（1 GB 内 = 1–1000 MB 每格 1 MB；50 GB 内 = 100 MB–50 GB 每格 100 MB；无限制 → 都藏起来）。"""
        st = st or self._cap_state()
        for j, fb in enumerate(e["fb"]):
            fb.setVisibility(0 if j == i else 8)
        if i >= 2:
            e["r"] = None
            return
        val = st[1] if st[0] == i else self._cap_def(i)
        k = 1 if i == 0 else 100
        val = max(k, min(1000 if i == 0 else 50000, val))
        e["r"], e["val"][i] = i, val
        e["fb"][i].set(max(1, val // k), e["op"][i], e["cb"][i])
        self._log("DEBUG", f"fine range: stop={i} {('1-1000 MB', '100 MB-50 GB')[i]} value={val} MB", mod="SLIDER")

    def _sl_all(self):
        """UI 线程：上限变了以后，刷新还挂在页面上的滑块。"""
        for e in list(self._sl.values()):
            try:
                if e["v"].isAttachedToWindow():
                    self._sl_set(e)
            except Exception as x:
                self._log_once("sl_all", "WARN", f"slider refresh failed: {type(x).__name__}", mod="SLIDER")

    def _sl_e(self, sid, what):
        e = self._sl.get(sid)
        if e is None:
            self._log_once("sl_miss_" + what, "WARN", f"{what}: unknown slider id {sid} (known {list(self._sl)[:4]})", mod="SLIDER")
        return e

    def _on_slider(self, sid, i):
        """滑块停到第 i 档（客户端 SlideChooseView 自己的回调，点按 / 拖动 / 无障碍都走这里）：细调条马上换成这一档的；
        保存不再依赖触摸监听：onTouchEnd 时马上存，没有 onTouchEnd（无障碍）就 600 ms 后存。"""
        e = self._sl_e(sid, "stop")
        if e is None:
            return
        self._log("DEBUG", f"stop chosen: {i} ({('1GB', '50GB', 'unlimited')[min(i, 2)]})", mod="SLIDER")
        self._fb_show(e, i)
        e["tg"] += 1
        g = e["tg"]
        run_on_ui_thread(lambda: self._safe(self._sl_save, e, g), 600)

    def _sl_end(self, sid):
        e = self._sl_e(sid, "touch_end")
        if e is not None:
            self._sl_save(e, e["tg"])

    def _sl_save(self, e, g):
        if e["tg"] != g:
            return
        e["tg"] += 1
        sel, st = int(e["v"].getSelectedIndex()), self._cap_state()
        if sel != st[0]:
            self._cap_set(sel, e["val"][sel] if sel < 2 else 0, "slider stop")
            self._log("DEBUG", f"value saved: stop={sel} -> {self._cap_txt()}", mod="SLIDER")

    def _fb_change(self, sid, r, n):
        """细调条值变了（客户端每变一格调一次）：记下值；停 500 ms 后保存（手指还按着就再等，最多约 4 秒）。"""
        e = self._sl_e(sid, "fine")
        if e is None:
            return
        e["val"][r] = n * (1 if r == 0 else 100)
        e["g"] += 1
        g = e["g"]
        e["n"] = 0
        run_on_ui_thread(lambda: self._safe(self._fb_end, e, r, g), 500)

    def _fb_end(self, e, r, g):
        if e["g"] != g:
            return
        try:
            if e["n"] < 12 and self._get(e["fb"][r], _SIC, "seekBarView").isDragging():
                e["n"] += 1
                run_on_ui_thread(lambda: self._safe(self._fb_end, e, r, g), 300)
                return
        except Exception as x:
            self._log_once("sl_drag", "WARN", f"isDragging unreadable: {type(x).__name__} (saving anyway)", mod="SLIDER")
        self._cap_set(r, e["val"][r], "fine bar")
        self._log("DEBUG", f"value saved: fine bar -> {self._cap_txt()}", mod="SLIDER")

    def _sync_all(self, why):
        if not self._alive:
            return
        try:
            for k in _KINDS:
                self._km_sync(k)
            self._cap_sync()
        except Exception as e:
            self._err("sync_" + why, e, mod="SET")

    # ============================================================ 插件自己的设置窗口（AlertDialog 里放客户端的设置行）

    def _activity(self):
        try:
            fr = get_last_fragment()
            return fr.getParentActivity() if fr is not None else None
        except Exception:
            return None

    def _cap_after(self):
        self._cap_sync()
        self._sl_all()
        self._ui_refresh("cap")

    def _safe(self, fn, *a):
        try:
            fn(*a)
        except Exception as e:
            self._err("ui_click", e, mod="UI")

    def _open_cca(self, *a):
        def go():
            try:
                fr = get_last_fragment()
                if fr is not None:
                    fr.presentFragment(jclass(_CCA)())
            except Exception as e:
                self._err("open_storage_page", e, mod="UI")
        self._set_log("open", "-", "storage_page", "from plugin settings")
        run_on_ui_thread(go)
