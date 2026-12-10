import CoreGraphics
import Foundation

/// What to show when a tip is tapped: play the clip from `playFrom` to `freezeAt` (seconds
/// into the video), then hold that frame with `drawing` on top.
nonisolated struct TipMoment: Equatable, Sendable {
    var playFrom: Double
    var freezeAt: Double
    /// nil when no body was found near the moment, or the rule has nothing to point at.
    var drawing: TipDrawing?

    /// How much of the clip plays before the freeze, in seconds.
    static let lead = 2.0

    /// The moment for a tip, or nil for tips about the whole climb (no time to go to).
    ///
    /// The server counts a tip's `time_s` in analyzed frames (frame number / fps), so
    /// `time_s * fps` is the frame in `clip.poses`, and that frame's `tMs` is where it
    /// sits in the video.
    static func of(_ tip: ClimbTip, in clip: PoseClip) -> TipMoment? {
        guard let start = tip.timeS, !clip.poses.isEmpty, clip.fps > 0 else { return nil }
        // Stretches (a barn door, a pause) are clearest halfway through.
        let middle = start + ((tip.evidence?.durationS ?? tip.evidence?.pauseS) ?? 0) / 2
        let index = min(max(Int((middle * clip.fps).rounded()), 0), clip.poses.count - 1)
        guard let frame = nearestPose(to: index, in: clip, within: Int(clip.fps / 2)) else {
            let freeze = Double(clip.poses[index].tMs) / 1000
            return TipMoment(playFrom: max(0, freeze - lead), freezeAt: freeze, drawing: nil)
        }
        let freeze = Double(frame.tMs) / 1000
        return TipMoment(
            playFrom: max(0, freeze - lead),
            freezeAt: freeze,
            drawing: TipDrawing.of(tip, body: frame.landmarks ?? [], width: clip.width, height: clip.height)
        )
    }

    /// The closest frame to `index` that has a body in it, no more than `within` frames away.
    static func nearestPose(to index: Int, in clip: PoseClip, within: Int) -> PoseFrame? {
        for distance in 0...max(within, 0) {
            for i in [index - distance, index + distance] where clip.poses.indices.contains(i) {
                if clip.poses[i].landmarks != nil { return clip.poses[i] }
            }
        }
        return nil
    }
}

/// A circle on the body part the tip is about and an arrow showing where it should go,
/// in the upright video's pixels.
nonisolated struct TipDrawing: Equatable, Sendable {
    var circle: CGPoint
    var radius: Double
    /// The arrow starts at the circle's edge and points here.
    var arrowTo: CGPoint

    /// The circle's size, and how far an arrow reaches, as shares of the climber's height.
    static let radiusShare = 0.12
    static let arrowShare = 0.3

    /// MediaPipe's point numbers.
    static let nose = 0
    static let hips = [23, 24]
    static let ankles = [27, 28]
    static let toes = [31, 32]

    static func of(_ tip: ClimbTip, body: [Landmark], width: Int, height: Int) -> TipDrawing? {
        guard body.count >= 33 else { return nil }
        func point(_ indices: [Int]) -> CGPoint {
            let xs = indices.map { body[$0].x * Double(width) }
            let ys = indices.map { body[$0].y * Double(height) }
            return CGPoint(x: xs.reduce(0, +) / Double(xs.count), y: ys.reduce(0, +) / Double(ys.count))
        }
        // Nose to lowest foot point: close enough to the climber's height for sizing.
        let lowest = (ankles + toes).map { body[$0].y }.max() ?? 0
        var tall = (lowest - body[nose].y) * Double(height)
        if tall <= 0 { tall = 0.3 * Double(height) }
        let radius = radiusShare * tall

        switch tip.rule {
        case "barn_door":
            // Hips hung out to one side: point them back the other way, as far as they hung.
            let hips = point(hips)
            let back: Double = tip.evidence?.side == "left" ? 1 : -1
            let reach = radius + max(tip.evidence?.maxOffset ?? 0, 0.1) * tall
            return TipDrawing(circle: hips, radius: radius, arrowTo: CGPoint(x: hips.x + back * reach, y: hips.y))
        case "long_pause":
            // Stopped too long: keep the hips moving up.
            let hips = point(hips)
            return TipDrawing(circle: hips, radius: radius, arrowTo: CGPoint(x: hips.x, y: hips.y - arrowShare * tall))
        case "big_reach", "feet_first":
            // Big reach: the lower foot is the one to step up first. Feet first: the higher
            // foot is the one that stepped up, well done. (Bigger y is lower in the picture.)
            let lowerFirst = toes.sorted { body[$0].y > body[$1].y }
            let foot = point([tip.rule == "big_reach" ? lowerFirst[0] : lowerFirst[1]])
            return TipDrawing(circle: foot, radius: radius, arrowTo: CGPoint(x: foot.x, y: foot.y - arrowShare * tall))
        default:
            return nil
        }
    }
}

/// Where a point in the video lands on screen when the video fills `view` and its edges
/// are cropped to keep its shape (like `.resizeAspectFill`).
nonisolated func aspectFillPoint(_ point: CGPoint, video: CGSize, view: CGSize) -> CGPoint {
    let scale = aspectFillScale(video: video, view: view)
    return CGPoint(
        x: point.x * scale + (view.width - video.width * scale) / 2,
        y: point.y * scale + (view.height - video.height * scale) / 2
    )
}

/// How much `.resizeAspectFill` scales the video up or down to fill `view`.
nonisolated func aspectFillScale(video: CGSize, view: CGSize) -> Double {
    guard video.width > 0, video.height > 0 else { return 1 }
    return max(view.width / video.width, view.height / video.height)
}
