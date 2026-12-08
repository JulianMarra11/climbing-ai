import Foundation
import Testing
@testable import ClimbAI

struct ZoomChoicesTests {
    @Test func iPhoneWithAnUltraWideLensOffersHalfZoom() {
        // Factor 1 is the 0.5x view, so the shown value is half the factor.
        #expect(zoomChoices(minFactor: 1, maxFactor: 123, multiplier: 0.5) == [0.5, 1, 2])
    }

    @Test func iPhoneWithOnlyAWideLensStartsAt1x() {
        #expect(zoomChoices(minFactor: 1, maxFactor: 16, multiplier: 1) == [1, 2])
    }

    @Test func cameraThatCannotZoomOffersNoChoice() {
        #expect(zoomChoices(minFactor: 1, maxFactor: 1, multiplier: 1) == [1])
    }
}

struct TakesTests {
    let filmed = Date(timeIntervalSince1970: 1_796_740_000)  // 2026-12-08 14:26:40 UTC

    @Test func filenameIsTheDateAndTimeItWasFilmed() {
        let utc = TimeZone(identifier: "UTC")!
        #expect(Takes.filename(for: filmed, timeZone: utc) == "2026-12-08 14.26.40.mov")
        #expect(Takes.filename(for: filmed, timeZone: TimeZone(identifier: "America/Toronto")!) == "2026-12-08 09.26.40.mov")
    }

    @Test func keepMovesTheTakeIntoTheClimbsFolder() throws {
        let root = FileManager.default.temporaryDirectory.appending(path: "takes-test-\(UUID().uuidString)")
        defer { try? FileManager.default.removeItem(at: root) }
        let folder = root.appending(path: "Climbs")

        let first = try makeTake(in: root, contents: "first")
        let kept = try Takes.keep(first, in: folder, filmedAt: filmed)
        #expect(kept.deletingLastPathComponent().lastPathComponent == "Climbs")
        #expect(kept.lastPathComponent == Takes.filename(for: filmed))
        #expect(!FileManager.default.fileExists(atPath: first.path(percentEncoded: false)))
        #expect(try String(contentsOf: kept, encoding: .utf8) == "first")

        // A second take in the same second doesn't overwrite the first.
        let second = try makeTake(in: root, contents: "second")
        let keptAgain = try Takes.keep(second, in: folder, filmedAt: filmed)
        #expect(keptAgain != kept)
        #expect(try String(contentsOf: kept, encoding: .utf8) == "first")
        #expect(try String(contentsOf: keptAgain, encoding: .utf8) == "second")
    }

    private func makeTake(in folder: URL, contents: String) throws -> URL {
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        let file = folder.appending(path: "climb-\(UUID().uuidString).mov")
        try Data(contents.utf8).write(to: file)
        return file
    }
}
