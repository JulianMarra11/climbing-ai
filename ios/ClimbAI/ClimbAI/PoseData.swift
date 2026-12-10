import Foundation

// The pose data sent to the server's POST /analyze-poses. It mirrors what
// climbing/pose.py's extract_poses returns, so the server can't tell whether the
// poses came from the phone or from a video it analyzed itself.

/// One body point. x and y are fractions (0 to 1) of the frame's width and height.
nonisolated struct Landmark: Codable, Equatable, Sendable {
    var x: Double
    var y: Double
    var z: Double
    var visibility: Double
    var presence: Double

    /// Rounds to 4 decimals like the Python side: about 0.2 px on a 1080p frame, far finer
    /// than MediaPipe's accuracy, and it roughly halves the size of the JSON.
    init(x: Double, y: Double, z: Double, visibility: Double, presence: Double) {
        self.x = rounded4(x)
        self.y = rounded4(y)
        self.z = rounded4(z)
        self.visibility = rounded4(visibility)
        self.presence = rounded4(presence)
    }
}

/// The pose in one analyzed frame.
nonisolated struct PoseFrame: Codable, Equatable, Sendable {
    /// Frame number in the video, counting skipped frames too.
    var index: Int
    var tMs: Int
    /// MediaPipe's 33 points, or nil when no climber was found in this frame.
    var landmarks: [Landmark]?

    enum CodingKeys: String, CodingKey {
        case index
        case tMs = "t_ms"
        case landmarks
    }

    /// Written by hand so a missing pose becomes `"landmarks": null`. Swift would
    /// otherwise leave the key out, and the server requires it.
    func encode(to encoder: Encoder) throws {
        var container = encoder.container(keyedBy: CodingKeys.self)
        try container.encode(index, forKey: .index)
        try container.encode(tMs, forKey: .tMs)
        try container.encode(landmarks, forKey: .landmarks)
    }
}

/// A whole clip's poses: the body of POST /analyze-poses (without `holds`).
nonisolated struct PoseClip: Codable, Equatable, Sendable {
    /// Rate of the analyzed frames, so `poses.count / fps` is the clip's length in seconds.
    var fps: Double
    /// The upright video's size in pixels.
    var width: Int
    var height: Int
    var poses: [PoseFrame]
}

/// Analyze every step-th frame to get about `targetFPS` frames a second (never fewer than
/// every frame); nil means every frame. Same rule as frame_step in climbing/pose.py,
/// including Python's rounding, where halves go to the even number: 2.5 rounds to 2.
nonisolated func frameStep(fps: Double, targetFPS: Double?) -> Int {
    guard let targetFPS, targetFPS < fps else { return 1 }
    return max(1, Int((fps / targetFPS).rounded(.toNearestOrEven)))
}

/// The timestamp to give MediaPipe for a frame, in milliseconds. MediaPipe needs strictly
/// increasing timestamps; some clips report broken ones, so this falls back to the frame
/// number, like climbing/pose.py.
nonisolated func frameTimestamp(elapsedMs: Double?, index: Int, fps: Double, lastMs: Int) -> Int {
    var elapsed = elapsedMs ?? .nan
    if !elapsed.isFinite || elapsed <= Double(lastMs) {
        elapsed = Double(index) * 1000 / fps
    }
    return max(lastMs + 1, Int(elapsed.rounded(.toNearestOrEven)))
}

/// True when reading a video stopped well before its end: the decoder can fail partway
/// and the reader still reports it finished. A tenth of slack covers rounding and clips
/// that trim a frame or two.
nonisolated func readStoppedEarly(framesRead: Int, duration: Double, fps: Double) -> Bool {
    guard duration.isFinite, duration > 0, fps > 0 else { return false }
    return Double(framesRead) < 0.9 * duration * fps
}

private nonisolated func rounded4(_ value: Double) -> Double {
    (value * 10_000).rounded(.toNearestOrEven) / 10_000
}
