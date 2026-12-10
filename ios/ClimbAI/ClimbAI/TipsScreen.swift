import SwiftUI

/// After the replay: every tip in a list. Tapping a tip with a moment replays that moment
/// and freezes on it with a circle and arrow drawn on the body. Then on to the log screen.
struct TipsScreen: View {
    let video: URL
    let tips: [ClimbTip]
    /// The poses found on the phone; nil if analysis failed (then nothing can replay).
    let clip: PoseClip?
    var onNext: () -> Void

    @State private var open: OpenMoment?

    struct OpenMoment: Identifiable {
        let id = UUID()
        var tip: ClimbTip
        var moment: TipMoment
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            Text("Your tips")
                .font(.system(size: 28, weight: .semibold))
                .padding(.horizontal, 20)
                .padding(.top, 24)
            Text("Tap a tip to see the moment")
                .font(.system(size: 15))
                .foregroundStyle(.white.opacity(0.55))
                .padding(.horizontal, 20)
                .padding(.top, 4)

            ScrollView {
                VStack(spacing: 10) {
                    ForEach(tips, id: \.self) { tip in
                        row(tip)
                    }
                }
                .padding(.horizontal, 20)
                .padding(.top, 20)
            }

            Button(action: onNext) {
                Text("Log climb")
                    .font(.system(size: 17, weight: .semibold))
                    .frame(maxWidth: .infinity, minHeight: 54)
                    .background(Color.accentColor, in: Capsule())
            }
            .padding(.horizontal, 20)
            .padding(.vertical, 12)
        }
        .foregroundStyle(.white)
        .background(Color.black.ignoresSafeArea())
        .preferredColorScheme(.dark)
        .fullScreenCover(item: $open) { open in
            MomentView(video: video, tip: open.tip, moment: open.moment, videoSize: videoSize)
        }
    }

    private var videoSize: CGSize {
        CGSize(width: clip?.width ?? 0, height: clip?.height ?? 0)
    }

    @ViewBuilder
    private func row(_ tip: ClimbTip) -> some View {
        if let clip, let moment = TipMoment.of(tip, in: clip) {
            Button { open = OpenMoment(tip: tip, moment: moment) } label: {
                TipCard(tip: tip)
                    .overlay(alignment: .trailing) {
                        Image(systemName: "play.fill")
                            .font(.system(size: 12))
                            .foregroundStyle(.white.opacity(0.7))
                            .frame(width: 30, height: 30)
                            .background(Color.white.opacity(0.1), in: Circle())
                            .padding(.trailing, 12)
                    }
            }
            .accessibilityHint("Replays this moment")
        } else {
            // About the whole climb: no single moment to show.
            TipCard(tip: tip)
        }
    }
}

/// One tip's moment, full screen: plays the seconds before it once, then holds the frame
/// and draws a circle on the body part and an arrow to where it should go.
struct MomentView: View {
    let tip: ClimbTip
    let moment: TipMoment
    let videoSize: CGSize

    @Environment(\.dismiss) private var dismiss
    @State private var player: ClipPlayer
    @State private var held = false
    @State private var replays = 0

    init(video: URL, tip: ClimbTip, moment: TipMoment, videoSize: CGSize) {
        self.tip = tip
        self.moment = moment
        self.videoSize = videoSize
        _player = State(initialValue: ClipPlayer(video: video))
    }

    var body: some View {
        ZStack {
            Color.black.ignoresSafeArea()
            ReplayView(player: player.player).ignoresSafeArea()
            if held, let drawing = moment.drawing {
                TipDrawingView(drawing: drawing, videoSize: videoSize)
                    .ignoresSafeArea()
                    .id(replays)  // draws itself in again after each replay
            }

            VStack(spacing: 0) {
                HStack {
                    roundButton("xmark", label: "Close") { dismiss() }
                    Spacer()
                    if held {
                        roundButton("arrow.counterclockwise", label: "Replay") { play() }
                            .transition(.opacity)
                    }
                }
                .padding(.horizontal, 16)
                .padding(.top, 8)
                Spacer()
                TipCard(tip: tip)
                    .padding(.horizontal, 16)
                    .padding(.bottom, 24)
            }
        }
        .preferredColorScheme(.dark)
        .animation(.easeOut(duration: 0.25), value: held)
        .onAppear(perform: play)
        .onDisappear { player.stop() }
    }

