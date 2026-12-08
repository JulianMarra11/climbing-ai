import Foundation
import Testing
@testable import ClimbAI

struct RecordingFlowTests {
    let start = Date(timeIntervalSinceReferenceDate: 1000)
    let video = URL(filePath: "/tmp/take.mov")

    @Test func recordStopAndConfirm() {
        var flow = RecordingFlow()
        #expect(flow.step == .ready)
        flow.start(at: start)
        #expect(flow.step == .recording(startedAt: start))
        flow.finish(video: video, at: start + 42)
        #expect(flow.step == .reviewing(video: video, duration: 42))
        flow.confirm()
        #expect(flow.step == .confirmed(video: video, duration: 42))
    }

    @Test func redoGoesBackToTheCameraAndHandsBackTheTake() {
        var flow = RecordingFlow()
        flow.start(at: start)
        flow.finish(video: video, at: start + 5)
        #expect(flow.redo() == video)
        #expect(flow.step == .ready)
    }

    @Test func buttonsAtTheWrongStepChangeNothing() {
        var flow = RecordingFlow()
        #expect(flow.redo() == nil)
        flow.confirm()
        flow.finish(video: video, at: start)
        #expect(flow.step == .ready)

        flow.start(at: start)
        flow.start(at: start + 3)  // double tap on record
        flow.confirm()
        #expect(flow.step == .recording(startedAt: start))
    }

    @Test func failedRecordingGoesBackToTheCamera() {
        var flow = RecordingFlow()
        flow.recordingFailed()  // not recording: nothing happens
        #expect(flow.step == .ready)
        flow.start(at: start)
        flow.recordingFailed()
        #expect(flow.step == .ready)
    }

    @Test func countdownThenRecording() {
        var flow = RecordingFlow()
        flow.start(at: start, countdown: 10)
        #expect(flow.step == .countingDown(endsAt: start + 10))
        #expect(flow.countdownLeft(at: start) == 10)
        #expect(flow.countdownLeft(at: start + 7.2) == 3)
        #expect(flow.elapsed(at: start + 5) == 0)

        #expect(flow.tick(at: start + 9.9) == false)
        #expect(flow.step == .countingDown(endsAt: start + 10))

        // The timer starts from when the countdown ended, even if the tick came a little late.
        #expect(flow.tick(at: start + 10.03) == true)
        #expect(flow.step == .recording(startedAt: start + 10))
        #expect(flow.countdownLeft(at: start + 11) == nil)
        #expect(flow.tick(at: start + 11) == false)
    }

    @Test func countdownCanBeCancelled() {
        var flow = RecordingFlow()
        flow.start(at: start, countdown: 5)
        flow.start(at: start + 1)  // record pressed again: still counting down
        #expect(flow.step == .countingDown(endsAt: start + 5))
        flow.cancelCountdown()
        #expect(flow.step == .ready)

        flow.start(at: start)
        flow.cancelCountdown()  // nothing to cancel while recording
        #expect(flow.step == .recording(startedAt: start))
    }

    @Test func timerCountsWhileRecordingThenHoldsTheTakesLength() {
        var flow = RecordingFlow()
        #expect(flow.elapsed(at: start + 10) == 0)
        flow.start(at: start)
        #expect(flow.elapsed(at: start + 7.5) == 7.5)
        #expect(flow.elapsed(at: start - 1) == 0)  // clock went backwards
        flow.finish(video: video, at: start + 12)
        #expect(flow.elapsed(at: start + 100) == 12)
    }

    @Test(arguments: [
        (0.0, "0:00"),
        (7.9, "0:07"),
        (65, "1:05"),
        (600, "10:00"),
        (3723, "1:02:03"),
        (-3, "0:00"),
    ])
    func timerText(seconds: TimeInterval, expected: String) {
        #expect(ClimbAI.timerText(seconds) == expected)
    }
}
