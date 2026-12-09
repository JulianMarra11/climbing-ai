import Foundation
import Testing
@testable import ClimbAI

/// The server's answer for a climb, shortened from a real one.
private let serverAnswer = Data("""
{"frames": 558, "frames_with_pose": 483, "metrics": {"duration_s": 37.2},
 "feedback": [
  {"rule": "barn_door", "message": "Your hips hung right of your holds for 1 s, ...", "time_s": 7.0,
   "evidence": {"side": "right"}, "title": "Barn door", "hint": "Flag your left leg to stay square", "kind": "fix"},
  {"rule": "feet_first", "message": "You stepped your feet up before this move, ...", "time_s": 10.47,
   "evidence": {}, "title": "Feet first", "hint": "You stepped up, then reached", "kind": "good"},
  {"rule": "smooth_climbing", "message": "You never stopped for 3 s or more, ...", "time_s": null,
   "evidence": {}, "title": "Smooth climbing", "hint": "You kept moving, no long stops", "kind": "good"}
 ]}
""".utf8)

private func response(_ status: Int) -> HTTPURLResponse {
    HTTPURLResponse(url: AnalysisClient.liveServer, statusCode: status, httpVersion: nil, headerFields: nil)!
}

private let clip = PoseClip(fps: 15, width: 1080, height: 1920, poses: [PoseFrame(index: 0, tMs: 0, landmarks: nil)])

struct AnalysisClientTests {
    @Test func readsTheTipsFromTheServersAnswer() throws {
        let tips = try AnalysisClient.tips(from: serverAnswer, response: response(200))

        #expect(tips.map(\.title) == ["Barn door", "Feet first", "Smooth climbing"])
        #expect(tips.map(\.isGood) == [false, true, true])
        #expect(tips[0].timeS == 7.0)
        #expect(tips[2].timeS == nil)  // about the whole climb
    }

    @Test func showsTheServersOwnReasonForABadClip() {
        let problem = Data(#"{"detail": "Pose data too large (max 25 MB)."}"#.utf8)

        #expect(throws: AnalysisError.server("Pose data too large (max 25 MB).")) {
            try AnalysisClient.tips(from: problem, response: response(413))
        }
    }

    @Test func otherFailuresGetAPlainMessage() {
        // FastAPI's validation errors have a list in "detail", not a sentence.
        let validation = Data(#"{"detail": [{"loc": ["body", "fps"], "msg": "bad"}]}"#.utf8)

        #expect(throws: AnalysisError.server("The server couldn't analyze this climb (error 422). Try again in a minute.")) {
            try AnalysisClient.tips(from: validation, response: response(422))
        }
        #expect(throws: AnalysisError.server("The server couldn't analyze this climb (error 502). Try again in a minute.")) {
            try AnalysisClient.tips(from: Data(), response: response(502))
        }
    }

    @Test func postsThePosesAsJSONAndWaitsForASleepingServer() throws {
        let request = try AnalysisClient().request(for: clip)

        #expect(request.url?.absoluteString == "https://climbing-ai.onrender.com/analyze-poses")
        #expect(request.httpMethod == "POST")
        #expect(request.value(forHTTPHeaderField: "Content-Type") == "application/json")
        #expect(request.timeoutInterval >= 120)
        #expect(try JSONDecoder().decode(PoseClip.self, from: request.httpBody!) == clip)
    }

    @Test(.serialized, arguments: [true, false])
    func analyzeTalksToTheServer(online: Bool) async throws {
        FakeServer.answer = online ? .success(serverAnswer) : .failure(URLError(.notConnectedToInternet))
        let configuration = URLSessionConfiguration.ephemeral
        configuration.protocolClasses = [FakeServer.self]
        let client = AnalysisClient(session: URLSession(configuration: configuration))

        if online {
            #expect(try await client.analyze(clip).count == 3)
        } else {
            await #expect(throws: AnalysisError.offline) { try await client.analyze(clip) }
        }
    }
}

struct TipTimingTests {
    let tips = [
        ClimbTip(rule: "a", message: "", timeS: 2.0, title: "A", hint: "", kind: "fix"),
        ClimbTip(rule: "b", message: "", timeS: 3.0, title: "B", hint: "", kind: "good"),
        ClimbTip(rule: "c", message: "", timeS: nil, title: "C", hint: "", kind: "good"),
    ]

    @Test func eachTipShowsFromItsMomentForAFewSeconds() {
        #expect(tipShowing(at: 1.9, in: tips) == nil)
        #expect(tipShowing(at: 2.0, in: tips)?.title == "A")
        #expect(tipShowing(at: 2.9, in: tips)?.title == "A")
        #expect(tipShowing(at: 5.4, in: tips)?.title == "B")
        #expect(tipShowing(at: 5.5, in: tips) == nil)  // 3.0 + 2.5 s
    }

    @Test func aNewTipReplacesTheOneBefore() {
        #expect(tipShowing(at: 3.0, in: tips)?.title == "B")
    }

    @Test func wholeClimbTipsNeverShowDuringTheReplay() {
        #expect(tipShowing(at: 100, in: tips) == nil)
    }
}

/// Answers every request with `answer`, instead of the network.
final class FakeServer: URLProtocol, @unchecked Sendable {
    nonisolated(unsafe) static var answer: Result<Data, Error> = .success(Data())

    override class func canInit(with request: URLRequest) -> Bool { true }
    override class func canonicalRequest(for request: URLRequest) -> URLRequest { request }

    override func startLoading() {
        switch Self.answer {
        case .success(let data):
            client?.urlProtocol(self, didReceive: response(200), cacheStoragePolicy: .notAllowed)
            client?.urlProtocol(self, didLoad: data)
            client?.urlProtocolDidFinishLoading(self)
        case .failure(let error):
            client?.urlProtocol(self, didFailWithError: error)
        }
    }

    override func stopLoading() {}
}
