#!/usr/bin/env python3
"""Print Markdown release notes for TAG: every plugin with its version, plus the newest
CHANGELOG section of each plugin whose file changed since PREV_TAG (all plugins when no PREV_TAG).
Usage: python3 tools/release_notes.py TAG [PREV_TAG]"""
import ast, os, re, subprocess, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from build_all import PLUGINS, held, source  # noqa: E402


def meta(pid):
    vals = {}
    for n in ast.parse(source(pid)).body:
        if isinstance(n, ast.Assign) and len(n.targets) == 1 and getattr(n.targets[0], "id", "") in ("__name__", "__version__"):
            vals[n.targets[0].id] = ast.literal_eval(n.value)
    return vals.get("__name__", pid), vals["__version__"]


def sums(text):
    return {name: h for h, name in (l.split() for l in text.splitlines() if l.strip())}


def main():
    tag = sys.argv[1]
    prev = sys.argv[2] if len(sys.argv) > 2 else ""
    now = sums(open(os.path.join(ROOT, "release", "SHA256SUMS")).read())
    old = {}
    if prev:
        try:
            old = sums(subprocess.run(["git", "-C", ROOT, "show", f"{prev}:release/SHA256SUMS"], check=True, capture_output=True, text=True).stdout)
        except subprocess.CalledProcessError:
            old = {}
    out = [f"## XVSVT Telegram Plugins {tag}", "", "| Plugin | Version | Changed |", "|---|---|---|"]
    changed = []
    hold = held()
    for pid in sorted(set(PLUGINS) - hold):
        name, ver = meta(pid)
        f = f"{pid}.plugin"
        ch = old.get(f) != now.get(f)
        if ch:
            changed.append(pid)
        out.append(f"| {name} (`{pid}`) | {ver} | {'yes' if ch else 'no'} |")
    for pid in changed:
        log = open(os.path.join(ROOT, "plugins", pid, "CHANGELOG.md"), encoding="utf-8").read()
        m = re.search(r"^## .*?(?=^## |\Z)", log, re.S | re.M)
        if m:
            out += ["", f"### {meta(pid)[0]}", "", m.group(0).strip().replace("## ", "", 1)]
    if hold:
        out += ["", "Not in this release (source is in the repository): " + ", ".join(f"{meta(p)[0]} (`{p}`)" for p in sorted(hold))]
    out += ["", "Verify: download every asset into one folder, then run `bash tools/verify.sh --files <folder>` from a clone of this repository. See README for details."]
    print("\n".join(out))


if __name__ == "__main__":
    main()
