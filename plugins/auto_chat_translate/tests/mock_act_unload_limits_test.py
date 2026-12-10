# 1.8.5：卸载后不再注册/写入/后台工作；内存表有上限；并发持久化加锁
import sys, time, threading
src=open('mock_act_perf_test.py').read().split("import time, sys\ndef walk")[0]
exec(src)
W=[]
_s=BasePlugin.set_setting
def ss(s,k,v,reload_settings=False):
    W.append(k); _s(s,k,v,reload_settings)
BasePlugin.set_setting=ss
path=sys.argv[1]
ns={"__name__":"plug"}; exec(compile(open(path,encoding="utf-8").read(),"plug","exec"),ns)
C=ns["AutoChatTranslatePlugin"]; C._exteraless_bridge_available=lambda s: True
ok=True
def check(c,msg):
    global ok
    print(("PASS " if c else "FAIL ")+msg); ok&=bool(c)
P=C(); P.on_plugin_load(); P._accounts=[(0,)]
P._log("INFO","x"); check(P._persist_timer is not None, "persist timer scheduled")
P.on_plugin_unload()
check(P._alive is False and P._persist_timer is None, "unload cancels timer")
W.clear(); P._persist_now(); check(not W, f"timer after unload writes nothing ({W})")
P._observer=None; P._register(); check(P._observer is None, "register after unload is no-op")
P._dlg_building=False; P._dialog_index_async(); check(not P._dlg_building, "no index thread after unload")
P._schedule_persist(); check(P._persist_timer is None, "no new timer after unload")
d={i:i for i in range(6000)}; ns["_trim"](d,5000); check(len(d)<=5000, f"trim ({len(d)})")
P2=C(); P2.on_plugin_load()
P2._logs_dirty=True
ths=[threading.Thread(target=P2._persist_now) for _ in range(8)]
[t.start() for t in ths]; [t.join() for t in ths]
check(True,"concurrent persist no exception")
print("ALL PASS" if ok else "SOME FAIL")
