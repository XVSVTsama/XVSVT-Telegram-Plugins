# 自动翻译 Auto Chat Translate

版本 **1.9.11** · id `auto_chat_translate` · 作者 @XVSVT

检测到「翻译为…」时自动替你开启整聊翻译；资料页简介自动翻译（译文原位显示，可切回原文）。

- 插件记录、开发者日志、翻译来源查看
- 零 Hook
- 界面语言：中文 / English / Русский / فارسی

## 安装

从仓库的 [Releases](https://github.com/XVSVTsama/XVSVT-Telegram-Plugins/releases) 下载 `auto_chat_translate.plugin`，在支持插件的 Telegram 客户端中打开安装。最低客户端版本 11.12.0。

## 源码与测试

- `src/`：可读源码；发布文件由 `python3 tools/build_all.py` 从这里构建（见根目录 README「如何复现构建」）。
- `tests/`：离线 mock 测试，`bash tests/run_all.sh [插件文件]`；传入客户端 SDK 目录时还会跑兼容测试。

## 更新记录

见 [CHANGELOG.md](CHANGELOG.md)。
