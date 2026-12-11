# 储存细化 Storage Tuner Changelog

## 0.3.0 · 2026-12-12 · 119.9 KB

```text
Feature: Export settings · plugin settings page → 导出设置 copies all settings to the clipboard as JSON
 · Plugin settings, f5/f6 exceptions and the client storage settings the plugin writes (keep_media_type_0-3, cache_limit)
Feature: Import settings · 导入设置 reads that JSON from the clipboard, asks for confirmation, then applies it
 · Rejects invalid JSON, another plugin's id, unknown keys and wrong types or values (numbers: half-width integers only)
 · Client values are written through the plugin's existing keep-media / cache-limit write path, then re-aligned with the plugin rules
 · [EXPORT] / [IMPORT] log lines with version, key count and result or reason; contents are not logged
Optimization: Chinese only · Russian / English / Persian texts and the language switch removed
Optimization: Log trimmed · session banner and duplicate slider "value saved" lines removed; errors and [SET] lines kept
Optimization: Size 149.1 KB → 119.9 KB
```

## 0.2.21 · 2026-12-12 · 149.1 KB

```text
Fix: Save folder cleanup (feature 6) reads the client's own save path on exteraGram / AyuGram
 · exteraless / Nagram XF: unchanged (nkmrcfg customSavePath, then the client's APP_NAME)
 · exteraGram / AyuGram: reads customSavePath from the client's exteraconfig preferences
 · If it cannot be read, cleanup is still refused; AyuGram no longer falls back to AyuConstants.APP_NAME
Fix: Storage page rows stay on when the client has no cachePagerRow (AyuGram fallback insert path)
Fix: Popup menu separators on exteraGram / AyuGram (no static addColoredGap there; a GapView is added instead)
```

## 0.2.20 · 2026-12-10 · 148.0 KB

```text
Optimization: Plugin display name (__name__) is now bilingual (储存细化 Storage Tuner), like all other plugins
```

## 0.2.19 · 2026-12-09 · 148.0 KB

```text
Fix: Removed the save folder row that did nothing when tapped
Feature: Save folder file types moved to the storage usage page as a multi-select menu that stays open while toggling
```

## 0.2.18 · 2026-12-09 · 147.7 KB

```text
Fix: Removed the save folder name setting and the package name guess
 · The save folder now follows the client save path exactly, read live the same way the client does
```

## 0.2.17 · 2026-12-09 · 149.5 KB

```text
Feature: The storage usage page refreshes live after the plugin removes files while it is open (chart, sizes and the clear cache button)
```

## 0.2.16 · 2026-12-09 · 149.2 KB

```text
Feature: Changing the cache limit (releasing a bar or switching range) runs a cleanup right away and restarts the interval timer from zero
```

## 0.2.15 · 2026-12-09 · 148.9 KB

```text
Fix: "Clean save folder" now uses the client's own switch row instead of a switch drawn into a text row
 · Tapping it flips the switch right away, like in the client's settings
```

## 0.2.14 · 2026-12-09 · 148.9 KB

```text
Fix: Toggling "Clean save folder" no longer makes the storage page jump; only the setting rows are refreshed
```

## 0.2.13 · 2026-12-09 · 148.7 KB

```text
Feature: "Clean save folder" on the storage page is now a native switch row
Optimization: Moved it above "Recent downloads"
 · Updated the section note to match
```

## 0.2.12 · 2026-12-09 · 147.6 KB

```text
Feature: Save folder cleanup is now a simple on/off; when on, all files of the selected types are deleted at each cleanup time
Optimization: Tapping "Save folder" on the storage page toggles it directly, with no popup
 · Removed the age and total size settings
```

## 0.2.11 · 2026-12-09 · 149.0 KB

```text
Fix: Subtitles in the storage page popups now line up with their item titles instead of being shifted right
```

## 0.2.10 · 2026-12-09 · 148.8 KB

```text
Fix: Manually paused downloads are no longer treated as stuck and are never cancelled; the 10-minute timer starts again when a download is resumed
```

## 0.2.9 · 2026-12-09 · 148.6 KB

```text
Feature: "Cancel stuck downloads" is now a single on/off switch with a fixed 10-minute limit
Optimization: Stuck downloads are checked every 2 minutes on their own, without running the other cleanup rules
 · Removed the "stuck for (hours)" setting
```

## 0.2.8 · 2026-12-09 · 148.2 KB

```text
Fix: Fine-tune bar colours now apply on the device (same track colours as the cache slider above it)
Optimization: Removed "Clean up now" from the Cleanup timing popup and the fallback entry; the client's own "Clear cache" already does this
```

## 0.2.7 · 2026-12-09 · 148.2 KB

```text
Fix: Plugin settings no longer show "Could not fully extend the Storage usage screen" when the screen was opened while the client was still measuring
 · Fine-tune bar now uses the same track colours as the cache slider above it
```

## 0.2.6 · 2026-12-09 · 148.2 KB

