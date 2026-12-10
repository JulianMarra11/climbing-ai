import Foundation
import Testing
@testable import ClimbAI

struct PoseDataTests {
    // The same cases as test_frame_step in tests/test_pose.py.
    @Test(arguments: [
        (30.0, 15.0 as Double?, 2),  // every 2nd frame
        (60, 15, 4),                 // phones often film at 60
        (30, 10, 3),
        (25, 15, 2),                 // 1.67 rounds to 2
        (15, 15, 1),                 // already at the target
        (10, 15, 1),                 // slower than the target: never skip
        (30, nil, 1),                // no target: every frame
        (37.5, 15, 2),               // 2.5 rounds to the even 2, as in Python
    ])
    func frameStepMatchesPython(fps: Double, target: Double?, step: Int) {
        #expect(frameStep(fps: fps, targetFPS: target) == step)
    }

    @Test func timestampsComeFromTheVideoWhenTheyMakeSense() {
        #expect(frameTimestamp(elapsedMs: 66.6667, index: 2, fps: 30, lastMs: 0) == 67)
    }

    @Test func aReadThatStopsAfterOneFrameIsCaught() {
        // What CI saw: a 1 s clip at 30 fps where the decoder gave up after a frame or two.
        #expect(readStoppedEarly(framesRead: 1, duration: 1, fps: 30))
        #expect(readStoppedEarly(framesRead: 2, duration: 1, fps: 30))
    }

    @Test func aWholeReadIsNotFlagged() {
        #expect(!readStoppedEarly(framesRead: 30, duration: 1, fps: 30))
        #expect(!readStoppedEarly(framesRead: 29, duration: 1, fps: 30))   // a trimmed frame
        #expect(!readStoppedEarly(framesRead: 1, duration: 1.0 / 30, fps: 30))  // one-frame clip
    }

    @Test func anUnknownLengthIsNeverFlagged() {
        #expect(!readStoppedEarly(framesRead: 1, duration: 0, fps: 30))
        #expect(!readStoppedEarly(framesRead: 1, duration: .nan, fps: 30))
    }

    @Test func brokenTimestampsFallBackToTheFrameNumber() {
        #expect(frameTimestamp(elapsedMs: nil, index: 3, fps: 30, lastMs: 67) == 100)
        #expect(frameTimestamp(elapsedMs: .nan, index: 3, fps: 30, lastMs: 67) == 100)
        #expect(frameTimestamp(elapsedMs: 50, index: 3, fps: 30, lastMs: 67) == 100)  // went backwards
    }

    @Test func timestampsAlwaysIncrease() {
        // Frame 1 at 30 fps would round to 33, but the last one was already 40.
        #expect(frameTimestamp(elapsedMs: 20, index: 1, fps: 30, lastMs: 40) == 41)
    }

    @Test func jsonMatchesWhatTheServerExpects() throws {
        let point = Landmark(x: 0.123456, y: 0.5, z: -0.00004, visibility: 0.99999, presence: 1)
        let clip = PoseClip(fps: 15, width: 1080, height: 1920, poses: [
            PoseFrame(index: 0, tMs: 0, landmarks: [point]),
            PoseFrame(index: 2, tMs: 67, landmarks: nil),
        ])
        let json = try JSONSerialization.jsonObject(with: JSONEncoder().encode(clip)) as! [String: Any]

        #expect(json["fps"] as? Double == 15)
        #expect(json["width"] as? Int == 1080)
        #expect(json["height"] as? Int == 1920)
        let poses = json["poses"] as! [[String: Any]]
        #expect(poses[0]["t_ms"] as? Int == 0)
        let first = (poses[0]["landmarks"] as! [[String: Double]])[0]
        #expect(first == ["x": 0.1235, "y": 0.5, "z": 0, "visibility": 1, "presence": 1])
        // A frame without a climber must say so with null, not leave the key out.
        #expect(poses[1].keys.contains("landmarks"))
        #expect(poses[1]["landmarks"] is NSNull)
    }
}
