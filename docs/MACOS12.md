# macOS 12 (Monterey) 兼容性 spike 记录

> 状态：进行中（2026-12-22），Electron 43.9.1 x64 换壳 spike。
> 本文件是 `dsh-desktop-macos12-electron43` 的实测记录；未通过的 gate 不得写成兼容结论。

## 环境

- Host: MacBookPro13,2, Intel i5-6267U, Intel Iris Graphics 550, x86_64, macOS 13.7.8 (没有 macOS 12 真机)。
- Source: `/Applications/DeepSeek Harness.app` (0.3.0-rc.4 macOS13 build; Electron 44.11.5; LSMinimumSystemVersion 13.5)。
- Runtime: `~/.maclator/repack-runtimes/43.9.1/Electron.app`，来自 `electron-v43.9.1-darwin-x64.zip` (128,108,928 B, sha256 87a3db70e9ee9d470b1dff87a8cd4c920e12f20d39ce64b992168d019bce2d7c)。
  - 官方 URL: https://github.com/electron/electron/releases/download/v43.9.1/electron-v43.9.1-darwin-x64.zip
  - 实测 `LC_BUILD_VERSION minos 12.0` (Electron Framework / main); Electron 43.9.1, Node 24.23.0, NODE_MODULE_VERSION 148。
- 当前 0.3.0-rc.4 macOS13 build 的 `scripts/repack/verify.sh --target 12`: rc=1, required 115 / optional 21 / unknown 0; required 里 104 个 minOS > 12.0 (Python 88, Electron 14, node 24.22.3 13.5, link-entry 13.0 等)。另有 8 个 optional >12.0 (CUA helper/animator/app-cast 13.0; node-pty 15.5, sherpa-onnx 15.0, rg 15.5 等)。

## 1.1 只读 plan — GO

```
python3 scripts/electron-repack/electron_repack.py plan '/Applications/DeepSeek Harness.app' \
  --runtime ~/.maclator/repack-runtimes/43.9.1/Electron.app --target-macos 12 --readiness dsh
```

结果: `status GO`, `verdict REPACKABLE`, `accepted true`, `gate.hard_blockers []`, `gate.soft_blockers []`,
`gate.launch_ready true`, `blockers []`。预期差异: electron_version 44.11.5→43.9.1, node_abi 149→148,
bundle_id com.deepseek.harness→com.github.Electron (downgrade 允许，build_bundle_identity 会写回)。原始 JSON: /tmp/dsh-plan12-r1.json。

## 1.2 entitlement_changes 的 InvalidFileException — 已解释，不是 blocker

4 个 source helper: `codesign -d --entitlements - --xml <helper>` rc=0 但 **stdout 0 字节**（这些 ad-hoc
重签的 helper 没有 entitlements）→ `read_entitlements()` 把 `b""` 交给 `plistlib.loads()` 抛
`InvalidFileException: Invalid file`。runtime 的 Electron helper 是 rc=1（未签名）。
=> `comparable=false` 是证据缺口，没有 entitlement 可保留/比较（blocker=None）。不是 hard blocker。
4 helper: GPU / Plugin / Renderer / 主 Helper。（复现见 2026-12-22 会话 /tmp/ent.*）

## 1.3 Electron 44-only API audit

- Electron 44.11.5 → 43.9.1 `electron.d.ts` 顶层 export 差集 12 个 44-only 名字：AppShimHost, ClipboardBookmark,
  ClipboardItem, Dark, HighlightColorsOptions, Light, Match, ProtocolRoute, ProtocolSource, Source,
  StartAppShimServerOptions, WindowStatePersistence。
- DSH `/tmp/rc3-src/src/apps/desktop` 源码未引用这些名字。
- `sharedTexture` 在 43.9.1 docs 存在（https://raw.githubusercontent.com/electron/electron/v43.9.1/docs/api/shared-texture.md）。
- 注意：这是 export-name 级初筛，不是 method 级完整比对 → 仍需真实 launch smoke。

## 1.4 43.9.1 换壳 + readiness — BLOCKED（未通过）

