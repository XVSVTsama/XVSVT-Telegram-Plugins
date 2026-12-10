import sys, types
def mod(n, **kw):
    m=types.ModuleType(n); m.__dict__.update(kw); sys.modules[n]=m; return m
class Item:
    def __init__(s,**k): s.__dict__.update(k)
class BasePlugin:
    def __init__(s): s._st={}
    def get_setting(s,k,d=None): return s._st.get(k,d)
    def set_setting(s,k,v,reload_settings=False): s._st[k]=v
    def add_menu_item(s,*a,**k): return "m"
    def remove_menu_item(s,*a,**k): pass
    def log(s,*a): pass
mod("base_plugin",BasePlugin=BasePlugin,MenuItemData=Item,MenuItemType=Item(CHAT_ACTION_MENU=1))
mod("android_utils",run_on_ui_thread=lambda f,*a: f(),copy_to_clipboard=lambda t:print("   [copied]",t))
class TC:
    def getDialogTranslateTo(s,d): return "zh"
    def isFeatureAvailable(s,*a): return True
DCS={5:5,6:1,7:5,8:2,10:4,-100:2,-200:5,-300:0}
class DL:
    def __init__(s,ids): s.ids=ids
    def size(s): return len(s.ids)
    def get(s,i): return Item(id=s.ids[i])
class MC:
    def getTranslateController(s): return TC()
    def getUser(s,i): return Item(first_name={5:"Alice",6:"Bob",7:"王五"}.get(i,"U%d"%i),last_name=None,bot=(i==10),username={5:"alice"}.get(i),photo=Item(dc_id=DCS.get(i,0)) if DCS.get(i) else None)
    def getChat(s,i): return Item(title={100:"TikTok You",200:"中文频道",300:"Throne Project Chat"}.get(i,"C"),megagroup=(i==300),forum=False,username=None,photo=Item(dc_id=DCS.get(-i,0)))
    def getChatFull(s,i): return Item(stats_dc=0)
    def getAllDialogs(s): return DL([5,6,7,10,-100,-200,-300])
class Frag:
    def __init__(s,did,about,acc=0): s.did=did; s.about=about; s.acc=acc
    def getClass(s): return Item(getName=lambda: "org.telegram.ui.ProfileActivity")
    def getCurrentAccount(s): return s.acc
    def hashCode(s): return id(s)
    def getDialogId(s): return s.did
    def getUserInfo(s): return Item(about=s.about)
    def getChatInfo(s): return Item(about=s.about)
CUR=[None]
mod("client_utils",get_messages_controller=lambda a: MC(),get_notification_center=lambda a: None,get_last_fragment=lambda: CUR[0])
mod("hook_utils",get_private_field=lambda o,n: None)
mod("ui"); mod("ui.settings",Header=Item,Switch=Item,Divider=Item,Text=Item,Selector=Item,Input=Item)
mod("ui.alert",AlertDialogBuilder=Item)
class BH:
    @staticmethod
    def show_with_button(text,icon,btn,cb,fragment=None,duration=None): print("   [bulletin]",text,"|",btn,"| icon",icon); BH.cb=cb
    @staticmethod
    def show_info(t,*a): print("   [info]",t)
mod("ui.bulletin",BulletinHelper=BH)
DET={"Видео и тренды каждый день":"ru","Link in Bio":"en","https://t.me/x @y":"und","每天更新":"zh","Merhaba dünya":"tr"}
calls=[]
class Restricted:
    def __init__(s,x): s.x=set(x)
    def contains(s,l): return l in s.x
    def toArray(s): return list(s.x)
class J:
    def __init__(s,n): s.n=n
    def __getattr__(s,a):
        n=s.n
        if a=="hasSupport": return lambda: True
        if a=="detectLanguage": return lambda t,ok,fail: ok.run(DET.get(t,"und"))
        if a=="getRestrictedLanguages": return lambda: Restricted(["zh","tr"])
        if a=="getCode2Locale": return lambda c: "Locale("+c+")"
        if a=="translate":
            def tr(loc,text,prov,cb): calls.append(text); cb.onSuccess("【译】"+text)
            return tr
        if a=="getInstance": return lambda acc: Item(getClientUserId=lambda: 999, isClientActivated=lambda: False)
        if a=="msg_translate": return 4242
        if a=="isEncryptedDialog": return lambda d: False
        if a=="isChannelAndNotMegaGroup": return lambda c: not c.megagroup
        if a=="forLanguageTag": return lambda t: Item(getDisplayLanguage=lambda l: {"ru":"俄语","en":"英语","zh":"中文"}.get(t,t))
        if a=="MAX_ACCOUNT_COUNT": return 0
        return J(n+"."+a)
    def __call__(s,*a,**k): return J(s.n+"()")
mod("java",jclass=lambda n: J(n),dynamic_proxy=lambda c: object)
src=open((__import__('sys').argv[1:] or [__import__('os').path.join(__import__('os').path.dirname(__import__('os').path.abspath(__file__)),'..','src','auto_chat_translate.py')])[0],encoding='utf-8').read()
ns={"__name__":"plug"}; exec(compile(src,"plug","exec"),ns)
P=ns["AutoChatTranslatePlugin"](); P.on_plugin_load()

P._accounts=[(0,)]
def open_profile(did,about):
    CUR[0]=Frag(did,about); P._on_profile_hint(0,"userInfoDidLoad")

ok=True
def chk(l,c):
    global ok; print(("OK   " if c else "FAIL ")+l); ok&=bool(c)
refresh=[]
orig=P.set_setting
def ss(k,v,reload_settings=False):
    if reload_settings: refresh.append(k)
    orig(k,v,reload_settings)
P.set_setting=ss
def alias(items,text):
    return [i.link_alias for i in items if getattr(i,"text",None)==text][0]
def flat(items,out):
    for i in items or []:
        out.append(i); f=getattr(i,"create_sub_fragment",None)
        if f: flat(f(),out)
    return out
m1=P.create_settings(); a1=alias(m1,P._t("log_view"))
for i in range(5): P._log("INFO","x%d"%i, force=True)
m2=P.create_settings(); a2=alias(m2,P._t("log_view"))
chk("日志行数变化 → 行编号变化（会重绘）", a1!=a2)
refresh.clear(); P._clear_logs(); chk("清空日志触发刷新", "ui_rev" in refresh or "dev_log_lines" in refresh)
s1=alias(P.create_settings(),P._t("exc_chat"))
P._st["chat_dc1"]=True
dcsw=[i for i in P._exc_page("chat") if getattr(i,"key",None)=="chat_dc1"][0]
refresh.clear(); dcsw.on_change(True); chk("DC 开关触发刷新", "ui_rev" in refresh)
s2=alias(P.create_settings(),P._t("exc_chat")); chk("例外摘要变化 → 主页那一行会重绘", s1!=s2)
allrows=flat(P.create_settings(),[])
texts=[i for i in allrows if type(i).__name__=="Item" and getattr(i,"subtext",None) and not hasattr(i,"key") and not hasattr(i,"items")]
chk("所有子页里带副标题的 Text 都有 link_alias", all(getattr(i,"link_alias",None) for i in texts))
refresh.clear(); P._exc_toggle("chat","0:6","Bob","private",True); chk("具体例外切换触发刷新", "ui_rev" in refresh)
refresh.clear(); P._allow_toggle("chat","0:5","Alice","private",True); chk("仍自动翻译切换触发刷新", "ui_rev" in refresh)
print("RESULT", "PASS" if ok else "FAIL")
