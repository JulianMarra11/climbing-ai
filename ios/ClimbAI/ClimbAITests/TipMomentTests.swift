import CoreGraphics
import Foundation
import Testing
@testable import ClimbAI

/// A climber in a 1000x2000 video: nose at 30% down, hips at 50%, left toe at 80% and
/// right toe a little higher at 75%, so they're 1000 px tall with their hips at
/// (500, 1000), left foot at (450, 1600) and right foot at (550, 1500).
private func body() -> [Landmark] {
    var points = Array(repeating: Landmark(x: 0.5, y: 0.5, z: 0, visibility: 1, presence: 1), count: 33)
    func set(_ i: Int, _ x: Double, _ y: Double) {
        points[i] = Landmark(x: x, y: y, z: 0, visibility: 1, presence: 1)
    }
    set(0, 0.5, 0.3)
    set(23, 0.45, 0.5); set(24, 0.55, 0.5)
    set(27, 0.45, 0.78); set(28, 0.55, 0.78)
    set(31, 0.45, 0.8); set(32, 0.55, 0.75)
    return points
}

/// 10 s at 15 fps, analyzed from a 30 fps video. `empty` frames have no climber.
private func clip(empty: Set<Int> = []) -> PoseClip {
    PoseClip(fps: 15, width: 1000, height: 2000, poses: (0..<150).map { i in
        PoseFrame(index: i * 2, tMs: Int((Double(i) * 1000 / 15).rounded()), landmarks: empty.contains(i) ? nil : body())
    })
}

private func tip(_ rule: String, at time: Double?, _ evidence: TipEvidence? = nil) -> ClimbTip {
    ClimbTip(rule: rule, message: "", timeS: time, title: rule, hint: "", kind: "fix", evidence: evidence)
}

/// Equal to within a hundredth of a pixel: 0.8 - 0.3 isn't exactly 0.5 in floating point.
private func close(_ a: CGPoint, _ b: CGPoint) -> Bool {
    abs(a.x - b.x) < 0.01 && abs(a.y - b.y) < 0.01
}

struct TipMomentTests {
    @Test func readsTheEvidenceTheDrawingNeeds() throws {
        let json = Data("""
        {"rule": "barn_door", "message": "", "time_s": 4.0, "title": "Barn door", "hint": "", "kind": "fix",
         "evidence": {"side": "right", "duration_s": 2.0, "max_offset": 0.21}}
        """.utf8)

        let tip = try JSONDecoder().decode(ClimbTip.self, from: json)

        #expect(tip.evidence == TipEvidence(side: "right", durationS: 2.0, maxOffset: 0.21))
    }

    @Test func oddEvidenceIsSkippedNotAnError() throws {
        // straight_arms sends a dict of shares; a tip without evidence must still decode.
        let json = Data("""
        [{"rule": "straight_arms", "message": "", "time_s": null, "title": "", "hint": "", "kind": "good",
          "evidence": {"straight_arm_share": {"left": 0.7}, "side": 3}},
         {"rule": "x", "message": "", "time_s": null, "title": "", "hint": "", "kind": "fix"}]
        """.utf8)

        let tips = try JSONDecoder().decode([ClimbTip].self, from: json)

        #expect(tips[0].evidence == TipEvidence())
        #expect(tips[1].evidence == nil)
    }

    @Test func wholeClimbTipsHaveNoMoment() {
        #expect(TipMoment.of(tip("bent_arms", at: nil), in: clip()) == nil)
    }

    @Test func playsTwoSecondsThenFreezesOnTheTipsFrame() throws {
        let moment = try #require(TipMoment.of(tip("big_reach", at: 6.0), in: clip()))

        #expect(moment.freezeAt == 6.0)
        #expect(moment.playFrom == 4.0)
    }

    @Test func aMomentNearTheStartPlaysFromZero() throws {
        let moment = try #require(TipMoment.of(tip("big_reach", at: 0.6), in: clip()))

        #expect(moment.playFrom == 0)
    }

    @Test func aBarnDoorFreezesHalfwayThroughTheStretch() throws {
        let moment = try #require(TipMoment.of(tip("barn_door", at: 4.0, TipEvidence(side: "right", durationS: 2.0)), in: clip()))

        #expect(moment.freezeAt == 5.0)
    }

