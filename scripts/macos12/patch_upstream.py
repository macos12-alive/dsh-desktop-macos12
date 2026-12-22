#!/usr/bin/env python3
"""Rewrite an upstream deepseek-harness checkout for the macOS 12 compatibility build.

The earlier implementation used static unified diffs under patches/macos12. Upstream
refactors these CUA files between tags (rc.2 -> rc.3 changed CaptureSession.swift and
WindowFeedback.swift), so patch context broke and the scheduled macOS 12 job failed
before building anything. Each transformation here is anchored on a small code
fragment and applied idempotently. A missing anchor stops the job before a binary is
produced, so a release can never silently keep macOS 14-only code.
"""
from __future__ import annotations

import argparse
import pathlib


class Patcher:
    def __init__(self, source: pathlib.Path) -> None:
        self.source = source
        self.applied = 0
        self.already = 0

    def install(self, rel: str, content: str, label: str) -> None:
        """Write a new source file (idempotently) into the upstream checkout."""
        path = self.source / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        current = path.read_text() if path.is_file() else None
        if current == content:
            self.already += 1
            print(f"already installed {rel}: {label}")
            return
        path.write_text(content)
        self.applied += 1
        print(f"installed {rel}: {label}")

    def replace(self, rel: str, old: str, new: str, label: str) -> None:
        path = self.source / rel
        if not path.is_file():
            raise SystemExit(f"missing upstream file: {rel}")
        text = path.read_text()
        if old in text:
            path.write_text(text.replace(old, new, 1))
            self.applied += 1
            print(f"patched {rel}: {label}")
            return
        if new in text:
            self.already += 1
            print(f"already patched {rel}: {label}")
            return
        raise SystemExit(f"anchor missing in {rel} ({label}); upstream changed this code")


