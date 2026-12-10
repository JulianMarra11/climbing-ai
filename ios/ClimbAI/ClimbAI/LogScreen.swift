import SwiftUI

/// After the results: the climber sets the climb's grade with − and +, picks what to work on next time
/// from this climb's tips (or writes their own), then saves or skips.
struct LogScreen: View {
    let video: URL
    let tips: [ClimbTip]
    /// Called with the log on Save, or nil on Skip.
    var onDone: (ClimbLog?) -> Void

    @State private var grade = ClimbLog.grades[0]
    @State private var picked = Set<String>()
    @State private var own = ""
    @FocusState private var writing: Bool

    private var choices: [String] { ClimbLog.workOnChoices(from: tips) }

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            Text("Log your climb")
                .font(.system(size: 28, weight: .semibold))
                .padding(.horizontal, 20)
                .padding(.top, 24)

            ScrollView {
                VStack(alignment: .leading, spacing: 28) {
                    gradeSection
                    workOnSection
                }
                .padding(.top, 24)
            }
            .scrollDismissesKeyboard(.interactively)

            buttons
        }
        .foregroundStyle(.white)
        .background(Color.black.ignoresSafeArea())
        .preferredColorScheme(.dark)
    }

    /// One big grade between a − and a + button; each tap moves one grade.
    private var gradeSection: some View {
        VStack(alignment: .leading, spacing: 12) {
            heading("Grade")
            HStack {
                stepButton("minus", label: "Easier", by: -1)
                Spacer()
                Text(grade)
                    .font(.system(size: 64, weight: .light))
                    .monospacedDigit()
                    .contentTransition(.numericText())
                    .animation(.snappy(duration: 0.2), value: grade)
                    .accessibilityLabel("Grade \(grade)")
                Spacer()
                stepButton("plus", label: "Harder", by: 1)
            }
            .padding(.horizontal, 20)
            .sensoryFeedback(.selection, trigger: grade)
        }
    }

    private func stepButton(_ symbol: String, label: String, by step: Int) -> some View {
        let next = ClimbLog.grade(after: grade, step: step)
        return Button { grade = next } label: {
            Image(systemName: symbol)
                .font(.system(size: 22, weight: .semibold))
                .frame(width: 56, height: 56)
                .background(Color.white.opacity(0.1), in: Circle())
        }
        .disabled(next == grade)  // at V0 or V17 already
        .opacity(next == grade ? 0.35 : 1)
        .accessibilityLabel(label)
    }

    private var workOnSection: some View {
        VStack(alignment: .leading, spacing: 10) {
            heading("Work on next time")
            ForEach(choices, id: \.self) { title in
                let isPicked = picked.contains(title)
                Button {
                    if isPicked { picked.remove(title) } else { picked.insert(title) }
                } label: {
                    row(title: title, hint: hint(for: title), picked: isPicked)
                }
                .accessibilityAddTraits(isPicked ? .isSelected : [])
            }
            TextField("Write your own…", text: $own)
                .font(.system(size: 15))
                .focused($writing)
                .submitLabel(.done)
                .padding(.horizontal, 14)
                .padding(.vertical, 13)
                .background(Color(white: 0.11), in: RoundedRectangle(cornerRadius: 16, style: .continuous))
                .padding(.horizontal, 20)
        }
    }

    /// Like a tip card: a square that turns purple with a check when picked.
    private func row(title: String, hint: String?, picked: Bool) -> some View {
        HStack(spacing: 12) {
            RoundedRectangle(cornerRadius: 10, style: .continuous)
                .fill(picked ? Color.accentColor : Color.white.opacity(0.14))
                .frame(width: 34, height: 34)
                .overlay {
                    Image(systemName: picked ? "checkmark" : "arrow.up.right")
                        .font(.system(size: 15, weight: .semibold))
                }
            VStack(alignment: .leading, spacing: 2) {
                Text(title).font(.system(size: 15, weight: .semibold))
                if let hint {
                    Text(hint)
                        .font(.system(size: 13))
                        .foregroundStyle(.white.opacity(0.7))
                }
            }
            .multilineTextAlignment(.leading)
            Spacer(minLength: 0)
        }
        .padding(.horizontal, 12)
        .padding(.vertical, 10)
        .background(Color(white: 0.11), in: RoundedRectangle(cornerRadius: 20, style: .continuous))
        .padding(.horizontal, 20)
    }

    private var buttons: some View {
        VStack(spacing: 10) {
            Button(action: save) {
                Text("Save climb")
                    .font(.system(size: 17, weight: .semibold))
                    .frame(maxWidth: .infinity, minHeight: 54)
                    .background(Color.accentColor, in: Capsule())
            }
            Button("Skip") { onDone(nil) }
                .font(.system(size: 15))
                .foregroundStyle(.white.opacity(0.7))
                .frame(minHeight: 36)
        }
        .padding(.horizontal, 20)
        .padding(.top, 12)
        .padding(.bottom, 8)
    }

    private func heading(_ text: String) -> some View {
        Text(text)
            .font(.system(size: 13, weight: .medium))
            .foregroundStyle(.white.opacity(0.55))
            .textCase(.uppercase)
            .padding(.horizontal, 20)
    }

    private func hint(for title: String) -> String? {
        tips.first { !$0.isGood && $0.title == title }?.hint
    }

    private func save() {
        writing = false
        onDone(ClimbLog(
            video: video.lastPathComponent,
            grade: grade,
            workOn: ClimbLog.workOn(picked: picked, from: choices, own: own),
            loggedAt: .now
        ))
    }
}

#Preview {
    LogScreen(
        video: URL(filePath: "/tmp/climb.mov"),
        tips: [
            ClimbTip(rule: "barn_door", message: "", timeS: 7, title: "Barn door",
                     hint: "Flag your left leg to stay square", kind: "fix"),
            ClimbTip(rule: "long_pauses", message: "", timeS: nil, title: "Long pauses",
                     hint: "You stopped 3 times for over 3 s", kind: "fix"),
        ],
        onDone: { _ in }
    )
}
