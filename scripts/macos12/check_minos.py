#!/usr/bin/env python3
"""Check the minimum macOS version declared by Mach-O files under a root.

Exit status is non-zero when any scanned Mach-O declares a minimum macOS version
higher than --target. Fat binaries are checked per architecture and the highest
declared minimum is used, matching scripts/repack/verify.sh.
"""
from __future__ import annotations

import argparse
import os
import struct
import sys
from pathlib import Path

MACHO_MAGICS = {
    b"\xce\xfa\xed\xfe": "<",
    b"\xcf\xfa\xed\xfe": "<",
    b"\xfe\xed\xfa\xce": ">",
    b"\xfe\xed\xfa\xcf": ">",
}
FAT_MAGICS = {
    b"\xca\xfe\xba\xbe": (">", False),
    b"\xbe\xba\xfe\xca": ("<", False),
    b"\xca\xfe\xba\xbf": (">", True),
    b"\xbf\xba\xfe\xca": ("<", True),
}


def _parse_thin(data: bytes, base: int) -> list[tuple[int, int, int]]:
    if len(data) - base < 28:
        return []
    if data[base:base + 4] not in MACHO_MAGICS:
        return []
    ncmds = struct.unpack_from("<I", data, base + 16)[0]
    offset = base + 32
    result: list[tuple[int, int, int]] = []
    for _ in range(min(ncmds, 4096)):
        if offset + 8 > len(data):
            break
        cmd, cmdsize = struct.unpack_from("<II", data, offset)
        if cmdsize < 8 or offset + cmdsize > len(data):
            break
        if cmd == 0x32 and cmdsize >= 16:  # LC_BUILD_VERSION
            value = struct.unpack_from("<I", data, offset + 12)[0]
            result.append((value >> 16, (value >> 8) & 0xFF, value & 0xFF))
        elif cmd == 0x24 and cmdsize >= 16:  # LC_VERSION_MIN_MACOSX
            value = struct.unpack_from("<I", data, offset + 12)[0]
            result.append((value >> 16, (value >> 8) & 0xFF, value & 0xFF))
        offset += cmdsize
    return result


def macho_min_os_bytes(data: bytes) -> tuple[int, int, int] | None:
    """Return the highest minimum macOS version declared by Mach-O bytes or None."""
    if len(data) < 8:
        return None
    magic = data[:4]
    if magic in MACHO_MAGICS:
        values = _parse_thin(data, 0)
        return max(values) if values else None
    if magic in FAT_MAGICS:
        endian, fat32 = FAT_MAGICS[magic]
        count = struct.unpack_from(endian + "I", data, 4)[0]
        offset = 8
        best: tuple[int, int, int] | None = None
        for _ in range(min(count, 32)):
            if fat32:
                if offset + 32 > len(data):
                    break
                _cpu, _sub, arch_offset, _size, _align = struct.unpack_from(endian + "IIIII", data, offset)
                offset += 32
            else:
                if offset + 20 > len(data):
                    break
                _cpu, _sub, arch_offset, _size, _align = struct.unpack_from(endian + "IIIII", data, offset)
                offset += 20
            values = _parse_thin(data, arch_offset)
            if values:
                candidate = max(values)
                if best is None or candidate > best:
                    best = candidate
        return best
    return None


def macho_min_os(path: Path) -> tuple[int, int, int] | None:
    try:
        return macho_min_os_bytes(path.read_bytes())
    except OSError:
        return None


def parse_version(text: str) -> tuple[int, int, int]:
    parts = [int(part) for part in text.split(".")[:3]]
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts)  # type: ignore[return-value]


def render(version: tuple[int, int, int]) -> str:
    return ".".join(str(part) for part in version)


def check_root(root: Path, target: tuple[int, int, int], show_ok: bool = False) -> list[tuple[Path, tuple[int, int, int] | None]]:
    violations: list[tuple[Path, tuple[int, int, int] | None]] = []
    files: list[Path] = []
    if root.is_file():
        files = [root]
    else:
        for dirpath, _dirs, names in os.walk(root):
            for name in names:
                path = Path(dirpath) / name
                if path.is_symlink():
                    continue
                files.append(path)
    for path in sorted(files):
        try:
            with path.open("rb") as handle:
                magic = handle.read(4)
        except OSError:
            continue
        if magic not in MACHO_MAGICS and magic not in FAT_MAGICS:
            continue
        version = macho_min_os(path)
        if version is None:
            continue
        if version > target:
            violations.append((path, version))
        elif show_ok:
            print(f"ok {path} {render(version)}")
    return violations


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--target", default="12.0")
    parser.add_argument("--show-ok", action="store_true")
    args = parser.parse_args()
    target = parse_version(args.target)
    violations = check_root(args.root, target, args.show_ok)
    if violations:
        print(f"VIOLATIONS: {len(violations)} Mach-O file(s) above macOS {render(target)}:", file=sys.stderr)
        for path, version in violations:
            print(f"  {path} {render(version) if version else 'unknown'}", file=sys.stderr)
        return 1
    print(f"OK: all Mach-O files under {args.root} declare macOS <= {render(target)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
