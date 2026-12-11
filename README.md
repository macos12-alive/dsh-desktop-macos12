# DeepSeek Harness Desktop — macOS 12 Releases

跟踪 [deepseek-ai/deepseek-harness](https://github.com/deepseek-ai/deepseek-harness)，把官方 macOS x64 desktop 构建 repack 成兼容 **macOS 12 (Monterey)** 的版本，并发布 GitHub Release。

## 目标

- 跟踪上游仓库的 tag / `master` commit；
- 跟踪官方 desktop x64 DMG：`https://download.deepseek.com/desktop/dsh-latest-macos-x64.dmg`；
- 用 Electron 43.9.1 x64 运行时 repack，输出 `LSMinimumSystemVersion=12.0`；
- 构建、验证、发布 `dsh-v<version>-macos12` Release。

> 上游 GitHub Releases 当前没有 desktop assets；desktop 二进制由 `download.deepseek.com` 提供，x64 可能落后于 arm64。本项目以 desktop x64 DMG 的 ETag / Last-Modified 作为构建触发条件，同时跟踪上游 tag/main。

## 目录

```text
scripts/electron-repack/       通用 Electron repack 引擎
scripts/repack/                DSH 编排脚本 + verify.sh
scripts/check-upstream.sh      检查上游 tag/main + desktop x64 headers
scripts/repack-release.sh      下载 desktop DMG + E43 runtime，repack、verify、打包
upstream.lock.json             上游 tag/commit + desktop ETag/版本锁
.github/workflows/             自动检查、构建、发布 Release
docs/REPACK-USER-MANUAL.md     通用 repack 使用手册
docs/AUTO-RELEASE.md           自动发布流程
```

## 快速开始

```sh
# 检查上游（不构建）
./scripts/check-upstream.sh

# 本地构建最新 desktop x64
./scripts/repack-release.sh
```

产物：

```text
dist/DeepSeek Harness.app
dist/DSH-<version>-macos12-x64.zip
```

## Release

- tag：`dsh-v<version>-macos12`
- 标题：`DeepSeek Harness <version> for macOS 12 (x64)`
- 资产：`DSH-<version>-macos12-x64.zip`
- 签名：ad-hoc；正式分发请使用 Developer ID 重签并 notarize。

Release 页面：https://github.com/macos12-alive/dsh-desktop-macos12/releases

## 注意

- 输入 source 是官方 **x64** desktop DMG；不做 arm64→x64 转换。
- 官方 x64 desktop 可能不是 upstream 最新 tag（arm64 更新更快）；ETag 不变时不会重复构建。
- 上游 GitHub Releases 没有 desktop asset，因此不能直接按 release asset 下载。
- 不提交 DMG/ZIP/build 产物；由 GitHub Actions artifact/Release 提供。