```
python3 scripts/electron-repack/electron_repack.py run '/Applications/DeepSeek Harness.app' \
  --runtime ~/.maclator/repack-runtimes/43.9.1/Electron.app --out /tmp/dsh-macos12-spike \
  --target-macos 12 --readiness dsh --signing ad-hoc
```

- 管道 build 成功：GO, output `/tmp/dsh-macos12-spike`, repack_work_performed true, 519 copied, no blockers;
  output Info.plist CFBundleIdentifier = com.deepseek.harness (identity stage OK)。
- 但 readiness probe: `final_status BLOCKED`, exit 2, `dsh_readiness_marker_not_observed`,
  probe launched true → `exited_before_ready true`, exit_code 0, elapsed 2.431s, `marker_found false`,
  stdout/stderr 0 bytes (timeout 8s)。
- 注意：`electron-repack build` 不跑 readiness probe；只有 `run --out` 走 `build_dsh_readiness_stage`（已把 artifact 的
  command 改为 `run`）。
- 怀疑与 current DSH 的 single-instance lock: `claimDesktopSingleInstance()` → `requestSingleInstanceLock()` false →
  `app.quit()` → exit 0。宿主正跑着 `/Applications/DeepSeek Harness.app` (pid 67809)，
  `~/Library/Application Support/@deepseek-ai/dsh-desktop/SingletonLock -> xLight-mbp.local-67809`。
  试过把 3 个 Singleton* symlink (`-L`) 移走后 rerun: 仍 exit 0 ~2s、無 diag（`DSH_DESKTOP_DIAGNOSTIC_FILE` 無文件）。
  把 output copy 成 `/tmp/dsh-macos12-spike2.app` 一次 probe: alive_at_end true, timed_out true (8s)；
  再一次 (30s) exit 4.329s exit_code 0。→ 成因未完全確認，readiness 未证明。
- **1.5 go/no-go: 未定（pending）。** 依 task 条件 GO 需 1.1–1.4 全过; 1.4 未过 → 不能记 GO，也不能当 app 本身 no-go。

## 1.6 runtime provenance

- zip: electron-v43.9.1-darwin-x64.zip, 128,108,928 B,
  sha256 `87a3db70e9ee9d470b1dff87a8cd4c920e12f20d39ce64b992168d019bce2d7c`
- URL: https://github.com/electron/electron/releases/download/v43.9.1/electron-v43.9.1-darwin-x64.zip
- 本地 cache `~/.maclator/repack-runtimes/43.9.1/Electron.app` 只是 cache 不是 lock。

## 尚未做

- 1.4 的 readiness 再验证 / 1.5 go-no-go（当前 BLOCKED）。
- group 2–4（runtime 12.0 重编、macOS12 workflow、docs）未开始。


## macOS 12 构建 / 发布路径（脚手架，未验证）

- 新 `scripts/macos12/`：macOS 13 构建链的 12.0 target 变体（build_pillow_deps.sh、build_python_wheels.py、
  build_cua_helper.py、patch_upstream.py、patch_app.py）。默认 deployment target / Swift platform 已是 12.0；
  `patch_app.py --minimum-macos 12.0` 设置 LSMinimumSystemVersion。
- 新 `.github/workflows/macos12-release.yml`（workflow_dispatch，独立 tag `dsh-v<version>-macos12`、asset
  `DSH-<version>-macos12-x64.dmg`）；不改 `macos13-release.yml`，不替换 shipped default。
- 状态：**experimental / not verified**。没有 macOS 12 真机结果，readiness 探针因当前宿主限制 1.4 未通过；
  不得声称 macOS 12 兼容。
- 当前 `/tmp/dsh-macos12-spike` 的 Contents/Resources **没有 app-update.yml**（macOS13 build 也没有）→
  update-coordinator 的 enabled() 需 existsSync 该文件才 true：updater stays disabled，macOS12 output 不得添加 update feed。
- 未完成：group 2 的真 rebuild（Python 88、Node 24.22.3、CUA helper/animator、link-entry）与 verify --target 12。

## GitHub Actions 实测（2026-12-22, run 50988128373, publish=false）

