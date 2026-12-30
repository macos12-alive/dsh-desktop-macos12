# macOS 13 兼容构建说明

目标：在 Intel (x86_64) 上让 DeepSeek Harness Desktop 运行于 **macOS 13.5+**（上游 Node.js 24.22.3 官方二进制最低 13.5；CUA helper、animator 与重建的 Python 扩展均为 macOS 13.0）。


## DMG 内容与安装

macOS 13 release 的 DMG 内（`dist/stage`）：

- `DeepSeek Harness.app`；
- `Applications` 符号链接 → `/Applications`：把 app 拖到 Applications 完成安装；
- `README-<version>.md`（如 `README-0.3.0-rc.4.md`）：安装说明 + 从 upstream 的 GitHub Release notes 取的更新内容（`gh api repos/deepseek-ai/deepseek-harness/releases/tags/<tag> --jq .body`），并带 upstream release 链接。

由 `macos13-release.yml` 的 `Package DMG` step 生成；release notes 为空时该 step 非零退出，不发布没有更新内容的 DMG。

GitHub Release 的 description 同样取自 upstream 的 Release notes：`Write release description from upstream release notes` step 用 `gh api repos/deepseek-ai/deepseek-harness/releases/tags/<tag> --jq .body` 取正文，写入 `dist/release-body.md`（前面保留本仓库的 macOS 13 兼容性与验证说明），发布时经 `body_path` 提交，不再启用 GitHub 自动生成本仓库的 changelog。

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

### 窗口材质（--window-material）

`python3 scripts/macos13/patch_upstream.py --source . --window-material <id>` 在构建期把 DSH 主窗口的 macOS 窗口材质烘焙进 `apps/desktop/src/main.ts`。三个标识符（默认 `upstream`，与 CLI 默认一致）：

- `upstream`：不改源码；上游默认 `vibrancy: 'sidebar'` + `visualEffectState: 'active'`；
- `follow-window`：`visualEffectState: 'followWindow'`（窗口失焦时材质跟随窗口 active 状态）；
- `none`：删除 `vibrancy` / `visualEffectState`，窗口背景改为不透明的 `chromeFallbackFill()`；同时改写 `applyBackdrop` 的可见状态分支及注释，并同步 `apps/desktop/tests/main-startup.spec.ts` 的三处断言。

未知标识符在调用任何变换之前以非零退出并列出三个标识符；`--window-material` 不作用于 `build-source-tag.yml`（它不运行 `patch_upstream.py`）。

### 渲染器 V8 并发标记 worker 上限（--renderer-gc-worker-cap）

`python3 scripts/macos13/patch_upstream.py --source . --renderer-gc-worker-cap <N>` 在构建期给 DSH 桌面 renderer 的 V8 设置并发标记 worker 上限（V8 的 `--concurrent-marking-max-worker-num`，本机 `--v8-options` 默认 7）。N 为正整数；**未设（默认）不插入任何 V8 flag，行为与 upstream 相同**。设置后在 `apps/desktop/src/main.ts` 的 `const ownsDesktopInstance = …` 之前插入一行 `app.commandLine.appendSwitch('js-flags', '--concurrent-marking-max-worker-num=N')`（在 app ready 之前生效）。

例：`python3 scripts/macos13/patch_upstream.py --source . --renderer-gc-worker-cap 2`

非正整数会在任何变换之前以非零退出并列出接受范围；与 `--window-material` 可叠加。该选项只作用于 macOS 13 构建链路（`build-source-tag.yml` 不运行 `patch_upstream.py`）。

### 桌面 UI 动画策略（--ui-animation）

`python3 scripts/macos13/patch_upstream.py --source . --ui-animation <policies>` 在构建期降低桌面 UI 中持续无限 CSS 动画的 CPU/GPU 占用（独立实现见 `scripts/macos13/ui_animation.py`）。`<policies>` 为逗号分隔列表，默认 `upstream`（完全不动源码）：

- `throttle`：把侧栏“进行中”spinner（StateDot 的 rotate / breathe-left / breathe-right，原为 `linear` / `ease-in-out` 连续动画）与工具行文字 shimmer（TextShimmer，原为 `steps(48, end)`）改为按周期步进的 `steps(..., end)`。步数由 `--ui-animation-steps N` 控制（整数 2–240，默认 **16**）：rotate 和 shimmer 用 N 步/1.5s 周期，breathe 两段各 N/2 步（合计 N 步）。spinner 约 10.7fps、shimmer 16fps；周期、关键帧和 `--dsh-state-dot-phase` 相位不变。步数越大越顺滑、CPU 越高；`N=4` 是极省档（GPU helper 约 −34%）但观感明显卡顿，已改为默认 16。
- `pause`：主进程在窗口 `focus`/`blur`/`show`/`hide` 时通过新的 `windowActive` IPC（沿用 `windowFullscreen` 的发送/preload 模式）通知渲染进程，preload 在 `<html data-window-inactive>` 上标记；CSS 在该属性下把 spinner 与 shimmer 的 `animation-play-state` 设为 `paused`。窗口失焦或隐藏时动画停帧（实测 GPU helper 48.7% → 14%、Renderer 18% → 7.4%），重新聚焦/显示后自动恢复。