def cua_macos(p: Patcher) -> None:
    base = "packages/computer-use/cua-macos/native"
    p.replace(f"{base}/Package.swift", "    platforms: [.macOS(.v14)],", "    platforms: [.macOS(.v12)],", "platform")
    p.replace(f"{base}/Package.swift", "    swiftLanguageModes: [.v6]", "    swiftLanguageModes: [.v5]", "language mode")
    p.replace(
        f"{base}/Info.plist",
        "    <key>LSMinimumSystemVersion</key>\n    <string>14.0</string>",
        "    <key>LSMinimumSystemVersion</key>\n    <string>12.0</string>",
        "Info.plist minimum",
    )

    # ExecutorJob / the new SerialExecutor requirement only exist on macOS 14.
    # Let AXWorker use the actor's default serial executor instead.
    p.replace(
        f"{base}/Sources/CuaNative/AXWorker.swift",
        r"""final class NativeSerialExecutor: SerialExecutor {
    private let queue = DispatchQueue(label: "dsh.cua.ax")
    func enqueue(_ job: consuming ExecutorJob) {
        let unowned = UnownedJob(job)
        let executor = asUnownedSerialExecutor()
        queue.async { unowned.runSynchronously(on: executor) }
    }
    func checkIsolated() { dispatchPrecondition(condition: .onQueue(queue)) }
}

""",
        "",
        "drop NativeSerialExecutor",
    )
    p.replace(
        f"{base}/Sources/CuaNative/AXWorker.swift",
        r"""    nonisolated let executor = NativeSerialExecutor()
    nonisolated var unownedExecutor: UnownedSerialExecutor { executor.asUnownedSerialExecutor() }
""",
        "",
        "drop custom actor executor",
    )

    p.replace(
        f"{base}/Sources/CuaNative/ApplicationDiscovery.swift",
        "// Installed application discovery is bounded to standard macOS application directories.\nimport AppKit\n",
        "// Installed application discovery is bounded to standard macOS application directories.\n@preconcurrency import AppKit\n",
        "preconcurrency AppKit",
    )
    p.replace(
        f"{base}/Sources/CuaNative/SharedHelperRuntime.swift",
        "// Version and executable-path locks outlive every client and release only at process exit.\nimport AppKit\n",
        "// Version and executable-path locks outlive every client and release only at process exit.\n@preconcurrency import AppKit\n",
        "preconcurrency AppKit",
    )
    p.replace(
        f"{base}/Sources/CuaNative/NativePlatform.swift",
        r"""    static func icon(candidates: [String?]) -> String? {
        candidates.lazy.compactMap { $0.flatMap(icon(at:)) }.first ?? genericIcon
    }
""",
        r"""    static func icon(candidates: [String?]) -> String? {
        for candidate in candidates {
            if let candidate, let artwork = icon(at: candidate) { return artwork }
        }
        return genericIcon
    }
""",
        "icon candidate loop",
    )

    # NSPanel.displayLink is macOS 14+; use a 60 Hz Timer on macOS 12.
    pg = f"{base}/Sources/CuaNative/PermissionGuide.swift"
    p.replace(pg, "    private var link: CADisplayLink?\n", "    private var link: AnyObject?\n    private var timer: Timer?\n", "display link storage")
    p.replace(
        pg,
        r"""        let link = panel.displayLink(target: self, selector: #selector(displayFrame))
        link.isPaused = true
        link.add(to: .main, forMode: .common)
        self.link = link
""",
        r"""        if #available(macOS 14.0, *) {
            let link = panel.displayLink(target: self, selector: #selector(displayFrame))
            link.isPaused = true
            link.add(to: .main, forMode: .common)
            self.link = link
        } else {
            // macOS 12 fallback: a paused timer is toggled while the pinned Settings window is dragged.
            let timer = Timer(timeInterval: 1.0 / 60.0, target: self, selector: #selector(timerFrame), userInfo: nil, repeats: true)
            timer.tolerance = 0.005
            RunLoop.main.add(timer, forMode: .common)
            timer.fireDate = .distantFuture
            self.timer = timer
        }
""",
        "display link init fallback",
    )
    p.replace(
        pg,
        r"""    func receive(_ type: NSEvent.EventType, windowNumber: Int) {
        guard let link else { return }
        if type == .leftMouseDragged && windowNumber == Int(windowID) {
            isDragging = true
            link.isPaused = false
        } else if type == .leftMouseUp {
            finishDrag()
        }
    }

    func finishDrag() {
        guard isDragging else { return }
        isDragging = false
        link?.isPaused = true
        align()
    }

    @objc func displayFrame() {
        guard let link, !link.isPaused else { return }
        link.isPaused = true
        align()
    }

    func invalidate() {
        if let monitor { NSEvent.removeMonitor(monitor) }
        monitor = nil
        link?.invalidate()
        link = nil
        isDragging = false
    }
""",
        r"""    private var isActive: Bool { link != nil || timer != nil }

    func receive(_ type: NSEvent.EventType, windowNumber: Int) {
        guard isActive else { return }
        if type == .leftMouseDragged && windowNumber == Int(windowID) {
            isDragging = true
            setActive(true)
        } else if type == .leftMouseUp {
            finishDrag()
        }
    }

    private func setActive(_ active: Bool) {
        if #available(macOS 14.0, *) {
            (link as? CADisplayLink)?.isPaused = !active
        } else {
            timer?.fireDate = active ? Date() : .distantFuture
        }
    }

    func finishDrag() {
        guard isDragging else { return }
        isDragging = false
        setActive(false)
        align()
    }

    @objc func displayFrame() {
        if #available(macOS 14.0, *) {
            guard let link = link as? CADisplayLink, !link.isPaused else { return }
            link.isPaused = true
            align()
        }
    }

    @objc func timerFrame() {
        guard let timer, timer.fireDate != .distantFuture else { return }
        timer.fireDate = .distantFuture
        align()
    }

    func invalidate() {
        if let monitor { NSEvent.removeMonitor(monitor) }
        monitor = nil
        if #available(macOS 14.0, *) { (link as? CADisplayLink)?.invalidate() }
        link = nil
        timer?.invalidate()
        timer = nil
        isDragging = false
    }
""",
        "display link timer fallback",
    )

    # ScreenCaptureKit geometry APIs and SCScreenshotManager are macOS 14+.
    wc = f"{base}/Sources/CuaNative/WindowCapture.swift"
    p.replace(
        wc,
        r"""            guard window.frame.origin.x == expected.x, window.frame.origin.y == expected.y,
                  window.frame.width == expected.width, window.frame.height == expected.height,
                  filter.contentRect.width == expected.width, filter.contentRect.height == expected.height else {
""",
        r"""            guard window.frame.origin.x == expected.x, window.frame.origin.y == expected.y,
                  window.frame.width == expected.width, window.frame.height == expected.height else {
""",
        "window bounds guard",
    )
    p.replace(
        wc,
        r"""            let configuration = SCStreamConfiguration()
            let scale = Double(filter.pointPixelScale)
            let width = (filter.contentRect.width * scale).rounded(.up)
            let height = (filter.contentRect.height * scale).rounded(.up)
            guard let pixelsWide = Int(exactly: width), let pixelsHigh = Int(exactly: height), pixelsWide > 0, pixelsHigh > 0 else {
""",
        r"""            let configuration = SCStreamConfiguration()
            var pixelsWide = Int(exactly: expected.width.rounded(.up))
            var pixelsHigh = Int(exactly: expected.height.rounded(.up))
            if #available(macOS 14.0, *) {
                // macOS 14.0 supplies the pixel scale and content rect from the filter;
                // on older systems the window bounds are already in points and the one-shot
                // CGWindowListCreateImage fallback returns a best-resolution image.
                guard filter.contentRect.width == expected.width, filter.contentRect.height == expected.height else {
                    finish(.failure(NativeFailure(code: "WINDOW_CHANGED", message: "Capture surface does not match the selected window point geometry"))); return
                }
                let scale = Double(filter.pointPixelScale)
                pixelsWide = Int(exactly: (filter.contentRect.width * scale).rounded(.up))
                pixelsHigh = Int(exactly: (filter.contentRect.height * scale).rounded(.up))
            }
            guard let pixelsWide, let pixelsHigh, pixelsWide > 0, pixelsHigh > 0 else {
""",
        "filter geometry fallback",
    )
    p.replace(
        wc,
        r"""            // Attached sheets can otherwise capture the entire document window scaled to the sheet's dimensions.
            if #available(macOS 14.2, *) { configuration.includeChildWindows = false }
            configuration.ignoreShadowsSingleWindow = true
            configuration.ignoreGlobalClipSingleWindow = true
""",
        r"""            if #available(macOS 14.0, *) {
                // Attached sheets can otherwise capture the entire document window scaled to the sheet's dimensions.
                if #available(macOS 14.2, *) { configuration.includeChildWindows = false }
                configuration.ignoreShadowsSingleWindow = true
                configuration.ignoreGlobalClipSingleWindow = true
            }
""",
        "stream configuration options",
    )

    old_shot = r"""            SCScreenshotManager.captureImage(contentFilter: filter, configuration: configuration) { image, error in
                trace?.mark("capture-image.end")
                if isCancelled() { finish(.failure(Self.cancelled())); return }
                guard let image else { finish(.failure(Self.captureFailure(error))); return }
                guard image.width == pixelsWide, image.height == pixelsHigh else {
                    finish(.failure(NativeFailure(code: "WINDOW_CHANGED", message: "Capture pixel dimensions changed from the selected window geometry"))); return
                }
                trace?.mark("png-encode.queued")
                encoder.async {
                    do {
                        if isCancelled() { finish(.failure(Self.cancelled())); return }
                        try cancellation.check()
                        trace?.mark("png-encode.begin")
                        let png = try autoreleasepool { try Self.encode(image) }
                        trace?.mark("png-encode.end")
                        if isCancelled() { finish(.failure(Self.cancelled())); return }
                        try cancellation.check()
                        finish(.success(png))
                    } catch let error as NativeFailure { finish(.failure(error)) }
                    catch { finish(.failure(Self.captureFailure(error))) }
                }
            }
"""
    indented = "\n".join(("    " + line) if line.strip() else line for line in old_shot.splitlines())
    new_shot = (
        "            if #available(macOS 14.0, *) {\n"
        + indented
        + "\n            } else {\n"
        + r"""                // macOS 12.3-13.x fallback: CGWindowListCreateImage is deprecated on macOS 14 but
                // remains the public one-shot window capture API on older systems.
                guard let image = CGWindowListCreateImage(CGRect.null, .optionIncludingWindow, CGWindowID(target.window.windowID), [.boundsIgnoreFraming, .bestResolution]) else {
                    finish(.failure(Self.captureFailure(nil))); return
                }
                trace?.mark("capture-image.end")
                if isCancelled() { finish(.failure(Self.cancelled())); return }
                do {
                    try cancellation.check()
                    trace?.mark("png-encode.begin")
                    let png = try autoreleasepool { try Self.encode(image) }
                    trace?.mark("png-encode.end")
                    if isCancelled() { finish(.failure(Self.cancelled())); return }
                    try cancellation.check()
                    finish(.success(png))
                } catch let error as NativeFailure { finish(.failure(error)) }
                catch { finish(.failure(Self.captureFailure(error))) }
            }
"""
    )
    p.replace(wc, old_shot, new_shot, "screenshot fallback")


