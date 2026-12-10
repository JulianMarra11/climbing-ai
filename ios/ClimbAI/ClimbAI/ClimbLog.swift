import Foundation

/// What the climber logs after the results: the climb's grade and what to work on next time.
nonisolated struct ClimbLog: Codable, Hashable, Sendable {
    /// The kept take's file name in `Takes.folder`.
    var video: String
    /// "V0" to "V17".
    var grade: String
    /// Tip titles the climber picked, then their own note if they wrote one.
    var workOn: [String]
    var loggedAt: Date

    /// The V scale, easiest first. Font comes later as a setting.
    static let grades = (0...17).map { "V\($0)" }

    /// The grade `step` places up (+) or down (−) the scale, stopping at V0 and V17.
    /// An unknown grade starts from V0.
    static func grade(after grade: String, step: Int) -> String {
        let index = grades.firstIndex(of: grade) ?? 0
        return grades[min(max(index + step, 0), grades.count - 1)]
    }

    /// The things to work on that this climb's tips suggest: the "fix" tips' titles,
    /// each once, in the order the server sent them. Good tips aren't things to work on.
    static func workOnChoices(from tips: [ClimbTip]) -> [String] {
        var seen = Set<String>()
        return tips.filter { !$0.isGood }.map(\.title).filter { seen.insert($0).inserted }
    }

    /// The final list: the picked choices in screen order, then the climber's own note
    /// (trimmed, and left out if blank or the same as a picked one).
    static func workOn(picked: Set<String>, from choices: [String], own: String) -> [String] {
        var list = choices.filter(picked.contains)
        let note = own.trimmingCharacters(in: .whitespacesAndNewlines)
        if !note.isEmpty, !list.contains(note) {
            list.append(note)
        }
        return list
    }
}
