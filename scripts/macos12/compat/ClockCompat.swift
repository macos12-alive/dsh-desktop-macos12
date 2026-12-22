// macOS 12 compatibility shim for the Swift 5.7 Clock/Duration API family.
//
// Swift's `ContinuousClock`, `Duration`, `Task.sleep(for:)` and
// `Task.sleep(until:clock:)` are declared @available(macOS 13.0, *). This module
// is compiled with a macOS 12 deployment target, so those stdlib declarations are
// not visible. Declaring same-named types inside this module shadows the stdlib
// names for every file in the module, which lets the upstream call sites compile
// unchanged. Time is stored as signed nanoseconds (range ±292 years, ample for the
// sub-minute deadlines used here) and read from mach_absolute_time, the same
// monotonic clock Chromium and Foundation use, so semantics match the stdlib
// continuous clock: monotonic, unaffected by system clock changes.

import Foundation

/// Monotonic duration stored as signed nanoseconds; API-compatible with Swift.Duration.
public struct Duration: Comparable, Hashable, Sendable, CustomStringConvertible {
    public var nanoseconds: Int64

    public init(nanoseconds: Int64) { self.nanoseconds = nanoseconds }

    public static func seconds(_ seconds: some BinaryInteger) -> Duration {
        Duration(nanoseconds: Int64(clamping: seconds) * 1_000_000_000)
    }
    public static func seconds(_ seconds: Double) -> Duration {
        Duration(nanoseconds: Int64((seconds * 1_000_000_000).rounded()))
    }
    public static func milliseconds(_ milliseconds: some BinaryInteger) -> Duration {
        Duration(nanoseconds: Int64(clamping: milliseconds) * 1_000_000)
    }
    public static func milliseconds(_ milliseconds: Double) -> Duration {
        Duration(nanoseconds: Int64((milliseconds * 1_000_000).rounded()))
    }
    public static func microseconds(_ microseconds: some BinaryInteger) -> Duration {
        Duration(nanoseconds: Int64(clamping: microseconds) * 1_000)
    }
    public static var zero: Duration { Duration(nanoseconds: 0) }

    public static func + (lhs: Duration, rhs: Duration) -> Duration { Duration(nanoseconds: lhs.nanoseconds + rhs.nanoseconds) }
    public static func - (lhs: Duration, rhs: Duration) -> Duration { Duration(nanoseconds: lhs.nanoseconds - rhs.nanoseconds) }
    public static func += (lhs: inout Duration, rhs: Duration) { lhs.nanoseconds += rhs.nanoseconds }
    public static func -= (lhs: inout Duration, rhs: Duration) { lhs.nanoseconds -= rhs.nanoseconds }

    /// Returns a duration scaled by an integer or a floating-point factor.
    public static func * <T: BinaryInteger>(lhs: T, rhs: Duration) -> Duration { rhs * lhs }
    public static func * <T: BinaryInteger>(lhs: Duration, rhs: T) -> Duration { Duration(nanoseconds: lhs.nanoseconds * Int64(rhs)) }
    public static func * (lhs: Double, rhs: Duration) -> Duration { rhs * lhs }
    public static func * (lhs: Duration, rhs: Double) -> Duration {
        Duration(nanoseconds: Int64((Double(lhs.nanoseconds) * rhs).rounded()))
    }
    public static func / <T: BinaryInteger>(lhs: Duration, rhs: T) -> Duration { Duration(nanoseconds: lhs.nanoseconds / Int64(rhs)) }
    /// Ratio of two durations as a Double (for example `remaining / .seconds(1)`).
    public static func / (lhs: Duration, rhs: Duration) -> Double { Double(lhs.nanoseconds) / Double(rhs.nanoseconds) }
    public static func / (lhs: Duration, rhs: Double) -> Duration { lhs * (1 / rhs) }

    public static func < (lhs: Duration, rhs: Duration) -> Bool { lhs.nanoseconds < rhs.nanoseconds }

    public var description: String { String(format: "%.6fs", Double(nanoseconds) / 1e9) }
}

/// Monotonic clock backed by mach_absolute_time; call-site compatible with Swift.ContinuousClock
/// (it deliberately does not conform to the macOS 13 `Clock` protocol; the module never uses it generically).
public struct ContinuousClock: Sendable {
    public init() {}
    /// Lets call sites write `clock: .continuous` and resolve to this module's clock.
    public static var continuous: ContinuousClock { ContinuousClock() }
    /// The current instant; upstream also uses this as a static (`ContinuousClock.now`).
    public static var now: Instant { ContinuousClock().now }

    /// A point on the continuous (monotonic) clock; equivalent to Swift's ContinuousClock.Instant.
    public struct Instant: Comparable, Hashable, Sendable {
        public var offset: Duration

        public static var now: Instant { ContinuousClock.now }
        public static func < (lhs: Instant, rhs: Instant) -> Bool { lhs.offset < rhs.offset }
        public static func + (lhs: Instant, rhs: Duration) -> Instant { Instant(offset: lhs.offset + rhs) }
        public static func - (lhs: Instant, rhs: Duration) -> Instant { Instant(offset: lhs.offset - rhs) }
        public static func - (lhs: Instant, rhs: Instant) -> Duration { lhs.offset - rhs.offset }
        public func advanced(by duration: Duration) -> Instant { Instant(offset: offset + duration) }
        public func duration(to other: Instant) -> Duration { other.offset - offset }
    }

    public var now: Instant {
        var info = mach_timebase_info_data_t()
        if mach_timebase_info(&info) != KERN_SUCCESS { return Instant(offset: Duration.zero) }
        let ticks = mach_absolute_time()
        // Convert ticks to nanoseconds using the kernel timebase.
        let nanos = ticks * UInt64(info.numer) / UInt64(info.denom)
        return Instant(offset: Duration(nanoseconds: Int64(bitPattern: nanos)))
    }
    public func sleep(until deadline: Instant) async throws {
        let remaining = now.duration(to: deadline)
        guard remaining > .zero else { return }
        try await Task.sleep(nanoseconds: UInt64(remaining.nanoseconds))
    }
    public func sleep(until deadline: Instant, tolerance: Duration?) async throws {
        try await sleep(until: deadline)
    }
}

public extension Task where Success == Never, Failure == Never {
    static func sleep(for duration: Duration) async throws {
        guard duration > .zero else { return }
        try await Task.sleep(nanoseconds: UInt64(duration.nanoseconds))
    }
    static func sleep(for duration: Duration, tolerance: Duration?, clock: ContinuousClock = ContinuousClock()) async throws {
        try await clock.sleep(until: clock.now.advanced(by: duration), tolerance: tolerance)
    }
    static func sleep(until deadline: ContinuousClock.Instant, clock: ContinuousClock = ContinuousClock()) async throws {
        try await clock.sleep(until: deadline)
    }
    static func sleep(until deadline: ContinuousClock.Instant, tolerance: Duration?, clock: ContinuousClock = ContinuousClock()) async throws {
        try await clock.sleep(until: deadline, tolerance: tolerance)
    }
}
