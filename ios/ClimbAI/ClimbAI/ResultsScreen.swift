import SwiftUI

/// After a take is kept: finds the pose on the phone and gets tips from the server while
/// the climb plays dimmed at 2x behind a progress ring, then replays the climb with a
/// small card for each tip at its moment. Tips about the whole climb follow at the end.
struct ResultsScreen: View {
    let video: URL
    /// Called once the climber has seen everything, with the tips and the poses found on
    /// the phone (nil if analysis failed and was skipped). The tips list is next.
    var onFinished: ([ClimbTip], PoseClip?) -> Void

    @State private var player: ClipPlayer
    @State private var step = Step.analyzing
    @State private var progress = 0.0
    @State private var tips: [ClimbTip] = []
    @State private var clip: PoseClip?
    @State private var endTip: ClimbTip?
    @State private var attempt = 0

    enum Step: Equatable {
        case analyzing
        case replaying
        case wholeClimb
        case failed(String)
    }

    /// Pose detection's share of the ring; the server's answer fills the rest.
    static let poseShare = 0.85

    init(video: URL, onFinished: @escaping ([ClimbTip], PoseClip?) -> Void) {
        self.video = video
        self.onFinished = onFinished
        _player = State(initialValue: ClipPlayer(video: video))
    }

    var body: some View {
        ZStack {
            Color.black.ignoresSafeArea()
            ReplayView(player: player.player).ignoresSafeArea()
            Color.black
                .opacity(step == .replaying ? 0 : 0.62)
                .ignoresSafeArea()
                .animation(.easeOut(duration: 0.4), value: step)

            VStack(spacing: 0) {
                Text(timerText(player.time))
                    .font(.system(size: 64, weight: .light))
                    .monospacedDigit()
                    .foregroundStyle(.white.opacity(step == .replaying ? 1 : 0.5))
                    .shadow(color: .black.opacity(0.35), radius: 10)
                    .padding(.top, 24)
                Spacer()
                if let tip = shownTip {
                    TipCard(tip: tip)
                        .id(tip)
                        .transition(.opacity.combined(with: .offset(y: 8)))
                        .padding(.horizontal, 16)
                        .padding(.bottom, 18)
                }
                if step == .replaying {
                    ProgressView(value: player.length > 0 ? min(1, player.time / player.length) : 0)
                        .progressViewStyle(.linear)
                        .tint(.white)
                        .padding(.horizontal, 40)
                }
            }
            .padding(.bottom, 40)
            .animation(.easeOut(duration: 0.35), value: shownTip)

            switch step {
            case .analyzing:
                analyzingRing
            case .failed(let reason):
                failure(reason)
            case .replaying, .wholeClimb:
                EmptyView()
            }
        }
        .preferredColorScheme(.dark)
        .task(id: attempt) { await analyze() }
        .onDisappear { player.stop() }
    }

    private var shownTip: ClimbTip? {
        switch step {
        case .replaying: tipShowing(at: player.time, in: tips)
        case .wholeClimb: endTip
        default: nil
        }
    }

    private var analyzingRing: some View {
        VStack(spacing: 14) {
            ZStack {
                Circle().stroke(.white.opacity(0.18), lineWidth: 5)
                Circle()
                    .trim(from: 0, to: progress)
                    .stroke(Color.accentColor, style: StrokeStyle(lineWidth: 5, lineCap: .round))
                    .rotationEffect(.degrees(-90))
                    .animation(.easeOut(duration: 0.3), value: progress)
                Text("\(Int(progress * 100))%")
                    .font(.system(size: 20, weight: .light))
                    .monospacedDigit()
            }
            .frame(width: 96, height: 96)
            Text("Analyzing your climb")
                .font(.system(size: 14))
                .foregroundStyle(.white.opacity(0.75))
        }
        .overlay(alignment: .top) {
            Text("2x")
                .font(.system(size: 12, weight: .medium))
                .padding(.horizontal, 9)
                .padding(.vertical, 4)
                .background(.black.opacity(0.35), in: Capsule())
                .offset(y: -60)
        }
    }

    private func failure(_ reason: String) -> some View {
        VStack(spacing: 14) {
            Text(reason)
                .font(.system(size: 15))
                .multilineTextAlignment(.center)
                .padding(.horizontal, 36)
            Button("Try again") { attempt += 1 }
                .buttonStyle(.borderedProminent)
            Button("Skip") { onFinished([], nil) }
                .foregroundStyle(.white.opacity(0.75))
        }
    }

    private func analyze() async {
        step = .analyzing
        progress = 0
        player.loop(rate: 2)
        do {
            let found = try await PoseDetector.extractPoses(from: video) { fraction in
                Task { @MainActor in progress = max(progress, fraction * Self.poseShare) }
            }
            clip = found
            progress = Self.poseShare
            tips = try await AnalysisClient().analyze(found)
            progress = 1
            try await Task.sleep(for: .milliseconds(400))
            step = .replaying
            player.playOnce { Task { await showWholeClimbTips() } }
        } catch is CancellationError {
            // The screen closed mid-way; nothing to show.
        } catch {
            step = .failed(error.localizedDescription)
        }
    }

    /// Over the last frame, one card per whole-climb tip, then on to the next screen.
    private func showWholeClimbTips() async {
        let whole = tips.filter { $0.timeS == nil }
        step = .wholeClimb
        for tip in whole {
            endTip = tip
            try? await Task.sleep(for: .seconds(tipShowSeconds))
        }
        endTip = nil
        onFinished(tips, clip)
    }
}

/// A small dark card: a purple check for something done well, a grey arrow for something
/// to work on, then the tip's short title and hint.
struct TipCard: View {
    let tip: ClimbTip

    var body: some View {
        HStack(spacing: 12) {
            RoundedRectangle(cornerRadius: 10, style: .continuous)
                .fill(tip.isGood ? Color.accentColor : Color.white.opacity(0.14))
                .frame(width: 34, height: 34)
                .overlay {
                    Image(systemName: tip.isGood ? "checkmark" : "arrow.up.right")
                        .font(.system(size: 15, weight: .semibold))
                        .foregroundStyle(.white)
                }
            VStack(alignment: .leading, spacing: 2) {
                Text(tip.title)
                    .font(.system(size: 15, weight: .semibold))
                Text(tip.hint)
                    .font(.system(size: 13))
                    .foregroundStyle(.white.opacity(0.7))
            }
            Spacer(minLength: 0)
        }
        .foregroundStyle(.white)
        .padding(.horizontal, 12)
        .padding(.vertical, 10)
        .background(Color(white: 0.11).opacity(0.82), in: RoundedRectangle(cornerRadius: 20, style: .continuous))
        .accessibilityElement(children: .combine)
        .accessibilityLabel("\(tip.isGood ? "Done well" : "To work on"): \(tip.title). \(tip.hint)")
    }
}