- **2.1 Python 88 .so → 12.0：通过**（Build macOS 12 Python wheels 成功，已 cache）。
  numpy 2.3.5 (19 Mach-O, max minOS 12.0.0), pandas 3.0.1 (45, 12.0.0), Pillow 12.3.0 (16, 12.0.0),
  lxml 6.1.3 (7, 12.0.0)；脚本自带的 minOS≤12 断言全部通过。
- **2.3 CUA helper → 12.0：失败**。Swift 6.2.1 在 .macOS(.v12) 下报 552 个 availability 错误：
  ContinuousClock / Duration / Task.sleep(for:) 等是 macOS 13+ API，遍布 CuaNative 17 个文件
  （AXAccess、WindowShow、RequestScheduler、AXHover、ClipboardPaste、Runtime 等）。
  另有 SCStreamConfiguration / SCShareableContent / SCContentFilter 是 macOS 12.3+，需要 availability guard。
  因此 helper/animator/app-cast 尚未有 12.0 产物；它们当前属于 verify 的 optional 类别。
- 后续：Node 24.22.3 与 link-entry 仍未重编（2.2/2.4），`verify.sh --target 12.0` 尚未到。


## CI 第 6 轮（run 51028525954）：CUA helper 过，verify 给出精确缺口

- **ClockCompat 移植成功**：CUA native + animator + app-cast 三个 Swift target 在 `.macOS(.v12)` 下由 Swift 6.2.1 真编译通过（commit fe82f6b）。
  路径：module-local `ClockCompat.swift` 遮蔽 stdlib 的 macOS 13 `ContinuousClock/Duration/Task.sleep(for:)`；
  ScreenCaptureKit（12.3+）在 cua-macos 加 `guard #available(12.3)` 走 CGWindowList 回退，在 app-cast 用 `@available(12.3)` + 运行时 guard；
  `MainActor.assumeIsolated`、`capturesAudio`、`screenRect`、`SCStreamErrorDomain` 均加 availability 处理。
- **Build unsigned x64 desktop / Apply macOS 12 application patches 通过**；`LSMinimumSystemVersion = 12.0`。
- **Verify --target 12.0 失败**，required 115 的分布：88 个 Python .so = **12.0.0 ✓**，11 个 10.15 ✓，
  **16 个 > 12.0**：
  - 15 个 Electron 44 壳（13.0）：`Contents/MacOS/DeepSeek Harness`、Electron Framework、libvk_swiftshader/libffmpeg、
    app_shim_loader、chrome_crashpad_handler、ReactiveObjC、Squirrel+ShipIt、Mantle、4 个 Helper —— 由 electron-repack 换 43.9.1 壳解决（1.4/3.2）。
  - `runtime/primary-runtime/dependencies/node/bin/node`（**13.5**）与 `runtime/cli/link-entry`（**13.0**）—— 2.2/2.4 仍需重编。
- optional >12.0：node-pty/rg/sherpa-onnx 15.x（7 个）、11.0.0（8 个）等，不在 required 闸内。


## 2026-12-24：三条 workflow 共同的新阻塞（与 macOS 12 改动无关）

- schedule 的 `Track upstream` 把 lock 推进到 `dsh-v0.3.0-rc.5`（6d6c584）再到 `dsh-v0.4.0-alpha.1`（7d0d7c2）。
- 12/24 `macos13-release`、`build-source-tag`、`macos12-release` 的 build 全部在 `Collect … DMG` 报 `no dmg produced`。
- 真正的失败在上一步 `Build unsigned x64 desktop`（`continue-on-error: true` 把它吞掉了）：上游 `prepare:dsh` 的
  `smoke-runtime.ts` 对 docx/xlsx/pptx 做真实 LibreOffice 转换，`xlsx Office operations failed: OfficeKitError: LibreOffice conversion timed out.`
  （`@deepseek-ai/libreoffice-kit` 内部超时，无 env 开关；smoke 侧 fetch 超时 120s/240s）。
- 判定：**runner 环境波动**而非代码问题——rc.5 与 alpha.1 的 `smoke-runtime.ts` 完全相同；同一脚本 12/23 rc.5 成功
  （dsh-cua-animator 构建 57.7s），12/24 两次失败时 animator 构建 110.9s/28.8s，`macos-15-intel` runner 当天明显更慢。
