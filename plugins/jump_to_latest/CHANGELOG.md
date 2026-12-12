# 自动到底 Jump To Latest Changelog

## 0.5.8 · 2026-12-12 · 114.6 KB
```text
Feature: Settings backup (clipboard JSON export/import)
 · Export all user settings (switches, numbers, preview mode, scope, exceptions) as JSON to the clipboard
 · Import validates structure, types and ranges; invalid content is rejected, valid settings apply only after a confirmation dialog
 · Every setting change writes an English [SET] log line; export/import logs record only the item count and result
Optimization: Interface is Chinese only
 · English/Russian/Persian text tables and the language selector removed (__name__/__description__ stay bilingual); 144,393 B to 114,629 B
```

## 0.5.7 · 2026-12-12 · 144.8 KB
```text
Fix: "Long message from its start" (long_top) on exteraGram / AyuGram
 · ChatActivity.chatAdapter is private there; it is now read directly first, then via get_private_field
 · If the adapter still cannot be read, long_top is skipped with one WARN per plugin load instead of an ERROR on every jump
```

## 0.5.6 · 2026-12-10 · 144.4 KB
```text
Optimization: Plugin display name (__name__) is now bilingual (自动到底 Jump To Latest), like all other plugins
```

## 0.5.5 · 2026-11-11 · 144.4 KB
```text
Feature: Effective scope split into categories with sub-items
 · Private chats: contacts · non-contacts · secret chats
 · Bots (single switch)
 · Groups: basic groups · supergroups · topic groups
 · Channels: channels · channel comment sections
 · Jump status dialog and skip logs name the sub-type (e.g. "Private · non-contact")
Optimization: Category switches drive their sub-items
 · Turning a category on or off applies to all its sub-items; turning off the last sub-item turns the category off
 · A partly enabled category shows "Partially on n/m, tap to enable all"
 · Old jump_pm / jump_bot / jump_group / jump_channel / jump_comments settings migrated once on load
```

## 0.5.4 · 2026-11-10 · 137.7 KB
```text
Fix: Exception page search box kept the previous search text
 · Search text now lives only in memory (not saved via set_setting on exteraless; removed after the client writes it on Nagram XF)
 · Cleared when you leave or reopen the page; a "Clear search (N results)" row appears while searching
 · Old saved exc_q key removed on load
```

## 0.5.3 · 2026-11-10 · 133.8 KB
```text
Optimization: @/reply simulated pinned bar uses a strict boundary
 · Only lists unread @/replies that the plugin's own jump scrolled past; no bar when the plugin did not jump
 · Messages already visible after the jump (including the newest, albums as a group) are left out; no bar if all are visible
 · New @ arriving while the chat is open are no longer added
 · Count no longer includes items not in the local cache
```

## 0.5.2 · 2026-11-10 · 130.2 KB
```text
Fix: Chat reopened at the client's saved reading position was pulled to the bottom
 · Restored position now recognized; new switch "Take over the client's native back-to-bottom" (default off)
Fix: Reacting to a message could trigger another jump
 · Touches on message cells now count as touching the list; leaving the bottom only re-jumps when the client scrolls back to its own target
Feature: Channel comment sections
 · Jump when opened from "N comments" with unread comments; new scope item "Channel comment sections" (default on)
 · Exceptions follow the parent channel; records stored under the channel; @ bar lists only that thread
Feature: Per-chat cooldown before jumping again (default 10 s, 1–600)
```

## 0.5.1 · 2026-11-10 · 115.9 KB
```text
Feature: "Show long messages from the start" (default on)
 · After the plugin jumps, if the newest message (album as a group) is taller than the visible area, scroll so its top sits 8dp below the top bars
 · One measurement after about 0.1 s and one recheck after 0.3 s; no listeners, no per-frame work
```

## 0.5.0 · 2026-11-10 · 110.2 KB
```text
Feature: Exceptions sub-page under "Jump to latest" (search by name, @username or id; up to 2000)
Feature: Plugin records (300 kept, 100 shown; tap to open the chat)
Feature: Chat ⋮ menu "Jump status": type, scope, exception, why it jumped or not; set or remove exception in one tap
Optimization: Log header "date time.ms level version [module] text", grouped viewer with error/warning counts
 · Copied logs anonymize 9+ digit ids and @usernames (message ids kept)
 · Switch flips on exteraless no longer rebuild the settings page twice
```

## 0.4.5 · 2026-11-10 · 86.4 KB
```text
Fix: Final review fixes
 · A full refresh could be swallowed by an earlier single-chat refresh
 · Closed chat pages could be held (up to 20); now cleared first, limit 12
 · "Back to position" countdown kept running after leaving the chat; at most 5 buttons
 · Saved log and pending list are validated on load; pending list has a total limit
 · Log written to disk when going to background
```

## 0.4.4 · 2026-11-10 · 84.8 KB
```text
Optimization: Long-press preview default changed to mode two (users who never chose a mode get mode two)
```

## 0.4.3 · 2026-11-10 · 84.8 KB
```text
Optimization: Reworded "Jump when returning to Telegram" title, description and threshold row (logic unchanged)
```

