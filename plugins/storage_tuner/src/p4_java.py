

# ---------------------------------------------------------------- Java 访问层（测试里整体替换成假对象）

_P_FL = "org.telegram.messenger.FileLoader"
_P_UC = "org.telegram.messenger.UserConfig"
_P_MC = "org.telegram.messenger.MessagesController"


class _Java:
    """所有客户端调用集中在这里。除 dl_snapshot / dl_delete（UI 线程）外都在插件后台线程调用。"""

    def __init__(self):
        self._c = {}

    def cls(self, name):
        c = self._c.get(name)
        if c is None:
            c = self._c[name] = jclass(name)
        return c

    def accounts(self):
        UC = self.cls(_P_UC)
        try:
            n = int(UC.MAX_ACCOUNT_COUNT)
        except Exception:
            n = 1
        out = []
        for a in range(min(max(n, 1), 32)):
            try:
                if UC.getInstance(a).isClientActivated():
                    out.append(a)
            except Exception:
                pass
        return out

    def dirs(self):
        """FileLoader.checkDirectory(type)：0-6 是缓存媒体目录，100/101 是保存到相册的公共目录。"""
        FL, out = self.cls(_P_FL), {}
        for t in _DIR_TYPES + _PUBLIC_DIRS:
            try:
                f = FL.checkDirectory(t)
                p = str(f.getAbsolutePath()) if f is not None else ""
            except Exception:
                p = ""
            if p and p.startswith("/"):
                out[t] = p
        return out

    def locked(self):
        """AutoDeleteMediaTask.usingFilePaths：正在录音 / 录圆形视频等客户端锁住的文件。"""
        try:
            return {str(x) for x in self.cls("org.telegram.messenger.AutoDeleteMediaTask").usingFilePaths.toArray()}
        except Exception:
            return set()

    def playing(self):
        out = set()
        try:
            mo = self.cls("org.telegram.messenger.MediaController").getInstance().getPlayingMessageObject()
            if mo is not None:
                ap = mo.messageOwner.attachPath
                if ap:
                    out.add(str(ap))
                f = self.cls(_P_FL).getInstance(int(mo.currentAccount)).getPathToMessage(mo.messageOwner)
                if f is not None and str(f.getAbsolutePath()):
                    out.add(str(f.getAbsolutePath()))
        except Exception:
            pass
        return out

    def uploading(self, accs):
        """FileLoader.uploadOperationPaths（private，只读 key）：正在上传的本地文件。读不到就只靠 5 分钟新鲜度保护。"""
        out = set()
        for a in accs:
            try:
                fl = self.cls(_P_FL).getInstance(a)
                fld = fl.getClass().getDeclaredField("uploadOperationPaths")
                fld.setAccessible(True)
                for k in fld.get(fl).keySet().toArray():
                    out.add(str(k))
            except Exception:
                pass
        return out

    def loading(self, accs, name):
        FL = self.cls(_P_FL)
        for a in accs:
            try:
                if FL.getInstance(a).isLoadingFile(name):
                    return True
            except Exception:
                pass
        return False

    def forever(self, accs):
        """客户端「永久保留」的对话：CacheByChatsController.getKeepMediaExceptionsByDialogs() 里 keepMedia == FOREVER。"""
        out = set()
        try:
            FOREVER = int(self.cls("org.telegram.messenger.CacheByChatsController").KEEP_MEDIA_FOREVER)
        except Exception:
            return out
        MC = self.cls(_P_MC)
        for a in accs:
            try:
                arr = MC.getInstance(a).getCacheByChatsController().getKeepMediaExceptionsByDialogs()
                for i in range(int(arr.size())):
                    if int(arr.valueAt(i).keepMedia) == FOREVER:
                        out.add(f"{a}:{int(arr.keyAt(i))}")
            except Exception:
                pass
        return out

    def exc_all(self, accs):
        """客户端给单个对话设过保留时长（任何值）的对话 "acc:did"：按时长清理时交给客户端的设置。"""
        out = set()
        MC = self.cls(_P_MC)
        for a in accs:
            try:
                arr = MC.getInstance(a).getCacheByChatsController().getKeepMediaExceptionsByDialogs()
                for i in range(int(arr.size())):
                    out.add(f"{a}:{int(arr.keyAt(i))}")
            except Exception:
                pass
        return out

    _KM_DEF = {"ONE_DAY": 3, "TWO_DAY": 6, "ONE_WEEK": 0, "ONE_MONTH": 1, "FOREVER": 2, "ONE_MINUTE": 5}

    def km_ids(self):
        """CacheByChatsController.KEEP_MEDIA_* 的值（public static int，读不到用源码里的默认值）。"""
        out = {}
        try:
            C = self.cls("org.telegram.messenger.CacheByChatsController")
        except Exception:
            C = None
        for n, d in self._KM_DEF.items():
            try:
                out[n] = int(getattr(C, "KEEP_MEDIA_" + n))
            except Exception:
                out[n] = d
        return out

    def km_get(self, accs, t):
        """客户端「自动删除已缓存媒体」第 t 行（0 私聊 1 群聊 2 频道 3 动态）的当前值；读不到返回 None。"""
        for a in accs or [0]:
            try:
                return int(self.cls(_P_MC).getInstance(a).getCacheByChatsController().getKeepMedia(int(t)))
            except Exception:
                continue
        return None

    def km_set(self, accs, t, v):
        """改客户端这一行（偏好是全局的；每个账号的控制器各有一份内存缓存，所以每个都改）。"""
        n = 0
        for a in accs or [0]:
            try:
                self.cls(_P_MC).getInstance(a).getCacheByChatsController().setKeepMedia(int(t), int(v))
                n += 1
            except Exception:
                pass
        return n

    def cache_limit(self):
        """客户端缓存上限滑块（SharedConfig 偏好 cache_limit，单位 GB，Integer.MAX_VALUE = 不限）。"""
        try:
            return int(self.cls("org.telegram.messenger.SharedConfig").getPreferences().getInt("cache_limit", _INT_MAX))
        except Exception:
            return None

    def set_cache_limit(self, v):
        self.cls("org.telegram.messenger.SharedConfig").getPreferences().edit().putInt("cache_limit", int(v)).apply()

    def lookup(self, accs, paths):
        """文件 -> "acc:did"。用客户端 FilePathDatabase.lookupFiles（在它自己的数据库队列里查，阻塞到查完）。
        KeepMediaFile 的字段不是 public：用 System.identityHashCode 对回路径（同一批里撞号的路径记为「不确定」）。
        返回 ({path: "acc:did"}, 不确定的路径集合)；某个账号查询出错时，这一批剩下的路径都算不确定。"""
        res, unsure, left = {}, set(), list(paths)
        if not left:
            return res, unsure
        try:
            AL, F = self.cls("java.util.ArrayList"), self.cls("java.io.File")
            KMF = self.cls("org.telegram.messenger.CacheByChatsController$KeepMediaFile")
            FL, ihc = self.cls(_P_FL), self.cls("java.lang.System").identityHashCode
        except Exception:
            return res, set(left)
        for a in accs:
            if not left:
                break
            try:
                lst, back = AL(), {}
                for p in left:
                    k = KMF(F(p))
                    lst.add(k)
                    h = int(ihc(k))
                    if h in back:
                        unsure.update(x for x in (back[h], p) if x)
                        back[h] = None
                    else:
                        back[h] = p
                sa = FL.getInstance(a).getFileDatabase().lookupFiles(lst)
                for i in range(int(sa.size())):
                    did = int(sa.keyAt(i))
                    arr = sa.valueAt(i)
                    for j in range(int(arr.size())):
                        p = back.get(int(ihc(arr.get(j))))
                        if p is not None and did:
                            res[p] = f"{a}:{did}"
            except Exception:
                unsure.update(left)
                break
            left = [p for p in left if p not in res]
        unsure -= set(res)
        return res, unsure

    def kind(self, key):
        """对话类型，同客户端 CacheByChatsController.lookupFiles：用户（含机器人、私密聊天）= private；
        ChatObject.isChannel（频道和超级群）= channel；其余群 = group；查不到 = None（不按时长删）。"""
        try:
            a, did = (int(x) for x in key.split(":", 1))
            if did > 0:
                return "private"
            chat = self.cls(_P_MC).getInstance(a).getChat(-did)
            if chat is None:
                return None
            return "channel" if self.cls("org.telegram.messenger.ChatObject").isChannel(chat) else "group"
        except Exception:
            return None

    def title(self, key):
        try:
            a, did = (int(x) for x in key.split(":", 1))
            mc = self.cls(_P_MC).getInstance(a)
            DO = self.cls("org.telegram.messenger.DialogObject")
            if DO.isEncryptedDialog(did):
                ec = mc.getEncryptedChat(int(DO.getEncryptedChatId(did)))
                u = mc.getUser(int(ec.user_id)) if ec is not None else None
                return "🔒 " + (str(self.cls("org.telegram.messenger.UserObject").getUserName(u)) if u is not None else "")
            if did > 0:
                u = mc.getUser(did)
                return str(self.cls("org.telegram.messenger.UserObject").getUserName(u)) if u is not None else ""
            c = mc.getChat(-did)
            return str(c.title or "") if c is not None else ""
        except Exception:
            return ""

    def dl_snapshot(self, accs):
        """UI 线程：DownloadController 的两张表（客户端只在 UI 线程改它们）。"""
        out = []
        DC = self.cls("org.telegram.messenger.DownloadController")
        for a in accs:
            try:
                dc = DC.getInstance(a)
                r, d = dc.recentDownloadingFiles, dc.downloadingFiles
                fl = self.cls(_P_FL).getInstance(a)
                out.append((a, [r.get(i) for i in range(int(r.size()))], [x for x in (d.get(i) for i in range(int(d.size()))) if self._loading(fl, x)]))
            except Exception:
                pass
        return out

    def _loading(self, fl, mo):
        """0.2.10：手动暂停的下载不在 FileLoader 的加载表里，不算卡住；读不到也当暂停，绝不误取消。"""
        try:
            return bool(fl.isLoadingFile(mo.getFileName()))
        except Exception:
            return False

    def dl_info(self, a, mo):
        """后台线程：一条下载的 (dk, mid, 文件名, 路径, 消息时间)。"""
        did, mid = int(mo.getDialogId()), int(mo.getId())
        name = str(mo.getFileName() or "")
        try:
            f = self.cls(_P_FL).getInstance(a).getPathToMessage(mo.messageOwner)
            path = str(f.getAbsolutePath()) if f is not None else ""
        except Exception:
            path = ""
        try:
            date = int(mo.messageOwner.date)
        except Exception:
            date = 0
        return f"{a}:{did}", mid, name, path, date

    def progress(self, name):
        try:
            v = self.cls("org.telegram.messenger.ImageLoader").getInstance().getFileProgress(name)
            return None if v is None else round(float(v), 4)
        except Exception:
            return None

    def clip_get(self):
        """0.3.0 导入设置：读剪贴板第一项的文字（系统 clipboard 服务，和 SDK copy_to_clipboard 写入的是同一个）。"""
        ctx = self.cls("org.telegram.messenger.ApplicationLoader").applicationContext
        c = ctx.getSystemService("clipboard").getPrimaryClip()
        if c is None or int(c.getItemCount()) < 1:
            return None
        it = c.getItemAt(0)
        v = it.getText()
        if v is None:
            v = it.coerceToText(ctx)
        return None if v is None else str(v)

    def dl_delete(self, a, mos):
        """UI 线程：客户端自己的「从下载列表删除」：移出列表、取消下载、删除文件、删数据库记录。"""
        lst = self.cls("java.util.ArrayList")()
        for mo in mos:
            lst.add(mo)
        self.cls("org.telegram.messenger.DownloadController").getInstance(a).deleteRecentFiles(lst)

    def save_base(self):
        """系统 Download 目录（MediaController.saveFileInternal 用 Environment.DIRECTORY_DOWNLOADS）。"""
        try:
            E = self.cls("android.os.Environment")
            return str(E.getExternalStoragePublicDirectory(E.DIRECTORY_DOWNLOADS).getAbsolutePath())
        except Exception:
            return ""

    def save_name(self):
        """客户端「保存路径」的当前值，客户端给什么就用什么（不替客户端猜）。返回 (名字, 来源)；读不到返回 (None, "none")，不清理。
        exteraless / Nagram XF：MediaController 每次保存都读 customSavePath（nkmrcfg 里），拼成 Download/<值>[/<对话名>]；
        先读这个当前值，读不到再用客户端启动时记下的 AyuConstants.APP_NAME（这两个客户端里 APP_NAME 来自同一个值）。
        exteraGram / AyuGram（带插件分析器的客户端）：MediaController.saveFileInternal 用客户端自己的保存路径，
        存在偏好 exteraconfig 的 customSavePath；只读这一处，不回退到 APP_NAME。
        （不直接调用该配置类：capability_scan 会因类名多报 settings 权限。）"""
        ctx = None
        try:
            ctx = self.cls("org.telegram.messenger.ApplicationLoader").applicationContext
        except Exception:
            pass
        ext = False
        if not getattr(self, "exl", False):
            try:
                self.cls("com.exteragram.messenger.plugins.analyzer.AnalyzerReport")
                ext = True
            except Exception:
                ext = False
        if ext:
            try:
                v = ctx.getSharedPreferences("exteraconfig", 0).getString("customSavePath", None)
                if v is not None:
                    return str(v), "app"
            except Exception:
                pass
            return None, "none"
        try:
            v = ctx.getSharedPreferences("nkmrcfg", 0).getString("customSavePath", None)
            if v is not None:
                return str(v), "app"
        except Exception:
            pass
        try:
            v = self.cls("com.radolyn.ayugram.AyuConstants").APP_NAME
            return ("" if v is None else str(v)), "app"
        except Exception:
            return None, "none"

    def ayu_dir(self):
        try:
            return str(self.cls("com.radolyn.ayugram.messages.AyuMessagesController").attachmentsPath.getAbsolutePath())
        except Exception:
            return ""

    def env(self, exteraless):
        parts = []
        try:
            bv = self.cls("org.telegram.messenger.BuildVars")
            parts.append(f"app={bv.BUILD_VERSION_STRING}({bv.BUILD_VERSION})")
        except Exception:
            pass
        try:
            parts.append(f"pkg={self.cls('org.telegram.messenger.ApplicationLoader').applicationContext.getPackageName()}")
        except Exception:
            pass
        try:
            B, V = self.cls("android.os.Build"), self.cls("android.os.Build$VERSION")
            parts.append(f"android={V.RELEASE}(sdk{V.SDK_INT}) vendor={B.MANUFACTURER}")
        except Exception:
            pass
        parts.append(f"python={sys.version.split()[0]} sdk={'exteraless' if exteraless else 'other'}")
        return " ".join(parts)


def _free_bytes(path):
    try:
        st = os.statvfs(path)
        return int(st.f_bavail) * int(st.f_frsize)
    except Exception:
        return -1
