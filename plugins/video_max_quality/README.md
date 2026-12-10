# 媒体传输增强 video_max_quality

> **开发中，未全部真机验证。** 0.4.0 在真机上确认了「视频最高画质」和上传进度显示生效；下载防中断、降级拦截和唤醒锁还没有真机触发记录；0.4.1、0.4.2 尚未真机测试（0.4.2 只加了署名，功能与 0.4.1 相同）。

视频直接发送用最高画质；下载显示速度和剩余时间；离开聊天不中断文件下载。

## 功能

- **视频最高画质**：相册里直接发送视频时改用原分辨率、原码率（长边超过 3840 时缩到 3840）。
- **传输进度**：下载和上传的进度标签显示「百分比 · 速度 · 剩余时间」。
- **离开不中断**：只在客户端真的要取消文件下载时拦截取消，并拦截把这类文件降到低优先级。
- **唤醒锁（可选）**：有下载任务时保持唤醒，每 10 秒检查一次，每次最长 30 分钟。
- 每项功能有独立开关；设置页显示各 Hook 安装状态；开发者日志可复制报告。

## 信息

- 版本：0.4.2（20,305 B）
- 最低客户端版本：11.12.0
- 权限：`hooks`、`messages.send`（只因 Hook 的类名是 SendMessagesHelper，插件不发送任何消息）
- 界面语言：中文

## 安装

从仓库的 [Releases](https://github.com/XVSVTsama/XVSVT-Telegram-Plugins/releases) 下载 `video_max_quality.plugin`，在支持插件的 Telegram 客户端中打开安装。

## 源码与测试

- `src/video_max_quality.py` 就是发布文件本身，构建时原样复制。
- `tests/run_all.sh [插件文件] [exteraless Python SDK 目录]`：总会做编译和元数据检查；给出 SDK 目录（exteraless 源码的 `TMessagesProj/src/main/python`）时再跑 mock 测试。

## 致谢

本插件合并并改写了以下两个第三方插件：

- Download Speed & ETA 1.0.0（download_eta），作者 @Nedomyzekant
- Don't kill the download! [fixed] 1.10（shareui_dkta_fixed），作者 @itNotMax，原版作者 @shareui

上游原文件没有许可证声明。如果上游作者对收录有任何意见，请提 Issue。

## 更新记录

见 [CHANGELOG.md](CHANGELOG.md)。
