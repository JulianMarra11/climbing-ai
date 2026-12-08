import Foundation

/// Where the climber is in recording a climb.
nonisolated enum RecordingStep: Equatable {
    /// Camera on, waiting for the record button.
    case ready
    /// Record was pressed with a countdown, giving time to walk to the wall. Filming starts at `endsAt`.
    case countingDown(endsAt: Date)
    /// Filming; the timer counts up from `startedAt`.
    case recording(startedAt: Date)
    /// Filming stopped: the take replays and the climber confirms it or redoes it.
    case reviewing(video: URL, duration: TimeInterval)
    /// The climber kept this take; it goes on to pose detection.
    case confirmed(video: URL, duration: TimeInterval)
}

/// The record → review → confirm or redo steps, kept apart from the camera so they can be tested.
/// A button pressed at the wrong step (such as a double tap on record) changes nothing.
nonisolated struct RecordingFlow {
    private(set) var step: RecordingStep = .ready

    /// Starts filming now, or after `countdown` seconds.
    mutating func start(at time: Date, countdown: TimeInterval = 0) {
        guard step == .ready else { return }
        if countdown > 0 {
            step = .countingDown(endsAt: time + countdown)
        } else {
            step = .recording(startedAt: time)
        }
    }

    /// Called often while the screen is showing (e.g. every frame).
    /// Returns true at the moment the countdown runs out, so the caller starts the camera recording.
    @discardableResult
    mutating func tick(at time: Date) -> Bool {
        guard case .countingDown(let endsAt) = step, time >= endsAt else { return false }
        step = .recording(startedAt: endsAt)
        return true
    }

    /// Stops a countdown before filming has started.
    mutating func cancelCountdown() {
        guard case .countingDown = step else { return }
        step = .ready
    }

    /// Whole seconds left to show during a countdown ("3", "2", "1"), or nil when not counting down.
    func countdownLeft(at now: Date) -> Int? {
        guard case .countingDown(let endsAt) = step else { return nil }
        return max(1, Int(endsAt.timeIntervalSince(now).rounded(.up)))
    }

    /// Called once the camera has saved the take to `video`.
    mutating func finish(video: URL, at time: Date) {
        guard case .recording(let startedAt) = step else { return }
        step = .reviewing(video: video, duration: max(0, time.timeIntervalSince(startedAt)))
    }

    /// The camera couldn't save the take (e.g. the phone is full): back to the camera.
    mutating func recordingFailed() {
        guard case .recording = step else { return }
        step = .ready
    }

    /// Throws the take away and goes back to the camera.
    /// Returns the discarded video so the caller can delete the file.
    mutating func redo() -> URL? {
        guard case .reviewing(let video, _) = step else { return nil }
        step = .ready
        return video
    }

    mutating func confirm() {
        guard case .reviewing(let video, let duration) = step else { return }
        step = .confirmed(video: video, duration: duration)
    }

    /// Seconds to show on the timer at `now`.
    func elapsed(at now: Date) -> TimeInterval {
        switch step {
        case .ready, .countingDown:
            0
        case .recording(let startedAt):
            max(0, now.timeIntervalSince(startedAt))
        case .reviewing(_, let duration), .confirmed(_, let duration):
            duration
        }
    }
}

/// Timer text such as "0:07", "1:05" or "1:02:03" (whole seconds, rounded down).
nonisolated func timerText(_ seconds: TimeInterval) -> String {
    let total = Int(max(0, seconds))
    let hours = total / 3600
    let minutes = total % 3600 / 60
    let secs = total % 60
    if hours > 0 {
        return String(format: "%d:%02d:%02d", hours, minutes, secs)
    }
    return String(format: "%d:%02d", minutes, secs)
}
