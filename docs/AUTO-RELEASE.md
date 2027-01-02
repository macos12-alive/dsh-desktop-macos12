# DSH Desktop 自动发布流程

```text
schedule / workflow_dispatch
        |
        v
check-upstream.sh
  - deepseek-harness releases[0] tag
  - origin/master commit
  - HEAD dsh-latest-macos-x64.dmg (ETag/Last-Modified/Content-Length)
        |
        +-- changed=false -> skip
        |
        +-- changed=true -> macos-15-intel
                              |
                              v
                     package-release.sh
                     download official DMG
                     read version/minOS/sha256
                              |
                              v
                artifact + GitHub Release
                tag: dsh-v<version>-x64
                asset: DSH-<version>-mac-x64.dmg
```

## 说明

- 官方 desktop x64 DMG 的 ETag/Last-Modified 是 desktop 版本触发的真相源；
- 上游 tag/main 变化也会触发检查；
- Release 发布的是官方 DMG，不做 Electron 降级；
- DSH 自带 Python 运行时（minOS 14.2/26.5），无法安全宣称 macOS12 兼容，详见 README 限制。

## macOS 13.5 兼容发布链

`track-upstream.yml` 检测到上游变化后，除了更新 `upstream.lock.json` 和 dispatch `build-source-tag.yml`，还会 dispatch `macos13-release.yml`：

```text
track-upstream.yml (cron / workflow_dispatch)
  check-upstream.sh -> changed=true
        |
        +-> build-source-tag.yml (exact upstream tag, unsigned; macOS 12.0+ x64 release name)
        +-> macos13-release.yml -f tag=<tag>
              |
              v
        macos-15-intel:
          checkout upstream tag
          python3 scripts/macos13/patch_upstream.py --source .
          pnpm install
          build_pillow_deps.sh (macOS 13.0 deps)
          build_python_wheels.py (numpy/pandas/Pillow/lxml, macosx_13_0_x86_64)
          build_cua_helper.py (dsh-cua-native + app-cast, minOS 13.0)
          pnpm run package:desktop:mac:x64:unsigned
          patch_app.py (wheels, helper, animator, pnpm reflink, LSMinimum=13.5, ad-hoc sign)
          verify.sh --target 13.5
          DMG + SHA256SUMS -> Release dsh-v<version>-macos13
```

- source-tag Release（`build-source-tag.yml`，tag 为 exact upstream tag）自 2027-01-02 起标题格式为 `DeepSeek Harness <version> (macOS 12.0+, x64)`（由 `inputs.tag` 去掉 `dsh-v` 前缀）；该标题是发布命名，不代表 macOS 12 兼容性验证已通过；
- 已有同名 release 且 `force!=true` 时直接跳过；
- GitHub Release 的 description 从上游对应 tag 的 Release notes 获取（`gh api repos/deepseek-ai/deepseek-harness/releases/tags/<tag> --jq .body`），release notes 为空时不发布；
- 补丁/源码变换应用或验证失败时 workflow 失败，不发布；
- `build-source-tag.yml` 的 ZIP 资产从生成的 DMG 中提取 `DeepSeek Harness.app` 后用 `ditto` 打包；早期版本的 `find source -name '*.zip' -size +100M` 曾误把 `.desktop-build/downloads` 里的 Electron runtime zip 当发布资产（rc.2/rc.3 已修正）。
- 详细设计与本地验证记录见 [MACOS13.md](MACOS13.md)。

## 已发布验证

- Release：https://github.com/macos12-alive/dsh-desktop-macos12/releases/tag/dsh-v0.2.1-rc.1-x64
- 资产：`DSH-0.2.1-rc.1-mac-x64.dmg`（289,480,824 bytes）
- SHA256：`932c56d1c8e99f6f9b03c5c0ba71fade20c018a34029668c37522ebcf1c2a122`
- 来源：官方 `download.deepseek.com` desktop x64 DMG（当前 x64 为 0.2.1-rc.1，上游 tag 为 dsh-v0.2.3-alpha.4，官方 x64 desktop 暂时落后）
- 该官方 desktop 的 `LSMinimumSystemVersion` 为 13.0；其内置 Python runtime 的若干 dylib minOS 更高，不能安全宣称 macOS12 兼容

