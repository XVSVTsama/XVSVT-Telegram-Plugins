# 1.8.3：设置读取缓存、开关不重复重建、对话索引后台重建、写入在后台
import sys, time, threading
src=open('mock_act_perf_test.py').read().split("import time, sys\ndef walk")[0]
exec(src)
JNI=[0]
_g=BasePlugin.get_setting
def g(s,k,d=None): JNI[0]+=1; return _g(s,k,d)
BasePlugin.get_setting=g
REL=[]
_s=BasePlugin.set_setting
def ss(s,k,v,reload_settings=False):
    if reload_settings: REL.append(k)
    _s(s,k,v,reload_settings)
BasePlugin.set_setting=ss
path=sys.argv[1]
def load(exteraless):
    ns={"__name__":"plug"}; exec(compile(open(path,encoding="utf-8").read(),"plug","exec"),ns)
    C=ns["AutoChatTranslatePlugin"]
    if exteraless: C._exteraless_bridge_available=lambda s: True
    P=C(); P.on_plugin_load(); P._accounts=[(0,)]; return P,ns
ok=True
def check(c,msg):
    global ok
    print(("PASS " if c else "FAIL ")+msg); ok&=bool(c)
P,ns=load(True)
JNI[0]=0
for _ in range(200): P._t("auto")
check(JNI[0]==0, f"Chinese-only texts need no setting reads (reads={JNI[0]})")
P.set_setting("ui_lang",2); check(P._t("auto")=="自动开启整聊翻译","legacy ui_lang ignored, interface stays Chinese")
P.set_setting("ui_lang",0)
# memo during build
P.create_settings(); JNI[0]=0
for _ in range(50): P.get_setting("chat_dc5",False)
check(JNI[0]<=1, f"memo during build (reads={JNI[0]})")
P.set_setting("chat_dc5",True)
check(P.get_setting("chat_dc5",False) is True, "write invalidates memo")
# switch on exteraless: no extra reload
REL.clear(); P._switch_cb("bio_scope_bots")(False); time.sleep(0.05)
check(not REL, f"exteraless switch: no extra reload ({REL})")
P2,_=load(False)
REL.clear(); P2._switch_cb("bio_scope_bots")(False); time.sleep(0.05)
check(REL==["ui_rev"], f"NagramXF switch: one reload ({REL})")
# dialog index: stale -> background
P._dialog_index(); old=P._dlg_idx
P._dlg_idx=(time.time()-10000, old[1])
t=time.time(); P._dialog_index(); dt=time.time()-t
check(dt<0.05, f"stale index returns immediately ({dt*1000:.0f}ms)")
for _ in range(100):
    if not P._dlg_building: break
    time.sleep(0.02)
check(P._dlg_idx[0]>time.time()-5, "background rebuild finished")
check(P._dlg_meta.get("0:5",(None,))[0]==5, "DC stored in index")
# persist in background
P._persist_pending=False; P._logs_dirty=True
ns["_PERSIST_DELAY"]=0.05
P._log("INFO","x"); time.sleep(0.3)
check(not P._persist_pending, "persist ran on timer thread")
print("ALL PASS" if ok else "SOME FAILED")
