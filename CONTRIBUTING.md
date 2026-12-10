# 贡献指南

欢迎提 Issue 和 Pull Request。

## 提 Issue

- 写明插件、版本、客户端（exteraless / Nagram XF / 其他）和客户端版本。
- 能附上插件「开发者日志」里复制的报告最好；发之前请检查里面没有你不想公开的信息。

## 提 Pull Request

1. 只改 `plugins/<id>/src/` 里的可读源码，不要提交构建产物（`dist/` 已忽略）。
2. 本地确认能构建并通过测试：

   ```sh
   python3 tools/build_all.py
   bash tools/test_all.sh
   ```

   构建会比较源码和产物的语法树，不一致会直接失败；发布文件必须小于 150,000 字节。
3. 在 `plugins/<id>/CHANGELOG.md` 顶部加一段 `## Unreleased`，用英文写改动，格式同已有条目（`Feature:` / `Fix:` / `Optimization:`，子项用 ` · `）。版本号和日期由维护者在发行时确定。
4. `release/SHA256SUMS` 只在发行时由维护者更新，PR 里不要改它。CI 会提示构建结果与上次发行不同，这是改了源码后的正常情况。
5. 不要在代码、测试或文档里放 token、密钥、邮箱或其他个人信息。
6. 提交信息一律用英文（插件用英文名或 id 指代，不写中文名）。

## 签名

维护者的提交和 tag 都有 SSH 签名。贡献者的提交不强制签名，合并后由维护者签名的提交和发行 tag 负责发行完整性。