## 已发布的 latest tag 源码构建

- 上游 tag：`dsh-v0.2.3-alpha.4`
- Release：https://github.com/macos12-alive/dsh-desktop-macos12/releases/tag/dsh-v0.2.3-alpha.4
- Asset：`DSH-dsh-v0.2.3-alpha.4-mac-x64.dmg`
- 大小：305,739,937 bytes
- 构建 run：https://github.com/macos12-alive/dsh-desktop-macos12/actions/runs/48737338488
- 说明：该版本由 upstream source tag + `package:desktop:mac:x64:unsigned` 构建；runner 上 LibreOffice smoke 超时，但 DMG 已产出并以 unsigned 形式发布，属于实验性构建，正式分发需 Developer ID 签名和 notarization。

## 已发布的 macOS 13.5 兼容构建

- 上游 tag：`dsh-v0.3.0-rc.2`
- Release：https://github.com/macos12-alive/dsh-desktop-macos12/releases/tag/dsh-v0.3.0-rc.2-macos13
- Asset：`DSH-0.3.0-rc.2-macos13-x64.dmg`（480,829,034 bytes，SHA256 `38581963cda6c7039a2105140668c412dbfbb39604547544613e94802bbe978c`）以及 `SHA256SUMS.txt`
- 构建 run：https://github.com/macos12-alive/dsh-desktop-macos12/actions/runs/49630489206
- 日志证据：`verify.sh --target 13.5` 输出 `OK: required binaries and plist within target`；helper / app-cast / animator 的 `check_minos.py` 均为 `macOS <= 13.0.0`；Pillow/animator/helper 均在 macOS 13 路径重建。
- 实际最低系统：macOS 13.5（内置 Node.js 24.22.3 官方二进制要求 macOS 13.5；CUA helper 本身为 13.0）。

### 0.3.0-rc.3

- 上游 tag：`dsh-v0.3.0-rc.3`
- Release：https://github.com/macos12-alive/dsh-desktop-macos12/releases/tag/dsh-v0.3.0-rc.3-macos13
- Asset：`DSH-0.3.0-rc.3-macos13-x64.dmg`（482,461,737 bytes，SHA256 `a65dbeccd77b74ff6abf8b51408a175f3c951a9ca495549be7aec1454ebaafd5`）以及 `SHA256SUMS.txt`
- 构建 run：https://github.com/macos12-alive/dsh-desktop-macos12/actions/runs/49962613093
- 说明：上游 rc.3 修改了 `CaptureSession.swift`、`WindowFeedback.swift` 等文件，导致旧静态补丁无法 `git apply`（run 49824390677 失败）。现改为 `scripts/macos13/patch_upstream.py` 的锚点式源码变换；本 run 的验证日志同样确认 required 二进制全部 <= 13.5，helper/app-cast/animator 均为 minOS 13.0。

### 源码 tag Release 的 ZIP 修复

- `dsh-v0.3.0-rc.2` / `dsh-v0.3.0-rc.3` 的 `DSH-dsh-v0.3.0-rc.x-mac-x64.zip` 此前错误地取自 `.desktop-build/downloads/electron-v44.11.5-darwin-x64.zip`（Electron runtime），不是应用本身；`build-source-tag.yml` 已改为从产物 DMG 中提取 `DeepSeek Harness.app` 后用 `ditto` 生成 ZIP。两个已发布 Release 的 ZIP 资产也已替换：
  - rc.3：404,791,034 bytes，SHA256 `570590990ce3fcdd6fc2a0a5e3dee7132aff7d49a19c650d5b1249e5deb4f2ba`
  - rc.2：404,698,832 bytes，SHA256 `a9b4923d85326ddb3876cd8a8fda5578ef3b17c3bf16ee30ccc5659dab64eddf`
