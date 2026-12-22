#!/usr/bin/env python3
"""Build the binary Python wheels pinned by upstream's primary-runtime lock for macOS 12 x86_64.

Upstream's locked PyPI wheels carry filename tags such as macosx_10_13_x86_64 but their
Mach-O files declare LC_VERSION_MIN_MACOSX 14.2/15.5/26.5 (numpy, pandas, Pillow, lxml).
This script rebuilds those four distributions from their PyPI source archives with
MACOSX_DEPLOYMENT_TARGET=12.0, bundles their third-party dylibs with delocate, and
refuses any wheel that still declares a minimum macOS above 12.0.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from check_minos import macho_min_os_bytes, render  # noqa: E402

PACKAGES = [("numpy", "numpy"), ("pandas", "pandas"), ("Pillow", "pillow"), ("lxml", "lxml")]
TARGET = (12, 0, 0)
USER_AGENT = "dsh-desktop-macos12-builder/1"


def run(command: list[object], env: dict[str, str] | None = None, cwd: pathlib.Path | None = None) -> None:
    print("+", " ".join(str(part) for part in command), flush=True)
    subprocess.run([str(part) for part in command], env=env, cwd=str(cwd) if cwd else None, check=True)


def sha256_of(path: pathlib.Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def fetch_json(url: str) -> dict:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=60) as response:
        return json.load(response)


def download(url: str, destination: pathlib.Path) -> None:
    print(f"download {url}", flush=True)
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=300) as response, destination.open("wb") as handle:
        shutil.copyfileobj(response, handle)


def wheel_min_os(wheel: pathlib.Path) -> list[tuple[str, tuple[int, int, int]]]:
    found: list[tuple[str, tuple[int, int, int]]] = []
    with zipfile.ZipFile(wheel) as archive:
        for name in archive.namelist():
            if not name.endswith((".so", ".dylib")):
                continue
            version = macho_min_os_bytes(archive.read(name))
            if version is not None:
                found.append((name, version))
    return found


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lock", required=True, type=pathlib.Path, help="upstream scripts/primary-runtime/lock.json")
    parser.add_argument("--out", required=True, type=pathlib.Path)
    parser.add_argument("--work", type=pathlib.Path)
    parser.add_argument("--python", default=sys.executable, help="x86_64 Python 3.12 interpreter used to build")
    parser.add_argument("--pillow-deps", type=pathlib.Path, help="prefix built by build_pillow_deps.sh")
    parser.add_argument("--only", action="append", default=[], help="restrict to these PyPI names")
    args = parser.parse_args()

    lock = json.loads(args.lock.read_text())
    versions = lock["pythonPackages"]
    work = (args.work or pathlib.Path(tempfile.mkdtemp(prefix="dsh-wheels-"))).resolve()
    work.mkdir(parents=True, exist_ok=True)
    args.out.mkdir(parents=True, exist_ok=True)

    base_env = os.environ.copy()
    base_env["MACOSX_DEPLOYMENT_TARGET"] = "12.0"
    base_env["ARCHFLAGS"] = "-arch x86_64"
    base_env["_PYTHON_HOST_PLATFORM"] = "macosx-12.0-x86_64"
    base_env.pop("PIP_NO_BINARY", None)

    for display, pypi_name in PACKAGES:
        if args.only and pypi_name not in {name.lower() for name in args.only}:
            continue
        version = str(versions[display])
        existing = sorted(args.out.glob(f"{pypi_name}-{version}-*.whl"))
        if len(existing) == 1:
            print(f"cached: {existing[0]}", flush=True)
            continue
        meta = fetch_json(f"https://pypi.org/pypi/{pypi_name}/{version}/json")
        candidates = [entry for entry in meta["urls"] if entry["packagetype"] == "sdist"]
        if not candidates:
            raise SystemExit(f"{pypi_name} {version}: no source distribution on PyPI")
        sdist = candidates[0]
        sdist_path = work / sdist["filename"]
        if not sdist_path.exists() or sha256_of(sdist_path) != sdist["digests"]["sha256"]:
            download(sdist["url"], sdist_path)
        if sha256_of(sdist_path) != sdist["digests"]["sha256"]:
            raise SystemExit(f"{sdist_path}: SHA-256 mismatch")

        env = base_env.copy()
        if pypi_name == "lxml":
            # lxml's STATIC_DEPS downloads prebuilt libxml2/libxslt from a host that is
            # unreliable on GitHub runners; the macOS SDK ships both libraries and headers,
            # so link lxml against the system copies (present on every macOS 12 system).
            env["XML2_CONFIG"] = "/usr/bin/xml2-config"
            env["XSLT_CONFIG"] = "/usr/bin/xslt-config"
        if pypi_name == "pillow" and args.pillow_deps:
            prefix = str(args.pillow_deps.resolve())
            for variable in ("JPEG_ROOT", "TIFF_ROOT", "WEBP_ROOT", "LCMS_ROOT", "FREETYPE_ROOT", "ZLIB_ROOT"):
                env[variable] = prefix
            # Pillow's setup.py adds Homebrew's prefix and asks pkg-config when brew exists.
            # Hide both so only our macOS 12 dependencies are discovered.
            empty_prefix = work / "empty-prefix"
            empty_prefix.mkdir(exist_ok=True)
            shim = work / "shim"
            shim.mkdir(exist_ok=True)
            brew = shim / "brew"
            brew.write_text(f"#!/bin/sh\necho '{empty_prefix}'\n")
            brew.chmod(0o755)
            env["PKG_CONFIG"] = "/usr/bin/false"
            env["PATH"] = f"{shim}:{env['PATH']}"

        raw_dir = work / "raw" / pypi_name
        shutil.rmtree(raw_dir, ignore_errors=True)
        raw_dir.mkdir(parents=True)
        config_settings: list[str] = []
        if pypi_name == "pillow":
            # Only the feature set we build under --pillow-deps is allowed; otherwise
            # Pillow auto-detects unrelated Homebrew libraries on the runner.
            for feature in ("avif", "xcb", "raqm", "jpeg2000", "imagequant"):
                config_settings.extend(["-C", f"{feature}=disable"])
        run([args.python, "-m", "pip", "wheel", "--no-deps", *config_settings,
             "--wheel-dir", raw_dir, sdist_path], env=env, cwd=work)
        built = sorted(raw_dir.glob(f"{pypi_name}-{version}-*.whl"))
        if len(built) != 1:
            raise SystemExit(f"{pypi_name} {version}: expected one built wheel, found {[p.name for p in built]}")

        deloc_dir = work / "delocated" / pypi_name
        shutil.rmtree(deloc_dir, ignore_errors=True)
        deloc_dir.mkdir(parents=True)
        run([
            args.python, "-m", "delocate.cmd.delocate_wheel", "--require-archs", "x86_64",
            "-w", deloc_dir, built[0],
        ], env=base_env, cwd=work)
        final = sorted(deloc_dir.glob(f"{pypi_name}-{version}-*.whl"))
        if len(final) != 1:
            raise SystemExit(f"{pypi_name} {version}: delocate did not produce a wheel")

        binaries = wheel_min_os(final[0])
        if not binaries:
            raise SystemExit(f"{final[0].name}: no Mach-O files found")
        highest = max(version for _name, version in binaries)
        if highest > TARGET:
            offenders = [name for name, version in binaries if version > TARGET]
            raise SystemExit(f"{final[0].name}: Mach-O minOS {render(highest)} above {render(TARGET)}: {offenders[:5]}")

        destination = args.out / final[0].name
        shutil.copy2(final[0], destination)
        print(f"wheel: {destination} ({len(binaries)} Mach-O files, max minOS {render(highest)})", flush=True)

    print("all requested wheels are macOS 12.0 compatible")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())