def cua_macos_12_availability(p: Patcher) -> None:
    """macOS 12.0 deployment-target fixes that the macOS 13 build does not need.

    - Swift's ContinuousClock / Duration / Task.sleep(for:) are @available(macOS 13); the
      upstream Computer Use helper uses them across 17 files. A module-local ClockCompat.swift
      shadows those stdlib names (backed by mach_absolute_time) so the call sites compile
      unchanged instead of rewriting ~150 deadline sites.
    - ScreenCaptureKit's SCShareableContent / SCContentFilter / SCStreamConfiguration are
      @available(macOS 12.3). The ScreenCaptureKit branch now sits behind
      #available(macOS 12.3, *); macOS 12.0-12.2 take the CGWindowListCreateImage fallback.
    """
    base = "packages/computer-use/cua-macos/native"
    compat = pathlib.Path(__file__).resolve().parent / "compat" / "ClockCompat.swift"
    p.install(f"{base}/Sources/CuaNative/ClockCompat.swift", compat.read_text(), "Clock/Duration shim")
    p.install(
        "packages/computer-use/cua-animations/native/macos/ClockCompat.swift",
        compat.read_text(),
        "Clock/Duration shim (animator)",
    )
    # MainActor.assumeIsolated is macOS 14+. main() is already @MainActor and the closure is
    # dispatched to the main queue, so in Swift 5 mode it inherits main-actor isolation directly.
    p.replace(
        "packages/computer-use/cua-animations/native/macos/Animator.swift",
        "                DispatchQueue.main.async { MainActor.assumeIsolated { animator.accept(line) } }\n",
        "                DispatchQueue.main.async { animator.accept(line) }\n",
        "drop MainActor.assumeIsolated (macOS 12)",
    )
    # app-cast: ScreenCaptureKit types (SCWindow / SCShareableContent / SCContentFilter) are
    # macOS 12.3+. Mark the types that hold them and refuse at runtime on 12.0-12.2 with a
    # proper helper failure instead of a dyld missing-symbol crash.
    cast = "packages/computer-use/app-cast/native/macos"
    p.replace(f"{cast}/Window.swift", "struct SelectedWindow {\n", "@available(macOS 12.3, *)\nstruct SelectedWindow {\n", "SelectedWindow 12.3 availability")
    p.replace(f"{cast}/Window.swift", "func resolveWindow(_ windowId: String) async throws -> SelectedWindow {\n", "@available(macOS 12.3, *)\nfunc resolveWindow(_ windowId: String) async throws -> SelectedWindow {\n", "resolveWindow 12.3 availability")
    p.replace(f"{cast}/CaptureSession.swift", "final class CaptureSession: NSObject, SCStreamOutput, SCStreamDelegate, @unchecked Sendable {\n", "@available(macOS 12.3, *)\nfinal class CaptureSession: NSObject, SCStreamOutput, SCStreamDelegate, @unchecked Sendable {\n", "CaptureSession 12.3 availability")
    # SCStreamErrorDomain (an NSString constant) is 12.3+; read it only where it exists and fall
    # back to its literal domain name, which is what the SDK constant evaluates to.
    p.replace(
        f"{cast}/Protocol.swift",
        "func captureFailure(_ error: Error) -> Error {\n"
        "    let nsError = error as NSError\n"
        "    if nsError.domain == SCStreamErrorDomain && nsError.code == -3801 {\n",
        "/// ScreenCaptureKit's error domain name; the SDK constant itself is only available on macOS 12.3+.\n"
        "let streamErrorDomain: String = {\n"
        "    if #available(macOS 12.3, *) { return SCStreamErrorDomain }\n"
        "    return \"SCStreamErrorDomain\"\n"
        "}()\n\n"
        "func captureFailure(_ error: Error) -> Error {\n"
        "    let nsError = error as NSError\n"
        "    if nsError.domain == streamErrorDomain && nsError.code == -3801 {\n",
        "captureFailure error domain (macOS 12)",
    )
    p.replace(
        f"{cast}/CaptureSession.swift",
        "nsError.domain == SCStreamErrorDomain &&",
        "nsError.domain == streamErrorDomain &&",
        "CaptureSession error domain (macOS 12)",
    )
    # CastJob stores an optional CaptureSession; a stored property cannot hold a 12.3+ type
    # unconditionally, so erase it to AnyObject and cast at the (12.3-guarded) use sites.
    p.replace(f"{cast}/Main.swift", "    var session: CaptureSession?\n", "    var session: AnyObject?\n", "CastJob.session type erasure (macOS 12)")
    p.replace(
        f"{cast}/Main.swift",
        "                if let session = job.session { await session.stop() }\n",
        "                if #available(macOS 12.3, *), let session = job.session as? CaptureSession { await session.stop() }\n",
        "session stop cast A (macOS 12)",
    )
    p.replace(
        f"{cast}/Main.swift",
        "        if let session = job.session { await session.stop() }\n",
        "        if #available(macOS 12.3, *), let session = job.session as? CaptureSession { await session.stop() }\n",
        "session stop cast B (macOS 12)",
    )
    # SCStreamConfiguration.capturesAudio is 13.0+ (false is the default, so only set it where it exists).
    p.replace(
        f"{cast}/CaptureSession.swift",
        "        configuration.capturesAudio = false\n        return configuration\n",
        "        if #available(macOS 13.0, *) { configuration.capturesAudio = false }\n        return configuration\n",
        "capturesAudio availability (macOS 12)",
    )
    p.replace(
        f"{cast}/Main.swift",
        r"""        job.task = Task {
            do {
                try job.cancellation.check()
                let selected = try await resolveWindow(windowId)
""",
        r"""        job.task = Task {
            do {
                try job.cancellation.check()
                guard #available(macOS 12.3, *) else {
                    throw HelperFailure(code: "unsupported-macos", message: "App casting requires macOS 12.3 or newer; ScreenCaptureKit is unavailable on this system.")
                }
                let selected = try await resolveWindow(windowId)
""",
        "app-cast start runtime 12.3 guard",
    )
    p.replace(
        f"{cast}/Main.swift",
        r"""                case "resolveWindow":
                    guard let raw = request.windowId, let id = UInt32(raw),
""",
        r"""                case "resolveWindow":
                    guard #available(macOS 12.3, *) else {
                        throw HelperFailure(code: "unsupported-macos", message: "Window lookup requires macOS 12.3 or newer; ScreenCaptureKit is unavailable on this system.")
                    }
                    guard let raw = request.windowId, let id = UInt32(raw),
""",
        "app-cast resolveWindow runtime 12.3 guard",
    )

    wc = f"{base}/Sources/CuaNative/WindowCapture.swift"
    p.replace(
        wc,
        r"""        trace?.mark("shareable-content.begin")
        SCShareableContent.getExcludingDesktopWindows(false, onScreenWindowsOnly: false) { content, error in
""",
        r"""        guard #available(macOS 12.3, *) else {
            // macOS 12.0-12.2 have no ScreenCaptureKit; take the same legacy one-shot path.
            guard let image = CGWindowListCreateImage(CGRect.null, .optionIncludingWindow, CGWindowID(target.window.windowID), [.boundsIgnoreFraming, .bestResolution]) else {
                finish(.failure(Self.captureFailure(nil))); return
            }
            trace?.mark("capture-image.end")
            if isCancelled() { finish(.failure(Self.cancelled())); return }
            do {
                try cancellation.check()
                let png = try autoreleasepool { try Self.encode(image) }
                if isCancelled() { finish(.failure(Self.cancelled())); return }
                try cancellation.check()
                finish(.success(png))
            } catch let error as NativeFailure { finish(.failure(error)) }
            catch { finish(.failure(Self.captureFailure(error))) }
            return
        }
        trace?.mark("shareable-content.begin")
        SCShareableContent.getExcludingDesktopWindows(false, onScreenWindowsOnly: false) { content, error in
""",
        "ScreenCaptureKit 12.3 availability",
    )


