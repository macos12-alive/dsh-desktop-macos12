#!/usr/bin/env python3
"""Synthesize scroll-wheel events with CGEvent for the scroll measurement scenario.

Usage:
    scroll_driver.py <ticks> [--interval-ms 16] [--x X --y Y] [--dry-run]

Posts <ticks> CGEvent scroll-wheel events (line units, delta -1 = scroll down) at the
current pointer position, or after warping to (X, Y) when given. The window must be
frontmost; this helper only emits the events. It needs Accessibility permission and a
logged-in graphical session, so it is an on-machine helper and never runs in CI.
Do not use System Events element enumeration for this: Electron builds its
accessibility tree on demand, so System Events sees only the window shell.
"""
from __future__ import annotations

import argparse
import ctypes
import ctypes.util
import time


class CGPoint(ctypes.Structure):
    _fields_ = [("x", ctypes.c_double), ("y", ctypes.c_double)]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("ticks", type=int, help="number of scroll-wheel events to post")
    ap.add_argument("--interval-ms", type=int, default=16, help="delay between events (default 16 ms)")
    ap.add_argument("--delta", type=int, default=-1, help="wheel1 delta per event; -1 = scroll down, +1 = scroll up")
    ap.add_argument("--x", type=int, default=None, help="warp the pointer to this x first")
    ap.add_argument("--y", type=int, default=None, help="warp the pointer to this y first")
    ap.add_argument("--dry-run", action="store_true", help="build the event but do not post it")
    args = ap.parse_args()
    if args.ticks < 1:
        raise SystemExit("ticks must be >= 1")

    lib = ctypes.CDLL(ctypes.util.find_library("CoreGraphics"))
    lib.CGEventCreateScrollWheelEvent.restype = ctypes.c_void_p
    lib.CGEventCreateScrollWheelEvent.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_int32]
    lib.CGEventPost.argtypes = [ctypes.c_uint32, ctypes.c_void_p]
    lib.CGEventGetIntegerValueField.restype = ctypes.c_int64
    lib.CGEventGetIntegerValueField.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    lib.CFRelease.argtypes = [ctypes.c_void_p]
    lib.CGWarpMouseCursorPosition.argtypes = [CGPoint]
    lib.CGWarpMouseCursorPosition.restype = ctypes.c_int32

    if args.x is not None and args.y is not None:
        lib.CGWarpMouseCursorPosition(CGPoint(args.x, args.y))

    posted = 0
    for i in range(args.ticks):
        ev = lib.CGEventCreateScrollWheelEvent(None, 1, 1, args.delta)  # unit=line, wheel1 from --delta
        if not ev:
            raise SystemExit("CGEventCreateScrollWheelEvent returned NULL")
        if i == 0:
            # Show what the event carries (kCGScrollWheelEventDeltaAxis1 = 11).
            print("scroll_delta_axis1: %d" % lib.CGEventGetIntegerValueField(ev, 11))
        if not args.dry_run:
            lib.CGEventPost(0, ev)  # kCGHIDEventTap
        lib.CFRelease(ev)
        posted += 1
        if i + 1 < args.ticks:
            time.sleep(args.interval_ms / 1000.0)

    print("posted: %d scroll events (unit=line, delta=%d, interval_ms=%d, dry_run=%s)" % (posted, args.delta, args.interval_ms, args.dry_run))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
