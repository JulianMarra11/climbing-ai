import AVFoundation
import SwiftUI

/// Film a climb: live camera, timer, record button, countdown, zoom and flip;
/// then replay the take to keep it or redo it.
struct RecordScreen: View {
    @State private var camera = CameraRecorder()
    @State private var flow = RecordingFlow()
    @State private var access = Access.checking
    @State private var info: CameraInfo?
    @State private var zoom: CGFloat = 1
    @State private var countdown: TimeInterval = 0
    @State private var stoppedAt: Date?
    @State private var replay: Replay?
    @State private var savedNotice = false
    /// The kept take being analyzed and replayed with tips.
    @State private var results: URL?
    /// After the results: the kept take, its tips and poses, for the tips list and then
    /// the log screen.
    @State private var review: Review?

    struct Review: Equatable {
        var video: URL
        var tips: [ClimbTip]
        var clip: PoseClip?
        var logging = false
    }

    enum Access { case checking, allowed, denied }

    /// Countdown choices, cycled by the stopwatch button.
    static let countdowns: [TimeInterval] = [0, 5, 10]

    var body: some View {
        ZStack {
            Color.black.ignoresSafeArea()

            if let replay {
                ReplayView(player: replay.player).ignoresSafeArea()
            } else if access == .allowed {
                CameraPreview(session: camera.session).ignoresSafeArea()
            }

            VStack(spacing: 0) {
                timer.padding(.top, 24)
                Spacer()
                if savedNotice {
                    notice("Climb saved").padding(.bottom, 20)
                }
                if replay != nil {
                    reviewControls
                } else {
                    cameraControls
                }
            }
            .padding(.bottom, 28)

            if access == .denied {
                message("Camera access is off", "Turn it on in Settings to film your climbs.", settings: true)
            } else if access == .allowed, info == nil {
                message("No camera found", "Film on an iPhone with a camera.", settings: false)
            }

            countdownNumber

            if let results {
                ResultsScreen(video: results) { tips, clip in
                    // No tips (analysis failed and was skipped): nothing to list, go to the log.
                    review = Review(video: results, tips: tips, clip: clip, logging: tips.isEmpty)
                    self.results = nil
                }
                .transition(.opacity)
            }

            if let review {
                if review.logging {
                    LogScreen(video: review.video, tips: review.tips, onDone: finishLog)
                        .transition(.opacity)
                } else {
                    TipsScreen(video: review.video, tips: review.tips, clip: review.clip) {
                        self.review?.logging = true
                    }
                    .transition(.opacity)
                }
            }
        }
        .preferredColorScheme(.dark)
        .animation(.easeOut(duration: 0.3), value: results)
        .animation(.easeOut(duration: 0.3), value: review?.logging)
        .animation(.easeOut(duration: 0.3), value: review == nil)
        .animation(.easeOut(duration: 0.2), value: replay != nil)
        .animation(.easeOut(duration: 0.2), value: savedNotice)
        .sensoryFeedback(.impact(weight: .medium), trigger: isRecording)
        .task { await openCamera() }
        .task(id: flow.step) { await runCountdown() }
        .onChange(of: flow.step) { _, step in
            // Don't let the phone lock itself mid-climb: that would stop the recording.
            UIApplication.shared.isIdleTimerDisabled = isFilming(step)
        }
        .onDisappear {
            camera.stop()
            UIApplication.shared.isIdleTimerDisabled = false
        }
    }

    // MARK: Pieces of the screen

    private var timer: some View {
        TimelineView(.periodic(from: .now, by: 0.1)) { context in
            Text(timerText(timerSeconds(at: context.date)))
                .font(.system(size: 64, weight: .light))
                .monospacedDigit()
                .foregroundStyle(.white)
                .shadow(color: .black.opacity(0.35), radius: 10)
        }
        .opacity(isCountingDown ? 0 : 1)
    }

