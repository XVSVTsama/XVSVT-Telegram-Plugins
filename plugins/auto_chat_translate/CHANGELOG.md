# 自动翻译 Auto Chat Translate Changelog

## 1.9.11 · 2026-12-12 · 115.8 KB
```text
Feature: Settings backup (clipboard JSON export/import)
 · Export all user settings (switches, both scope sets, DC exceptions, specific exceptions and still-translate lists) as JSON to the clipboard; runtime data and the anonymous-log salt are never exported
 · Import validates structure, types and entries; invalid content is rejected as a whole, valid settings apply only after a confirmation dialog
 · Export/import write English [SET] log lines recording only the item count and result
Optimization: Interface is Chinese only
 · Russian/English/Persian text tables and the language selector removed (__name__/__description__ stay bilingual, translation language handling unchanged); 149,989 B to 115,826 B
```

## 1.9.10 · 2026-12-12 · 150.0 KB
```text
Fix: Developer log INFO rows had no icon on exteraGram / AyuGram (msg_check missing there)
 · Falls back to msg_text_check, which all four clients have
Optimization: A few debug log lines shortened to keep the release build under 150 KB (no feature removed)
```

## 1.9.9 · 2026-12-10 · 150.0 KB
```text
Optimization: Plugin display name (__name__) is now bilingual (自动翻译 Auto Chat Translate), like all other plugins
 · Description shortened slightly to stay under the 150,000-byte client size limit (149,989 B locally; CI Python builds 2 B larger)
```

## 1.9.8 · 2026-11-11 · 150.0 KB
```text
Feature: Effective scope split into categories with sub-items (both "Translate to…" and bio)
 · Private chats: contacts · non-contacts · secret chats (bio scope has no secret chats)
 · Bots
 · Groups: basic groups · supergroups · topic groups
 · Channels: channels · channel comment sections (bio scope: channels only)
Optimization: Category switches drive their sub-items
 · Turning a category on or off applies to all its sub-items; turning off the last sub-item turns the category off
 · A partly enabled category shows "Partially on n/m"; tap it to enable the whole group
 · Existing scope settings are migrated automatically
Fix: Channel comment sections moved from Groups to Channels as their own item and are recognized more reliably
 · Comment sections and their discussion group share one client translation state; exceptions still follow the discussion group
```

## 1.9.7 · 2026-11-10 · 143.8 KB
```text
Fix: Bio toggle icon misplaced
 · Horizontal: the icon only moves aside for "More" when the bio is actually collapsed
 · Vertical: icon centre now aligned with the "Bio" label centre (negative margin kept)
```

## 1.9.6 · 2026-11-10 · 143.8 KB
```text
Optimization: Bio original/translation toggle is now an icon button
 · Same style as the profile QR icon: 48dp, round ripple, tint copied from icons on the same page, client icon msg_translate
 · Placed at the right of the bio cell on the label row; moves left of "More" when shown; left side in RTL
 · Semi-transparent while showing the original; accessibility label "Original/Translation"
```

## 1.9.5 · 2026-11-10 · 143.1 KB
```text
Fix: In-place bio translation failed on exteraless (AttributeError: AboutLinkCell has no attribute isInstance)
 · All 5 calls switched to Python isinstance, falling back to Class.forName().isInstance
```

## 1.9.4 · 2026-11-10 · 142.7 KB
```text
Fix: Exception sub-page search boxes kept the previous search text
 · Search text now lives only in memory and is no longer saved as a setting (old chat_q_* / bio_q_* keys removed on load)
 · A "Clear search (N results)" row appears while a search is active
```

## 1.9.3 · 2026-11-10 · 141.2 KB
```text
Feature: Bio translation shown in place
 · The translation replaces the bio text on the profile page; no bottom bulletin or "Full text" dialog
 · An "Original"/"Translation" toggle next to the "Bio" (channel: "Description") label
 · Uses the client's AboutLinkCell.setTextAndValue, so links, @usernames, #tags and "More" keep working; zero hooks
 · Re-applied after list rebinds via a listener (no polling); released when the profile page closes
 · Falls back to the old bulletin only when the profile layout is not recognized
Fix: New chats, channels, groups and bots are auto-translated too
 · Type, name and DC are read from the open chat page, with one retry after 1.5 s; unknown DC counts as "DC unknown"
```

