import AVFoundation
import MediaPipeTasksVision

enum PoseDetectionError: LocalizedError {
    case noModel
    case unreadableVideo
    case noFrames
    case cutShort

    var errorDescription: String? {
        switch self {
        case .noModel: "The pose model is missing from the app. Run ios/get_pose_model.sh and build again."
        case .unreadableVideo: "This video couldn't be read."
        case .noFrames: "The video has no frames."
        case .cutShort: "Only part of this video could be read. Try analyzing it again."
        }
    }
}

/// Finds the climber's pose in a recorded video, on the phone, with the same MediaPipe
/// model as the server.
nonisolated enum PoseDetector {
    /// Same rate as the server's ANALYSIS_FPS: on a real clip it gave the same tips as
    /// every frame, about twice as fast.
    static let analysisFPS: Double = 15

    static var modelPath: String? {
        Bundle.main.path(forResource: "pose_landmarker_lite", ofType: "task")
    }

    /// Returns the clip's poses in the server's format. Pose detection takes a while, so
    /// `@concurrent` runs it off the main thread and the screen stays smooth.
    /// `progress` gets 0 to 1 as it goes.
    @concurrent
    static func extractPoses(
        from video: URL,
        targetFPS: Double? = analysisFPS,
        progress: (@Sendable (Double) -> Void)? = nil
    ) async throws -> PoseClip {
        guard let modelPath else { throw PoseDetectionError.noModel }

        let asset = AVURLAsset(url: video)
        guard let track = try await asset.loadTracks(withMediaType: .video).first else {
            throw PoseDetectionError.unreadableVideo
        }
        // The video track's own length: the file's can be longer when the sound runs on.
        let length = try await track.load(.timeRange).duration.seconds

        // The camera saves frames sideways plus a note to rotate them on playback. A video
        // composition applies that rotation, so MediaPipe sees the climber upright (as
        // OpenCV gives the server) and x and y mean the same on both.
        let upright = try await AVMutableVideoComposition.videoComposition(withPropertiesOf: asset)
        let frameDuration = upright.frameDuration.seconds
        guard frameDuration.isFinite, frameDuration > 0 else { throw PoseDetectionError.unreadableVideo }
        let fps = 1 / frameDuration
        let step = frameStep(fps: fps, targetFPS: targetFPS)

        // Now and then the video decoder fails for a moment and the reader just stops,
        // as if the video had ended. Reading again works, so try twice before giving up.
        for _ in 1...2 {
            let (poses, framesRead) = try readPoses(
                asset: asset, track: track, upright: upright, modelPath: modelPath,
                step: step, fps: fps, length: length, progress: progress
            )
            if framesRead == 0 {
                throw PoseDetectionError.noFrames
            }
            if readStoppedEarly(framesRead: framesRead, duration: length, fps: fps) {
                continue
            }
            return PoseClip(
                fps: fps / Double(step),
                width: Int(upright.renderSize.width.rounded()),
                height: Int(upright.renderSize.height.rounded()),
                poses: poses
            )
        }
        throw PoseDetectionError.cutShort
    }

    /// Reads the video once, running the model on every step-th frame. Returns the poses
    /// and how many frames were read in all, skipped ones included.
    private static func readPoses(
        asset: AVURLAsset,
        track: AVAssetTrack,
        upright: AVVideoComposition,
        modelPath: String,
        step: Int,
        fps: Double,
        length: Double,
        progress: (@Sendable (Double) -> Void)?
    ) throws -> ([PoseFrame], Int) {
        let frameDuration = upright.frameDuration.seconds
        let reader = try AVAssetReader(asset: asset)
        let output = AVAssetReaderVideoCompositionOutput(
            videoTracks: [track],
            videoSettings: [kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_32BGRA]
        )
        output.videoComposition = upright
        output.alwaysCopiesSampleData = false
        guard reader.canAdd(output) else { throw PoseDetectionError.unreadableVideo }
        reader.add(output)
        guard reader.startReading() else { throw PoseDetectionError.unreadableVideo }
        defer { reader.cancelReading() }

        let landmarker = try PoseLandmarker(options: PoseLandmarkerOptions(
            baseOptions: BaseOptions(modelAssetPath: modelPath),
            runningMode: .video,
            numPoses: 1
        ))

        var poses: [PoseFrame] = []
        var index = 0  // frame number in the video, counting skipped frames too
        var lastMs = -1
        while let sample = output.copyNextSampleBuffer() {
            defer { index += 1 }
            if index % step != 0 { continue }
            try Task.checkCancellation()
            guard let pixels = CMSampleBufferGetImageBuffer(sample) else { continue }  // skip it

            // The composition hands out evenly paced frames, so a frame's time is its
            // number times the frame length: what OpenCV reports on the server. (Its own
            // timestamps can be off a little: on a real clip that trims its first frame,
            // they ran 14 ms early.)
            let elapsed = Double(index) * frameDuration * 1000
            let timestamp = frameTimestamp(elapsedMs: elapsed, index: index, fps: fps, lastMs: lastMs)
            let result = try landmarker.detect(
                videoFrame: try MPImage(pixelBuffer: pixels),
                timestampInMilliseconds: timestamp
            )
            lastMs = timestamp
            poses.append(PoseFrame(
                index: index,
                tMs: timestamp,
                landmarks: result.landmarks.first.map { $0.map(landmark) }
            ))
            if length > 0 {
                progress?(min(1, elapsed / 1000 / length))
            }
        }
        if reader.status == .failed {
            throw PoseDetectionError.unreadableVideo
        }
        return (poses, index)
    }

    private static func landmark(_ point: NormalizedLandmark) -> Landmark {
        Landmark(
            x: Double(point.x),
            y: Double(point.y),
            z: Double(point.z),
            visibility: Double(point.visibility ?? 0),
            presence: Double(point.presence ?? 0)
        )
    }
}
