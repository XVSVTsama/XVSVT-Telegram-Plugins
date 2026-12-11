<p align="center">
  <img src="https://github.com/XVSVTsama.png" alt="XVSVTsama" width="120" />
</p>

<h1 align="center">XVSVT Telegram Plugins</h1>

<p align="center">
  <strong>自用</strong> · Telegram 客户端插件 · 可复现构建 · 签名发行
</p>

<p align="center">
  <a href="https://github.com/XVSVTsama/XVSVT-Telegram-Plugins/commits/main"><img src="https://img.shields.io/github/last-commit/XVSVTsama/XVSVT-Telegram-Plugins?style=flat-square&label=Last%20Commit&color=informational" alt="Last Commit"></a>
  <a href="https://github.com/XVSVTsama/XVSVT-Telegram-Plugins"><img src="https://img.shields.io/github/repo-size/XVSVTsama/XVSVT-Telegram-Plugins?style=flat-square&label=Repo%20Size&color=informational" alt="Repo Size"></a>
  <a href="https://github.com/XVSVTsama/XVSVT-Telegram-Plugins/stargazers"><img src="https://img.shields.io/github/stars/XVSVTsama/XVSVT-Telegram-Plugins?style=flat-square&label=Stars&color=informational" alt="Stars"></a>
  <a href="https://github.com/XVSVTsama"><img src="https://img.shields.io/badge/XVSVTsama-Homepage-informational?style=flat-square" alt="Homepage"></a>
</p>

<p align="center">
  <a href="tools/build_all.py"><img src="https://img.shields.io/badge/Python-%E6%9E%84%E5%BB%BA%E8%84%9A%E6%9C%AC-yellow?style=flat-square&logo=python&logoColor=white" alt="Python"></a>
  <a href="https://github.com/XVSVTsama/XVSVT-Telegram-Plugins/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/XVSVTsama/XVSVT-Telegram-Plugins/ci.yml?branch=main&style=flat-square&label=CI&color=informational" alt="CI"></a>
  <a href="https://github.com/XVSVTsama/XVSVT-Telegram-Plugins/releases"><img src="https://img.shields.io/github/v/release/XVSVTsama/XVSVT-Telegram-Plugins?style=flat-square&label=Release&color=informational" alt="Release"></a>
</p>

<p align="center">
  <a href="#plugins">插件</a> ·
  <a href="#layout">目录</a> ·
  <a href="#build">复现构建</a> ·
  <a href="#verify">验证签名</a> ·
  <a href="#release">发行流程</a> ·
  <a href="#contributing">贡献</a> ·
  <a href="#acknowledgments">致谢</a> ·
  <a href="#star-history">Star History</a> ·
  <a href="#disclaimer">免责声明</a>
</p>

---

<a id="plugins"></a>

## 🧩 插件

@XVSVT 开发的 Telegram 客户端插件。源码、构建脚本和测试全部公开，发布文件可以从源码逐字节复现，发行由签名保护。