def cua_animations(p: Patcher) -> None:
    base = "packages/computer-use/cua-animations/native"
    p.replace(f"{base}/Package.swift", "    platforms: [.macOS(.v14)],", "    platforms: [.macOS(.v12)],", "platform")
    p.replace(f"{base}/Package.swift", "    swiftLanguageModes: [.v6]", "    swiftLanguageModes: [.v5]", "language mode")
    p.replace(
        f"{base}/build.mjs",
        r"""    '--product', 'dsh-cua-animator', '--arch', arch === 'x64' ? 'x86_64' : 'arm64'])
""",
        r"""    '--product', 'dsh-cua-animator', '--arch', arch === 'x64' ? 'x86_64' : 'arm64',
    '-Xswiftc', '-Xfrontend', '-Xswiftc', '-disable-round-trip-debug-types'])
""",
        "swift 5 round-trip workaround flag",
    )

    wf = f"{base}/macos/WindowFeedback.swift"
    p.replace(wf, "    private var followLink: CADisplayLink?\n", "    private var followLink: AnyObject?\n    private var followTimer: Timer?\n", "display link storage")
    p.replace(
        wf,
        r"""    // Interactive resize can deliver move notifications in batches. Sample only during a geometry burst.
    private func follow(_ view: NSView) {
        followUntil = .now.advanced(by: .milliseconds(100))
        guard followLink == nil else { return }
        let link = view.displayLink(target: self, selector: #selector(followFrame))
        link.add(to: .main, forMode: .common)
        followLink = link
    }

    @objc private func followFrame() {
        if ContinuousClock.now >= followUntil {
            followLink?.invalidate()
            followLink = nil
        } else {
            invalidate()
        }
    }
""",
        r"""    // Interactive resize can deliver move notifications in batches. Sample only during a geometry burst.
    private func follow(_ view: NSView) {
        followUntil = .now.advanced(by: .milliseconds(100))
        guard followLink == nil && followTimer == nil else { return }
        if #available(macOS 14.0, *) {
            let link = view.displayLink(target: self, selector: #selector(followFrame))
            link.add(to: .main, forMode: .common)
            followLink = link
        } else {
            // macOS 12 fallback: a 60 Hz timer replaces NSView.displayLink.
            let timer = Timer(timeInterval: 1.0 / 60.0, target: self, selector: #selector(followTimerFrame), userInfo: nil, repeats: true)
            timer.tolerance = 0.005
            RunLoop.main.add(timer, forMode: .common)
            followTimer = timer
        }
    }

    @objc private func followFrame() {
        if ContinuousClock.now >= followUntil {
            if #available(macOS 14.0, *) { (followLink as? CADisplayLink)?.invalidate() }
            followLink = nil
        } else {
            invalidate()
        }
    }

    @objc private func followTimerFrame() {
        if ContinuousClock.now >= followUntil {
            followTimer?.invalidate()
            followTimer = nil
        } else {
            invalidate()
        }
    }
""",
        "display link timer fallback",
    )
    p.replace(
        wf,
        r"""        followLink?.invalidate()
        followLink = nil
        if let dragMonitor {
""",
        r"""        if #available(macOS 14.0, *) { (followLink as? CADisplayLink)?.invalidate() }
        followLink = nil
        followTimer?.invalidate()
        followTimer = nil
        if let dragMonitor {
""",
        "display link cleanup",
    )


