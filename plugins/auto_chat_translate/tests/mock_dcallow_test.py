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
mc=MC(); ok=True
def chk(lbl,c):
    global ok; print(("OK   " if c else "FAIL ")+lbl); ok&=bool(c)
def page(scope="chat",cat="private"):
    return [(getattr(i,'text',None),getattr(i,'key',None),getattr(i,'default',None),getattr(i,'subtext',None)) for i in P._exc_cat_page(scope,cat)]
# Alice(5)=DC5, 王五(7)=DC5, Bob(6)=DC1
P._exc_toggle("chat","0:7","王五","private",True)          # 先给 DC5 的王五设具体例外
P._st["chat_dc5"]=True; P._dlg_idx=None
pg=page(); print(*pg,sep="\n")
cov=[r for r in pg if r[1] and r[1].startswith("a_chat_")]
chk("DC5 对话进入变暗区（Alice、王五）", sorted(r[0] for r in cov)==["Alice","王五"])
chk("变暗区开关默认关（=不自动翻译）", all(r[2] is False for r in cov))
chk("Bob(DC1) 仍是普通例外开关", any(r[0]=="Bob" and r[1]=="x_chat_0:6" for r in pg))
chk("Alice 命中 DC 例外", P._excluded("chat",0,5,mc)=="exception_dc(DC5)")
P._allow_toggle("chat","0:5","Alice","private",True)
chk("Alice 设为仍自动翻译 → 不再例外", P._excluded("chat",0,5,mc) is None)
P._allow_toggle("chat","0:7","王五","private",True)
chk("王五仍自动翻译 → 具体例外同时去掉", "0:7" not in P._excs["chat"] and P._excluded("chat",0,7,mc) is None)
chk("状态页文案", P._t("st_exc_allow",n=P._dcn(P._dc_allowed("chat",0,5,mc))).startswith("DC5"))
chk("bio 一套不受影响", P._excluded("bio",0,5,mc) is None and not P._allows["bio"])
P._st["chat_dc5"]=False
pg=page(); print(*pg,sep="\n")
chk("取消 DC5 例外 → 不再有变暗区", not any(r[1] and r[1].startswith("a_") for r in pg))
chk("取消后 Alice/王五 照常自动翻译", P._excluded("chat",0,5,mc) is None and P._excluded("chat",0,7,mc) is None)
chk("取消后它们是普通开关且为关", any(r[0]=="Alice" and r[1]=="x_chat_0:5" and r[2] is False for r in pg))
P._st["chat_dc5"]=True
P._exc_toggle("chat","0:6","Bob","private",True)
chk("非 DC5 的 Bob 具体例外照常", P._excluded("chat",0,6,mc)=="exception_specific")
P._allow_toggle("chat","0:5","Alice","private",False)
chk("Alice 关掉仍自动翻译 → 回到 DC 例外", P._excluded("chat",0,5,mc)=="exception_dc(DC5)")
# 1.7.1：DC 未知 = 独立 DC；清除全部也清“仍自动翻译”
chk("未开 DC 未知时，无 DC 的群不例外", P._excluded("chat",0,-300,mc) is None)
P._st["chat_dc0"]=True
chk("开 DC 未知 → 无 DC 的群例外", P._excluded("chat",0,-300,mc)=="exception_dc(unknown)")
gp=[(getattr(i,'text',None),getattr(i,'key',None),getattr(i,'subtext',None)) for i in P._exc_cat_page("chat","group")]; print(*gp,sep="\n")
chk("群组页出现「DC 未知 已整体例外」区", any(r[0]=="DC 未知 已整体例外（1）" for r in gp))
P._allow_toggle("chat","0:-300","Throne Project Chat","group",True)
chk("DC 未知里设仍自动翻译 → 不例外", P._excluded("chat",0,-300,mc) is None)
chk("状态文案", P._t("st_exc_allow",n=P._dcn(P._dc_allowed("chat",0,-300,mc)))=="DC 未知 已整体设为例外，但此对话设为仍自动翻译")
ep=[getattr(i,'text',None) for i in P._exc_page("chat")]; print(ep)
chk("例外页列出「排除 DC 未知」", "排除 DC 未知" in ep and "排除 DC5" in ep)
P._exc_clear("chat")
chk("清除全部 → 具体例外与仍自动翻译都清空", not P._excs["chat"] and not P._allows["chat"])
chk("清除后 Throne 回到 DC 未知例外", P._excluded("chat",0,-300,mc)=="exception_dc(unknown)")
print(P._exc_summary("chat"))
print("\n".join(l for l in P._logs if "DC_ALLOW" in l or "EXCEPTION" in l))
print("RESULT", "PASS" if ok else "FAIL")
def btns(): return [getattr(i,'text',None) for i in P._exc_page("chat") if getattr(i,'red',False)]
ok2=True
def c2(l,c):
    global ok2; print(("OK   " if c else "FAIL ")+l); ok2&=bool(c)
P._exc_clear("chat","all"); c2("都为空 → 无清除按钮", btns()==[])
P._exc_toggle("chat","0:6","Bob","private",True); c2("只有具体例外 → 只有按钮一", btns()==["清除所有具体例外（1）"])
P._allow_toggle("chat","0:5","Alice","private",True); c2("两种都有 → 三个按钮", btns()==["清除所有具体例外（1）","清除所有「仍自动翻译」（1）","清除所有具体设置（2）"])
P._exc_clear("chat","exc"); c2("清例外只清例外", not P._excs["chat"] and P._allows["chat"] and btns()==["清除所有「仍自动翻译」（1）"])
P._exc_toggle("chat","0:6","Bob","private",True); P._exc_clear("chat","allow"); c2("清仍自动翻译只清它", P._excs["chat"] and not P._allows["chat"])
P._allow_toggle("chat","0:5","Alice","private",True); P._exc_clear("chat","all"); c2("清所有具体设置", not P._excs["chat"] and not P._allows["chat"])
print("RESULT2", "PASS" if ok2 else "FAIL")
