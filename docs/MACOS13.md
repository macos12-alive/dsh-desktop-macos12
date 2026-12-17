# macOS 13 兼容构建说明

目标：在 Intel (x86_64) 上让 DeepSeek Harness Desktop 运行于 **macOS 13.5+**（上游 Node.js 24.22.3 官方二进制最低 13.5；CUA helper、animator 与重建的 Python 扩展均为 macOS 13.0）。

## 原版为什么不能在 macOS 13 上完整工作

`scripts/repack/verify.sh --target 13` 在 0.3.0-rc.2 官方包上报告 99 个 required 二进制高于 13.0：

| 组件 | 声明 minOS | 原因 |
| --- | --- | --- |
| `dsh-cua-cacos-native` (CUA helper) | 14.0 | `Package.swift` / Info.plist 写死 14.0；使用 `SCScreenshotManager`、`SCStreamConfiguration.ignoreShadowsSingleWindow/ignoreGlobalClipSingleWindow`、`CADisplayLink`、`ExecutorJob` 等 macOS 14 API |
| `dsh-cua-animator` | 14.0 | `NSView.displayLink` / `CADisplayLink`（macOS 14+） |
| numpy 2.3.5 | 14.2 | PyPI wheel 文件名 `macosx_10_13_x86_64`，实际 Mach-O 为 `LC_VERSION_MIN_MACOSX 14.2` |
| pandas 3.0.1 | 15.5 | 同上，45 个扩展 |
| Pillow 12.3.0 | 26.5 | 同上，26 个扩展/随包 dylib |
| lxml 6.1.3 | 26.5 | 同上，7 个扩展 |
| Node.js 24.22.3 | 13.5 | 官方 darwin-x64 二进制最低 macOS 13.5 |
| pnpm `@reflink/reflink-darwin-x64` | 14.2 | pnpm 在 darwin 强制加载的原生 reflink 插件 |

另外 CUA helper 编译时还会直接引用当前系统 Swift 运行库里不存在的符号：

- `_$sSa034_makeUniqueAndReserveCapacityIfNotB0yyFyXl_Ts5`（Swift 6 标准库预特化）
- `_$sScF7enqueueyys11ExecutorJobVnFTq`（Swift 6 `SerialExecutor.enqueue(ExecutorJob)` witness；macOS 13 的 libswift_Concurrency 没有）

因此只改 minOS / 只改 plist 无法运行，必须重编并替换 API。

## 源码变换（scripts/macos13/patch_upstream.py）

旧实现使用 `patches/macos13/*.patch` 静态 diff；上游 0.3.0-rc.3 修改了 `CaptureSession.swift` 与 `WindowFeedback.swift` 等上下文，导致 `git apply` 失败、macOS 13 release 运行中断。现在改由锚点式 Python 脚本应用以下变换：

### CUA macOS native

- `Package.swift`：`.macOS(.v13)`，`swiftLanguageModes: [.v5]`（Swift 6.2.1 在 Swift 6 模式下对这份代码报 `SendingRisksDataRace`，且 Swift 5 模式配合 `-disable-round-trip-debug-types` 可稳定编译并保留 `@MainActor` 等隔离语义）；
- `Info.plist`：`LSMinimumSystemVersion 13.0`；
- `WindowCapture.swift`：
  - `ignoreShadowsSingleWindow` / `ignoreGlobalClipSingleWindow` 放入 `if #available(macOS 14.0, *)`；
  - `SCContentFilter.contentRect` / `pointPixelScale`（macOS 14.0+）放入 `#available(macOS 14.0, *)`，macOS 13 直接以窗口 bounds 预估像素尺寸并走 `CGWindowListCreateImage`；
  - macOS 13 路径用 `CGWindowListCreateImage(..., .optionIncludingWindow, ...)` 截图（废弃但 13 可用），macOS 14+ 继续走 `SCScreenshotManager`；
- `PermissionGuide.swift`：macOS 13 上用 60Hz `Timer` 替代 `NSPanel.displayLink`；
- `AXWorker.swift`：移除自定义 `SerialExecutor`，让 actor 使用默认串行 executor，避免 `ExecutorJob` witness 符号；
- `ApplicationDiscovery.swift` / `SharedHelperRuntime.swift`：`@preconcurrency import AppKit`；
- `NativePlatform.swift`：图标候选循环改为普通 for 循环，避免 closure 隔离错误。

### CUA animations native

