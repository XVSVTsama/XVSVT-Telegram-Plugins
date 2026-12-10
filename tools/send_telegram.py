#!/usr/bin/env python3
"""Send a release's .plugin files to a Telegram channel via the Bot API.

Usage: python3 tools/send_telegram.py TAG NOTES_FILE FILE.plugin [FILE.plugin ...]
       python3 tools/send_telegram.py --dry-run TAG NOTES_FILE FILE.plugin [...]

Environment:
  TELEGRAM_BOT_TOKEN  Bot token (required unless --dry-run). Never printed.
  TELEGRAM_CHAT_ID    Target chat, e.g. @xvsvts (required unless --dry-run).
  GITHUB_REPOSITORY   owner/repo for the release link (default: XVSVTsama/XVSVT-Telegram-Plugins).
  TELEGRAM_API_BASE   API base override for local tests; only the official API
                      or a loopback address is accepted, so the token cannot
                      be redirected to a third-party host.

Files are sent as documents, at most 10 per message (the Bot API media-group
limit); when there are more, they go in batches and only the last batch
carries the caption. The caption is a minimal summary parsed from the
release-notes table (title, plugin versions, release link) and is kept
within Telegram's 1024-character caption limit. Only HTTP 429 responses are
retried (honouring retry_after): any other failure may already have been
accepted by Telegram, so retrying it could post duplicates.
"""
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

MAX_PER_MESSAGE = 10
MAX_CAPTION = 1024
MAX_FILE_SIZE = 50 * 1024 * 1024  # Bot API sendDocument limit
DEFAULT_REPO = "XVSVTsama/XVSVT-Telegram-Plugins"


def caption(tag, notes):
    rows = []
    for line in notes.splitlines():
        m = re.match(r"\|\s*(.+?)\s*\(`[^`]+`\)\s*\|\s*([^|]+?)\s*\|\s*(yes|no)\s*\|", line)
        if m:
            rows.append((m.group(1), m.group(2), m.group(3) == "yes"))
    repo = os.environ.get("GITHUB_REPOSITORY") or DEFAULT_REPO
    link = f"https://github.com/{repo}/releases/tag/{urllib.parse.quote(tag, safe='')}"
    head = f"XVSVT Telegram Plugins {tag}"
    tail = f"完整更新说明：{link}"
    lines = [f"• {name} {ver}" + (" ✦" if changed else "") for name, ver, changed in rows]
    for keep in range(len(lines), -1, -1):
        shown = lines[:keep] + (["• …"] if keep < len(lines) else [])
        text = head + ("\n\n" + "\n".join(shown) if shown else "") + "\n\n" + tail
        if len(text) <= MAX_CAPTION:
            return text
    return head + "\n\n" + tail


def api_base():
    base = os.environ.get("TELEGRAM_API_BASE") or "https://api.telegram.org"
    host = urllib.parse.urlparse(base).hostname or ""
    if base.rstrip("/") != "https://api.telegram.org" and host not in ("127.0.0.1", "localhost", "::1"):
        raise SystemExit("TELEGRAM_API_BASE must be the official API or a loopback address")
    return base.rstrip("/")


def post(token, method, fields, files):
    """POST multipart/form-data; fields is a dict, files a list of (field, path)."""
    boundary = uuid.uuid4().hex
    body = b""
    for name, value in fields.items():
        body += f"--{boundary}\r\n".encode()
        body += f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode()
        body += value.encode() + b"\r\n"
    for name, path in files:
        filename = os.path.basename(path)
        body += f"--{boundary}\r\n".encode()
        body += (
            f'Content-Disposition: form-data; name="{name}"; filename="{filename}"\r\n'
            "Content-Type: application/octet-stream\r\n\r\n"
        ).encode()
        with open(path, "rb") as fh:
            body += fh.read()
        body += b"\r\n"
    body += f"--{boundary}--\r\n".encode()
    url = f"{api_base()}/bot{token}/{method}"
    for attempt in range(4):
        req = urllib.request.Request(
            url,
            data=body,
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        )
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                result = json.load(resp)
        except urllib.error.HTTPError as e:
            try:
                result = json.load(e)
            except Exception:
                raise SystemExit(f"Telegram {method} failed: HTTP {e.code}")
        except urllib.error.URLError as e:
            raise SystemExit(f"Telegram {method} failed: {e.reason}")
        if result.get("ok"):
            return result
        if result.get("error_code") == 429 and attempt < 3:
            wait = int(result.get("parameters", {}).get("retry_after", 5)) + 1
            print(f"Telegram rate limit; retrying in {wait}s", file=sys.stderr)
            time.sleep(wait)
            continue
        code = result.get("error_code")
        desc = result.get("description", "")
        hint = ""
        if code in (401, 404):
            hint = " (bot token invalid: check the TELEGRAM_BOT_TOKEN secret against BotFather's current token)"
        elif code == 400 and "chat not found" in desc:
            hint = " (check the TELEGRAM_CHAT_ID secret)"
        elif code == 403:
            hint = " (check that the bot is an administrator of the target channel)"
        raise SystemExit(f"Telegram {method} failed: {code} {desc}{hint}".strip())


def main():
    args = sys.argv[1:]
    dry_run = "--dry-run" in args
    args = [a for a in args if a != "--dry-run"]
    if len(args) < 3:
        raise SystemExit(__doc__)
    tag, notes_file, files = args[0], args[1], sorted(args[2:])
    for path in files:
        if not path.endswith(".plugin"):
            raise SystemExit(f"refusing to send non-plugin file: {path}")
        if not os.path.isfile(path):
            raise SystemExit(f"file not found: {path}")
        if os.path.getsize(path) > MAX_FILE_SIZE:
            raise SystemExit(f"file over the 50 MB Bot API limit: {path}")
    with open(notes_file, encoding="utf-8") as fh:
        text = caption(tag, fh.read())
    batches = [files[i:i + MAX_PER_MESSAGE] for i in range(0, len(files), MAX_PER_MESSAGE)]
    if dry_run:
        print(f"caption ({len(text)} chars):\n{text}\n")
        for i, batch in enumerate(batches, 1):
            print(f"batch {i}/{len(batches)}: {', '.join(os.path.basename(p) for p in batch)}"
                  + ("  [with caption]" if i == len(batches) else ""))
        return
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        raise SystemExit("TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID must be set")
    for i, batch in enumerate(batches):
        last = i == len(batches) - 1
        if len(batch) == 1:
            fields = {"chat_id": chat_id}
            if last:
                fields["caption"] = text
            post(token, "sendDocument", fields, [("document", batch[0])])
        else:
            media = []
            uploads = []
            for j, path in enumerate(batch):
                item = {"type": "document", "media": f"attach://file{j}"}
                if last and j == len(batch) - 1:
                    # Telegram renders an album caption under the file it is
                    # attached to, so attach it to the very last file.
                    item["caption"] = text
                media.append(item)
                uploads.append((f"file{j}", path))
            post(token, "sendMediaGroup",
                 {"chat_id": chat_id, "media": json.dumps(media, ensure_ascii=False)},
                 uploads)
        print(f"sent batch {i + 1}/{len(batches)} ({len(batch)} files) to {chat_id}")


if __name__ == "__main__":
    main()
