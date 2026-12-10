import AVFoundation
import Observation
import SwiftUI

/// The live camera, filling its space. SwiftUI has no camera view of its own, so this wraps
/// UIKit's: a UIView whose layer is AVFoundation's preview layer.
struct CameraPreview: UIViewRepresentable {
    let session: AVCaptureSession

    func makeUIView(context: Context) -> PreviewView {
        let view = PreviewView()
        view.previewLayer.session = session
        view.previewLayer.videoGravity = .resizeAspectFill
        return view
    }

    func updateUIView(_ view: PreviewView, context: Context) {
        if let connection = view.previewLayer.connection, connection.isVideoRotationAngleSupported(90) {
            connection.videoRotationAngle = 90
        }
    }

    final class PreviewView: UIView {
        override class var layerClass: AnyClass { AVCaptureVideoPreviewLayer.self }
        var previewLayer: AVCaptureVideoPreviewLayer { layer as! AVCaptureVideoPreviewLayer }
    }
}

/// Plays a take on a loop, muted, and tracks how far through it is.
@Observable
final class Replay {
    let player = AVQueuePlayer()
    /// 0 at the start of the take, 1 at the end.
    private(set) var progress: Double = 0

    @ObservationIgnored private var looper: AVPlayerLooper?
    @ObservationIgnored private var observer: Any?

    init(video: URL) {
        looper = AVPlayerLooper(player: player, templateItem: AVPlayerItem(url: video))
        player.isMuted = true
        observer = player.addPeriodicTimeObserver(
            forInterval: CMTime(value: 1, timescale: 30), queue: .main
        ) { [weak self] time in
            MainActor.assumeIsolated { self?.update(time) }
        }
        player.play()
    }

    /// Call before throwing the replay away.
    func stop() {
        player.pause()
        if let observer {
            player.removeTimeObserver(observer)
        }
        observer = nil
        looper = nil
    }

    private func update(_ time: CMTime) {
        guard let length = player.currentItem?.duration.seconds, length.isFinite, length > 0 else { return }
        progress = min(1, max(0, time.seconds / length))
    }
}

/// Plays a climb for the results: on a loop at 2x while it's being analyzed, then once
/// at normal speed with the tips, saying when it reaches the end. Also plays one tip's
/// moment and holds its last frame.
@Observable
final class ClipPlayer {
    let player: AVPlayer
    /// Seconds into the clip.
    private(set) var time: Double = 0
    private(set) var length: Double = 0

    @ObservationIgnored private var looping = false
    @ObservationIgnored private var onEnd: (() -> Void)?
    @ObservationIgnored private var timeObserver: Any?
    @ObservationIgnored private var endObserver: NSObjectProtocol?
    @ObservationIgnored private var momentObserver: Any?
    @ObservationIgnored private var momentEnd = CMTime.zero

    init(video: URL) {
        let item = AVPlayerItem(url: video)
        player = AVPlayer(playerItem: item)
        player.isMuted = true
        timeObserver = player.addPeriodicTimeObserver(
            forInterval: CMTime(value: 1, timescale: 20), queue: .main
        ) { [weak self] time in
            MainActor.assumeIsolated { self?.update(time) }
        }
        endObserver = NotificationCenter.default.addObserver(
            forName: AVPlayerItem.didPlayToEndTimeNotification, object: item, queue: .main
        ) { [weak self] _ in
            MainActor.assumeIsolated { self?.reachedEnd() }
        }
    }

    /// Plays from the start, over and over, at `rate` (2 = double speed).
    func loop(rate: Float) {
        looping = true
        onEnd = nil
        start(rate: rate)
    }

    /// Plays from the start once at normal speed, then calls `onEnd`.
    func playOnce(onEnd: @escaping () -> Void) {
        looping = false
        self.onEnd = onEnd
        start(rate: 1)
    }

    /// Plays from `start` to `end` (seconds) at normal speed, holds the frame at `end`,
    /// then calls `onEnd`.
    func playMoment(from start: Double, to end: Double, onEnd: @escaping () -> Void) {
        looping = false
        clearMoment()
        momentEnd = CMTime(seconds: end, preferredTimescale: 600)
        // If the clip runs out before `end`, its end-of-clip notice holds the frame instead.
        self.onEnd = onEnd
        guard end - start > 0.05 else {
            holdMoment()
            return
        }
        momentObserver = player.addBoundaryTimeObserver(forTimes: [NSValue(time: momentEnd)], queue: .main) {
            [weak self] in MainActor.assumeIsolated { self?.holdMoment() }
        }
        player.seek(to: CMTime(seconds: start, preferredTimescale: 600), toleranceBefore: .zero, toleranceAfter: .zero)
        player.defaultRate = 1
        player.play()
    }

    private func holdMoment() {
        clearMoment()
        player.pause()
        player.seek(to: momentEnd, toleranceBefore: .zero, toleranceAfter: .zero)
        let done = onEnd
        onEnd = nil
        done?()
    }

    private func clearMoment() {
        if let momentObserver {
            player.removeTimeObserver(momentObserver)
        }
        momentObserver = nil
    }

    /// Call before throwing the player away.
    func stop() {
        clearMoment()
        player.pause()
        if let timeObserver {
            player.removeTimeObserver(timeObserver)
        }
        if let endObserver {
            NotificationCenter.default.removeObserver(endObserver)
        }
        timeObserver = nil
        endObserver = nil
        onEnd = nil
    }

    private func start(rate: Float) {
        player.seek(to: .zero, toleranceBefore: .zero, toleranceAfter: .zero)
        player.defaultRate = rate
        player.play()
    }

    private func reachedEnd() {
        if momentObserver != nil {
            holdMoment()
        } else if looping {
            start(rate: player.defaultRate)
        } else {
            let done = onEnd
            onEnd = nil
            done?()
        }
    }

    private func update(_ time: CMTime) {
        self.time = max(0, time.seconds)
        if let length = player.currentItem?.duration.seconds, length.isFinite {
            self.length = length
        }
    }
}

/// Shows a `Replay`'s video, filling its space.
struct ReplayView: UIViewRepresentable {
    let player: AVPlayer

    func makeUIView(context: Context) -> PlayerView {
        let view = PlayerView()
        view.playerLayer.player = player
        view.playerLayer.videoGravity = .resizeAspectFill
        return view
    }

    func updateUIView(_ view: PlayerView, context: Context) {
        view.playerLayer.player = player
    }

    final class PlayerView: UIView {
        override class var layerClass: AnyClass { AVPlayerLayer.self }
        var playerLayer: AVPlayerLayer { layer as! AVPlayerLayer }
    }
}