    @ViewBuilder
    private var countdownNumber: some View {
        if isCountingDown {
            TimelineView(.periodic(from: .now, by: 0.1)) { context in
                Text("\(flow.countdownLeft(at: context.date) ?? 0)")
                    .font(.system(size: 160, weight: .ultraLight))
                    .monospacedDigit()
                    .contentTransition(.numericText(countsDown: true))
                    .foregroundStyle(.white)
                    .shadow(color: .black.opacity(0.35), radius: 12)
                    .animation(.easeOut(duration: 0.25), value: flow.countdownLeft(at: context.date))
            }
            .allowsHitTesting(false)
        }
    }

    private var cameraControls: some View {
        VStack(spacing: 14) {
            zoomBubble
            HStack(spacing: 34) {
                iconButton("stopwatch", label: "Countdown") { nextCountdown() }
                    .overlay(alignment: .topTrailing) {
                        if countdown > 0 {
                            Text("\(Int(countdown))s")
                                .font(.system(size: 11, weight: .semibold))
                                .padding(.horizontal, 5)
                                .padding(.vertical, 2)
                                .background(Color.accentColor, in: Capsule())
                                .offset(x: 8, y: -2)
                        }
                    }
                    .opacity(flow.step == .ready ? 1 : 0)

                Button(action: recordPressed) {
                    RecordButton(recording: isRecording || isCountingDown)
                }
                .accessibilityLabel(isRecording ? "Stop" : isCountingDown ? "Cancel countdown" : "Record")

                iconButton("arrow.triangle.2.circlepath", label: "Flip camera") { flip() }
                    .opacity(flow.step == .ready ? 1 : 0)
            }
        }
    }

    private var reviewControls: some View {
        VStack(spacing: 22) {
            ProgressView(value: replay?.progress ?? 0)
                .progressViewStyle(.linear)
                .tint(.white)
                .padding(.horizontal, 40)
            HStack(spacing: 34) {
                iconButton("arrow.uturn.backward", label: "Redo") { redo() }
                Button(action: keep) {
                    RecordButton(recording: false, symbol: "checkmark")
                }
                .accessibilityLabel("Use this climb")
                Color.clear.frame(width: 44, height: 44)
            }
        }
    }

    @ViewBuilder
    private var zoomBubble: some View {
        if let choices = info?.zoomChoices, choices.count > 1 {
            Button {
                let next = (choices.firstIndex(of: zoom).map { $0 + 1 } ?? 0) % choices.count
                zoom = choices[next]
                camera.zoom(to: zoom)
            } label: {
                Text(String(format: "%.1fx", zoom))
                    .font(.system(size: 12, weight: .medium))
                    .monospacedDigit()
                    .foregroundStyle(.white)
                    .frame(width: 38, height: 38)
                    .background(.black.opacity(0.5), in: Circle())
            }
            .accessibilityLabel("Zoom")
        } else {
            Color.clear.frame(height: 38)
        }
    }

