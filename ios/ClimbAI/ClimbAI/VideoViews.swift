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