def app_cast(p: Patcher) -> None:
    base = "packages/computer-use/app-cast/native"
    p.replace(f"{base}/build.mjs", "'-apple-macosx14.0'", "'-apple-macosx12.0'", "swiftc deployment target")
    cs = f"{base}/macos/CaptureSession.swift"
    if "import AppKit" in (p.source / cs).read_text():
        p.already += 1
        print(f"already patched {cs}: AppKit import")
    else:
        p.replace(
            cs,
            "import Foundation\nimport ScreenCaptureKit\nimport CoreMedia\n",
            "import AppKit\nimport Foundation\nimport ScreenCaptureKit\nimport CoreMedia\n",
            "AppKit import",
        )
    p.replace(
        cs,
        "        self.pixelScale = max(1, Double(selected.filter.pointPixelScale))\n",
        r"""        var scale: Double
        if #available(macOS 14.0, *) {
            scale = Double(selected.filter.pointPixelScale)
        } else {
            // macOS 12 fallback: SCContentFilter.pointPixelScale is macOS 14+;
            // pick the backing scale of the screen containing the selected window.
            let windowFrame = selected.window.frame
            let primaryHeight = NSScreen.screens.first?.frame.height ?? windowFrame.maxY
            let nsFrame = CGRect(x: windowFrame.minX, y: primaryHeight - windowFrame.maxY,
                                 width: windowFrame.width, height: windowFrame.height)
            let screen = NSScreen.screens.first { $0.frame.intersects(nsFrame) } ?? NSScreen.main
            scale = Double(screen?.backingScaleFactor ?? 1)
        }
        self.pixelScale = max(1, scale)
""",
        "pixel scale fallback",
    )
    p.replace(
        cs,
        r"""        configuration.scalesToFit = true
        configuration.preservesAspectRatio = false
        configuration.ignoreShadowsSingleWindow = true
""",
        r"""        configuration.scalesToFit = true
        if #available(macOS 14.0, *) {
            configuration.preservesAspectRatio = false
            configuration.ignoreShadowsSingleWindow = true
        }
""",
        "stream configuration options",
    )
    p.replace(
        cs,
        r"""        guard let rectValue = info[.screenRect] as? [String: Any],
              let rect = CGRect(dictionaryRepresentation: rectValue as CFDictionary), rect.width.isFinite, rect.height.isFinite,
              rect.width > 0, rect.height > 0 else { return }
""",
        r"""        var candidate: CGRect?
        if #available(macOS 12.1, *) {
            if let rectValue = info[.screenRect] as? [String: Any] {
                candidate = CGRect(dictionaryRepresentation: rectValue as CFDictionary)
            }
        }
        guard let rect = candidate, rect.width.isFinite, rect.height.isFinite,
              rect.width > 0, rect.height > 0 else { return }
""",
        "screenRect availability",
    )


