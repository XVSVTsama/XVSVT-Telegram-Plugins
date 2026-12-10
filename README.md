# XVSVT Telegram Plugins

@XVSVT 开发的 Telegram 客户端插件。源码、构建脚本和测试全部公开，发布文件可以从源码逐字节复现，发行由签名保护。

| 插件 | 版本 | 功能 |
|---|---|---|
| [自动翻译 Auto Chat Translate](plugins/auto_chat_translate/) | 1.9.8 | 检测到「翻译为…」时自动开启整聊翻译，资料页简介自动翻译 |
| [自动到底 Jump To Latest](plugins/jump_to_latest/) | 0.5.5 | 打开聊天直接到最新消息，未读 @ 与回复显示在置顶栏 |
| [视觉隐私保护 Visual Privacy](plugins/visual_privacy/) | 0.1.5 | 指定范围内的照片、视频、GIF 自动盖上剧透遮罩，只改本机显示 |
| [储存细化 Storage Tuner](plugins/storage_tuner/) | 0.2.19 | 在原生「存储使用情况」页补上精确缓存上限、自定义保留时长和自动清理 |
| [媒体传输增强](plugins/video_max_quality/) | 0.4.1 | 视频直接发送用最高画质，传输显示速度和剩余时间，离开聊天不中断下载（开发中，未全部真机验证；合并了两个第三方插件，见其 README 致谢） |

下载：[Releases](https://github.com/XVSVTsama/XVSVT-Telegram-Plugins/releases)。每次发行一次性包含全部插件、`SHA256SUMS` 和它的签名 `SHA256SUMS.sig`。

## 目录

```
plugins/<id>/src/        可读源码
plugins/<id>/tests/      离线测试（run_all.sh）
plugins/<id>/CHANGELOG.md
tools/build_all.py       从源码构建全部插件到 dist/
tools/test_all.sh        对 dist/ 里的构建结果跑全部离线测试
tools/verify.sh          验证签名并复现构建
tools/make_release.sh    维护者用：准备一次签名发行
release/SHA256SUMS       最近一次发行的哈希（发行时附 SHA256SUMS.sig）
keys/allowed_signers     用于验证的签名公钥
```

## 如何复现构建

需要 Python 3.12（已固定；3.13 实测结果相同），不需要任何第三方依赖。

```sh
git clone https://github.com/XVSVTsama/XVSVT-Telegram-Plugins.git
cd XVSVT-Telegram-Plugins
python3 tools/build_all.py --check
```

`dist/` 里会生成全部 `.plugin` 和 `SHA256SUMS`；`--check` 会把结果与 `release/SHA256SUMS` 逐字节比对。

构建只做两件事：去掉注释和文档字符串，再压缩空白（`tools/buildlib/`）。每个插件构建后都会比较前后两份语法树，不一致就停止，保证发布文件和源码逻辑完全相同。储存细化的源码分成 `src/p*.py` 几段，构建时按固定顺序拼接。媒体传输增强的源码就是发布文件，构建时原样复制。

跑测试：

```sh
bash tools/test_all.sh
```

## 如何验证签名

所有提交、tag 和发行的 `SHA256SUMS` 都由同一把 SSH 密钥签名：

- 身份：`221306796+XVSVTsama@users.noreply.github.com`
- 公钥：`keys/signing.pub`（`ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIAxoZYNVarO/xDmhGSm4m/Nd1PoE3f4d8/H+bVYtdHGJ`）
- 指纹：`SHA256:4wq2OTrf0ltzkq5/0o+W54JnanmKX/CcGBb9M/74IFg`

需要 OpenSSH 8.2 以上。

验证下载的发行文件（把全部附件放在同一个文件夹）：

```sh
bash tools/verify.sh --files ~/Downloads/release
```

在克隆的仓库里验证某次发行（tag 签名 → SHA256SUMS 签名 → 从源码重新构建并比对哈希）：

```sh
bash tools/verify.sh v2026.12.10
```

手动验证：

```sh
ssh-keygen -Y verify -f keys/allowed_signers -I 221306796+XVSVTsama@users.noreply.github.com -n file -s SHA256SUMS.sig < SHA256SUMS
sha256sum -c SHA256SUMS
git -c gpg.ssh.allowedSignersFile=keys/allowed_signers log --show-signature -1
```

## 发行流程

1. 维护者在本地 `main` 上运行 `bash tools/make_release.sh vYYYY.MM.DD`（同一天再发用 `vYYYY.MM.DD.2`）：从源码构建、跑测试、写入 `release/SHA256SUMS`、用签名密钥生成 `release/SHA256SUMS.sig`、提交签名的发行提交，并打签名 tag。
2. 推送 `main` 和该 tag。
3. GitHub Actions（`.github/workflows/release.yml`）收到 tag 后：用仓库里的 `keys/allowed_signers` 验证 tag 签名和 `SHA256SUMS.sig` → 从源码重新构建 → 核对哈希一致 → 跑测试 → 一次性创建一个 Release，附全部插件、`SHA256SUMS`、`SHA256SUMS.sig`，说明里汇总各插件版本和本次 CHANGELOG。任何一步失败都不会发布。

## 贡献

见 [CONTRIBUTING.md](CONTRIBUTING.md)。

作者：@XVSVT
