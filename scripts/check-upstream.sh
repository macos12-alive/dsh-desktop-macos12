#!/bin/bash
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
REPO=${UPSTREAM_REPO:-deepseek-ai/deepseek-harness}
BRANCH=${UPSTREAM_BRANCH:-master}
DESKTOP_URL=${DSH_DESKTOP_URL:-https://download.deepseek.com/desktop/dsh-latest-macos-x64.dmg}
LOCK="$ROOT/upstream.lock.json"
TMP=$(mktemp -d "${TMPDIR:-/tmp}/dsh-upstream.XXXXXX")
trap 'rm -rf "$TMP"' EXIT
auth=(-H 'Accept: application/vnd.github+json')
if [ -n "${GITHUB_TOKEN:-}" ]; then auth+=(-H "Authorization: Bearer $GITHUB_TOKEN"); fi
# latest release is intentionally queried as list[0]: DSH currently publishes prereleases only
curl -fsSL "${auth[@]}" "https://api.github.com/repos/${REPO}/releases?per_page=1" -o "$TMP/release.json"
curl -fsSL "${auth[@]}" "https://api.github.com/repos/${REPO}/commits/${BRANCH}" -o "$TMP/commit.json"
curl -fsSIL --max-time 30 "$DESKTOP_URL" -o "$TMP/desktop.headers"
out=$(python3 - "$TMP/release.json" "$TMP/commit.json" "$TMP/desktop.headers" "$LOCK" <<'PY'
import json, re, sys
rel=json.load(open(sys.argv[1]))
commit=json.load(open(sys.argv[2]))
headers=open(sys.argv[3],errors='replace').read()
lock=json.load(open(sys.argv[4]))
first=rel[0] if isinstance(rel,list) and rel else {}
tag=first.get('tag_name','')
commit_sha=commit.get('sha','')
etag=''
m=re.search(r'^etag:\s*"?([^"\r\n]+)',headers,re.I|re.M)
if m: etag=m.group(1).strip()
lm=''
m=re.search(r'^last-modified:\s*(.+)$',headers,re.I|re.M)
if m: lm=m.group(1).strip()
changed = tag != lock.get('latest_tag') or commit_sha != lock.get('tag_commit') or (etag and etag != lock.get('desktop_etag'))
print(f'tag={tag}')
print(f'version={tag.replace("dsh-v","")}')
print(f'commit={commit_sha}')
print(f'desktop_etag={etag}')
print(f'desktop_last_modified={lm}')
print(f'desktop_version={lock.get("desktop_version","")}')
print(f'changed={str(changed).lower()}')
PY
)
echo "$out"
if [ -n "${GITHUB_OUTPUT:-}" ]; then printf '%s\n' "$out" >> "$GITHUB_OUTPUT"; fi