两种策略可叠加：`--ui-animation throttle,pause --ui-animation-steps 16`（workflow `ui_animation` / `ui_animation_steps` 输入的默认值）。重复运行幂等；锚点不匹配或最终文本断言失败会以非零退出并停止构建。更换步数会改变 CSS 文本，需从干净 checkout 重新构建（构建流程本来就是干净 checkout）。

例：`python3 scripts/macos13/patch_upstream.py --source . --ui-animation throttle,pause --ui-animation-steps 16`

`throttle` 改 `packages/client/ui-primitives/src/client/{StateDot,TextShimmer}.module.css`；`pause` 改同一目录下两个 CSS、`apps/desktop/src/{main.ts,ipc.ts,preload-app.ts,preload-platform.ts}`。macOS 12 workflow 仍使用 `scripts/macos12/` 下的独立实现，未接此选项。

## 构建脚本（scripts/macos13）

- `build_pillow_deps.sh`：从源码以 macOS 13.0 编译 zlib、libjpeg-turbo、libpng、libwebp、lcms2、freetype、libtiff（避免 macOS 15 runner 的 Homebrew bottle 带来新的 minOS）；
- `build_python_wheels.py`：读取上游 `scripts/primary-runtime/lock.json` 的 `pythonPackages` 版本，从 PyPI sdist 以 `MACOSX_DEPLOYMENT_TARGET=13.0` 重建 numpy/pandas/Pillow/lxml（lxml 使用 macOS SDK 自带的 libxml2/libxslt，不依赖 GitHub runner 上不稳定的预编译下载），强制 `ARCHFLAGS=-arch x86_64` / `_PYTHON_HOST_PLATFORM=macosx-13.0-x86_64`（避免 universal2 runner 把 Pillow 编成 universal2），使用 delocate 打包依赖，并逐个检查 Mach-O minOS <= 13.0；Pillow 构建时用 brew shim + `PKG_CONFIG=/usr/bin/false`，并通过 `-C <feature>=disable` 关闭未随包构建的特性（AVIF、XCB、Raqm、JPEG2000、ImageQuant），避免链接 runner 上的 Homebrew 库。Pillow 保留 JPEG/PNG/TIFF/WebP/FreeType/LCMS/Zlib 支持；
- `build_cua_helper.py`：SwiftPM 构建 `dsh-cua-native`、通过上游 `build.mjs` 构建 `app-cast` companion、调用上游 `build_app.publish` 生成带 `current.json` 的 helper 应用目录；
- `patch_app.py`：替换 site-packages 四个包、安装 helper、替换 animator、pnpm worker 的 reflink 分支改成 Node POSIX clone 并删除 `reflink-darwin-x64.node`、设置 `LSMinimumSystemVersion=13.5`、ad-hoc 深度重签；
- `check_minos.py`：独立检查任意目录下 Mach-O 的 minOS。

## GPU 帧成本测量（scripts/macos13/measure_frame_cost.sh）

    scripts/macos13/measure_frame_cost.sh <duration-seconds> <scenario>

先通过进程树定位 DSH 自己的进程：找主进程（命令行以 `DeepSeek Harness.app/Contents/MacOS/DeepSeek Harness` 结尾且没有 `--type=`），再按 ppid 取 `--type=gpu-process` 与 `--type=renderer` 的直接子进程；缺失或不唯一时非零退出并列出候选 pid。不要按 `--type=` 全局匹配——本机同时有 4 个 GPU 进程（Edge、WPS 等）与 14 个 renderer。之后用 `ps -o time`（10 ms 分辨率）记录前后 CPU 时间。

场景（30 秒，窗口在前台可见）：

- **rest**：没有 Session 在运行，鼠标不在窗口上，没有动画；
- **scroll**：固定 ≥1000 条消息的 Conversation 模板，固定数量的滚轮 tick、固定速率；由 CGEvent 合成滚轮事件驱动（需辅助功能权限与已登录的图形会话，因此是本机测量，不在 CI 跑）——它是 30% 门槛依据的确定性主场景；
- **stream**：真实流式回复（次要场景，token 速率不可控；记录窗口内到达的字符数作协变量）；
- **occluded**：scroll 场景下用不透明窗口完全遮挡或切到另一个 Space 的对照 pass。

遮挡只能用不透明窗口或另一个 Space：macOS 13.3–25.x 的 Chromium occlusion 判断只比较窗口 frame，会把透明覆盖当遮挡（Electron PR #52391），得出假近零。occluded 结果不是近零时记为测量有效性失败，而不是当作结果。

滚动驱动：`python3 scripts/macos13/scroll_driver.py <ticks> [--interval-ms 16] [--x X --y Y]`，用 CGEvent 合成 `<ticks>` 个滚轮事件（line 单位、delta -1 向下）；需要辅助功能权限与已登录的图形会话，因此只在本机跑。每次运行打印发出的事件数（`posted: N scroll events`）。