- `Package.swift`：`.macOS(.v13)`、`swiftLanguageModes: [.v5]`；
- `WindowFeedback.swift`：`NSView.displayLink` 放到 `#available(macOS 14.0, *)`，macOS 13 用 `Timer` 回退；
- `build.mjs`：Swift 构建增加 `-Xswiftc -Xfrontend -Xswiftc -disable-round-trip-debug-types`（Swift 6.2 Swift 5 模式需要）。

### app-cast native

- `build.mjs`：`-target x86_64-apple-macosx13.0`；
- `CaptureSession.swift`：`preservesAspectRatio` / `ignoreShadowsSingleWindow` 加 `#available(macOS 14.0, *)`，`SCStreamFrameInfo.screenRect` 加 `#available(macOS 13.1, *)`，`SCContentFilter.pointPixelScale`（macOS 14+）加 `#available` 并用 `NSScreen.backingScaleFactor` 回退。

## 构建脚本（scripts/macos13）

- `build_pillow_deps.sh`：从源码以 macOS 13.0 编译 zlib、libjpeg-turbo、libpng、libwebp、lcms2、freetype、libtiff（避免 macOS 15 runner 的 Homebrew bottle 带来新的 minOS）；
- `build_python_wheels.py`：读取上游 `scripts/primary-runtime/lock.json` 的 `pythonPackages` 版本，从 PyPI sdist 以 `MACOSX_DEPLOYMENT_TARGET=13.0` 重建 numpy/pandas/Pillow/lxml（lxml 使用 macOS SDK 自带的 libxml2/libxslt，不依赖 GitHub runner 上不稳定的预编译下载），强制 `ARCHFLAGS=-arch x86_64` / `_PYTHON_HOST_PLATFORM=macosx-13.0-x86_64`（避免 universal2 runner 把 Pillow 编成 universal2），使用 delocate 打包依赖，并逐个检查 Mach-O minOS <= 13.0；Pillow 构建时用 brew shim + `PKG_CONFIG=/usr/bin/false`，并通过 `-C <feature>=disable` 关闭未随包构建的特性（AVIF、XCB、Raqm、JPEG2000、ImageQuant），避免链接 runner 上的 Homebrew 库。Pillow 保留 JPEG/PNG/TIFF/WebP/FreeType/LCMS/Zlib 支持；
- `build_cua_helper.py`：SwiftPM 构建 `dsh-cua-native`、通过上游 `build.mjs` 构建 `app-cast` companion、调用上游 `build_app.publish` 生成带 `current.json` 的 helper 应用目录；
- `patch_app.py`：替换 site-packages 四个包、安装 helper、替换 animator、pnpm worker 的 reflink 分支改成 Node POSIX clone 并删除 `reflink-darwin-x64.node`、设置 `LSMinimumSystemVersion=13.5`、ad-hoc 深度重签；
- `check_minos.py`：独立检查任意目录下 Mach-O 的 minOS。

## 本地验证（0.3.0-rc.2，macOS 13.7.8 x86_64）

- CUA helper（`dsh-cua-native`、`dsh-app-cast-helper`）minOS 13.0，`codesign --verify --deep --strict` 通过；`dsh-cua-native --serve --runtime-key ... --startup-timeout-ms 2000` 正常输出 `ready` 并退出 0；
- 四个 Python wheel 内全部 Mach-O 均为 minOS 13.0（或更低），在应用自带 Python 3.12 中可 import 并执行 numpy/pandas/Pillow/lxml 基本操作；
- patch 后的 0.3.0-rc.2 app 副本：`verify.sh --target 13.5` 返回 0，required 二进制全部 <= 13.5，`codesign --verify --deep --strict` 通过；pnpm `11.28.5` 可启动；
- `dsh-cua-animator` 重建后 minOS 13.0。

## 限制与后续

- 发布包为 ad-hoc 签名；正式分发需要 Developer ID 签名与 notarization；
- `app.asar.unpacked` 中仍有可选第三方模块声明 minOS > 13.5（`sherpa-onnx.node` 15.0、`rg` 15.5、`node-pty` 15.5、`spawn-helper` 15.5、`node-addon-require-builtin` 15.0）。它们不影响 `verify.sh` 的 required 门槛，但用到这些可选功能时在 13 上可能失败；
- 上游后续 tag 若修改了 CUA helper 源码或 Python 包版本，`scripts/macos13/patch_upstream.py` 的锚点或重建脚本可能需要同步更新；workflow 在锚点缺失时会失败，不会发布错误产物；
- macOS 12 仍不可行。