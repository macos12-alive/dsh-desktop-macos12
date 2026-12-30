#!/usr/bin/env python3
"""dsh-desktop-ui-animation-cost: throttle and pause the desktop's decorative infinite CSS animations.

Applied at build time by patch_upstream.py (--ui-animation throttle,pause).

throttle: the sidebar "ongoing" spinner (StateDot) rotates and breathes at a
  continuous 60 fps and the tool-row TextShimmer sweeps at steps(48). Every
  running instance forces the compositor to produce frames for as long as the
  window is visible. Quantising the spinner (rotate and breathe) and the shimmer
  to N steps per 1.5 s cycle keeps the visual "ongoing" cue while cutting the
  distinct frame count. Keyframe percentages and the shared 1.5 s period stay
  untouched so the phase convention (--dsh-state-dot-phase) holds.
  `--ui-animation-steps N` sets the cycle steps; the default is 16 (rotate 16
  steps, breathe 8 steps per half-cycle = 16 in total, shimmer 16 steps).
  steps(4) was the extreme setting (GPU helper 28-54% -> 12-36%, Renderer -35%);
  it read as visibly choppy, so 16 is the smoother shipped default.

pause: CSS animations keep running while an Electron window is merely unfocused
  (the page stays `visible`; only `document.hidden` stops them). The host window's
  active state is mirrored onto `<html data-window-inactive>` through the existing
  windowFullscreen IPC pattern (main -> preload -> dataset -> CSS) and the
  decorative infinite animations pause while the user is not looking at the window.
  Measured while unfocused: GPU helper 48.7% -> 14%, Renderer 18% -> 7.4%.
  `prefers-reduced-motion` already disables these animations upstream; the pause
  rules reuse the same selectors for the inactive state.
"""
from __future__ import annotations

import pathlib

POLICIES = ("throttle", "pause")
STEPS = 16
MIN_STEPS = 2
MAX_STEPS = 240
MARKER = "dsh-desktop-ui-animation-cost=pause"

UI_PRIMITIVES = "packages/client/ui-primitives/src/client"
STATEDOT_CSS = UI_PRIMITIVES + "/StateDot.module.css"
TEXTSHIMMER_CSS = UI_PRIMITIVES + "/TextShimmer.module.css"
MAIN_TS = "apps/desktop/src/main.ts"
IPC_TS = "apps/desktop/src/ipc.ts"
PRELOAD_APP_TS = "apps/desktop/src/preload-app.ts"
PRELOAD_PLATFORM_TS = "apps/desktop/src/preload-platform.ts"

def throttle_edits(steps: int) -> tuple[tuple[str, str, str], ...]:
    """(file, anchor, replacement) for the throttle policy.

    Patcher.replace treats "replacement already present" as idempotent, which
    holds for every one of these. Breathe has two keyframe segments per cycle, so
    it takes half the steps to land on the same per-cycle frame count.
    """
    breathe_steps = max(2, round(steps / 2))
    return (
        (STATEDOT_CSS,
         "  animation: dsh-state-dot-rotate 1.5s linear infinite;\n",
         "  animation: dsh-state-dot-rotate 1.5s steps(%d, end) infinite;\n" % steps),
        (STATEDOT_CSS,
         "  animation: dsh-state-dot-breathe-left 1.5s ease-in-out infinite;\n",
         "  animation: dsh-state-dot-breathe-left 1.5s steps(%d, end) infinite;\n" % breathe_steps),
        (STATEDOT_CSS,
         "  animation: dsh-state-dot-breathe-right 1.5s ease-in-out infinite;\n",
         "  animation: dsh-state-dot-breathe-right 1.5s steps(%d, end) infinite;\n" % breathe_steps),
        (TEXTSHIMMER_CSS,
         "  animation-timing-function: steps(48, end);\n",
         "  animation-timing-function: steps(%d, end);\n" % steps),
    )

