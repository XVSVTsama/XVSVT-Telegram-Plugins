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

fails=[]
def chk(name, cond):
    print(("PASS " if cond else "FAIL ")+name)
    if not cond: fails.append(name)
def lab(b): return None if not b else [x[1] for x in b]
T=P._t
# 1 screenshot case: no record, not translatable, zh->zh
tc.translatable=set(); tc.getDialogDetectedLanguage=lambda d:"zh"
chk("no record, nothing to translate -> no button", P._status_buttons(0,-500,tc) is None)
txt=P._status_text(0,-500); chk("status text no 'needs manual tap'", "需要手动" not in txt and "由谁开启" not in txt)
# 2 no record, translatable en->zh
tc.translatable={-501}; tc.getDialogDetectedLanguage=lambda d:"en"
chk("no record, translatable -> turn on now", lab(P._status_buttons(0,-501,tc))==[T("turn_on_now")])
# 3 same language with region code
tc.getDialogDetectedLanguage=lambda d:"zh-CN"; tc.translatable={-502}
chk("zh-CN -> zh no button", P._status_buttons(0,-502,tc) is None)
# 4 und language
tc.getDialogDetectedLanguage=lambda d:"und"
chk("und -> no button", P._status_buttons(0,-502,tc) is None)
tc.getDialogDetectedLanguage=lambda d:"en"
# 5 manual record, translatable
P._src["0:-503"]="m"; tc.translatable={-503}
chk("manual + translatable -> delete and turn on", lab(P._status_buttons(0,-503,tc))==[T("takeover")])
# 6 manual record, not translatable -> clear only
P._src["0:-504"]="m"; tc.translatable=set()
chk("manual + not translatable -> delete record only", lab(P._status_buttons(0,-504,tc))==[T("opt_clear")])
# 7 manual record, translating
P._src["0:-505"]="m"; tc.tr[-505]=True
chk("manual + translating -> delete record only", lab(P._status_buttons(0,-505,tc))==[T("opt_clear")])
chk("manual + translating plugin line", T("pl_man") in P._status_text(0,-505))
# 8 translating, no record
tc.tr[-506]=True
chk("translating no record -> no button", P._status_buttons(0,-506,tc) is None)
chk("translating plugin line says already", T("pl_on") in P._status_text(0,-506))
# 9 takeover success bulletin only after success
msgs=[]; P._bulletin=lambda t: msgs.append(t)
tc.translatable={-507}; P._takeover(0,-507)
chk("turn on works", tc.isTranslatingDialog(-507) and msgs==[T("takeover_done")])
# 10 takeover with auto switch off still works
P._st["enabled"]=False; P._gs_cache=None if hasattr(P,"_gs_cache") else None
msgs.clear(); tc.translatable={-508}; P._takeover(0,-508)
chk("auto switch off: user request still works", tc.isTranslatingDialog(-508) and msgs==[T("takeover_done")])
# 11 takeover failing -> fail bulletin
msgs.clear(); tc.tr[-509]=True; P._takeover(0,-509)
chk("already translating -> fail bulletin, not done", msgs==[T("takeover_fail")])
# 12 manual record + takeover removes record and turns on
P._st["enabled"]=True; msgs.clear(); P._src["0:-510"]="m"; tc.translatable={-510}; P._takeover(0,-510)
chk("manual takeover: record cleared and on", P._src.get("0:-510")=="p" and tc.isTranslatingDialog(-510))
print("ALL PASS" if not fails else "SOME FAIL")
print("---- samples")
tc.translatable=set(); tc.getDialogDetectedLanguage=lambda d:"zh"; print(P._status_text(0,-600)); print(lab(P._status_buttons(0,-600,tc)))
P._src["0:-601"]="m"; P._man["0:-601"]={"kind":"manual_hide"}; tc.translatable={-601}; tc.getDialogDetectedLanguage=lambda d:"en"; print(P._status_text(0,-601)); print(lab(P._status_buttons(0,-601,tc)))
print(P._status_text(0,-507)); print(lab(P._status_buttons(0,-507,tc)))