    private func iconButton(_ symbol: String, label: String, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            Image(systemName: symbol)
                .font(.system(size: 22, weight: .regular))
                .foregroundStyle(.white)
                .shadow(color: .black.opacity(0.35), radius: 6)
                .frame(width: 44, height: 44)
        }
        .accessibilityLabel(label)
    }

    private func notice(_ text: String) -> some View {
        Text(text)
            .font(.system(size: 14, weight: .medium))
            .foregroundStyle(.white)
            .padding(.horizontal, 16)
            .padding(.vertical, 9)
            .background(.ultraThinMaterial, in: Capsule())
            .transition(.opacity.combined(with: .move(edge: .bottom)))
    }

    private func message(_ title: String, _ detail: String, settings: Bool) -> some View {
        VStack(spacing: 8) {
            Text(title).font(.headline)
            Text(detail).font(.subheadline).foregroundStyle(.secondary)
            if settings {
                Button("Open Settings") {
                    if let url = URL(string: UIApplication.openSettingsURLString) {
                        UIApplication.shared.open(url)
                    }
                }
                .buttonStyle(.borderedProminent)
                .padding(.top, 8)
            }
        }
        .multilineTextAlignment(.center)
        .padding(32)
    }

    // MARK: What the buttons do

    private var isRecording: Bool {
        if case .recording = flow.step { true } else { false }
    }

    private var isCountingDown: Bool {
        if case .countingDown = flow.step { true } else { false }
    }

    private func isFilming(_ step: RecordingStep) -> Bool {
        switch step {
        case .countingDown, .recording: true
        default: false
        }
    }

    /// While replaying, the timer follows the replay; otherwise it's the flow's clock.
    private func timerSeconds(at now: Date) -> TimeInterval {
        if let replay, case .reviewing(_, let length) = flow.step {
            return replay.progress * length
        }
        return flow.elapsed(at: now)
    }

    private func openCamera() async {
        access = await CameraRecorder.requestAccess() ? .allowed : .denied
        guard access == .allowed else { return }
        camera.start(position: .back) { info = $0 }
    }

    private func recordPressed() {
        switch flow.step {
        case .ready:
            guard info != nil else { return }  // no camera to film with
            flow.start(at: .now, countdown: countdown)
            if isRecording {
                beginFilming()
            }
        case .countingDown:
            flow.cancelCountdown()
        case .recording:
            stoppedAt = .now
            camera.stopRecording()
        case .reviewing, .confirmed:
            break
        }
    }

    /// Checks the countdown often and starts filming the moment it runs out.
    private func runCountdown() async {
        while isCountingDown, !Task.isCancelled {
            if flow.tick(at: .now) {
                beginFilming()
                return
            }
            try? await Task.sleep(for: .milliseconds(50))
        }
    }

    private func beginFilming() {
        stoppedAt = nil
        camera.startRecording { video in
            if let video {
                flow.finish(video: video, at: stoppedAt ?? .now)
                replay = Replay(video: video)
            } else {
                flow.recordingFailed()
            }
        }
    }

    private func redo() {
        replay?.stop()
        replay = nil
        if let video = flow.redo() {
            try? FileManager.default.removeItem(at: video)
        }
    }

    private func keep() {
        guard case .reviewing(let video, let length) = flow.step else { return }
        replay?.stop()
        replay = nil
        flow.confirm()
        let filmedAt = (stoppedAt ?? .now) - length
        let kept = (try? Takes.keep(video, in: Takes.folder, filmedAt: filmedAt)) ?? video
        camera.stop()  // not needed while the results show; saves battery
        results = kept
    }

    /// Back to the camera once the climb is logged or skipped. Keeping the log on the
    /// phone comes with the history list; for now only the notice shows it was saved.
    private func finishLog(_ log: ClimbLog?) {
        review = nil
        flow = RecordingFlow()
        camera.start(position: info?.position ?? .back) { newInfo in if let newInfo { info = newInfo } }
        guard log != nil else { return }
        savedNotice = true
        Task {
            try? await Task.sleep(for: .seconds(1.8))
            savedNotice = false
        }
    }

    private func nextCountdown() {
        let index = Self.countdowns.firstIndex(of: countdown) ?? 0
        countdown = Self.countdowns[(index + 1) % Self.countdowns.count]
    }

    private func flip() {
        let next: AVCaptureDevice.Position = info?.position == .front ? .back : .front
        camera.start(position: next) { newInfo in
            if let newInfo {
                info = newInfo
                zoom = 1
            }
        }
    }
}

/// A dotted ring around the accent colour: a circle when ready, a smaller rounded square
/// while recording (press it to stop).
struct RecordButton: View {
    var recording: Bool
    var symbol: String?

    var body: some View {
        ZStack {
            Circle()
                .strokeBorder(.white.opacity(0.85), style: StrokeStyle(lineWidth: 3, lineCap: .round, dash: [0.1, 7]))
                .frame(width: 86, height: 86)
            RoundedRectangle(cornerRadius: recording ? 10 : 33, style: .continuous)
                .fill(Color.accentColor)
                .frame(width: recording ? 38 : 66, height: recording ? 38 : 66)
            if let symbol {
                Image(systemName: symbol)
                    .font(.system(size: 24, weight: .semibold))
                    .foregroundStyle(.white)
            }
        }
        .animation(.spring(duration: 0.3, bounce: 0.2), value: recording)
        .contentShape(Circle())
    }
}

#Preview {
    RecordScreen()
}
