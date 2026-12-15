#!/usr/bin/env python3
"""Build the Intel Computer Use helper application for macOS 13 from a patched upstream checkout.

The upstream desktop source build does not compile the Computer Use helper on macOS; the
helper normally comes from the separate signed `cua-helper` packaging job. This script
compiles the patched Swift package, builds its app-cast companion through upstream's
build.mjs, and hands both to upstream's build_app.publish so the bundle digest receipt,
Info.plist and ad-hoc signatures match what @deepseek-ai/dsh-cua-macos expects.
"""
from __future__ import annotations

import argparse
import importlib.util
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from check_minos import macho_min_os  # noqa: E402

TARGET = (13, 0, 0)


def swift_command() -> list[str]:
    # CI installs a selected toolchain through TOOLCHAINS; local runs can put swift 6.2 first on PATH.
    if os.environ.get("TOOLCHAINS") or shutil.which("swift") is None:
        return ["/usr/bin/xcrun", "swift"]
    return ["swift"]


def run(command: list[object], cwd: pathlib.Path | None = None) -> None:
    print("+", " ".join(str(part) for part in command), flush=True)
    subprocess.run([str(part) for part in command], cwd=str(cwd) if cwd else None, check=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream", required=True, type=pathlib.Path, help="patched deepseek-harness checkout")
    parser.add_argument("--out", required=True, type=pathlib.Path, help="destination darwin-x64 receipt directory")
    parser.add_argument("--scratch", type=pathlib.Path, help="SwiftPM scratch directory")
    args = parser.parse_args()

    upstream = args.upstream.resolve()
    native = upstream / "packages/computer-use/cua-macos/native"
    companion_source = upstream / "packages/computer-use/app-cast/native/build.mjs"
    if not native.is_dir() or not companion_source.is_file():
        raise SystemExit(f"upstream checkout does not contain the Computer Use packages: {upstream}")

    scratch = args.scratch or pathlib.Path(tempfile.mkdtemp(prefix="dsh-cua-build-"))
    scratch.mkdir(parents=True, exist_ok=True)

    version = subprocess.run([*swift_command(), "--version"], capture_output=True, text=True, check=True).stdout
    extra: list[str] = []
    if "Swift version 6.2" in version:
        # Swift 6.2 emits a debug-type round-trip assertion for this package in Swift 5 mode.
        extra = ["-Xswiftc", "-Xfrontend", "-Xswiftc", "-disable-round-trip-debug-types"]

    run([
        *swift_command(), "build", "--package-path", native, "--scratch-path", scratch,
        "--configuration", "release", "--product", "dsh-cua-native", "--arch", "x86_64", *extra,
    ])
    binary = scratch / "x86_64-apple-macosx/release/dsh-cua-native"
    if not binary.is_file():
        raise SystemExit(f"SwiftPM did not produce {binary}")

    appcast_dir = scratch / "appcast"
    appcast_dir.mkdir(parents=True, exist_ok=True)
    run([
        "node", companion_source, "--arch", "x64", "--output-directory", appcast_dir,
    ], cwd=upstream)
    companion = appcast_dir / "dsh-app-cast-helper"
    license_file = companion.with_suffix(".LICENSE")
    if not companion.is_file() or not license_file.is_file():
        raise SystemExit(f"app-cast build did not produce {companion} and its license")

    for path in (binary, companion):
        min_os = macho_min_os(path)
        if min_os is None or min_os > TARGET:
            raise SystemExit(f"{path} declares macOS {min_os}, expected <= {TARGET}")

    spec = importlib.util.spec_from_file_location("dsh_cua_build_app", native / "build_app.py")
    if spec is None or spec.loader is None:
        raise SystemExit("cannot load upstream build_app.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    output = args.out.resolve()
    shutil.rmtree(output, ignore_errors=True)
    executable = module.publish(binary, output, "-", native / "Info.plist", companion, "release", None)
    print(f"helper executable: {executable}")
    print(f"helper receipt directory: {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
