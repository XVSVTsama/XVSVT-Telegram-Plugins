import sys, types; sys.path.insert(0,".")
java=types.ModuleType("java"); java.dynamic_proxy=lambda c:object; java.jfloat=float; java.jint=int; sys.modules["java"]=java
NS=types.SimpleNamespace
class MC:
    br=20_000_000
    getVideoBitrate=staticmethod(lambda p: MC.br)
    makeVideoBitrate=staticmethod(lambda oh,ow,ob,h,w: 12_000_000)
    extractRealEncoderBitrate=staticmethod(lambda w,h,b,t: b)
class Paint:
    def measureText(s,t): return len(str(t))*10
class Layout:
    def __init__(s,t,*a): s.t=t
    def getText(s): return s.t
class Lst(list):
    def size(s): return len(s)
DL={"downloading":False}; PV={"vis":False}; WL={"held":False,"acq":0}
class WLock:
    def setReferenceCounted(s,v): pass
    def acquire(s,ms): WL["held"]=True; WL["acq"]+=1
    def isHeld(s): return WL["held"]
    def release(s): WL["held"]=False
loading=[0]
cls={
 "org.telegram.messenger.MediaController":MC,
 "org.telegram.messenger.FileLoader":NS(getAttachFileName=lambda d:f"{d.id}.mp4",getDocumentFileName=lambda d:d.name,
    getInstance=lambda a:NS(getCurrentLoadingFiles=lambda l:(l.clear(),l.extend([1]*loading[0])))),
 "org.telegram.ui.ActionBar.Theme":NS(chat_infoPaint=Paint()),
 "org.telegram.messenger.AndroidUtilities":NS(dp=lambda v:int(v)),
 "android.text.TextUtils":NS(ellipsize=lambda t,p,w,e:t),
 "android.text.TextUtils$TruncateAt":NS(END=0),
 "android.text.StaticLayout":Layout,
 "android.text.Layout$Alignment":NS(ALIGN_NORMAL=0),
 "org.telegram.messenger.MessageObject":NS(isStickerDocument=lambda d:d.kind=="st",isAnimatedStickerDocument=lambda d,b:False,isGifDocument=lambda d:d.kind=="gif",isRoundVideoDocument=lambda d:False),
 "org.telegram.messenger.DownloadController":NS(getInstance=lambda a:NS(isDownloading=lambda i:DL["downloading"])),
 "org.telegram.ui.PhotoViewer":NS(getInstance=lambda:NS(isVisible=lambda:PV["vis"])),
 "org.telegram.messenger.UserConfig":NS(MAX_ACCOUNT_COUNT=3,getInstance=lambda a:NS(isClientActivated=lambda:a==0)),
 "java.util.ArrayList":Lst,
 "org.telegram.messenger.ApplicationLoader":NS(applicationContext=NS(getSystemService=lambda n:NS(newWakeLock=lambda f,t:WLock()))),
 "android.os.PowerManager":NS(PARTIAL_WAKE_LOCK=1),
}
java.jclass=lambda n: cls[n]
au=types.ModuleType("android_utils"); au.copy_to_clipboard=lambda t: None; au.run_on_ui_thread=lambda f,d=0: None; sys.modules["android_utils"]=au
cu=types.ModuleType("client_utils"); cu.get_last_fragment=lambda: None; sys.modules["client_utils"]=cu
for _n in ("ui","ui.alert","ui.settings"):
    _m=types.ModuleType(_n); sys.modules[_n]=_m
sys.modules["ui.alert"].AlertDialogBuilder=object
for _n in ("Divider","Header","Switch","Text"): setattr(sys.modules["ui.settings"],_n,lambda **k: types.SimpleNamespace(**k))
hu=types.ModuleType("hook_utils"); hu.get_private_field=lambda o,n: getattr(o,n,None)
def spf(o,n,v): setattr(o,n,v); return True
hu.set_private_field=spf; sys.modules["hook_utils"]=hu
m=types.ModuleType("p"); exec(open(sys.argv[1]).read(), m.__dict__)
P=m.VideoMaxQuality.__new__(m.VideoMaxQuality); st={}
P.get_setting=lambda k,d=None: st.get(k,d); P.set_setting=lambda k,v,**kw: st.__setitem__(k,v)
P.hook_method=lambda a,b: object()
P._method=lambda cn,mn,n: (_ for _ in ()).throw(RuntimeError("x")) if mn=="changePriority" and st.get("failprio") else object()
P.on_plugin_load()
assert P._hst=={"video":True,"label":True,"cancel":True,"prio":True}
class R:
    def __init__(s,args,this=None,res=None): s.args=args; s.thisObject=this; s.r=res; s.set=False
    def getResult(s): return s.r
    def setResult(s,v): s.set=True