## 0.4.2 · 2026-11-10 · 84.2 KB
```text
Feature: In mode two, new jump source "After the native preview is expanded" (default on)
 · Preview is checked every 0.5 s while open (stops on close or after 10 minutes)
```

## 0.4.1 · 2026-11-10 · 81.9 KB
```text
Feature: Long-press preview has two modes (default mode one)
 · Mode one: long-press outside the avatar shows the client's native open position while held
 · Mode two: the plugin does nothing in the native avatar preview, nor after it is expanded
```

## 0.4.0 · 2026-11-10 · 78.7 KB
```text
Feature: Long-press preview of the native position (debugging aid, own switch)
 · Long-press outside the avatar in the chat list opens the client's own chat preview at its native position; the plugin hides top bars and does not jump
 · No screenshots, no read marking
 · No separate delivery of this version found in the chat log (0.4.1 delivered next)
```

## 0.3.7 · 2026-11-10 · 68.8 KB
```text
Fix: "Back to position" check now skips messages still fading out and waits for the animation to finish
Optimization: Every log header line carries the plugin version (e.g. DEBUG v0.3.7 #j…)
```

## 0.3.6 · 2026-11-10 · 68.5 KB
```text
Fix: "Back to position" button shown when the plugin had not really moved the chat
 · Position recorded at the moment the plugin requests the jump; button only when you did not touch the list, the client had no pending jump of its own, and the original top message is off screen
 · Tapping returns to the real recorded position and highlights it
```

## 0.3.5 · 2026-11-10 · 66.0 KB
```text
Fix: "Back from background" threshold accepts only integers 1–50; decimals, fractions, full-width digits, signs and spaces are rejected with a notice
```

## 0.3.4 · 2026-11-10 · 66.0 KB
```text
Fix: Number inputs accept only in-range half-width integers (button seconds 1–600, new messages 1–9999)
 · Invalid input is discarded with a notice and the previous value restored; leading zeros dropped
```

## 0.3.3 · 2026-11-10 · 64.4 KB
```text
Feature: "Back to position" targets are highlighted with the client's native highlight
```

## 0.3.2 · 2026-11-10 · 64.4 KB
```text
Fix: No "Back to position" button when the chat was already at the bottom before the jump, or the original message is still on screen
```

## 0.3.1 · 2026-11-10 · 64.2 KB
```text
Feature: "Back to position" button after each automatic jump
 · Shows where it returns to (first unread, jumped-to message, position when you left) with a countdown
 · Settings: show the button (default on), seconds shown (default 5, 1–600)
```

## 0.3.0 · 2026-11-10 · 57.2 KB
```text
Feature: Per-source jump options in the sub-page "When opened from"
 · 8 sources, all default on: notifications/other apps · links in chats · search results · reply quotes · forward source · media and profile · jump to date · other
 · The source is inferred from the previous page and the 2.5 s window after returning to the app
Fix: @/replies already visible on screen after the jump are removed from the pending list (ones hidden under the pinned bar stay)
```

## 0.2.2 · 2026-11-10 · 47.6 KB
```text
Fix: Topics were skipped (topic start message mistaken for a link target); topics now jump like groups, with their own @ list
Optimization: @ bar works like the pinned bar: "#N", tap jumps and advances (newest first), list button opens all
 · On a real pinned bar, "@ N" tap jumps to the newest, long-press shows all
 · Database read only when new messages mention you; unchanged state no longer logged
```

## 0.2.1 · 2026-11-10 · 43.6 KB
```text
Fix: Chat sometimes not at the bottom after opening
 · Keeps watching for 3.5 s after the jump and jumps again if scrolled away (stops when you touch the list)
```

## 0.2.0 · 2026-11-10 · 43.0 KB
```text
Feature: Jump when returning from background (default off, minimum new messages default 1)
Fix: @/replies no longer disappear when the jump marks the chat read
 · Recorded from the local database before jumping; removed when tapped, seen or marked all read; kept across restarts
Feature: List shows each @/reply with sender, text and time; tap to jump
```

## 0.1.2 · 2026-11-10 · 30.7 KB
```text
Fix: Chats with unread messages were always skipped (load_type=3 misread as "opened from a link")
 · Now uses the chat page's own fields (target message, date, highlight); scheduled-message loads ignored
```

## 0.1.1 · 2026-11-10 · 30.2 KB
```text
Fix: Chat did not reach the bottom
 · Rechecks several times within 3.5 s and jumps again; stops when you touch the list; waits for the chat page
Optimization: Developer log on by default
```

## 0.1.0 · 2026-11-10 · 27.7 KB
```text
Feature: Open chats at the latest message (scrollToLastMessage after the first load; once per chat page)
 · Skips links, notifications, search, reply targets, comments, threads, special modes and chats without unread
Feature: Unread @ and replies
 · "@ N" on the pinned bar, or a local pinned-style bar when there is no pin; list with "Next" and "Mark all read"
Feature: Settings: interface language (zh / ru / en / fa), jump switch and scope, pinned-bar switch, English developer log
```
