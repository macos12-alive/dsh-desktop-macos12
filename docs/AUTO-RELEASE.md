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