- 处置：重跑即可；若持续超时，再考虑在 build 步骤前给 runner 预热/或在 workflow 里重试 `package:desktop:mac:x64:unsigned`。
- 注意：macOS 12 的 `verify --target 12.0` 结论（16 个 required > 12.0：15 个 Electron 44 壳 + node 13.5 + link-entry 13.0）不受此影响。


## 2026-12-25：重跑验证 + 重试落地

- 三条 workflow 的 `Build unsigned x64 desktop` 加了一次自动重试并打印 packaging evidence（commit b66e51b）。
- 重跑结果：`macos13-release`（run 51621451394）与 `build-source-tag`（51621459515）**success**——证实 12/24 的失败是 runner 侧 LibreOffice smoke 超时波动。
- `macos12-release`（51621468128）：build 过（重试触发 1 次后成功），停在 `Verify --target 12.0`，
  清单与 rc.4 时**完全一致**：required 115 = 88×12.0（Python ✓）+ 11×10.15 ✓ + **16 个 > 12.0**
  （15 个 Electron 44 壳 @13.0、node 24.22.3 @13.5、link-entry @13.0）。

## 2026-12-27：GitHub Release description 改用上游 notes

- `build-source-tag.yml` / `macos13-release.yml` / `macos12-release.yml` 三处 `Publish GitHub Release` 的
  description 改为从上游 Release 取更新内容：新增 `Write release description from upstream release notes` step，
  用 `gh api repos/deepseek-ai/deepseek-harness/releases/tags/<tag> --jq .body` 取上游 Release 正文后写入
  `dist/release-body.md`（附本仓库的兼容性/构建说明），经 `body_path` 发布；`generate_release_notes` 已移除。
- 与 DMG 内 `README-<version>.md` 同一来源：release notes 为空时构建失败，不发布。

## 2026-12-27 晚：dsh-v0.4.0-rc.1 的两次失败与 hdiutil Resource busy

- `Track upstream` 把 lock 推到 `dsh-v0.4.0-rc.1`（82955d3）并 dispatch `build-source-tag` / `macos13-release`；
  10:41 UTC 两个 run 都在 `Build unsigned x64 desktop` 的 LibreOffice smoke 超时（`xlsx Office operations failed:
  OfficeKitError: LibreOffice conversion timed out.`），重试一次后仍失败（与 12-24 一样是 runner 慢：animator 构建 102s/87s，正常 35s）。
- 21:08 CST 重跑：`build-source-tag` success；`macos13-release` 的 smoke 通过，但最后 `Package DMG` 的
  `hdiutil create` 报 `hdiutil: create failed - Resource busy`（GitHub runner 上的已知瞬时错误）。
- 修复：macos13-release / macos12-release 的 `Package DMG` step 中 `hdiutil create` 改为最多 5 次、仅对
  `Resource busy` 的退避重试（5/10/15/20s），其他错误立即失败；同时清理半成品 .dmg 和临时日志。

## 2027-01-02：source-tag Release 标题改名（仅命名）

- 按所有者要求，把 `dsh-v0.4.1-alpha.2` 的 Release 标题从 `DeepSeek Harness dsh-v0.4.1-alpha.2 (macOS x64, unsigned build)` 改为 `DeepSeek Harness 0.4.1-alpha.2 (macOS 12.0+, x64)`。
- `build-source-tag.yml` 的 Release 标题同步改为 `DeepSeek Harness <version> (macOS 12.0+, x64)`（从 inputs.tag 去掉 `dsh-v` 前缀），workflow 名也标注 macOS 12.0+ x64；同时修正 `files: dist/*` 会把 `release-body.md` 当 asset 上传的问题（改为 `dist/*.dmg` + `dist/*.zip`）。
- **注意**：这只是发布命名，不是 macOS 12 兼容性结论；构建内容未变，`LSMinimumSystemVersion` 仍为 13.0，`verify --target 12.0` 的 16 个 required 超标仍未解决。
