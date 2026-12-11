# DSH 自动发布流程

`dsh-desktop-macos12` 通过 GitHub Actions 跟踪上游并发布 desktop Release。

```text
每天 schedule / workflow_dispatch
          |
          v
check-upstream.sh
  - GitHub releases[0] (DSH tag)
  - GitHub commits/master
  - HEAD dsh-latest-macos-x64.dmg (ETag/Last-Modified)
          |
          +-- changed=false -> skip
          |
          +-- changed=true -> macos-15-intel build
                                  |
                                  v
                         repack-release.sh
                         (E43.9.1 x64 + DSH x64 DMG)
                                  |
                                  v
                    artifact + GitHub Release
                    tag: dsh-v<version>-macos12
```

## 版本与触发

- 上游 GitHub release tag：`deepseek-ai/deepseek-harness` 的 `releases[0]`；
- 上游源码：`master` commit；
- desktop 二进制：`download.deepseek.com/desktop/dsh-latest-macos-x64.dmg` 的 ETag / Last-Modified / Content-Length；
- 三者任一变化即触发构建（desktop x64 可能滞后于上游 tag，但 ETag 变化会触发）。

## 手动构建

GitHub Actions: `.github/workflows/repack-release.yml` -> Run workflow。

本地：

```sh
./scripts/repack-release.sh
```

## Release 规则

| 项 | 值 |
|---|---|
| tag | `dsh-v<app version>-macos12` |
| asset | `DSH-<app version>-macos12-x64.zip` |
| runtime | Electron 43.9.1 x64 |
| minOS | 12.0 |

## 验证

```sh
scripts/repack/verify.sh "dist/DeepSeek Harness.app" --target 12
```

日志应包含 `stage all: OK`、`required binaries ... unknown: 0`、`plist.LSMinimumSystemVersion = 12.0`。
