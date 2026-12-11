# 视觉隐私保护 Visual Privacy

版本 **0.1.7** · id `visual_privacy` · 作者 @XVSVT

照片、视频、GIF 自动盖上剧透遮罩，点一下才看得到。只改本机显示，不影响别人。

- **生效范围**：收藏夹、私聊、私密聊天、群组、频道、机器人各自开关；可按发送者和时间范围细分，自己发的默认不遮
- **小锁标记**：插件遮住的媒体右上角有一把小锁，可关闭
- **视觉隐私状态**：聊天 ⋮ 菜单里查看本对话会不会被遮、为什么，可一键开启或移除例外，也可暂时全部显示 10 分钟
- **例外**：按对话或转发来源排除
- **记录**：按对话记下被遮住的消息（只记类型、发送者和时间，不记内容），点按跳到原消息
- **不碍事**：编辑、重发前自动还原，不会把遮罩发出去
- **开发者日志**：设置改动和判断过程都有记录
- 权限：hooks、messages.read、messages.send（插件本身不发送任何消息）
- 兼容：exteraless、Nagram XF（Nagram XF 开启「直接显示剧透」时插件无法生效）
- 界面语言：中文 / English / Русский / فارسی

## 安装

从仓库的 [Releases](https://github.com/XVSVTsama/XVSVT-Telegram-Plugins/releases) 下载 `visual_privacy.plugin`，在支持插件的 Telegram 客户端中打开安装。最低客户端版本 11.12.0。

## 源码与测试

- `src/`：可读源码；发布文件由 `python3 tools/build_all.py` 从这里构建（见根目录 README「如何复现构建」）。
- `tests/`：离线 mock 测试，`bash tests/run_all.sh [插件文件]`；传入客户端 SDK 目录时还会跑兼容测试。

## 更新记录

见 [CHANGELOG.md](CHANGELOG.md)。