## 1.9.2 · 2026-11-10 · 125.7 KB
```text
Feature: Channel comment sections supported
 · Comment sections follow their discussion group: scope counts as Groups, exceptions use the discussion group
 · Manual toggles in a comment section are recorded as manual records of the discussion group
 · Records show "Channel name · Comments"; exception pages can find the group by channel name
 · "Open chat" opens the channel at that post (falls back to the discussion group)
```

## 1.9.1 · 2026-11-10 · 118.6 KB
```text
Feature: Every developer log header line carries the plugin version (e.g. INFO v1.9.1 [CHAT] #c12)
 · Old unversioned lines still display; entries from other versions are marked in the log viewer
Optimization: Saved data is validated on load
 · Wrong types or broken entries are dropped, strings truncated, over-limit lists keep the newest; a WARN is logged when anything was repaired
 · All resource limits collected at the top of the source; new limits: exceptions and "still auto-translate" 5000 each, manual records 3000, bios over 4000 chars not cached
 · Translation rules, layout and setting keys unchanged
```

## 1.9.0 · 2026-11-10 · 113.5 KB
```text
Feature: Translation status dialog reworked
 · At most one action button, and only when it has a real effect; result shown after it runs
 · Wording: language line "Original X → Translated to Y"; "Turned on by" only shown while translating; manual records state what you did; the plugin line states why it will not turn on
Fix: Five status dialog problems
 · Manual records could not be deleted when client translation was unavailable
 · "Turn on" could force Chinese → Chinese
 · "Turned on" shown before it actually was
 · Manual "Turn on" did nothing while the auto switch was off
 · "Will turn on automatically" shown while already translating
Optimization: Release build (comments and docstrings stripped, tab indents, AST-checked) introduced: 113,486 B
```

## 1.8.8 · 2026-11-10 · 143.7 KB
```text
Optimization: Removed the "Close" button from all plugin dialogs; tap outside or press Back to close
```

## 1.8.7 · 2026-11-10 · 143.9 KB
```text
Fix: Translation status dialog offered "Delete manual record and turn on" even with no manual record
 · Now only shown when a manual record exists; "Turn on translation now" only when the bar can translate and source ≠ target
```

## 1.8.6 · 2026-11-09 · 143.0 KB
```text
Optimization: Developer log de-identified in reports and memory capped
 · Log at most 1500 lines / 300,000 chars, records 500, other caches capped (estimated worst case about 1 MB)
```

## 1.8.5 · 2026-11-09 · 139.7 KB
```text
Fix: Security and stability review
 · Delayed callbacks and background threads now stop on unload
 · Observers are no longer left registered when the switch is toggled quickly or unload happens before registration
 · In-memory state tables capped
```

## 1.8.4 · 2026-11-09 · 137.6 KB
```text
Fix: Sub-page settings "snapping back" on exteraless
 · Sub-page entry rows now have fixed identities, so an open sub-page is still matched after its subtitle changes
```

## 1.8.3 · 2026-11-09 · 136.8 KB
```text
Optimization: Settings page lag on exteraless
 · Settings reads per rebuild cut to about one seventh; a switch flip rebuilds once instead of twice
 · DC lookups and log writes moved off the main thread
 · Translation table and dead code cleaned up
```

## 1.8.2 · 2026-11-09 · 141.6 KB
```text
Optimization: One combined DC5 exception suggestion at the top of the settings page
 · Hidden once any exception exists in either section; one tap excludes DC5 in both
```

## 1.8.1 · 2026-11-09 · 140.4 KB
```text
Optimization: Each feature has its own effective scope, moved into a sub-page
 · Entry subtitle lists the selected types; bio scope defaults to all, "Translate to…" keeps the previous setting
 · Copy report and clear log moved into the log viewer
```

## 1.8.0 · 2026-11-09 · 135.6 KB
```text
Optimization: Settings page split into four sections: General (interface language), "Translate to…", Bio, Developer log
 · Each feature has its own switch, DC5 suggestion, exceptions and records; records stored and cleared separately
```

## 1.7.3 · 2026-11-09 · 120.9 KB
```text
Fix: Rows with subtitles did not redraw on exteraless (DiffUtil compares titles only)
 · Rows now redraw when their content changes; all open pages refresh after DC, exception, "still auto-translate" and log changes
```

