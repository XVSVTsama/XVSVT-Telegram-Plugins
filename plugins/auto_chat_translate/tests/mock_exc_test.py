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
print("tip shown:", [getattr(i,"text",None) for i in P._tip_items()])
P._apply_dc5(); print("after dc5 tip:", P._tip_items("chat"), P._exc_summary("chat"), "|", P._exc_summary("bio"))
for did,ab in ((5,"Link in Bio"),(6,"Hello there"),(-200,"Видео"),(-100,"Видео")):
    calls.clear(); open_profile(did,ab); print(" bio",did,"translated" if calls else "skipped")
print("chat excl -200:",P._excluded("chat",0,-200,MC()),"| -100:",P._excluded("chat",0,-100,MC()))
pg=P._exc_cat_page("bio","private"); print("private page:",[(getattr(i,'text',None)) for i in pg])
CUR[0]=None; P._exc_search("bio_q_private","ali"); print("search ali:",[getattr(i,'text',None) for i in P._exc_cat_page("bio","private")])
P._exc_toggle("bio","0:6","Bob","private",True); calls.clear(); open_profile(6,"Hello again"); print("bob after specific:", "translated" if calls else "skipped")
P._exc_search("bio_q_private",""); print("page:",[getattr(i,'text',None) for i in P._exc_cat_page("bio","private")])
print("chan page:",[getattr(i,'text',None) for i in P._exc_cat_page("chat","channel")])
print("excpage:",[(getattr(i,'text',None),getattr(i,'subtext',None)) for i in P._exc_page("bio")][-6:])
print("chat excl 6:",P._excluded("chat",0,6,MC()))
P._exc_clear("bio"); print("after clear:",P._exc_summary("bio"))
print("\n".join(l for l in P._logs if "EXC" in l or "exception" in l))
P._st["ui_lang"]=2; print(P._exc_summary("chat"))
# 1.8.2：任何一套有任何例外都不提示
for sc in ("chat","bio"):
    P.set_setting(f"{sc}_dc5", False)
P._excs["chat"]={}; P._excs["bio"]={}; P._allows["chat"]={}; P._allows["bio"]={}
assert P._tip_items(), "tip should show when nothing set"
P._excs["bio"]={"0:123":1}
assert not P._tip_items(), "tip hidden when bio has one specific"
P._excs["bio"]={}; P.set_setting("chat_dc0", True)
assert not P._tip_items(), "tip hidden when chat DC unknown excluded"
P.set_setting("chat_dc0", False)
print([sc for sc in ("chat","bio") if P._scope_has_exc(sc)], P._excs, P._allows, {k:v for k,v in P._st.items() if "_dc" in k})
top=P._build_settings()[0]
assert getattr(top,"text",None)==P._t("tip_title"), top
print("1.8.2 tip tests PASS")
