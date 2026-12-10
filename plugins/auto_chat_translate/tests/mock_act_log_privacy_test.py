import sys
src=open('mock_act_perf_test.py').read().split("import time, sys\ndef walk")[0]
exec(src)
ns={"__name__":"plug"}; exec(compile(open(sys.argv[1],encoding="utf-8").read(),"plug","exec"),ns)
C=ns["AutoChatTranslatePlugin"]; C._exteraless_bridge_available=lambda s: True
ok=True
def check(c,m):
    global ok; print(("PASS " if c else "FAIL ")+m); ok&=bool(c)
P=C()
P.set_setting("dev_log_lines",["2026-11-09 22:40:01.123 DEBUG [EXC] exception search chat_q_users -> 'Alice Bob'",
  "2026-11-09 22:40:01.123 INFO  [CHAT] #c1 AUTO_ON acc=0 chat=user id=123456789 @alice_secret +8613800138000"])
P.on_plugin_load()
rep=P._report()
for bad in ("123456789","alice_secret","13800138000","Alice Bob"):
    check(bad not in rep, f"no {bad!r} in report")
a=P._scrub("2026-11-09 22:40:01.123 INFO  x id=-1001234567"); b=P._scrub("2026-11-09 22:40:01.123 INFO  y key=0:-1001234567")
check(a.rsplit("=",1)[1]==b.rsplit("0:",1)[1], f"stable pseudonym {a[-9:]} {b[-9:]}")
check("2026-11-09 22:40:01.123" in a, "timestamp kept")
check("anon_salt" not in rep and P.get_setting("anon_salt","") not in rep, "salt not in report")
for i in range(5000): P._log("INFO","z"*500)
tot=sum(len(l) for l in P._logs)
check(tot<=ns["_LOG_CHARS"] and len(P._logs)<=ns["_LOG_LIMIT"], f"log capped chars={tot} lines={len(P._logs)}")
P._log("INFO","q"*5000); check(len(P._logs[-1])<=ns["_LINE_CHARS"]+20,"line truncated")
print("ALL PASS" if ok else "SOME FAIL")
