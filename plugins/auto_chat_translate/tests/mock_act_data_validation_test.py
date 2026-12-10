# 1.9.1：日志标题带版本号；读取已保存数据时校验；资源上限
import sys, time, types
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
VER=ns["__version__"]
ok=True; n_pass=0
def check(c,msg):
    global ok, n_pass
    print(("PASS " if c else "FAIL ")+msg); ok&=bool(c); n_pass+=bool(c)
# ---- 1. version in headline, parsers
P=C(); P.on_plugin_load(); P._accounts=[(0,)]
P._logs=[]; P._log_chars=None
P._log("INFO","AUTO_ON acc=0 chat=group id=-x1", mod="CHAT", tid="c9", steps=[("a","b"),("result","OK")])
head=[l for l in P._logs if "AUTO_ON" in l][-1]
check(f"INFO  v{VER} [CHAT] #c9 AUTO_ON" in head, f"headline has version: {head[24:70]!r}")
check(not P._is_cont(head) and P._is_cont(P._logs[-1]), "headline / branch detection")
P._log("ERROR","boom failed acc=0")
old_lines=["2026-11-09 22:40:01.123 ERROR [CHAT] #c1 old error",
           "2026-11-09 22:40:01.123 ERROR   └ result: x",
           "2026-11-09 22:40:02.000 INFO  [SYS] old info",
           "2026-11-09 22:40:03.000 WARN  [SYS] old warn"]
P._logs=old_lines+P._logs
ents=P._log_entries()
check(ents[0]==old_lines[:2] and ents[1]==[old_lines[2]], "old lines without version still group")
items=P._log_items()
hdr=items[0].text
check("2" in hdr and "1" in hdr, f"level counts header: {hdr}")
e=sum(1 for en in ents if P._head(en[0])[2]=="ERROR"); w=sum(1 for en in ents if P._head(en[0])[2]=="WARN")
check(e==2 and w==1, f"level counts ERROR={e} WARN={w} (old+new formats)")
texts=[getattr(i,"text","") for i in items]
check("[SYS] old info" in texts and any(t.startswith("[CHAT] #c9 AUTO_ON") for t in texts), "viewer strips version from title, shows old lines")
check(P._head(old_lines[0])[3]=="" and P._head(head)[3]==VER, "version parse")
check(P._head("garbage line")[4]=="garbage line", "unparseable line kept")
check(f"v{VER}" in P._report() and "plugin version" in P._report(), "report legend")
check(P._scrub(head)[:24]==head[:24], "scrub keeps timestamp")

# ---- 3. corrupted stored data
bad_values=[None, 5, "str", 3.5, True, [1,2,{}], {"a":1}, {"0:1":"q","x":"p","0:2":"m"}, [None,"ok line",5],
            {"0:1":{"title":1234,"type":None,"ts":"zz"}, "0:2":"x", 7:{}}, [{"acc":"a"},{"acc":0,"did":1,"title":"t"*9999},"r"]]
keys=["dev_log_lines","plugin_records","manual_meta","dialog_sources","exc_chat","exc_bio","allow_chat","allow_bio",
      "auto_enabled_dialogs","anon_salt","dev_log","chat_q_private"]
fails=0
for bv in bad_values:
    for k in keys:
        Px=C(); Px._st[k]=bv
        try:
            Px.on_plugin_load(); Px.create_settings(); Px._log_items(); Px._report(); Px.on_plugin_unload()
        except Exception as ex:
            fails+=1; print("   load failed", k, repr(bv)[:40], type(ex).__name__, ex)
check(fails==0, f"{len(bad_values)*len(keys)} corrupted combinations load cleanly")
Px=C()
Px._st.update({"dialog_sources":{"0:1":"p","0:2":"z","bad":"m"}, "plugin_records":[{"acc":0,"did":1,"title":"t"*9999,"ts":5},5,{"did":2}],
               "exc_chat":{"0:1":{"title":"x"},"0:2":3}, "dev_log_lines":["a"*5000, 7]})
Px.on_plugin_load()
check(Px._src=={"0:1":"p"}, f"sources cleaned {Px._src}")
check(len(Px._recs)==1 and len(Px._recs[0]["title"])==ns["_TITLE_CHARS"], "records cleaned + title truncated")
check(list(Px._excs["chat"])==["0:1"] and Px._excs["chat"]["0:1"]["type"]=="unknown", "exceptions cleaned")
check(len(Px._logs[0])<=ns["_LINE_CHARS"]+20 and any("stored data repaired" in l for l in Px._logs), "log line truncated, repair logged")
big={f"0:{i}":"p" for i in range(9000)}
Py=C(); Py._st["dialog_sources"]=big; Py._st["plugin_records"]=[{"acc":0,"did":i} for i in range(2000)]
Py._st["exc_bio"]={f"0:{i}":{"title":"t","type":"private","ts":i} for i in range(7000)}
Py._st["dev_log_lines"]=["2026-11-09 22:40:01.123 INFO  [SYS] "+"y"*500 for _ in range(5000)]
Py.on_plugin_load()
check(len(Py._src)==ns["_SRC_LIMIT"] and "0:8999" in Py._src, "sources capped, newest kept")
check(len(Py._recs)==ns["_REC_LIMIT"], "records capped")
check(len(Py._excs["bio"])==ns["_EXC_LIMIT"] and "0:6999" in Py._excs["bio"], "exceptions capped on load")
check(len(Py._logs)<=ns["_LOG_LIMIT"] and sum(map(len,Py._logs))<=ns["_LOG_CHARS"]+2000, "logs capped")

# ---- 4. caps at runtime
Pz=C(); Pz.on_plugin_load()
Pz._excs["chat"]={f"0:{i}":{"title":"t","type":"private","ts":0} for i in range(ns["_EXC_LIMIT"])}
Pz._exc_toggle("chat","0:-77","new","group",True)
check(len(Pz._excs["chat"])==ns["_EXC_LIMIT"] and "0:-77" in Pz._excs["chat"] and "0:0" not in Pz._excs["chat"], "exception add over cap drops oldest")
Pz._allows["bio"]={f"0:{i}":{"title":"t","type":"private","ts":0} for i in range(ns["_EXC_LIMIT"])}
Pz._allow_toggle("bio","0:-78","new","group",True)
check(len(Pz._allows["bio"])==ns["_EXC_LIMIT"], "allow add over cap drops oldest")
src_text=open(path,encoding="utf-8").read()
for c in ("_LOG_LIMIT","_LOG_CHARS","_LINE_CHARS","_REC_LIMIT","_SRC_LIMIT","_MAN_LIMIT","_EXC_LIMIT","_DEDUPE_LIMIT","_STATE_LIMIT","_BIO_REC_LIMIT","_BIO_CACHE_LIMIT"):
    check(c in ns, f"cap constant {c}={ns.get(c)}")
print(f"{n_pass} checks passed")
print("ALL PASS" if ok else "SOME FAIL")