WINDOW_MATERIALS = ("upstream", "follow-window", "none")


def _window_step(p: Patcher, rel: str, old: str, new: str, label: str) -> None:
    """One window-material source edit.

    Patcher.replace treats `new in text` as an already-applied signal. That is not
    reliable for these strings: main.ts already contains chromeFallbackFill() six
    times and '#00000000' twice. Every `new` below therefore carries a
    `window-material=` comment that exists only in the transformed state, and
    desktop_window_material asserts the expected final text afterwards.
    """
    path = p.source / rel
    text = path.read_text()
    if old in text:
        path.write_text(text.replace(old, new, 1))
        p.applied += 1
        print(f"patched {rel}: {label}")
        return
    if new in text:
        p.already += 1
        print(f"already patched {rel}: {label}")
        return
    raise SystemExit(f"anchor missing in {rel} ({label}); upstream changed this code")


def _assert_window_material(source: pathlib.Path, strategy: str) -> None:
    """Post-transform assertion on the expected final text (not the Patcher counters)."""
    main = (source / "apps/desktop/src/main.ts").read_text()
    if strategy == "follow-window":
        if main.count("visualEffectState: 'followWindow' as const") != 1:
            raise SystemExit("window material assertion: follow-window visualEffectState missing")
        if "'active' as const" in main:
            raise SystemExit("window material assertion: follow-window still has the active value")
    elif strategy == "none":
        if "vibrancy: 'sidebar' as const" in main:
            raise SystemExit("window material assertion: none still has vibrancy")
        if "'#00000000'" in main:
            raise SystemExit("window material assertion: none still has a transparent background")
        if "window.setVibrancy('sidebar')" in main:
            raise SystemExit("window material assertion: none still re-enables vibrancy")
        if "visualEffectState" in main:
            raise SystemExit("window material assertion: none still has visualEffectState")


