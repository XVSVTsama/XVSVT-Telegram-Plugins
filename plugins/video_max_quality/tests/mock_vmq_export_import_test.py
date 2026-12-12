import sys, types, json, os
# standalone stubs
java = types.ModuleType("java"); java.jclass = lambda n: (_ for _ in ()).throw(RuntimeError(n))
java.jfloat = float; java.jint = int; sys.modules["java"] = java
bp = types.ModuleType("base_plugin")
class BasePlugin: pass
class MethodHook: pass
bp.BasePlugin = BasePlugin; bp.MethodHook = MethodHook; sys.modules["base_plugin"] = bp
clip = {}
au = types.ModuleType("android_utils")
au.copy_to_clipboard = lambda t: clip.__setitem__("t", t)
au.run_on_ui_thread = lambda f, d=0: None; sys.modules["android_utils"] = au
hu = types.ModuleType("hook_utils"); hu.get_private_field = lambda o, n: getattr(o, n, None)
hu.set_private_field = lambda o, n, v: setattr(o, n, v); sys.modules["hook_utils"] = hu
cu = types.ModuleType("client_utils"); cu.get_last_fragment = lambda: types.SimpleNamespace(getParentActivity=lambda: None)
sys.modules["client_utils"] = cu
for n in ("ui", "ui.alert", "ui.settings"):
    sys.modules[n] = types.ModuleType(n)
dlg = {}
class ADB:
    def __init__(s, a): dlg["b"] = s
    def set_title(s, t): dlg["title"] = t
    def set_message(s, t): dlg["msg"] = t
    def set_positive_button(s, t, f): dlg["pos"] = f
    def set_negative_button(s, t, f): dlg["neg"] = f
    def show(s): dlg["shown"] = True
sys.modules["ui.alert"].AlertDialogBuilder = ADB
for n in ("Divider", "Header", "Switch", "Text"):
    setattr(sys.modules["ui.settings"], n, lambda **k: types.SimpleNamespace(**k))

path = sys.argv[1]
src = open(path, encoding="utf-8").read()
fails = []
def chk(label, cond):
    print(("PASS " if cond else "FAIL ") + label)
    if not cond: fails.append(label)

chk("size <= 20000", os.path.getsize(path) <= 20000)
chk("version 0.4.7", '__version__ = "0.4.7"' in src)
chk("license kept", "MIT License" in src and "Nedomyzekant" in src and "itNotMax" in src)
chk("no banned config names", not any(x in src for x in ("NaConfig", "NekoConfig", "ExteraConfig")))
m = types.ModuleType("p"); exec(compile(src, path, "exec"), m.__dict__)
chk("has export/import", hasattr(m.VideoMaxQuality, "_cfg_export") and hasattr(m.VideoMaxQuality, "_cfg_import"))
if fails:
    print("SOME FAILED", fails); sys.exit(1)

import threading
P = m.VideoMaxQuality.__new__(m.VideoMaxQuality)
st = {"video": False, "wake": True, "log": "x"}
P.get_setting = lambda k, d=None: st.get(k, d)
P.set_setting = lambda k, v, **kw: st.__setitem__(k, v)
P._lk = threading.Lock(); P._l = []; P._dirty = False; P._timer = None; P._poll = False; P._wl = None
P._start_poll = lambda: setattr(P, "_poll", True)
P._cfg_export()
data = json.loads(clip["t"])
chk("export envelope", data["plugin"] == "video_max_quality" and data["version"] == "0.4.7")
chk("export 7 keys no log", set(data["settings"]) == set(m.VideoMaxQuality._KEYS) and "log" not in data["settings"])
chk("export values", data["settings"]["video"] is False and data["settings"]["wake"] is True and data["settings"]["eta"] is True)
chk("export log count only", any("exported count=7" in l and "[SET]" in l for l in P._l))

# import: valid, confirm applies
clip_in = {"plugin": "video_max_quality", "version": "0.4.7", "settings": {"video": True, "keep": False}}
m.jclass = lambda n: types.SimpleNamespace(applicationContext=types.SimpleNamespace(
    getSystemService=lambda s: types.SimpleNamespace(getPrimaryClip=lambda: types.SimpleNamespace(
        getItemCount=lambda: 1, getItemAt=lambda i: types.SimpleNamespace(coerceToText=lambda c: json.dumps(clip_in))))))
P._cfg_import()
chk("dialog shown", dlg.get("shown") is True)
chk("not applied before confirm", st["video"] is False)
dlg["pos"]()
chk("applied after confirm", st["video"] is True and st["keep"] is False)
chk("import log count only", any("imported count=2" in l for l in P._l))

# cancel does not apply
clip_in["settings"] = {"video": False}
dlg.clear(); P._cfg_import(); dlg["neg"]()
chk("cancel keeps value", st["video"] is True)

# invalid rejected whole
for bad in ({"plugin": "other", "settings": {"video": False}},
            {"plugin": "video_max_quality", "settings": {"video": 1}},
            {"plugin": "video_max_quality", "settings": {"nope": True}},
            {"plugin": "video_max_quality", "settings": {}},
            {"plugin": "video_max_quality", "settings": {"video": False}, "x": 1}):
    clip_in.clear(); clip_in.update(bad); dlg.clear()
    P._cfg_import()
    chk(f"reject {list(bad.get('settings', {}))}", "shown" not in dlg and st["video"] is True)
chk("reject logged", any("import rejected" in l for l in P._l))
# settings page has backup rows
P._hst = {"video": True, "label": True, "cancel": True, "prio": True}
texts = [getattr(i, "text", "") for i in P.create_settings()]
chk("settings backup rows", "导出设置" in texts and "导入设置" in texts)
print("SOME FAILED" if fails else "ALL PASS", fails)
sys.exit(1 if fails else 0)