    private func play() {
        held = false
        replays += 1
        player.playMoment(from: moment.playFrom, to: moment.freezeAt) { held = true }
    }

    private func roundButton(_ symbol: String, label: String, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            Image(systemName: symbol)
                .font(.system(size: 16, weight: .semibold))
                .foregroundStyle(.white)
                .frame(width: 40, height: 40)
                .background(.black.opacity(0.45), in: Circle())
        }
        .accessibilityLabel(label)
    }
}

/// The purple circle and arrow over the held frame. They draw themselves in: the circle
/// first, then the arrow grows out of it. A thin white edge keeps them visible on any wall.
struct TipDrawingView: View {
    let drawing: TipDrawing
    let videoSize: CGSize

    @State private var shown = 0.0

    /// On screen, never smaller than this, so a climber far from the camera still gets
    /// a drawing you can see.
    static let minRadius = 24.0
    static let minArrow = 64.0

    var body: some View {
        GeometryReader { geometry in
            let scale = aspectFillScale(video: videoSize, view: geometry.size)
            let centre = aspectFillPoint(drawing.circle, video: videoSize, view: geometry.size)
            let radius = max(drawing.radius * scale, Self.minRadius)
            let tip = Self.arrowTip(from: centre, to: aspectFillPoint(drawing.arrowTo, video: videoSize, view: geometry.size),
                                    minLength: radius + Self.minArrow)
            ZStack {
                ForEach([(Color.white.opacity(0.9), 8.0), (Color.accentColor, 4.5)], id: \.1) { colour, width in
                    Circle()
                        .trim(from: 0, to: min(1, shown * 2))
                        .rotation(.degrees(-90))
                        .stroke(colour, style: StrokeStyle(lineWidth: width, lineCap: .round))
                        .frame(width: radius * 2, height: radius * 2)
                        .position(centre)
                    Arrow(from: centre, to: tip, startGap: radius + 6)
                        .trim(from: 0, to: max(0, shown * 2 - 1))
                        .stroke(colour, style: StrokeStyle(lineWidth: width, lineCap: .round, lineJoin: .round))
                }
            }
            .shadow(color: .black.opacity(0.35), radius: 4)
        }
        .allowsHitTesting(false)
        .accessibilityHidden(true)
        .onAppear {
            withAnimation(.easeOut(duration: 0.7)) { shown = 1 }
        }
    }

    /// `to`, moved further out along the same line if it's closer than `minLength`.
    static func arrowTip(from: CGPoint, to: CGPoint, minLength: Double) -> CGPoint {
        let dx = to.x - from.x, dy = to.y - from.y
        let length = (dx * dx + dy * dy).squareRoot()
        guard length > 0, length < minLength else { return to }
        return CGPoint(x: from.x + dx / length * minLength, y: from.y + dy / length * minLength)
    }
}

/// A straight line from just outside a circle to `to`, with an arrowhead there.
struct Arrow: Shape {
    var from: CGPoint
    var to: CGPoint
    /// How far from `from` the line starts, so it begins at the circle's edge.
    var startGap: Double

    func path(in rect: CGRect) -> Path {
        let dx = to.x - from.x, dy = to.y - from.y
        let length = (dx * dx + dy * dy).squareRoot()
        guard length > startGap else { return Path() }
        let ux = dx / length, uy = dy / length
        let start = CGPoint(x: from.x + ux * startGap, y: from.y + uy * startGap)
        let head = 16.0
        var path = Path()
        path.move(to: start)
        path.addLine(to: to)
        // Two short lines back from the tip, 30° either side of the shaft.
        for angle in [Double.pi / 6, -Double.pi / 6] {
            let c = cos(angle), s = sin(angle)
            let bx = -(ux * c - uy * s), by = -(ux * s + uy * c)
            path.move(to: to)
            path.addLine(to: CGPoint(x: to.x + bx * head, y: to.y + by * head))
        }
        return path
    }
}