def cua_macos_12_after_app_cast(p: Patcher) -> None:
    """Runs after app_cast(): the macOS 13 transform rewrote updateWindowSize with a 12.1 guard,
    but SCStreamFrameInfo.screenRect is really 13.1+, so tighten that guard for macOS 12."""
    p.replace(
        "packages/computer-use/app-cast/native/macos/CaptureSession.swift",
        "        if #available(macOS 12.1, *) {\n            if let rectValue = info[.screenRect] as? [String: Any] {\n",
        "        if #available(macOS 13.1, *) {\n            if let rectValue = info[.screenRect] as? [String: Any] {\n",
        "screenRect availability (macOS 12)",
    )


def desktop_window_material(p: Patcher, strategy: str) -> None:
    """Bake the macOS window material strategy into apps/desktop/src/main.ts (build-time).

    `upstream` is a no-op: the upstream source already carries the default
    (vibrancy sidebar + visualEffectState active). `follow-window` follows the
    window active state; `none` removes vibrancy and uses the opaque fill.
    """
    if strategy == "upstream":
        return
    rel = "apps/desktop/src/main.ts"
    test = "apps/desktop/tests/main-startup.spec.ts"
    if strategy == "follow-window":
        _window_step(
            p, rel,
            "      // 'active' keeps the vibrancy material stable when the window blurs;\n"
            "      // 'followWindow' washes the sidebar out behind an unfocused window.\n"
            "      visualEffectState: 'active' as const,\n",
            "      // window-material=follow-window: follow the window's active state\n"
            "      // (Electron's default); 'active' keeps the material stable while blurred.\n"
            "      visualEffectState: 'followWindow' as const,\n",
            "follow-window visualEffectState",
        )
    elif strategy == "none":
        _window_step(
            p, rel,
            "    // hiddenInset places traffic lights inside the sidebar; sidebar vibrancy\n"
            "    // needs a transparent window background to show through the page.\n"
            "    ...(process.platform === 'darwin' ? {\n"
            "      titleBarStyle: 'hiddenInset' as const,\n"
            "      trafficLightPosition: { x: 16, y: 18 },\n"
            "      vibrancy: 'sidebar' as const,\n"
            "      // 'active' keeps the vibrancy material stable when the window blurs;\n"
            "      // 'followWindow' washes the sidebar out behind an unfocused window.\n"
            "      visualEffectState: 'active' as const,\n"
            "      backgroundColor: '#00000000',\n",
            "    // window-material=none: no vibrancy; an opaque workspace background.\n"
            "    ...(process.platform === 'darwin' ? {\n"
            "      titleBarStyle: 'hiddenInset' as const,\n"
            "      trafficLightPosition: { x: 16, y: 18 },\n"
            "      backgroundColor: chromeFallbackFill(),\n",
            "none darwin window options",
        )
        _window_step(
            p, rel,
            "    // Deminiaturize reattaches the NSVisualEffectView material late\n"
            "    // (electron/electron#25368), so a transparent window shows the desktop\n"
            "    // through the sidebar until then. Paint an opaque base while minimized or\n"
            "    // hidden so the deminiaturize animation and the reattachment gap show a\n"
            "    // solid fill; restoring flips back, and the null -> 'sidebar' transition\n"
            "    // forces the material to reattach.\n",
            "    // window-material=none: no vibrancy material exists to reattach, so paint\n"
            "    // the opaque base while minimized or hidden and return to the opaque fill\n"
            "    // when the window is visible again.\n",
            "none applyBackdrop comment",
        )
        _window_step(
            p, rel,
            "      } else {\n        window.setVibrancy('sidebar')\n        window.setBackgroundColor('#00000000')\n      }",
            "      } else {\n        // window-material=none: no material to re-enable.\n        window.setBackgroundColor(chromeFallbackFill())\n      }",
            "none applyBackdrop visible branch",
        )
        # main-startup.spec.ts: re-expect the three darwin vibrancy assertions.
        _window_step(
            p, test,
            "      expect(window.options).toMatchObject({ titleBarStyle: 'hiddenInset', vibrancy: 'sidebar', backgroundColor: '#00000000', acceptFirstMouse: true })",
            "      expect(window.options).toMatchObject({ titleBarStyle: 'hiddenInset', backgroundColor: '#f9fafb', acceptFirstMouse: true })\n      expect(window.options).not.toHaveProperty('vibrancy')",
            "none test titlebar styling",
        )
        _window_step(
            p, test,
            "        else expect(window.options).toMatchObject({ backgroundColor: '#00000000', vibrancy: 'sidebar' })",
            "        else expect(window.options).toMatchObject({ backgroundColor: color })",
            "none test host theme",
        )
        _window_step(
            p, test,
            "    // Restoring re-requests the material and returns to the transparent base.\n    window.minimized = false\n    window.emit('restore')\n    expect(window.setVibrancy).toHaveBeenLastCalledWith('sidebar')\n    expect(window.setBackgroundColor).toHaveBeenLastCalledWith('#00000000')",
            "    // Restoring returns to the opaque fill; window-material=none has no material.\n    window.minimized = false\n    window.emit('restore')\n    expect(window.setVibrancy).not.toHaveBeenCalledWith('sidebar')\n    expect(window.setBackgroundColor).toHaveBeenLastCalledWith('#f9fafb')",
            "none test reattach restore",
        )
        _window_step(
            p, test,
            "    window.visible = true\n    window.emit('show')\n    expect(window.setBackgroundColor).toHaveBeenLastCalledWith('#00000000')",
            "    window.visible = true\n    window.emit('show')\n    expect(window.setBackgroundColor).toHaveBeenLastCalledWith('#1b1b1c')",
            "none test reattach show",
        )
    _assert_window_material(p.source, strategy)


