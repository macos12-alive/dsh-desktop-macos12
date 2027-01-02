# DeepSeek Harness Desktop Releases

监控 [deepseek-ai/deepseek-harness](https://github.com/deepseek-ai/deepseek-harness)，跟踪上游 tag / `master` commit 和官方 desktop 下载文件，并发布新的 desktop Release。

## 发布流水线

- 官方 desktop 包：`scripts/package-release.sh` 下载 `https://download.deepseek.com/desktop/dsh-latest-macos-x64.dmg`，读取版本、写入 lock 并发布 `dsh-v<version>-x64`；
- 上游源码 tag 构建（发布名 macOS 12.0+ x64）：`build-source-tag.yml` 从最新 tag 构建 unsigned x64 DMG，发布 exact-tag Release，标题格式为 `DeepSeek Harness <version> (macOS 12.0+, x64)`；
- **macOS 13.5 兼容构建**：`macos13-release.yml` 从最新上游 tag 构建、打 macOS 13 兼容补丁、验证并发布 `dsh-v<version>-macos13`。

`track-upstream.yml` 每天检查上游 tag / `master` commit / desktop ETag，变化时更新 `upstream.lock.json`，并依次 dispatch `build-source-tag.yml` 和 `macos13-release.yml`。`macos13-release.yml` 也可以手动触发（`tag` 可选，默认取 `upstream.lock.json`），如果目标 Release 已存在则跳过，`force=true` 可强制重建。

## macOS 13 兼容构建（macOS 13.5+）

上游官方 desktop 的 `LSMinimumSystemVersion` 是 13.0，但内部多个组件实际要求更高（详见 [docs/MACOS13.md](docs/MACOS13.md)）：

- CUA helper（`dsh-cua-native`）minOS 14.0，依赖 macOS 14 才有的 `SCScreenshotManager`、`SCStreamConfiguration` 选项、`CADisplayLink` 及 Swift 6 `ExecutorJob` 并发符号；
- CUA animator minOS 14.0（`NSView.displayLink`）；
- 内置 Python 3.12 的 numpy/pandas/Pillow/lxml 来自 PyPI wheel，wheel 文件名虽为 `macosx_10_13`，Mach-O 实际声明 minOS 14.2/15.5/26.5；
- 内置 Node.js 24.22.3 官方 x64 二进制最低 macOS 13.5；
- pnpm 的 `@reflink/reflink-darwin-x64` minOS 14.2。

`macos13-release.yml` 在 `macos-15-intel` 上执行：

1. 检出上游 tag 源码，运行 `scripts/macos13/patch_upstream.py` 应用 macOS 13 源码变换（锚点式替换；上游重构导致锚点缺失时会失败，不会生成错误产物）；
2. 用 Python 3.12 从源码重建 numpy/pandas/Pillow/lxml 的 `macosx_13_0_x86_64` wheel（Pillow 的 jpeg/png/zlib/tiff/webp/lcms/freetype 也从源码以 macOS 13.0 编译）；
3. 用 Swift 6.2.1 构建 `dsh-cua-native`（以及 `app-cast` companion），生成 `DSH Computer Use.app`；
4. 从上游源码构建 unsigned x64 desktop；
5. `scripts/macos13/patch_app.py` 替换 Python 包、安装 CUA helper、替换 animator、把 pnpm reflink 切到 Node 内置 POSIX clone、设置 `LSMinimumSystemVersion=13.5` 并 ad-hoc 重签；
6. `scripts/repack/verify.sh --target 13.5` 校验全部 required 二进制；打包 DMG 并发布 Release（资产包含 SHA256SUMS）。

已知限制：

- 发布包为 ad-hoc 签名，不是 Developer ID 签名 / notarized；
- `app.asar.unpacked` 中仍有一些可选第三方原生模块声明 minOS 高于 13.5（`sherpa-onnx.node` 15.0、`rg` 15.5、`node-pty` 15.5/`spawn-helper` 15.5、`node-addon-require-builtin` 15.0），`verify.sh` 把它们当作 optional soft exception；CUA helper / animator 已降到 13.0；
- macOS 12 仍不可行：Electron 44 主程序与 Electron Framework 最低 13.0、Node 24 最低 13.5、Python 栈也需要额外重建。本仓库的 repack 引擎仅作研究工具保留。
- source-tag Release 的 `macOS 12.0+` 是发布命名，不等于 macOS 12 兼容性结论：该 unsigned 构建未打 macOS 13/12 兼容补丁，`LSMinimumSystemVersion` 仍为 13.0，也未通过 `verify.sh --target 12.0`。

## 目录

```text
scripts/check-upstream.sh          检查上游 tag/main + desktop ETag
scripts/package-release.sh         下载官方 DMG、读取版本/校验并准备 Release 资产
scripts/repack-release.sh          可选：Electron repack 实验入口（当前不用于 release）
scripts/electron-repack/           通用 repack 引擎
scripts/repack/verify.sh           按 minOS 校验 .app（required / optional）
scripts/macos13/                   macOS 13 兼容构建脚本（源码变换、helper、Python wheels、app 补丁）
upstream.lock.json                 上游 tag/main + desktop ETag/版本锁
.github/workflows/                 自动跟踪 + source tag（macOS 12.0+ x64 发布名）+ macOS 13 release
docs/AUTO-RELEASE.md               自动发布流程
docs/MACOS13.md                    macOS 13 兼容构建细节与验证记录
```

## 快速开始

```sh
./scripts/check-upstream.sh
./scripts/package-release.sh
```

产物：

```text
dist/DSH-<version>-x64.dmg
dist/release.env
```

本地复现 macOS 13 构建（需要 Xcode、Swift 6.2.1、pnpm、Node 24、Python 3.12 与完整上游源码 checkout）：

```sh
git clone --branch <upstream-tag> https://github.com/deepseek-ai/deepseek-harness source
python3 scripts/macos13/patch_upstream.py --source source
(cd source && pnpm install --frozen-lockfile)
./scripts/macos13/build_pillow_deps.sh "$PWD/pillow-deps"
python3 scripts/macos13/build_python_wheels.py --lock source/scripts/primary-runtime/lock.json \
  --out "$PWD/wheels" --pillow-deps "$PWD/pillow-deps"
python3 scripts/macos13/build_cua_helper.py --upstream source --out "$PWD/helper/darwin-x64"
# 构建 unsigned desktop 并取出 .app 后：
python3 scripts/macos13/patch_app.py --app "/path/DeepSeek Harness.app" \
  --helper-bin "$PWD/helper/darwin-x64" --wheels "$PWD/wheels" --minimum-macos 13.5
./scripts/repack/verify.sh "/path/DeepSeek Harness.app" --target 13.5
```

## Release

- 官方 desktop 包：`dsh-v<version>-x64`（如 `dsh-v0.2.1-rc.1-x64`）
- 上游源码 tag 构建（macOS 12.0+ x64 发布名）：exact tag（如 `dsh-v0.3.0-rc.2`），标题 `DeepSeek Harness <version> (macOS 12.0+, x64)`，资产名 `DSH-<tag>-mac-x64.dmg`，unsigned
- macOS 13.5 兼容构建：`dsh-v<version>-macos13`，资产名 `DSH-<version>-macos13-x64.dmg`
- Release 页面：https://github.com/macos12-alive/dsh-desktop-macos12/releases

## 说明

- 不提交 DMG/构建产物；由 GitHub Actions artifact/Release 提供。
- 官方 x64 desktop 可能落后于上游 arm64/tag；ETag 不变时不会重复构建。
- 上游源码变更后，若 `scripts/macos13/patch_upstream.py` 的锚点找不到，workflow 会直接失败而不会发布错误产物。
- 上游源码 tag 构建的 ZIP 资产从产物 DMG 内的 `DeepSeek Harness.app` 用 `ditto` 生成；不再从 `.desktop-build/downloads` 中拾取 Electron runtime 的 zip。
