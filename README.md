# DeepSeek Harness Desktop Releases

监控 [deepseek-ai/deepseek-harness](https://github.com/deepseek-ai/deepseek-harness)，跟踪上游 tag / `master` commit 和官方 desktop 下载文件，并发布新的 desktop Release。

## 范围

- 上游 GitHub Releases 当前没有 desktop assets；
- 官方 desktop x64 下载：`https://download.deepseek.com/desktop/dsh-latest-macos-x64.dmg`；
- 本仓库跟踪该 DMG 的 ETag / Last-Modified，发生变化时下载、读取版本、校验并发布 GitHub Release；
- 当前发布策略：官方 desktop 包保持可用；同时 `build-source-tag.yml` 可从上游最新 tag（当前 `dsh-v0.2.3-alpha.4`）构建 unsigned x64 DMG，并发布 exact-tag Release。
- `track-upstream.yml` 检测到最新 tag 变化时，会 dispatch `build-source-tag.yml`，由源码构建产出 Release。

> 重要限制：DSH desktop 包含 `Contents/Resources/runtime/primary-runtime/dependencies/python` 等 Python 3.12 运行时，若干 dylib 的 minOS 为 14.2/26.5，`verify.sh --target 12` 会识别出 131 个 required 二进制高于 12，因此**不能安全降级为 macOS12**。本仓库保留 Electron repack 引擎作为后续研究工具，但 release workflow 只发布官方 desktop 包。

## 目录

```text
scripts/check-upstream.sh     检查上游 tag/main + desktop ETag
scripts/package-release.sh    下载官方 DMG、读取版本/校验并准备 Release 资产
scripts/repack-release.sh     可选：Electron repack 实验入口（当前不用于 release）
scripts/electron-repack/      通用 repack 引擎
upstream.lock.json            上游 tag/main + desktop ETag/版本锁
.github/workflows/            自动跟踪 + 发布 Release
docs/AUTO-RELEASE.md          自动发布流程
```

## 快速开始

```sh
./scripts/check-upstream.sh
./scripts/package-release.sh
```

产物：

```text
dist/DSH-<version>-mac-x64.dmg
dist/release.env
```

## Release

- 官方 desktop 包：`dsh-v<version>-x64`（如 `dsh-v0.2.1-rc.1-x64`）
- 上游源码 tag 构建：exact tag（如 `dsh-v0.2.3-alpha.4`），资产名 `DSH-<tag>-mac-x64.dmg`，unsigned
- 标题：`DeepSeek Harness <tag> (macOS x64, unsigned build)`
- Release 页面：https://github.com/macos12-alive/dsh-desktop-macos12/releases

## 说明

- 不提交 DMG/构建产物；由 GitHub Actions artifact/Release 提供。
- 官方 x64 desktop 可能落后于上游 arm64/tag；ETag 不变时不会重复构建。
- 如果以后上游 desktop 发布 macOS12 兼容构建，可在 `scripts/repack-release.sh` 接回 repack 流水线并更新验证门槛。
