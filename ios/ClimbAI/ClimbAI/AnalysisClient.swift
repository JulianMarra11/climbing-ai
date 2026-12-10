import Foundation

/// One coaching tip from the server (climbing/feedback.py's Tip).
nonisolated struct ClimbTip: Codable, Hashable, Sendable {
    var rule: String
    var message: String
    /// When in the clip it happened, in seconds; nil for tips about the whole climb.
    var timeS: Double?
    /// The short version for the tip card.
    var title: String
    var hint: String
    /// "good" for something done well, "fix" for something to work on.
    var kind: String
    /// The numbers behind the tip; only the few the phone draws with are kept.
    var evidence: TipEvidence? = nil

    var isGood: Bool { kind == "good" }

    enum CodingKeys: String, CodingKey {
        case rule, message, title, hint, kind, evidence
        case timeS = "time_s"
    }
}

/// The parts of a tip's evidence used to replay its moment. Every rule sends different
/// fields, so each is optional and one of an unexpected type is skipped, not an error.
nonisolated struct TipEvidence: Codable, Hashable, Sendable {
    /// Barn door: which side of the holds the hips hung on ("left" or "right" in the picture).
    var side: String?
    /// Moves: "left_hand", "right_foot", ...
    var limb: String?
    /// Barn door: how long it lasted. Long pause: `pauseS`.
    var durationS: Double?
    var pauseS: Double?
    /// Barn door: how far the hips hung out at worst, as a share of the climber's height.
    var maxOffset: Double?

    enum CodingKeys: String, CodingKey {
        case side, limb
        case durationS = "duration_s"
        case pauseS = "pause_s"
        case maxOffset = "max_offset"
    }

    init(side: String? = nil, limb: String? = nil, durationS: Double? = nil,
         pauseS: Double? = nil, maxOffset: Double? = nil) {
        self.side = side
        self.limb = limb
        self.durationS = durationS
        self.pauseS = pauseS
        self.maxOffset = maxOffset
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        side = try? c.decodeIfPresent(String.self, forKey: .side)
        limb = try? c.decodeIfPresent(String.self, forKey: .limb)
        durationS = try? c.decodeIfPresent(Double.self, forKey: .durationS)
        pauseS = try? c.decodeIfPresent(Double.self, forKey: .pauseS)
        maxOffset = try? c.decodeIfPresent(Double.self, forKey: .maxOffset)
    }
}

/// The parts of the server's answer the app uses.
nonisolated struct AnalysisResult: Decodable, Sendable {
    var feedback: [ClimbTip]
}

nonisolated enum AnalysisError: LocalizedError, Equatable {
    case offline
    case server(String)

    var errorDescription: String? {
        switch self {
        case .offline: "Couldn't reach the server. Check your connection and try again."
        case .server(let reason): reason
        }
    }
}

/// Sends a clip's poses to the server's POST /analyze-poses and gets the tips back.
/// Only the landmarks leave the phone, never the video.
nonisolated struct AnalysisClient: Sendable {
    static let liveServer = URL(string: "https://climbing-ai.onrender.com")!

    var server: URL = liveServer
    var session: URLSession = .shared

    func analyze(_ clip: PoseClip) async throws -> [ClimbTip] {
        let data: Data
        let response: URLResponse
        do {
            (data, response) = try await session.data(for: request(for: clip))
        } catch is URLError {
            throw AnalysisError.offline
        }
        return try Self.tips(from: data, response: response)
    }

    /// The request for a clip. The free server sleeps when nobody uses it and takes about
    /// a minute to wake up, so this waits longer than the usual 60 seconds.
    func request(for clip: PoseClip) throws -> URLRequest {
        var request = URLRequest(url: server.appending(path: "analyze-poses"))
        request.httpMethod = "POST"
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.timeoutInterval = 150
        request.httpBody = try JSONEncoder().encode(clip)
        return request
    }

    /// The tips from a server answer, or the reason it failed.
    static func tips(from data: Data, response: URLResponse) throws -> [ClimbTip] {
        let status = (response as? HTTPURLResponse)?.statusCode ?? 0
        guard status == 200 else {
            // The server explains problems with the clip (422) in "detail", written for people.
            struct Problem: Decodable { var detail: String }
            if status == 422 || status == 413, let problem = try? JSONDecoder().decode(Problem.self, from: data) {
                throw AnalysisError.server(problem.detail)
            }
            throw AnalysisError.server("The server couldn't analyze this climb (error \(status)). Try again in a minute.")
        }
        return try JSONDecoder().decode(AnalysisResult.self, from: data).feedback
    }
}

/// How long each tip card stays on screen, in seconds.
nonisolated let tipShowSeconds = 2.5

/// The timed tip to show at `time` during the replay: the latest one that started in the
/// last `tipShowSeconds`, so a new tip replaces the one before it.
nonisolated func tipShowing(at time: Double, in tips: [ClimbTip]) -> ClimbTip? {
    tips.last { tip in
        guard let start = tip.timeS else { return false }
        return start <= time && time < start + tipShowSeconds
    }
}