MAIN_ACTIVE_ANCHOR = (
    "    window.on('enter-full-screen', sendFullscreen)\n"
    "    window.on('leave-full-screen', sendFullscreen)\n"
)
MAIN_ACTIVE_INJECT = (
    "    // dsh-desktop-ui-animation-cost=pause: let the page pause decorative\n"
    "    // infinite CSS animations while the window is unfocused or hidden.\n"
    "    const sendActive = (): void => {\n"
    "      if (!window.isDestroyed()) window.webContents.send(DESKTOP_IPC.windowActive, window.isFocused() && window.isVisible())\n"
    "    }\n"
    "    window.on('focus', sendActive)\n"
    "    window.on('blur', sendActive)\n"
    "    window.on('show', sendActive)\n"
    "    window.on('hide', sendActive)\n"
    "    window.webContents.on('did-finish-load', sendActive)\n"
)
IPC_FULLSCREEN_ANCHOR = "  windowFullscreen: 'dsh-desktop:window-fullscreen',\n"
IPC_ACTIVE_INJECT = IPC_FULLSCREEN_ANCHOR + "  windowActive: 'dsh-desktop:window-active',\n"
PRELOAD_IMPORT_ANCHOR = "import { markDocumentPlatform, syncWindowFullscreen } from './preload-platform.ts'\n"
PRELOAD_IMPORT_INJECT = "import { markDocumentPlatform, syncWindowActive, syncWindowFullscreen } from './preload-platform.ts'\n"
PRELOAD_CALL_ANCHOR = "markDocumentPlatform()\nsyncWindowFullscreen()\n"
PRELOAD_CALL_INJECT = "markDocumentPlatform()\nsyncWindowFullscreen()\nsyncWindowActive()\n"
# Append after the whole syncWindowFullscreen function so its own JSDoc stays attached.
PRELOAD_PLATFORM_ANCHOR = (
    "    if (fullscreen) root.dataset.fullscreen = 'true'\n"
    "    else delete root.dataset.fullscreen\n"
    "  })\n"
    "}\n"
)
PRELOAD_PLATFORM_INJECT = (
    PRELOAD_PLATFORM_ANCHOR
    + "\n"
    + "/**\n"
    + " * Mirrors the host window's active state onto `<html data-window-inactive>` (dsh-desktop-ui-animation-cost).\n"
    + " * The main process sends `true` while the window is focused and visible on every\n"
    + " * focus/blur/show/hide transition and after each load; CSS pauses the decorative\n"
    + " * infinite spinner and shimmer animations while the attribute is present.\n"
    + " */\n"
    + "export function syncWindowActive(): void {\n"
    + "  ipcRenderer.on(DESKTOP_IPC.windowActive, (_event, active: boolean) => {\n"
    + "    const root = document.documentElement as HTMLElement | null\n"
    + "    if (root === null) return\n"
    + "    if (active) delete root.dataset.windowInactive\n"
    + "    else root.dataset.windowInactive = 'true'\n"
    + "  })\n"
    + "}\n"
)

# Appended to the upstream stylesheets. The selectors mirror the reduced-motion
# blocks upstream so exactly the same animations are paused.
PAUSE_CSS = {
    STATEDOT_CSS: """
/* dsh-desktop-ui-animation-cost=pause: the window is not the active one, so the
 * decorative infinite animations stop producing frames until it is focused or
 * shown again (see preload-platform.ts syncWindowActive). */
:root[data-window-inactive] .spinnerRotor,
:root[data-window-inactive] .spinnerClip[data-side='left'] .spinnerArc,
:root[data-window-inactive] .spinnerClip[data-side='right'] .spinnerArc {
  animation-play-state: paused;
}
""",
    TEXTSHIMMER_CSS: """
/* dsh-desktop-ui-animation-cost=pause: see StateDot.module.css. */
:root[data-window-inactive] .sweep,
:root[data-window-inactive] .highlight {
  animation-play-state: paused;
}
""",
}


def parse_policies(raw: str) -> tuple[str, ...]:
    """Parse --ui-animation: `upstream` -> (); otherwise a comma list of POLICIES.

    Raises SystemExit for anything else so the CLI fails before any transform runs.
    """
    if raw == "upstream":
        return ()
    policies = tuple(x.strip() for x in raw.split(",") if x.strip())
    if not policies or any(x not in POLICIES for x in policies):
        raise SystemExit("unknown --ui-animation %r; supported: upstream, %s" % (raw, ", ".join(POLICIES)))
    return policies


def throttle(patch, steps: int = STEPS) -> None:
    """patch is patch_upstream.Patcher (duck-typed: replace(rel, old, new, label))."""
    for rel, old, new in throttle_edits(steps):
        patch.replace(rel, old, new, "ui-animation throttle steps=%d" % steps)


def parse_steps(raw: str) -> int:
    """Parse --ui-animation-steps: integer %d..%d; raises SystemExit otherwise.""" % (MIN_STEPS, MAX_STEPS)
    try:
        steps = int(raw, 10)
    except ValueError:
        raise SystemExit("invalid --ui-animation-steps %r; accepted: integer %d..%d" % (raw, MIN_STEPS, MAX_STEPS))
    if steps < MIN_STEPS or steps > MAX_STEPS:
        raise SystemExit("invalid --ui-animation-steps %r; accepted: integer %d..%d" % (raw, MIN_STEPS, MAX_STEPS))
    return steps


def _insert_once(patch, rel: str, old: str, new: str, marker: str) -> None:
    """Insert `new` once, using `marker` (present only in the transformed text) for idempotence.

    The anchors for the pause edits stay a substring of the injected text, so
    Patcher.replace would insert a second copy on the next run.
    """
    path = patch.source / rel
    text = path.read_text()
    if marker in text:
        patch.already += 1
        print("already patched %s: ui-animation pause (%s)" % (rel, marker))
        return
    if text.count(old) != 1:
        raise SystemExit("anchor missing/ambiguous in %s (ui-animation pause); upstream changed this code" % rel)
    path.write_text(text.replace(old, new, 1))
    patch.applied += 1
    print("patched %s: ui-animation pause (%s)" % (rel, marker))