输出字段：`scenario`、`main_pid`、`gpu_pid`、`renderer_pid`、`gpu_cpu_seconds`、`renderer_cpu_seconds`、`elapsed_seconds`、`macos_version`、`gpu_model`。

## 渲染器 GC worker cap A/B 测量（`--renderer-gc-worker-cap`，2026-12-21）

- 机器指纹：MacBookPro13,2 / Intel(R) Core(TM) i5-6267U CPU @ 2.90GHz / x86_64 / Intel Iris Graphics 550 / macOS 13.7.8。
- 构建：同 tag `dsh-v0.3.0-rc.4`、head `345fb09`；baseline dmg sha256 `9882eb07…`（无 selector），candidate dmg sha256 `94116df9…`（`renderer_gc_worker_cap=2`）。candidate renderer 命令行有 `--js-flags=--concurrent-marking-max-worker-num=2`，baseline 无；candidate `lib/main.js` 的 appendSwitch 行 1 次、baseline 0 次。
- 工作负载：600 字 prompt 的 `stream`，`measure_frame_cost.sh 30 stream` 各 3 次；`rest` 各 1 次。

| 指标 | baseline | candidate | 结论 |
|---|---|---|---|
| renderer_cpu_seconds（stream） | 5.56 / 4.25 / 3.88，中位 **4.25**，range 3.88–5.56 | 7.52 / 5.87 / 3.43，中位 **5.87**，range 3.43–7.52 | candidate 中位 **+38.1%** → no-regression FAIL |
| rest renderer_cpu_seconds | 0.44 | 0.89 | — |
| xctrace concurrent-marking worker self ms | 25 / 83（2 个 valid，range 25–83） | 30 / 34 / 67，中位 **34**（range 30–67） | 54→34 = −37%，但 range 重叠、baseline 仅 2 个 valid → 不得当降幅（instability） |

- xctrace：5s Time Profiler，`ThreadPoolForegroundWorker` 的 `ConcurrentMarking*`/`MarkingVisitor*` self 毫秒（Breakpad 符号化，`ConcurrentMarking::RunMajor` 等行可见）；Sweeper 仅作诊断，不进 30% 判据。baseline 11 次尝试仅 2 次见 marking（其余 marking=0 → measurement-validity failure）；candidate valid 3 次（cxc1 34 / cxc4 30 / cxc5 67），cxc2/cxc3 marking=0 invalid。
- char count 协变量：baseline 632 / 561 / 574，candidate 8502 / 610 / 388 → 差异大、未达 ≤10%，测量不稳；candidate 的另外 3 次（原 #3/#4/#5）因 assistant 在 30s 窗口之后才 finalize 记 validity failure，未用。
- **判定：not offered**。30% 门槛（xctrace concurrent-marking worker self time 降幅 ≥30% 且 total renderer CPU 不增）未通过：主指标噪声重叠不能算降幅；次要指标 candidate 中位 5.87 > baseline 4.25（+38.1%）直接违反 no-regression。`--renderer-gc-worker-cap` 仅保留为显式 build option；shipped default 仍为 upstream。
## 本地验证（0.3.0-rc.2，macOS 13.7.8 x86_64）

- CUA helper（`dsh-cua-native`、`dsh-app-cast-helper`）minOS 13.0，`codesign --verify --deep --strict` 通过；`dsh-cua-native --serve --runtime-key ... --startup-timeout-ms 2000` 正常输出 `ready` 并退出 0；
- 四个 Python wheel 内全部 Mach-O 均为 minOS 13.0（或更低），在应用自带 Python 3.12 中可 import 并执行 numpy/pandas/Pillow/lxml 基本操作；
- patch 后的 0.3.0-rc.2 app 副本：`verify.sh --target 13.5` 返回 0，required 二进制全部 <= 13.5，`codesign --verify --deep --strict` 通过；pnpm `11.28.5` 可启动；
- `dsh-cua-animator` 重建后 minOS 13.0。

## 限制与后续

- 发布包为 ad-hoc 签名；正式分发需要 Developer ID 签名与 notarization；
- `app.asar.unpacked` 中仍有可选第三方模块声明 minOS > 13.5（`sherpa-onnx.node` 15.0、`rg` 15.5、`node-pty` 15.5、`spawn-helper` 15.5、`node-addon-require-builtin` 15.0）。它们不影响 `verify.sh` 的 required 门槛，但用到这些可选功能时在 13 上可能失败；
- 上游后续 tag 若修改了 CUA helper 源码或 Python 包版本，`scripts/macos13/patch_upstream.py` 的锚点或重建脚本可能需要同步更新；workflow 在锚点缺失时会失败，不会发布错误产物；
- macOS 12 兼容工作是独立变更，见 [docs/MACOS12.md](MACOS12.md)（进行中／未验证，尚未发布）。