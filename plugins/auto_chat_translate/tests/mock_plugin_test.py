import sys, types
def mod(n, **kw):
    m=types.ModuleType(n); m.__dict__.update(kw); sys.modules[n]=m; return m
class Any:
    def __init__(s,*a,**k): s.__dict__.update(k)
    def __getattr__(s,n): return Any()
    def __call__(s,*a,**k): return Any()
    def __int__(s): return 1
    def __str__(s): return "x"
class BasePlugin:
    def __init__(s): s._st={}
    def get_setting(s,k,d=None): return s._st.get(k,d)
    def set_setting(s,k,v,reload_settings=False): s._st[k]=v
    def add_menu_item(s,*a,**k): return "m"
    def remove_menu_item(s,*a,**k): pass
    def log(s,*a): pass
class Item:
    def __init__(s,**k): s.__dict__.update(k)
mod("base_plugin",BasePlugin=BasePlugin,MenuItemData=Item,MenuItemType=Any())
mod("android_utils",run_on_ui_thread=lambda f,*a: f(),copy_to_clipboard=lambda *a:None)
class TC:
    def __init__(s): s.tr={}; s.translatable={-300}
    def isTranslatingDialog(s,d): return s.tr.get(d,False)
    def isDialogTranslatable(s,d): return d in s.translatable
    def isFeatureAvailable(s,d): return True
    def isTranslateDialogHidden(s,d): return d in getattr(s,'hid',set())
    def getDialogDetectedLanguage(s,d): return "en"
    def getDialogTranslateTo(s,d): return "zh"
    def toggleTranslatingDialog(s,d,v):
        if s.tr.get(d,False)==v: return False
        s.tr[d]=v; P._on_translate_changed(0,d,v); return True
tc=TC()
class MC:
    def getTranslateController(s): return tc
    def getChat(s,i): return Item(title="Throne Project Chat",megagroup=True,forum=False)
    def getUser(s,i): return None
mod("client_utils",get_messages_controller=lambda a: MC(),get_notification_center=lambda a: Any(),get_last_fragment=lambda: None)
mod("hook_utils",get_private_field=lambda o,n: None)
mod("ui"); mod("ui.settings",Header=Item,Switch=Item,Divider=Item,Text=Item,Selector=Item,Input=Item)
mod("ui.alert",AlertDialogBuilder=Any)
class J:
    def __init__(s,n): s.n=n
    def __getattr__(s,a):
        if a=="isChannelAndNotMegaGroup": return lambda c: False
        if a=="isEncryptedDialog": return lambda d: False
        if a=="forLanguageTag": return lambda t: Item(getDisplayLanguage=lambda l: {"en":"英语","zh":"中文"}.get(t,t))
        return Any()
mod("java",jclass=lambda n: J(n),dynamic_proxy=lambda c: object)
src=open((__import__('sys').argv[1:] or [__import__('os').path.join(__import__('os').path.dirname(__import__('os').path.abspath(__file__)),'..','src','auto_chat_translate.py')])[0],encoding='utf-8').read()
ns={"__name__":"plug"}; exec(compile(src,"plug","exec"),ns)
P=ns["AutoChatTranslatePlugin"](); P._bulletin=lambda t: print("   [bulletin]",t)
P.on_plugin_load()
def show():
    for it in P._rec_items(): print("   ", getattr(it,"text",None), "|", getattr(it,"subtext",None))
P._on_chat_loaded(0,-300); print("auto tap:", tc.isTranslatingDialog(-300))
tc.toggleTranslatingDialog(-300,False); show()
P._delete_record(P._recs[0]["id"]); print("-- deleted auto record"); show()
P._clear_records(); print("-- delete all records"); show()
P._on_chat_loaded(0,-300); print("still manual, no tap:", tc.isTranslatingDialog(-300))
P._clear_manual(0,-300); print("-- manual deleted"); show()
P._on_chat_loaded(0,-300); print("taps again:", tc.isTranslatingDialog(-300))
print("== hide test")
tc.translatable.add(-400); tc.hid=set()
P._on_chat_loaded(0,-400); print("auto -400:", tc.isTranslatingDialog(-400))
tc.hid.add(-400); tc.tr[-400]=False; P._on_translate_changed(0,-400,False)
print("src -400:", P._src.get("0:-400"))
P._on_chat_loaded(0,-400); print("after hide no tap:", tc.isTranslatingDialog(-400))
for it in P._rec_items()[:6]: print("   ", getattr(it,"icon",None), getattr(it,"text",None), "|", getattr(it,"subtext",None))
print([getattr(i,"key",None) for i in P.create_settings()])
