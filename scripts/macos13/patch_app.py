#!/usr/bin/env python3
"""Apply the macOS 13 compatibility payloads to an unsigned DeepSeek Harness.app.

- replaces the four upstream Python binary wheels that declare minOS > 13
  with locally rebuilt macOS 13 wheels (same pinned versions)
- installs the rebuilt macOS 13 Computer Use helper into app.asar.unpacked
- routes pnpm's reflink path through Node's POSIX clone on macOS instead of
  the separate native addon whose binary declares minOS 14.2
- raises LSMinimumSystemVersion to the release minimum (Node 24 requires 13.5)
- ad-hoc re-signs the whole application
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import plistlib
import shutil
import subprocess
import sys
import tempfile
import zipfile

SITE_GLOB = "Contents/Resources/runtime/primary-runtime/dependencies/python/lib/python3.*/site-packages"
PNPM_WORKER = "Contents/Resources/runtime/primary-runtime/dependencies/pnpm/dist/worker.js"
PNPM_REFLINK = "Contents/Resources/runtime/primary-runtime/dependencies/pnpm/dist/node_modules/@reflink/reflink-darwin-x64"
UNPACKED = "Contents/Resources/app.asar.unpacked"
CUA_HELPER_DEST = UNPACKED + "/dsh/node_modules/@deepseek-ai/dsh-cua-macos/native/bin/darwin-x64"
ANIMATOR_DEST = UNPACKED + "/dsh/node_modules/@deepseek-ai/dsh-cua-animations/native/bin/darwin-x64"

WHEEL_VERSIONS = {"numpy": "numpy", "pandas": "pandas", "pillow": "Pillow", "lxml": "lxml"}


def run(command: list[object], cwd: pathlib.Path | None = None) -> None:
    print("+", " ".join(str(part) for part in command), flush=True)
    subprocess.run([str(part) for part in command], cwd=str(cwd) if cwd else None, check=True)


def install_wheel(site: pathlib.Path, wheel: pathlib.Path) -> None:
    pypi_name = wheel.name.split("-", 1)[0].lower()
    with zipfile.ZipFile(wheel) as archive:
        names = archive.namelist()
        tops = {name.split("/", 1)[0] for name in names if name}
        package_tops = {top for top in tops if not top.endswith(".dist-info")}
        for top in package_tops:
            target = site / top
            if target.is_dir() and not target.is_symlink():
                shutil.rmtree(target)
            elif target.exists() or target.is_symlink():
                target.unlink()
        for entry in list(site.iterdir()):
            if not entry.name.endswith(".dist-info"):
                continue
            base = entry.name[: -len(".dist-info")].split("-", 1)[0].lower().replace("_", "-")
            if base == pypi_name:
                if entry.is_dir() and not entry.is_symlink():
                    shutil.rmtree(entry)
                else:
                    entry.unlink()
        for info in archive.infolist():
            destination = site / info.filename
            if info.is_dir():
                destination.mkdir(parents=True, exist_ok=True)
                continue
            destination.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(info) as source, destination.open("wb") as output:
                shutil.copyfileobj(source, output)
            mode = (info.external_attr >> 16) & 0o777
            if mode:
                os.chmod(destination, mode)
    print(f"installed wheel {wheel.name}")


def patch_pnpm_reflink(app: pathlib.Path) -> None:
    worker = app / PNPM_WORKER
    if not worker.is_file():
        raise SystemExit(f"pnpm worker.js not found: {worker}")
    text = worker.read_text()
    old = 'if (process.platform === "darwin" || process.platform === "win32") {'
    new = 'if (process.platform === "win32") {'
    if old in text:
        worker.write_text(text.replace(old, new, 1))
    elif new not in text:
        raise SystemExit("pnpm worker.js does not contain the expected reflink platform check")
    reflink = app / PNPM_REFLINK
    if reflink.exists():
        shutil.rmtree(reflink)
    print("patched pnpm reflink fallback for macOS")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--app", required=True, type=pathlib.Path)
    parser.add_argument("--helper-bin", required=True, type=pathlib.Path, help="built native/bin/darwin-x64 directory")
    parser.add_argument("--wheels", required=True, type=pathlib.Path, help="directory with the four rebuilt wheels")
    parser.add_argument("--animator-dir", type=pathlib.Path, help="optional directory with rebuilt animator files")
    parser.add_argument("--minimum-macos", default="13.5")
    parser.add_argument("--no-sign", action="store_true")
    args = parser.parse_args()

    app = args.app.resolve()
    if not (app / "Contents/Info.plist").is_file():
        raise SystemExit(f"not an app bundle: {app}")

    site_matches = list(app.glob(SITE_GLOB))
    if len(site_matches) != 1:
        raise SystemExit(f"cannot identify Python site-packages under {app}: {site_matches}")
    site = site_matches[0]

    runtime = json.loads((app / "Contents/Resources/runtime/primary-runtime/runtime.json").read_text())
    packages = runtime.get("pythonPackages", {})
    wheels = sorted(p for p in args.wheels.glob("*.whl") if p.is_file())
    expected = {}
    for package in ("numpy", "pandas", "Pillow", "lxml"):
        version = packages.get(package)
        if version is None:
            raise SystemExit(f"runtime.json does not pin {package}")
        expected[package.lower()] = (package, str(version))
    seen: set[str] = set()
    for wheel in wheels:
        name = wheel.name.split("-", 1)[0].lower()
        if name not in expected:
            print(f"skipping unrelated wheel {wheel.name}")
            continue
        package, version = expected[name]
        if not wheel.name.startswith(f"{name}-{version}-"):
            raise SystemExit(f"{wheel.name}: expected {package} {version}")
        install_wheel(site, wheel)
        seen.add(name)
    missing = sorted(set(expected) - seen)
    if missing:
        raise SystemExit(f"missing rebuilt wheels for: {missing}")

    helper_source = args.helper_bin.resolve()
    if not (helper_source / "current.json").is_file():
        raise SystemExit(f"helper receipt missing: {helper_source}/current.json")
    helper_dest = app / CUA_HELPER_DEST
    shutil.rmtree(helper_dest, ignore_errors=True)
    helper_dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(helper_source, helper_dest)
    print(f"installed Computer Use helper into {helper_dest}")

    if args.animator_dir:
        animator_source = args.animator_dir.resolve()
        animator_dest = app / ANIMATOR_DEST
        animator_dest.mkdir(parents=True, exist_ok=True)
        for name in ("dsh-cua-animator", "dsh-cua-animator.json", "WindowBorder.metal"):
            source = animator_source / name
            if not source.is_file():
                raise SystemExit(f"animator payload missing: {source}")
            shutil.copy2(source, animator_dest / name)
        print(f"installed Computer Use animator into {animator_dest}")

    patch_pnpm_reflink(app)

    plist_path = app / "Contents/Info.plist"
    plist = plistlib.loads(plist_path.read_bytes())
    plist["LSMinimumSystemVersion"] = args.minimum_macos
    plist_path.write_bytes(plistlib.dumps(plist))
    print(f"LSMinimumSystemVersion = {args.minimum_macos}")

    if not args.no_sign:
        run(["/usr/bin/codesign", "--force", "--deep", "--sign", "-", app])
        run(["/usr/bin/codesign", "--verify", "--deep", "--strict", app])
    print("patched", app)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
