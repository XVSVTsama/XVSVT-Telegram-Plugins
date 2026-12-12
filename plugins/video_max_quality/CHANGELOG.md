# 媒体传输增强 Media Transfer Enhancer Changelog

## 0.4.7 · 2026-12-12 · 20.0 KB
```text
Feature: Settings backup (clipboard JSON export/import)
 · Export all 7 settings as JSON to the clipboard
 · Import validates structure, plugin id, keys and boolean types; invalid content is rejected as a whole, valid settings apply only after a confirmation dialog
 · Export/import/cancel/reject write English [SET] log lines recording only the item count and result
Optimization: Back under the 20 KB cap, copy-as-is build kept
 · 21,647 B to 19,972 B by shortening log lines, settings copy, comments and redundant expressions; credits and the full MIT license text kept intact, no feature logic changed
 · All log lines are concise English with the version in the log title; interface stays Chinese only
```

## 0.4.6 · 2026-12-10 · 21.6 KB

```text
Optimization: Plugin display name (__name__) is now bilingual (媒体传输增强 Media Transfer Enhancer), like all other plugins
 · Device verification completed; in-development notes removed and the release hold lifted
```

Name and documentation only; functional code is identical to 0.4.5.

## 0.4.5 · 2026-12-10 · 21.6 KB

```text
Optimization: Linked @itNotMax (https://t.me/itNotMax) in the credits, next to the channel credit
```

Credits only; functional code is identical to 0.4.4. Not yet tested on a device.

## 0.4.4 · 2026-12-10 · 21.6 KB

```text
Optimization: Added channel credit for Don't kill the download! [fixed] author @itNotMax (@MaxExteraPlugins, as requested; permission received, no license)
 · Original author @shareui credited without separate inquiry, per @itNotMax
```

Credits only; functional code is identical to 0.4.3. Not yet tested on a device.

## 0.4.3 · 2026-12-10 · 21.5 KB

```text
Optimization: Added MIT license notice and links for Download Speed & ETA (author permission received)
 · No-license note now applies to Don't kill the download! only
```

Credits and license notice only; functional code is identical to 0.4.2. Not yet tested on a device.

## 0.4.2 · 2026-12-10 · 20.3 KB

```text
Optimization: Added upstream author credits to the file header (Download Speed & ETA 1.0.0 by @Nedomyzekant; Don't kill the download! [fixed] 1.10 by @itNotMax, original by @shareui; upstream files carry no license notice)
 · Header docstring now shows the current version and author; hook-level notes shortened to keep the file near 20 KB
```

Credits only; functional code is identical to 0.4.1. Not yet tested on a device.

## 0.4.1 · 2026-12-10 · 20.3 KB

```text
Fix: Uploads all have document id 0, so every upload shared one stats key (0_0.mp4); uploads are now keyed by message id
 · Average speed on completion mixed the original start bytes with the reset start time; both now come from the last reset
Optimization: Wake-lock check logs the download count whenever it changes, so polling is visible in the log
 · Section renamed to 传输进度; subtitle says it covers both downloads and uploads
```

Not yet tested on a device.

## 0.4.0 · 2026-12-10 · 20.1 KB

```text
Feature: Merged Download Speed & ETA 1.0.0 and Don't kill the download 1.10 into this plugin (renamed "媒体传输增强", same id), Chinese-only UI
 · Download label: percent · speed · time left (hooks ChatMessageCell.createLoadingProgressLayout(long,long))
 · Keep downloads: blocks ChatMessageCell.cancelLoading only when the client would really cancel a file; blocks FileLoader.changePriority to LOW for the same kind of files
 · Optional wake lock while downloads are active (checked every 10 s, 30 min timeout per acquire)
 · Each feature has its own switch; settings show per-hook install status; log page restored
Fix: (relative to the merged upstream plugins) ETA key mismatch between hooks; per-cell key cache broke on recycled cells; double cancelLoading hook and nonexistent overloads; global LOW-priority block; wake switch needed reload; embedded DEX removed
```

Device report: video quality rewrite and upload progress confirmed working; download keep-alive, priority block and wake lock not yet triggered on a device.

## 0.3.0 · 2026-12-10 · 4.9 KB

```text
Optimization: Rewritten to 4,916 B (was 12,777 B)
 · Developer log: copy report and clear only (view sub-page removed)
 · Removed the one-time restore of 0.2.0 preview defaults
```

## 0.2.1 · 2026-12-10 · 12.8 KB

```text
Details not recorded
```

## 0.2.0 · 2026-12-10 · 13.1 KB

```text
Details not recorded
```
