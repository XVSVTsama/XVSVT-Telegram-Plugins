#!/usr/bin/env python3
"""Build every plugin from source into dist/<id>.plugin, deterministically.

Usage:
  python3 tools/build_all.py            # build into dist/ and write dist/SHA256SUMS
  python3 tools/build_all.py --check    # also compare dist/SHA256SUMS with release/SHA256SUMS

Recipes (the release file is the source with comments/docstrings removed and
whitespace compacted; an AST comparison guarantees the logic is unchanged):
  auto_chat_translate, jump_to_latest : release_strip.strip() + release_strip.retab()
  visual_privacy                      : release_strip.strip() + minify.minify()
  storage_tuner                       : concatenate src/p*.py in order, then strip() + minify()
  video_max_quality                   : copied unchanged (the source is the release file)

Plugins listed in release/HOLD are built into dist/held/ and left out of
dist/SHA256SUMS, so they are tested but not released.

Output depends only on the source files and the Python tokenizer, so use the
pinned Python version (see README, "Reproducible build").
"""
import hashlib, os, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools", "buildlib"))
import release_strip as br  # noqa: E402
import minify  # noqa: E402

PYTHON = (3, 12)

PLUGINS = {
    "auto_chat_translate": (["auto_chat_translate.py"], "retab"),
    "jump_to_latest": (["jump_to_latest.py"], "retab"),
    "visual_privacy": (["visual_privacy.py"], "minify"),
    "storage_tuner": (["p1_head.py", "p2_i18n.py", "p3_logic.py", "p4_java.py", "p45_integ.py", "p5_plugin.py"], "minify"),
    "video_max_quality": (["video_max_quality.py"], "copy"),
}
LIMIT = 150000  # client size limit for a release .plugin, in bytes


def held():
    path = os.path.join(ROOT, "release", "HOLD")
    if not os.path.exists(path):
        return set()
    ids = {l.strip() for l in open(path, encoding="utf-8") if l.strip() and not l.lstrip().startswith("#")}
    unknown = ids - set(PLUGINS)
    if unknown:
        sys.exit(f"release/HOLD names unknown plugins: {sorted(unknown)}")
    return ids


def source(pid):
    parts, _ = PLUGINS[pid]
    # newline="" keeps the bytes exactly as committed (no newline translation)
    return "".join(open(os.path.join(ROOT, "plugins", pid, "src", p), encoding="utf-8", newline="").read() for p in parts)


def build(pid):
    src = source(pid)
    mode = PLUGINS[pid][1]
    if mode == "copy":
        out = src
    else:
        stripped = br.strip(src)
        out = br.retab(stripped) if mode == "retab" else minify.minify(stripped)
    if not br.same(src, out):
        sys.exit(f"{pid}: AST mismatch, refusing to write")
    compile(out, f"{pid}.plugin", "exec")
    data = out.encode("utf-8")
    if len(data) >= LIMIT:
        sys.exit(f"{pid}: {len(data)} B is over the {LIMIT} B limit")
    return data


def main():
    check = "--check" in sys.argv[1:]
    if sys.version_info[:2] != PYTHON:
        msg = f"warning: Python {sys.version_info[0]}.{sys.version_info[1]} is not the pinned {PYTHON[0]}.{PYTHON[1]}; output may differ"
        if check:
            sys.exit(msg.replace("warning", "error"))
        print(msg, file=sys.stderr)
    dist = os.path.join(ROOT, "dist")
    hold = held()
    os.makedirs(os.path.join(dist, "held"), exist_ok=True)
    for name in os.listdir(dist):
        if name.endswith(".plugin"):
            os.remove(os.path.join(dist, name))
    for name in os.listdir(os.path.join(dist, "held")):
        os.remove(os.path.join(dist, "held", name))
    lines = []
    for pid in sorted(PLUGINS):
        data = build(pid)
        name = f"{pid}.plugin"
        h = hashlib.sha256(data).hexdigest()
        if pid in hold:
            with open(os.path.join(dist, "held", name), "wb") as f:
                f.write(data)
            print(f"{name}: {len(data)} B  sha256 {h}  (held, not released)")
            continue
        with open(os.path.join(dist, name), "wb") as f:
            f.write(data)
        lines.append(f"{h}  {name}\n")
        print(f"{name}: {len(data)} B  sha256 {h}")
    with open(os.path.join(dist, "SHA256SUMS"), "w", encoding="ascii", newline="\n") as f:
        f.writelines(lines)
    if check:
        want = open(os.path.join(ROOT, "release", "SHA256SUMS"), encoding="ascii").read()
        if want != "".join(lines):
            sys.exit("MISMATCH: dist/SHA256SUMS differs from release/SHA256SUMS")
        print("OK: all released plugins match release/SHA256SUMS byte for byte")


if __name__ == "__main__":
    main()