RENDERER_GC_WORKER_CAP_ANCHOR = (
    "const ownsDesktopInstance = claimDesktopSingleInstance(app, () => { focusPrimaryWindow() })\n"
)


def _parse_renderer_gc_worker_cap(raw: str) -> int:
    """Parse --renderer-gc-worker-cap: a strictly positive decimal integer."""
    try:
        value = int(raw, 10)
    except ValueError:
        raise SystemExit(
            "invalid --renderer-gc-worker-cap %r; accepted: a positive integer (e.g. 2)" % raw
        )
    if value < 1:
        raise SystemExit(
            "invalid --renderer-gc-worker-cap %r; accepted: a positive integer (e.g. 2)" % raw
        )
    return value


def desktop_renderer_gc_worker_cap(p: Patcher, cap: int) -> None:
    """Bake a V8 concurrent-marking worker cap into apps/desktop/src/main.ts (build-time).

    Uses a transformed-only sentinel (`// renderer-gc-worker-cap=<n>`): Patcher.replace's
    `old in text` branch would match a prepended block's trailing anchor again on a
    second run (the anchor stays a substring), so idempotence is checked by the sentinel.
    """
    rel = "apps/desktop/src/main.ts"
    path = p.source / rel
    text = path.read_text()
    sentinel = "// renderer-gc-worker-cap=%d" % cap
    if "renderer-gc-worker-cap=" in text:
        if sentinel in text:
            p.already += 1
            print(f"already patched {rel}: renderer gc worker cap={cap}")
            return
        raise SystemExit(
            "apps/desktop/src/main.ts already carries another renderer-gc-worker-cap marker; "
            "use a clean checkout for a different cap"
        )
    if text.count(RENDERER_GC_WORKER_CAP_ANCHOR) != 1:
        raise SystemExit(
            "anchor for renderer-gc-worker-cap not found exactly once in %s; upstream changed this code" % rel
        )
    injected = (
        sentinel + ": V8 concurrent-marking worker cap (dsh-desktop-renderer-gc-cost)\n"
        + "app.commandLine.appendSwitch('js-flags', '--concurrent-marking-max-worker-num=%d')\n\n" % cap
    )
    path.write_text(text.replace(RENDERER_GC_WORKER_CAP_ANCHOR, injected + RENDERER_GC_WORKER_CAP_ANCHOR, 1))
    p.applied += 1
    print(f"patched {rel}: renderer gc worker cap={cap}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=pathlib.Path, help="deepseek-harness checkout")
    parser.add_argument("--renderer-gc-worker-cap", default=None, metavar="N", help="V8 concurrent-marking worker cap for the desktop renderer (positive integer); unset keeps upstream")
    parser.add_argument("--window-material", default="upstream", help="window material strategy: upstream (default), follow-window, none")
    args = parser.parse_args()
    if args.renderer_gc_worker_cap is not None:
        args.renderer_gc_worker_cap = _parse_renderer_gc_worker_cap(args.renderer_gc_worker_cap)
    if args.window_material not in WINDOW_MATERIALS:
        raise SystemExit("unknown --window-material %r; supported: %s" % (args.window_material, ", ".join(WINDOW_MATERIALS)))
    source = args.source.resolve()
    if not (source / "packages/computer-use").is_dir():
        raise SystemExit(f"not a deepseek-harness checkout: {source}")

    patcher = Patcher(source)
    cua_macos(patcher)
    cua_macos_12_availability(patcher)
    cua_animations(patcher)
    app_cast(patcher)
    cua_macos_12_after_app_cast(patcher)
    if args.window_material != "upstream":
        desktop_window_material(patcher, args.window_material)
    if args.renderer_gc_worker_cap is not None:
        desktop_renderer_gc_worker_cap(patcher, args.renderer_gc_worker_cap)
    print(f"source transformations: {patcher.applied} applied, {patcher.already} already present")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
