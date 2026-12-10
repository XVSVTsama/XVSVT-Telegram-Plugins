# 储存细化 Storage Tuner

版本 **0.2.19** · id `storage_tuner` · 作者 @XVSVT

把客户端做不到的储存设置补进原生「存储使用情况」页，不另开设置页。

- **缓存上限精确到 MB**：滑块分 1 GB 内 / 50 GB 内 / 无限制三档，下方细调条可拖到任意 MB，超出时先删最久没用过的文件
- **保留时长可自定义**：私聊、群组、频道、动态的保留时长菜单多一项「自定义…」，按小时或天填
- **清理时机**：启动时、定时、剩余空间不足时
- **最近下载**：按天数或条数自动移出列表并删除文件；10 分钟没有进度的下载自动取消，手动暂停的不算
- **保存文件夹**：每到清理时机按所选文件类型清空客户端的保存文件夹，路径跟随客户端设置，无法确认时不删
- **安全**：不删正在使用、播放、上传、下载或刚写入的文件
- **例外与记录**、**开发者日志**
- 需要 Hook 权限；接不进存储页时自动提供备用入口
- 兼容：exteraless、Nagram XF
- 界面语言：中文 / English / Русский / فارسی

## 安装

从仓库的 [Releases](https://github.com/XVSVTsama/XVSVT-Telegram-Plugins/releases) 下载 `storage_tuner.plugin`，在支持插件的 Telegram 客户端中打开安装。最低客户端版本 11.12.0。

## 源码与测试

- `src/`：可读源码；发布文件由 `python3 tools/build_all.py` 从这里构建（见根目录 README「如何复现构建」）。
- `tests/`：离线 mock 测试，`bash tests/run_all.sh [插件文件]`；传入客户端 SDK 目录时还会跑兼容测试。

## 更新记录

见 [CHANGELOG.md](CHANGELOG.md)。
