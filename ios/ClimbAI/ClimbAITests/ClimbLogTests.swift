import Foundation
import Testing
@testable import ClimbAI

private func tip(_ title: String, _ kind: String) -> ClimbTip {
    ClimbTip(rule: title.lowercased(), message: "", timeS: nil, title: title, hint: "", kind: kind)
}

struct ClimbLogTests {
    @Test func gradesRunFromV0ToV17() {
        #expect(ClimbLog.grades.first == "V0")
        #expect(ClimbLog.grades.last == "V17")
        #expect(ClimbLog.grades.count == 18)
    }

    @Test func plusAndMinusMoveOneGrade() {
        #expect(ClimbLog.grade(after: "V4", step: 1) == "V5")
        #expect(ClimbLog.grade(after: "V4", step: -1) == "V3")
    }

    @Test func gradeStopsAtTheEndsOfTheScale() {
        #expect(ClimbLog.grade(after: "V0", step: -1) == "V0")
        #expect(ClimbLog.grade(after: "V17", step: 1) == "V17")
    }

    @Test func anUnknownGradeStartsFromV0() {
        #expect(ClimbLog.grade(after: "5.10a", step: 1) == "V1")
    }

    @Test func choicesAreTheFixTipsOnlyEachOnceInOrder() {
        let tips = [tip("Barn door", "fix"), tip("Feet first", "good"),
                    tip("Long pauses", "fix"), tip("Barn door", "fix")]

        #expect(ClimbLog.workOnChoices(from: tips) == ["Barn door", "Long pauses"])
    }

    @Test func noTipsMeansNoChoices() {
        #expect(ClimbLog.workOnChoices(from: []).isEmpty)
    }

    @Test func pickedChoicesKeepTheScreenOrderThenTheOwnNote() {
        let choices = ["Barn door", "Long pauses", "Bent arms"]

        let list = ClimbLog.workOn(picked: ["Bent arms", "Barn door"], from: choices, own: "  Quiet feet \n")

        #expect(list == ["Barn door", "Bent arms", "Quiet feet"])
    }

    @Test func aBlankOrRepeatedNoteIsLeftOut() {
        let choices = ["Barn door"]

        #expect(ClimbLog.workOn(picked: ["Barn door"], from: choices, own: "   ") == ["Barn door"])
        #expect(ClimbLog.workOn(picked: ["Barn door"], from: choices, own: "Barn door") == ["Barn door"])
    }

    @Test func nothingPickedAndNoNoteIsAnEmptyList() {
        #expect(ClimbLog.workOn(picked: [], from: ["Barn door"], own: "").isEmpty)
    }
}