```text
Optimization: Everything the plugin adds to the Storage usage page now uses the client's native style
 · Fine-tune bar uses the same track colours as the cache slider above it, the current value is shown in the accent colour, and the gap between the two bars is gone so they read as one block
 · Popups for Cleanup timing, Recent downloads and Save folder are built like the client's keep-media popup: opened at the right side next to the row value, same width, background and dividers, the selected option marked with a check on the right
 · The long save-folder location item was removed from the Save folder popup (the folder is still set in the plugin settings)
 · The plugin's item in the client's keep-media popup now reads just "Custom…"
 · Section header renamed to "Downloads and saving"; the info texts under it and under Cleanup timing are short native-style sentences in all 4 languages
```

## 0.2.5 · 2026-12-08 · 147.3 KB

```text
Fix: Cache size limit: tapping "Up to 1 GB" / "Up to 50 GB" / "No limit" now saves right away, and the fine bar switches to the matching range at once (1–1000 MB / 100 MB–50 GB; hidden for No limit)
 · Fine bar value is now saved after you let go
 · Slider stop and fine bar value always match, also after reopening the page
Optimization: "Cleanup timing" row moved below the cache size limit info text
 · Slider diagnostics in the developer log
```

## 0.2.4 · 2026-12-08 · 146.4 KB

```text
Feature: Cache size slider now has three stops (Up to 1 GB / Up to 50 GB / No limit) with a draggable fine bar right below it (1 MB steps up to 1 GB, 100 MB steps up to 50 GB), saved when you let go
 · "Cleanup timing", "Recent downloads" and "Save folder" rows now open the client's own popup menus with fixed choices instead of dialogs
 · Save folder location and file types moved to a dedicated entry in the plugin settings
Fix: Choosing a cap sets the client's own limit to the nearest value that never deletes earlier than the plugin; "No limit" turns both off
 · Scrolling the list across the slider no longer changes the setting
Optimization: Per-category caps removed (old values are ignored) together with the cap and downloads dialogs, making the plugin smaller and simpler
```

## 0.2.3 · 2026-12-08 · 149.1 KB

```text
Feature: Custom keep-media duration dialog with inline Days / Hours choice, pre-filled current value, Cancel / OK
 · Downloads section split into "Recent downloads" and "Save folder" rows with short values, each with its own dialog
Fix: Custom slider stop placed in size order (leftmost when unset) with correct client index mapping for every position
 · Custom cache cap no longer switched off by dragging across client stops or by a list scroll; a stored active cap shows as selected
 · Invalid input keeps the dialog open with an inline error under the field instead of an error popup and reopen
Optimization: Shorter dialog texts and labels
```

## 0.2.2 · 2026-12-08 · 146.0 KB

```text
Feature: Cache size slider gets a "Custom" stop that opens one dialog for the custom cap (MB), category caps and cleanup timing
 · Downloads and save folder cleanup now sit in a single row with one dialog
 · Cleanup records and exceptions moved to the plugin settings page
Fix: Values saved while their switch was off no longer start deleting files after the upgrade
Optimization: Removed the extra "Plugin custom durations" row and dialog; custom durations are set only via the native "Custom…" popup item, and picking a client value turns that type off
 · Removed the three rows under the slider; picking a normal slider stop turns the custom cap off
 · Cache exceptions now use the client's own "Add exception"; exceptions from older versions still apply and can be cleared
 · Smaller plugin file (149.4 KB → 146.0 KB)
```

## 0.2.1 · 2026-12-08 · 149.4 KB

```text
Fix: Storage page integration crashed on open ("superclass __init__ must be called"), which disabled the plugin rows, info and slider parts
 · Keep durations from 0.1.0 (14 days / 3 days / 24 hours) are restored after upgrading; values you set yourself are never overwritten
Optimization: Developer log now shows the thread each storage measurement runs on (always background)
```

## 0.2.0 · 2026-12-08 · 148.2 KB

```text
Feature: All storage settings moved into the client's Storage Usage page
 · "Custom..." option in keep-media menus, in hours or days
 · Custom cap (MB), category caps and cleanup timing under the cache size slider
 · New "Downloads & Save Folder" section at the end of the page
 · Client keep-media and slider values adjust automatically so they never delete earlier than plugin rules
 · Backup settings entry in plugin settings if the page integration fails
Optimization: Plugin settings now only hold language and developer log
 · Supergroups follow the client's chat type rules
 · Each hook installs separately; a failing hook disables only its own part
```

## 0.1.0 · 2026-12-08 · 119.9 KB

```text
Feature: Cache total cap in any MB, least recently used deleted first
 · Per-category caps: photos, videos, files, music, voice, stories, other
 · Keep duration per chat type (private, group, channel, stories) in hours or days
 · Cleanup triggers: on startup, every N minutes, low free space, run once now
 · Download cleanup: keep last N days or newest N items, files deleted; stuck downloads cancelled after N hours
 · Save folder cleanup by size, age and file type, with per-chat subfolder exceptions
 · Own switch, scope, exceptions and records for every feature; usage overview; developer log; 4 languages
Fix: Save folder cleanup only touches the configured save folder and does nothing if it cannot be identified
Optimization: All scanning and deleting run in background batches; settings pages do no heavy work
```