# video
vi=NS(originalWidth=1440,originalHeight=3200,resultWidth=576,resultHeight=1280,bitrate=2_600_000,estimatedDuration=17000,estimatedSize=5_000_000)
P._a_video(R(["/x",0],res=vi)); assert (vi.resultWidth,vi.bitrate)==(1440,20_000_000)
st["video"]=False; vi2=NS(**vars(vi)); vi2.resultWidth=576; P._a_video(R(["/x",0],res=vi2)); assert vi2.resultWidth==576; st["video"]=True
# label
doc=NS(id=7,name="a.zip",kind="doc")
cell=NS(getMessageObject=lambda:None,documentAttach=doc,backgroundWidth=400,infoWidth=200,docTitleWidth=200,loadingProgressLayout=Layout("1 MB / 10 MB"))
KEY="7.mp4"
import time as T
P._a_label(R([1_000_000,10_000_000],cell)); l1=cell.loadingProgressLayout.t
assert l1.startswith("10%"), l1
P._st[KEY].t-=1.0
P._a_label(R([3_000_000,10_000_000],cell)); l2=cell.loadingProgressLayout.t
assert "/s" in l2 and "剩" in l2, l2
lay=cell.loadingProgressLayout; P._a_label(R([3_000_000,10_000_000],cell)); assert cell.loadingProgressLayout is lay  # skip same
P._st[KEY].t-=1.0; P._a_label(R([10_000_000,10_000_000],cell)); assert "完成" in cell.loadingProgressLayout.t and KEY not in P._st
cell2=NS(documentAttach=None,loadingProgressLayout=None); P._a_label(R([1,2],cell2)); assert cell2.loadingProgressLayout is None
# cancel
mo=NS(mediaExists=False,putInDownloadsStore=False,loadingCancelled=False,currentAccount=0,messageOwner=NS(id=5),getDocument=lambda:doc,getId=lambda:5)
r=R([mo]); P._b_cancel(r); assert r.set
mo.putInDownloadsStore=True; r=R([mo]); P._b_cancel(r); assert not r.set; mo.putInDownloadsStore=False
DL["downloading"]=True; r=R([mo]); P._b_cancel(r); assert not r.set; DL["downloading"]=False
PV["vis"]=True; r=R([mo]); P._b_cancel(r); assert not r.set; PV["vis"]=False
st_doc=NS(id=8,name="s",kind="st"); mo2=NS(**{**vars(mo),"getDocument":lambda:st_doc}); r=R([mo2]); P._b_cancel(r); assert not r.set
mo3=NS(**{**vars(mo),"getDocument":lambda:None}); r=R([mo3]); P._b_cancel(r); assert not r.set
st["keep"]=False; r=R([mo]); P._b_cancel(r); assert not r.set; st["keep"]=True
# prio
r=R([0,doc,None,None,None,None,None]); P._b_prio(r); assert r.set
r=R([1,doc,None,None,None,None,None]); P._b_prio(r); assert not r.set
r=R([0,None,None,None,NS(),None,None]); P._b_prio(r); assert not r.set
r=R([0,NS(id=9,name="g",kind="gif"),None,None,None,None,None]); P._b_prio(r); assert not r.set
# wake
loading[0]=2; P._poll=True; P._tick(); assert WL["held"]
loading[0]=0; P._tick(); assert not WL["held"] and P._wl is None
P._cb("wake")(False); assert not P._poll
# settings & report
it=P.create_settings(); pg=P._log_page(); rep=P._report()
assert "cancel=1" in rep and "prio=1" in rep, rep[:400]
P.on_plugin_unload()
st["failprio"]=True; P2=m.VideoMaxQuality.__new__(m.VideoMaxQuality); P2.get_setting=P.get_setting; P2.set_setting=P.set_setting; P2.hook_method=P.hook_method; P2._method=P._method
P2.on_plugin_load(); assert P2._hst["prio"] is False and "降级✗" in P2._hook_line()
print("PASS", len(it), len(pg)); print("\n".join(rep.split("\n")[:24]))
up=NS(id=0,name="v.mp4",kind="doc")
c1=NS(getMessageObject=lambda:NS(getId=lambda:-11),documentAttach=up,backgroundWidth=400,infoWidth=200,docTitleWidth=200,loadingProgressLayout=None)
c2=NS(getMessageObject=lambda:NS(getId=lambda:-12),documentAttach=up,backgroundWidth=400,infoWidth=200,docTitleWidth=200,loadingProgressLayout=None)
P2._a_label(R([1,100],c1)); P2._a_label(R([1,100],c2)); assert "up-11" in P2._st and "up-12" in P2._st
print("PASS upload keys")
