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
class MC:
    def getTranslateController(s): return TC()
    def getUser(s,i): return Item(first_name="TikTok",last_name=None,bot=False,username=None)
    def getChat(s,i): return Item(title="TikTok You",megagroup=False,forum=False)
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
        if a=="isChannelAndNotMegaGroup": return lambda c: True
        if a=="forLanguageTag": return lambda t: Item(getDisplayLanguage=lambda l: {"ru":"俄语","en":"英语","zh":"中文"}.get(t,t))
        if a=="MAX_ACCOUNT_COUNT": return 0
        return J(n+"."+a)
    def __call__(s,*a,**k): return J(s.n+"()")
mod("java",jclass=lambda n: J(n),dynamic_proxy=lambda c: object)
src=open((__import__('sys').argv[1:] or [__import__('os').path.join(__import__('os').path.dirname(__import__('os').path.abspath(__file__)),'..','src','auto_chat_translate.py')])[0],encoding='utf-8').read()
ns={"__name__":"plug"}; exec(compile(src,"plug","exec"),ns)
P=ns["AutoChatTranslatePlugin"](); P.on_plugin_load()
print("available:",P._bio_available())
def open_profile(did,about):
    CUR[0]=Frag(did,about); print(f"open {did} about={about!r}")
    P._on_profile_hint(0,"userInfoDidLoad"); P._on_profile_hint(0,"mediaCountsDidLoad")
open_profile(-100,"Видео и тренды каждый день")
open_profile(-100,"Видео и тренды каждый день")   # reopen -> cache
open_profile(5,"Link in Bio")
open_profile(6,"https://t.me/x @y")
open_profile(7,"每天更新")
open_profile(8,"Merhaba dünya")
open_profile(999,"my own bio")
open_profile(9,"")
print("translator calls:",calls)
BH.cb()
P._st["bio_auto"]=False; open_profile(10,"Link in Bio"); print("calls after off:",len(calls))
print("records:"); [print("  ",r["title"],"|",P._fmt_sub(r)) for r in P._recs]
print("\n".join(l for l in P._logs if "BIO" in l))
s=[i for i in P.create_settings() if getattr(i,"key",None)=="bio_auto"][0]; print("switch:",s.text,"|",s.subtext)