def pause(patch) -> None:
    """Inject the window-active IPC mirror and append the pause CSS."""
    main = patch.source / MAIN_TS
    _insert_once(patch, MAIN_TS, MAIN_ACTIVE_ANCHOR, MAIN_ACTIVE_INJECT + MAIN_ACTIVE_ANCHOR,
                 "dsh-desktop-ui-animation-cost=pause")
    _insert_once(patch, IPC_TS, IPC_FULLSCREEN_ANCHOR, IPC_ACTIVE_INJECT, "windowActive:")
    preload = (patch.source / PRELOAD_APP_TS).read_text()
    if "syncWindowActive" in preload:
        patch.already += 1
        print("already patched %s: ui-animation pause (syncWindowActive)" % PRELOAD_APP_TS)
    else:
        _insert_once(patch, PRELOAD_APP_TS, PRELOAD_IMPORT_ANCHOR, PRELOAD_IMPORT_INJECT, "syncWindowActive")
        _insert_once(patch, PRELOAD_APP_TS, PRELOAD_CALL_ANCHOR, PRELOAD_CALL_INJECT, "syncWindowActive()")
    _insert_once(patch, PRELOAD_PLATFORM_TS, PRELOAD_PLATFORM_ANCHOR, PRELOAD_PLATFORM_INJECT, "syncWindowActive")
    for rel, css in PAUSE_CSS.items():
        path = patch.source / rel
        text = path.read_text()
        if MARKER in text:
            patch.already += 1
            print("already patched %s: ui-animation pause rules" % rel)
            continue
        path.write_text(text.rstrip("\n") + "\n" + css)
        patch.applied += 1
        print("patched %s: ui-animation pause rules" % rel)


def assert_final(source: pathlib.Path, policies: tuple[str, ...], steps: int = STEPS) -> None:
    """Post-transform assertion on the final text, independent of the Patcher counters."""
    dot = (source / STATEDOT_CSS).read_text()
    shimmer = (source / TEXTSHIMMER_CSS).read_text()
    if "throttle" in policies:
        breathe_steps = max(2, round(steps / 2))
        for expected in (
            "animation: dsh-state-dot-rotate 1.5s steps(%d, end) infinite;" % steps,
            "animation: dsh-state-dot-breathe-left 1.5s steps(%d, end) infinite;" % breathe_steps,
            "animation: dsh-state-dot-breathe-right 1.5s steps(%d, end) infinite;" % breathe_steps,
        ):
            if dot.count(expected) != 1:
                raise SystemExit("ui-animation assertion: missing/bad %r in %s" % (expected, STATEDOT_CSS))
        if "linear infinite" in dot or "ease-in-out infinite" in dot:
            raise SystemExit("ui-animation assertion: continuous timing still present in %s" % STATEDOT_CSS)
        if shimmer.count("animation-timing-function: steps(%d, end);" % steps) != 1 or "steps(48" in shimmer:
            raise SystemExit("ui-animation assertion: TextShimmer not throttled")
    if "pause" in policies:
        main = (source / MAIN_TS).read_text()
        ipc = (source / IPC_TS).read_text()
        preload = (source / PRELOAD_APP_TS).read_text()
        platform = (source / PRELOAD_PLATFORM_TS).read_text()
        if main.count("DESKTOP_IPC.windowActive") != 1 or "window.on('blur', sendActive)" not in main:
            raise SystemExit("ui-animation assertion: %s does not send windowActive" % MAIN_TS)
        if ipc.count("windowActive: 'dsh-desktop:window-active'") != 1:
            raise SystemExit("ui-animation assertion: %s windowActive channel missing" % IPC_TS)
        if "syncWindowActive()" not in preload:
            raise SystemExit("ui-animation assertion: %s does not call syncWindowActive" % PRELOAD_APP_TS)
        if "export function syncWindowActive" not in platform or "dataset.windowInactive" not in platform:
            raise SystemExit("ui-animation assertion: %s syncWindowActive missing" % PRELOAD_PLATFORM_TS)
        if MARKER not in dot or ":root[data-window-inactive] .spinnerRotor" not in dot:
            raise SystemExit("ui-animation assertion: pause rules missing in %s" % STATEDOT_CSS)
        if MARKER not in shimmer or ":root[data-window-inactive] .sweep" not in shimmer:
            raise SystemExit("ui-animation assertion: pause rules missing in %s" % TEXTSHIMMER_CSS)


def apply(patch, policies: tuple[str, ...], steps: int = STEPS) -> None:
    """Apply the requested policies to the Patcher's source tree and assert the result."""
    for policy in policies:
        if policy not in POLICIES:
            raise SystemExit("unknown ui animation policy %r; supported: %s" % (policy, ", ".join(POLICIES)))
    if "throttle" in policies:
        throttle(patch, steps)
    if "pause" in policies:
        pause(patch)
    assert_final(patch.source, policies, steps)
