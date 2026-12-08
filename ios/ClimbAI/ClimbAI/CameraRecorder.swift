import AVFoundation

/// Zoom buttons to offer, as the climber sees them (0.5x, 1x, 2x), for a camera whose
/// zoom factor can run from `minFactor` to `maxFactor`.
/// `multiplier` turns a camera factor into the shown value: it's 0.5 on iPhones with an
/// ultra-wide lens, where factor 1 is the 0.5x view, and 1 everywhere else.
nonisolated func zoomChoices(minFactor: CGFloat, maxFactor: CGFloat, multiplier: CGFloat) -> [CGFloat] {
    [0.5, 1, 2].filter { shown in
        let factor = shown / multiplier
        return factor >= minFactor - 0.001 && factor <= maxFactor + 0.001
    }
}

/// What the screen needs to know about the camera in use.
nonisolated struct CameraInfo: Equatable, Sendable {
    var position: AVCaptureDevice.Position
    var zoomChoices: [CGFloat]
}

/// Films video (no sound) from the iPhone camera into a file.
///
/// AVFoundation's calls can take a moment and must not freeze the screen, so all of the
/// camera work runs on its own queue; results come back to the main thread through the
/// completion handlers. That's also why this class is `@unchecked Sendable`: every
/// property is only touched on `queue`, which Swift can't check by itself.
nonisolated final class CameraRecorder: NSObject, @unchecked Sendable {
    /// Shown by the preview on screen.
    let session = AVCaptureSession()

    private let queue = DispatchQueue(label: "ClimbAI.camera")
    private let output = AVCaptureMovieFileOutput()
    private var input: AVCaptureDeviceInput?
    private var multiplier: CGFloat = 1
    private var finished: (@Sendable (URL?) -> Void)?

    /// Asks for camera access the first time; true if the climber allowed it.
    static func requestAccess() async -> Bool {
        switch AVCaptureDevice.authorizationStatus(for: .video) {
        case .authorized: true
        case .notDetermined: await AVCaptureDevice.requestAccess(for: .video)
        default: false
        }
    }

    /// Turns the camera on, facing `position`. `done` gets nil if there's no such camera
    /// (as in the Simulator).
    func start(position: AVCaptureDevice.Position, done: @escaping @MainActor @Sendable (CameraInfo?) -> Void) {
        queue.async {
            let info = self.useCamera(position)
            if info != nil, !self.session.isRunning {
                self.session.startRunning()
            }
            Task { @MainActor in done(info) }
        }
    }

    func stop() {
        queue.async {
            if self.session.isRunning {
                self.session.stopRunning()
            }
        }
    }

    /// Zooms to a value from `CameraInfo.zoomChoices`, such as 0.5 or 2.
    func zoom(to shown: CGFloat) {
        queue.async {
            guard let device = self.input?.device else { return }
            let factor = shown / self.multiplier
            do {
                try device.lockForConfiguration()
                device.videoZoomFactor = min(max(factor, device.minAvailableVideoZoomFactor), device.maxAvailableVideoZoomFactor)
                device.unlockForConfiguration()
            } catch {
                // Another app holds the camera's settings; keep the current zoom.
            }
        }
    }

    /// Starts filming into a new file. `finished` gets the file once filming has stopped
    /// and the file is complete, or nil if filming failed.
    func startRecording(finished: @escaping @MainActor @Sendable (URL?) -> Void) {
        queue.async {
            guard self.session.isRunning, !self.output.isRecording else {
                Task { @MainActor in finished(nil) }
                return
            }
            self.finished = { url in Task { @MainActor in finished(url) } }
            let file = FileManager.default.temporaryDirectory
                .appendingPathComponent("climb-\(UUID().uuidString).mov")
            self.output.startRecording(to: file, recordingDelegate: self)
        }
    }

    func stopRecording() {
        queue.async {
            if self.output.isRecording {
                self.output.stopRecording()
            }
        }
    }

    /// Swaps the session's camera. Runs on `queue`.
    private func useCamera(_ position: AVCaptureDevice.Position) -> CameraInfo? {
        guard let device = Self.bestCamera(position),
              let newInput = try? AVCaptureDeviceInput(device: device)
        else { return nil }

        session.beginConfiguration()
        defer { session.commitConfiguration() }
        session.sessionPreset = .high
        if let input {
            session.removeInput(input)
        }
        guard session.canAddInput(newInput) else {
            if let input { session.addInput(input) }
            return nil
        }
        session.addInput(newInput)
        input = newInput
        if !session.outputs.contains(output), session.canAddOutput(output) {
            session.addOutput(output)
        }
        // Film upright: the app only runs in portrait.
        if let connection = output.connection(with: .video), connection.isVideoRotationAngleSupported(90) {
            connection.videoRotationAngle = 90
        }

        multiplier = device.displayVideoZoomFactorMultiplier
        let choices = zoomChoices(
            minFactor: device.minAvailableVideoZoomFactor,
            maxFactor: device.maxAvailableVideoZoomFactor,
            multiplier: multiplier
        )
        // Open at 1x. On ultra-wide iPhones the camera would otherwise open at 0.5x.
        if (try? device.lockForConfiguration()) != nil {
            device.videoZoomFactor = min(max(1 / multiplier, device.minAvailableVideoZoomFactor), device.maxAvailableVideoZoomFactor)
            device.unlockForConfiguration()
        }
        return CameraInfo(position: position, zoomChoices: choices)
    }

    /// The back camera that can zoom out furthest, so a whole wall fits in the frame.
    private static func bestCamera(_ position: AVCaptureDevice.Position) -> AVCaptureDevice? {
        let types: [AVCaptureDevice.DeviceType] = position == .back
            ? [.builtInTripleCamera, .builtInDualWideCamera, .builtInWideAngleCamera]
            : [.builtInWideAngleCamera]
        for type in types {
            if let device = AVCaptureDevice.default(type, for: .video, position: position) {
                return device
            }
        }
        return nil
    }
}

extension CameraRecorder: AVCaptureFileOutputRecordingDelegate {
    func fileOutput(
        _ output: AVCaptureFileOutput,
        didFinishRecordingTo file: URL,
        from connections: [AVCaptureConnection],
        error: Error?
    ) {
        // Some "errors" still leave a complete video, e.g. when the phone gets a call.
        let complete = error == nil
            || (error as NSError?)?.userInfo[AVErrorRecordingSuccessfullyFinishedKey] as? Bool == true
        if !complete {
            try? FileManager.default.removeItem(at: file)
        }
        queue.async {
            self.finished?(complete ? file : nil)
            self.finished = nil
        }
    }
}