| 插件 | 版本 | 功能 |
|---|---|---|
| [自动翻译 Auto Chat Translate](plugins/auto_chat_translate/) | 1.9.10 | 检测到「翻译为…」时自动开启整聊翻译，资料页简介自动翻译 |
| [自动到底 Jump To Latest](plugins/jump_to_latest/) | 0.5.7 | 打开聊天直接到最新消息，未读 @ 与回复显示在置顶栏 |
| [视觉隐私保护 Visual Privacy](plugins/visual_privacy/) | 0.1.7 | 指定范围内的照片、视频、GIF 自动盖上剧透遮罩，只改本机显示 |
| [储存细化 Storage Tuner](plugins/storage_tuner/) | 0.2.21 | 在原生「存储使用情况」页补上精确缓存上限、自定义保留时长和自动清理 |
| [媒体传输增强 Media Transfer Enhancer](plugins/video_max_quality/) | 0.4.6 | 视频直接发送用最高画质，传输显示速度和剩余时间，离开聊天不中断下载（合并了两个第三方插件，见 [致谢](#acknowledgments)） |

下载：[Releases](https://github.com/XVSVTsama/XVSVT-Telegram-Plugins/releases)，或 Telegram 频道 [@xvsvts](https://t.me/xvsvts)（每次发行后自动推送全部插件文件）。每次发行一次性包含全部已发行插件、`SHA256SUMS` 和它的签名 `SHA256SUMS.sig`。列在 `release/HOLD` 里的插件只公开源码、参与构建和测试，暂不进入 Release。

<a id="layout"></a>

<br>

<h2 align="center">📁 目录</h2>

<br>

```
plugins/<id>/src/        可读源码
plugins/<id>/tests/      离线测试（run_all.sh）
plugins/<id>/CHANGELOG.md
tools/build_all.py       从源码构建全部插件到 dist/
tools/test_all.sh        对 dist/ 里的构建结果跑全部离线测试
tools/verify.sh          验证签名并复现构建
tools/make_release.sh    维护者用：准备一次签名发行
tools/send_telegram.py   把发行插件发送到 Telegram 频道（发行工作流调用）
release/SHA256SUMS       最近一次发行的哈希（发行时附 SHA256SUMS.sig）
release/HOLD             暂不发行的插件 id（构建到 dist/held/，不进 SHA256SUMS）
keys/allowed_signers     用于验证的签名公钥
```

<a id="build"></a>

<br>

<h2 align="center">🛠️ 复现构建</h2>

<br>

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

<a id="verify"></a>

<br>

<h2 align="center">🔏 验证签名</h2>

<br>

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

<a id="release"></a>

<br>

<h2 align="center">🚀 发行流程</h2>

<br>

1. 维护者在本地 `main` 上运行 `bash tools/make_release.sh vYYYY.MM.DD`（同一天再发用 `vYYYY.MM.DD.2`）：从源码构建、跑测试、写入 `release/SHA256SUMS`、用签名密钥生成 `release/SHA256SUMS.sig`、提交签名的发行提交，并打签名 tag。
2. 推送 `main` 和该 tag。
3. GitHub Actions（`.github/workflows/release.yml`）收到 tag 后：用仓库里的 `keys/allowed_signers` 验证 tag 签名和 `SHA256SUMS.sig` → 从源码重新构建 → 核对哈希一致 → 跑测试 → 一次性创建一个 Release，附全部已发行插件（不含 `release/HOLD` 里的）、`SHA256SUMS`、`SHA256SUMS.sig`，说明里汇总各插件版本和本次 CHANGELOG；随后由 `tools/send_telegram.py` 把全部插件文件以一条消息发送到 Telegram 频道 [@xvsvts](https://t.me/xvsvts)，附各插件版本和 Release 链接（bot token 与频道 id 存放在仓库 Actions Secrets）。发布前的任何一步失败都不会发布；Telegram 发送失败不影响已创建的 Release，可在 Actions 里手动运行 Release 工作流、填入 tag 补发。

<a id="contributing"></a>

<br>

<h2 align="center">🤝 贡献</h2>

<br>

欢迎提 Issue 和 Pull Request，规则见 [CONTRIBUTING.md](CONTRIBUTING.md)。

<a id="acknowledgments"></a>

<br>

<h2 align="center">🙏 致谢</h2>

<br>

以下列出本仓库插件合并、改写或参考的第三方项目；引用不代表这些项目与本仓库存在合作或背书关系。

### 第三方插件

- [Download Speed & ETA](https://github.com/Nedomyzekant/extera-plugins/tree/main/plugins/download_eta) 1.0.0（`download_eta`），作者 [@Nedomyzekant](https://t.me/Nedomyzekant)，仓库 [Nedomyzekant/extera-plugins](https://github.com/Nedomyzekant/extera-plugins)，MIT 许可，已获作者同意收录
- Don't kill the download! [fixed] 1.10（`shareui_dkta_fixed`），作者 [@itNotMax](https://t.me/itNotMax)（频道 [@MaxExteraPlugins](https://t.me/MaxExteraPlugins)），原版作者 [@shareui](https://github.com/shareui)，无许可证，已获作者同意发布改写版

以上两个插件已合并改写进 [媒体传输增强](plugins/video_max_quality/)。Download Speed & ETA 的 MIT 许可全文见 [LICENSE-download_eta](plugins/video_max_quality/LICENSE-download_eta)；Don't kill the download! 没有许可证，已获作者 [@itNotMax](https://t.me/itNotMax) 同意发布改写版并按其要求标注频道，原版作者 @shareui 未单独询问。如果上游作者对收录有任何意见，请提 Issue，收到后会处理。

<a id="star-history"></a>

<br>

<h2 align="center">⭐ Star History</h2>

<br>

[![Star History Chart](https://api.star-history.com/svg?repos=XVSVTsama/XVSVT-Telegram-Plugins&type=Date)](https://star-history.com/#XVSVTsama/XVSVT-Telegram-Plugins&Date)

<a id="disclaimer"></a>

<br>

<h2 align="center">⚠️ 免责声明</h2>

<br>

1. 本仓库的插件设计并非完美，或可能有代码质量问题，也不一定适合所有客户端与版本。
2. 使用者应自行评估使用、修改或传播本仓库内容所涉及的风险，并遵守所在地区适用的法律法规与 Telegram 的服务条款。因使用本仓库内容产生的后果，由使用者自行承担。