## 1.7.2 · 2026-11-09 · 118.7 KB
```text
Optimization: Clear actions split into three buttons: specific exceptions · "still auto-translate" · all specific settings
 · Each shows a count and appears only when there is something to clear; DC switches are never touched
```

## 1.7.1 · 2026-11-09 · 116.3 KB
```text
Fix: "Clear all specific exceptions" did not clear "still auto-translate" settings
 · Renamed to "Clear all specific settings" and now clears both
```

## 1.7.0 · 2026-11-09 · 114.2 KB
```text
Feature: DC exceptions override per chat
 · Chats in an excepted DC move to a "DCn excepted" section whose switch means "still auto-translate"
 · Enabling "still auto-translate" removes that chat's specific exception
```

## 1.6.3 · 2026-11-09 · 107.0 KB
```text
Fix: Developer log switch could not be turned off (log and switch shared the key dev_log)
 · Log moved to its own key; old log migrated automatically
```

## 1.6.2 · 2026-11-09 · unknown size
```text
Optimization: DC3 removed from DC exceptions; DC1, DC2, DC4, DC5 listed with location and common number notes
 · Includes the 1.6.1 performance fix
```

## 1.6.1 · 2026-11-09 · unknown size
```text
Fix: Exception settings page exceeded the client's main-thread budget
 · Dialog list scanned once and cached for 30 s (was once per category per rebuild)
 · @username lookups only when the name does not match; at most 40 shown per category; log writes merged
```

## 1.6.0 · 2026-11-09 · unknown size
```text
Feature: Exceptions for "Translate to…" and bio (the plugin will not auto-translate there; manual translation still works)
 · DC exceptions and specific chat exceptions, with per-category sub-pages and search
```

## 1.5.0 · 2026-11-09 · unknown size
```text
Feature: Automatic profile bio translation
 · One switch; translates when the bio language is one the client would offer to translate, using the client's detector and restricted-language list
 · Translation shown in a bottom bulletin with a "Full text" dialog; uses the client's translator (Nagram Translator)
```

## 1.4.1 · 2026-11-09 · unknown size
```text
Optimization: Tapping × on the translate bar now counts as a manual action ("closed the translate bar"); the related setting was removed
 · Every record is prefixed with the chat type, with icons per type
```

## 1.4.0 · 2026-11-09 · unknown size
```text
Feature: Records and developer log management
 · Delete single records and manual records; separate "delete all" for each
 · Developer log switch, native log viewer sub-page with level icons and counts, copy full report, clear all
Optimization: Log de-duplication: the same chat and skip reason logged once per 60 s, with the number of omitted events
```

## 1.3.0 · 2026-11-09 · unknown size
```text
Feature: Manual-record rule
 · Already translating → no action; manual record present → no action; otherwise tap "Translate to…" when it appears
 · Manual records merged into plugin records and clearable per chat
 · Status dialog shows the manual record and offers clear / clear and turn on
```

## 1.2.1 · 2026-11-09 · unknown size
```text
Fix: Chats whose "Translate to…" bar was already shown did not react
 · Checked on chat open (messagesDidLoad); "turned off manually" only counts actions the plugin observed
 · On start, cached chats are not turned on in bulk
Feature: "Let the plugin turn it on now" button in the status dialog
```

## 1.2.0 · 2026-11-09 · unknown size
```text
Optimization: Dual switch: the client's plugin switch plus the plugin's own "Auto-enable chat translation"; the extra master switch removed
Feature: Plugin records (for the user) and developer log (full English report) split apart
```

## 1.1.0 · 2026-11-09 · unknown size
```text
Feature: Plugin settings
 · Plugin switch, interface language (Chinese default / Russian / English / Persian), effective scope
 · Chat ⋮ menu "Translation status"
 · English log (last 300 entries)
```

## 1.0.1 · 2026-11-09 · unknown size
```text
Fix: Observer could not subclass the SDK's wrapped observer class under Chaquopy; now implemented with dynamic_proxy
```

## 1.0.0 · 2026-11-09 · unknown size
```text
Feature: Auto-taps "Translate to…" whenever the client marks a chat as translatable
 · Zero hooks; listens to NotificationCenter; uses the client's own translator and target language
 · Leaves chats alone where "Show original" was tapped
 · Version number inferred (the next build was 1.0.1); details from the delivery message only
```
