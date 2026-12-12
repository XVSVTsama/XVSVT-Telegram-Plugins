# 视觉隐私保护 Visual Privacy Changelog

## 0.1.8 · 2026-12-12 · 106.0 KB
```text
Feature: Settings backup (clipboard JSON export/import)
 · Export all 67 settings (switches, scope, time ranges, exception lists) as JSON to the clipboard
 · Import is fully validated and applied only after a confirmation dialog; invalid content changes nothing
 · Export/import logs record only the key count and result, never the content
Optimization: Interface is Chinese only
 · Russian/English/Persian string tables and the language selector removed; Chinese strings unchanged, a leftover ui_lang value is ignored; 142,121 B to 105,986 B
```

## 0.1.7 · 2026-12-12 · 142.4 KB

```text
Fix: Developer log INFO rows had no icon on exteraGram / AyuGram (msg_check missing there)
 · Falls back to msg_text_check, which all four clients have
```

## 0.1.6 · 2026-12-10 · 142.1 KB

```text
Optimization: Plugin display name (__name__) is now bilingual (视觉隐私保护 Visual Privacy), like all other plugins
```

## 0.1.5 · 2026-12-07 · 142.1 KB

```text
Feature: Media blurred by the plugin now shows a small lock in the top-right corner, only while the plugin's cover is on. Native spoilers and sensitive-content blur get no lock.
 · New switch "Show lock badge" (on by default). If the lock cannot be drawn, only the lock is turned off.
Fix: The status dialog no longer offers "Show all for now" when nothing in the chat is blurred by the plugin.
Optimization: The four main hooks no longer run an empty after-callback.
 · Smaller release file.
```

## 0.1.4 · 2026-12-07 · 144.3 KB

```text
Feature: New "Visual privacy status" item in the chat menu. It shows this chat's type, switches, senders, time range and exceptions, how many media are blurred, and whether new media will be blurred.
 · The status dialog offers one fix button: turn on the plugin, this type or the other side's messages, or remove the exception. "Sent by me" is never turned on.
 · "Show all for now" has moved into the status dialog.
Fix: "Turn everything on" and the "Partly on n/m" count no longer include "Sent by me".
 · A record created again after deletion is now logged.
Optimization: The chat index is rebuilt only while an exception page is open, not every 30 seconds.
 · A rebuild that finds far fewer chats keeps the previous index.
```

## 0.1.3 · 2026-12-07 · 126.1 KB

```text
Feature: Each chat type now has its own scope page: Saved, Private, Secret, Groups, Channels, Bots.
 · Each type page has its own switch and sender options. Saved has no sender options.
 · Each type has one time range: any time, last 1-5 years, last 1-12 months, last 1-30 days, last 1-24 hours, or an exact range (yyyyMMddHHmm, client time zone).
 · Narrowing the time range unblurs media that fall outside it.
 · Invalid input is rejected with a message; the previous value is kept.
 · All new settings are logged as [SET] lines.
Fix: "Sent by me" now starts off in Secret, Groups, Channels and Bots.
Optimization: Time limits are cached per type and recalculated at most once a minute.
```

## 0.1.2 · 2026-12-07 · 107.0 KB

```text
Feature: Records list each blurred message per chat: type, sender, time, and whether it is still blurred. No content stored.
 · Tap a message in Records to jump to it in the chat.
 · Long-press to delete a single entry, or delete a whole chat's records.
 · All settings changes are written to the developer log.
Optimization: Record details are size-capped, and sender names are cached.
```

## 0.1.1 · 2026-12-07 · 96.8 KB

```text
Fix: Hooks failed to install on exteraless, forcing fallback mode.
```

## 0.1.0 · 2026-12-07 · 96.7 KB

```text
Feature: Blur photos, videos and GIFs in chosen chats with the native spoiler effect. Display only, messages are never modified or sent.
 · Scope by chat and sender: Saved Messages, private chats, secret chats, groups, channels and bots.
 · Exceptions for trusted chats, and Saved Messages exceptions by forward source.
 · "Show all for now" in the chat menu.
 · Records: blurred media count per chat, no content stored.
 · Optional re-cover of opened spoilers.
Optimization: Blur applied before drawing, no flash. Blur removed before edit or resend, never saved or uploaded.
 · Automatic fallback to no-hook mode if a hook fails.
```
