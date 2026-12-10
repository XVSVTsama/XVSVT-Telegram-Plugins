# 自动到底 Jump To Latest

版本 **0.5.5** · id `jump_to_latest` · 作者 @XVSVT

打开聊天直接到最新消息；未读 @ 与回复显示在置顶栏，没有置顶时生成本地置顶栏。

- 零 Hook，不联网

## 安装

从仓库的 [Releases](https://github.com/XVSVTsama/XVSVT-Telegram-Plugins/releases) 下载 `jump_to_latest.plugin`，在支持插件的 Telegram 客户端中打开安装。最低客户端版本 11.12.0。

## 源码与测试

- `src/`：可读源码；发布文件由 `python3 tools/build_all.py` 从这里构建（见根目录 README「如何复现构建」）。
- `tests/`：离线 mock 测试，`bash tests/run_all.sh [插件文件]`；传入客户端 SDK 目录时还会跑兼容测试。

## 更新记录

见 [CHANGELOG.md](CHANGELOG.md)。
