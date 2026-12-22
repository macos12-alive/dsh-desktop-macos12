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