    @Test func aBarnDoorToTheRightCirclesTheHipsAndPointsLeft() throws {
        let tip = tip("barn_door", at: 4.0, TipEvidence(side: "right", durationS: 2.0, maxOffset: 0.2))
        let drawing = try #require(TipMoment.of(tip, in: clip())?.drawing)

        #expect(close(drawing.circle, CGPoint(x: 500, y: 1000)))
        #expect(abs(drawing.radius - 120) < 0.01)
        // Circle edge (120) plus how far the hips hung out (20% of 1000 px), to the left.
        #expect(close(drawing.arrowTo, CGPoint(x: 180, y: 1000)))
    }

    @Test func aBarnDoorToTheLeftPointsRight() throws {
        let tip = tip("barn_door", at: 4.0, TipEvidence(side: "left", durationS: 2.0, maxOffset: 0.2))
        let drawing = try #require(TipMoment.of(tip, in: clip())?.drawing)

        #expect(close(drawing.arrowTo, CGPoint(x: 820, y: 1000)))
    }

    @Test func aBigReachCirclesTheLowerFootAndPointsUp() throws {
        let drawing = try #require(TipMoment.of(tip("big_reach", at: 6.0), in: clip())?.drawing)

        #expect(close(drawing.circle, CGPoint(x: 450, y: 1600)))
        #expect(close(drawing.arrowTo, CGPoint(x: 450, y: 1300)))
    }

    @Test func feetFirstCirclesTheFootThatSteppedUp() throws {
        let drawing = try #require(TipMoment.of(tip("feet_first", at: 6.0), in: clip())?.drawing)

        #expect(close(drawing.circle, CGPoint(x: 550, y: 1500)))
    }

    @Test func aFrameWithNoClimberUsesTheNearestOneWithAClimber() throws {
        // Frame 90 is 6.0 s; 89 and 90 have no climber, so 91 (the nearest after) is used.
        let moment = try #require(TipMoment.of(tip("big_reach", at: 6.0), in: clip(empty: [89, 90])))

        #expect(moment.freezeAt == 6.067)
        #expect(moment.drawing != nil)
    }

    @Test func noClimberNearbyStillReplaysButDrawsNothing() throws {
        let moment = try #require(TipMoment.of(tip("big_reach", at: 6.0), in: clip(empty: Set(80...100))))

        #expect(moment.freezeAt == 6.0)
        #expect(moment.drawing == nil)
    }

    @Test func rulesWithNothingToPointAtDrawNothing() throws {
        let moment = try #require(TipMoment.of(tip("some_new_rule", at: 6.0), in: clip()))

        #expect(moment.drawing == nil)
    }

    @Test func aspectFillCentresTheVideoAndCropsTheSides() {
        // A 1000x2000 video in a 400x600 view scales by max(400/1000, 600/2000) = 0.4,
        // so it's 400x800 on screen and 100 px are cropped off the top and bottom.
        let video = CGSize(width: 1000, height: 2000), view = CGSize(width: 400, height: 600)

        #expect(aspectFillScale(video: video, view: view) == 0.4)
        #expect(aspectFillPoint(CGPoint(x: 500, y: 1000), video: video, view: view) == CGPoint(x: 200, y: 300))
        #expect(aspectFillPoint(CGPoint(x: 0, y: 0), video: video, view: view) == CGPoint(x: 0, y: -100))
    }
}

struct ArrowTipTests {
    @Test func aShortArrowIsStretchedAlongTheSameLine() {
        let tip = TipDrawingView.arrowTip(from: CGPoint(x: 100, y: 100), to: CGPoint(x: 80, y: 100), minLength: 88)

        #expect(tip == CGPoint(x: 12, y: 100))
    }

    @Test func aLongArrowIsLeftAlone() {
        let tip = TipDrawingView.arrowTip(from: CGPoint(x: 100, y: 100), to: CGPoint(x: 100, y: -50), minLength: 88)

        #expect(tip == CGPoint(x: 100, y: -50))
    }
}
