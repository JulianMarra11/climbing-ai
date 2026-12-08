import Foundation

/// Where confirmed takes are kept on the phone.
nonisolated enum Takes {
    /// The app's own Climbs folder. Nothing outside the app can see it.
    static var folder: URL {
        URL.documentsDirectory.appending(path: "Climbs", directoryHint: .isDirectory)
    }

    /// Moves a confirmed take out of the temporary folder (which iOS may empty at any time)
    /// into `folder`, named after when it was filmed. Returns the new location.
    static func keep(_ video: URL, in folder: URL, filmedAt time: Date) throws -> URL {
        let files = FileManager.default
        try files.createDirectory(at: folder, withIntermediateDirectories: true)
        var target = folder.appending(path: filename(for: time))
        if files.fileExists(atPath: target.path(percentEncoded: false)) {
            // Two takes in the same second: keep both.
            target = folder.appending(path: filename(for: time, suffix: "-\(UUID().uuidString.prefix(8))"))
        }
        try files.moveItem(at: video, to: target)
        return target
    }

    /// "2026-12-08 13.45.07.mov", in the phone's time zone. Sorting the names sorts by date.
    static func filename(for time: Date, timeZone: TimeZone = .current, suffix: String = "") -> String {
        let format = DateFormatter()
        format.locale = Locale(identifier: "en_US_POSIX")
        format.timeZone = timeZone
        format.dateFormat = "yyyy-MM-dd HH.mm.ss"
        return format.string(from: time) + suffix + ".mov"
    }
}
