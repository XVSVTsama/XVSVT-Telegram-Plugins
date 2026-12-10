# 设置页重建的完整成本：模拟 exteraless 序列化（每个 Switch/Selector/Input 读一次 get_setting）
import sys, time, json, runpy
sys.argv=[sys.argv[0], sys.argv[1]]
src=open('mock_act_perf_test.py').read().split("import time, sys\ndef walk")[0]
exec(src)
GETS=[0]
_g=BasePlugin.get_setting
def counting(s,k,d=None):
    GETS[0]+=1; return _g(s,k,d)
BasePlugin.get_setting=counting
def ser(items, depth=0):
    out=[]
    for it in items or []:
        d=dict(it.__dict__)
        if "key" in d and d.get("key"): d["value"]=it.__class__ and BasePlugin.get_setting(P, d["key"], d.get("default"))
        f=d.pop("create_sub_fragment",None)
        for k in list(d):
            if callable(d[k]): d.pop(k)
        if f:
            sub=f()
            if sub: d["sub_page"]=ser(sub,depth+1)
        out.append(d)
    return out
path=sys.argv[1]
ns={"__name__":"plug"}; exec(compile(open(path,encoding="utf-8").read(),"plug","exec"),ns)
P=ns["AutoChatTranslatePlugin"](); P.on_plugin_load(); P._accounts=[(0,)]
P.set_setting("chat_dc5",True)
for i in range(1600):
    P._log("DEBUG", f"chat check dialog={i}", mod="CHAT", steps=[("checks","switch=on → feature=ok → ✗ manual"),("result","SKIP")], tid=P._tid("c"))
now=time.time()
recs=[]
for i in range(520):
    recs.append({"id":f"{int(now)}-{i}","ts":now-i*60,"acc":0,"did":i+1,"title":f"U{i}","type":"private","lang":"en","to":"zh","src":"p","kind":"bio" if i%3==0 else "auto"})
P._recs=recs
for i in range(1,30): P._excs["chat"][f"0:{i}"]={"title":f"U{i}","type":"private"}
_res=[]
for r in range(4):
    GETS[0]=0; CNT[0]=0; t=time.time()
    js=json.dumps(ser(P.create_settings()),ensure_ascii=False)
    dt=(time.time()-t)*1000
    print(f"rebuild {r}: {dt:.0f}ms get_setting={GETS[0]} json={len(js)//1024}KB getUser/getChat={CNT[0]}")
    _res.append((CNT[0],dt))
# Thresholds: first rebuild < 2000 ms; cached rebuilds make no getUser/getChat calls and take < 300 ms
_ok=_res[0][1]<2000 and all(c==0 and ms<300 for c,ms in _res[1:])
from collections import Counter
C=Counter()
def c2(s,k,d=None):
    import re; C[re.sub(r'\d+','N',k)]+=1; return _g(s,k,d)
BasePlugin.get_setting=c2
ser(P.create_settings())
print(C.most_common(25))
import cProfile,pstats
BasePlugin.get_setting=_g
cProfile.run("ser(P.create_settings())","/tmp/prof")
pstats.Stats("/tmp/prof").sort_stats("cumtime").print_stats(18)
print("PASS heavy thresholds" if _ok else "FAIL heavy thresholds"); sys.exit(0 if _ok else 1)
