// One JSON object per line. Installed assets only, no downloads or UI.
import Foundation
import Translation

struct Request: Decodable {
    let text: String
    let target: String
}

func reply(_ fields: [String: String]) throws {
    var data = try JSONEncoder().encode(fields)
    data.append(10)
    FileHandle.standardOutput.write(data)
}

@available(macOS 26.0, *)
func serve() async throws {
    let english = Locale.Language(identifier: "en")
    let chinese = Locale.Language(identifier: "zh-Hans")
    let availability = LanguageAvailability()
    let traditional = Locale.Language(identifier: "zh-Hant")
    // The offline screen sends both directions. The app selects one per meeting.
    let targets = CommandLine.arguments.count == 1
        ? ["en", "zh-CN"] : Array(CommandLine.arguments.dropFirst())
    var sessions: [String: TranslationSession] = [:]
    for target in targets {
        let source = target == "en" ? chinese : english
        let destination: Locale.Language
        switch target {
        case "en": destination = english
        case "zh-CN": destination = chinese
        case "zh-TW": destination = traditional
        default:
            try reply(["error": "Unsupported target"])
            return
        }
        guard await availability.status(from: source, to: destination) == .installed else {
            try reply(["error": "Required language packs unavailable"])
            return
        }
        sessions[target] = TranslationSession(installedSource: source, target: destination)
    }
    try reply(["status": "ready"])
    while let line = readLine() {
        do {
            let request = try JSONDecoder().decode(Request.self, from: Data(line.utf8))
            guard let session = sessions[request.target] else {
                try reply(["error": "Unsupported target"])
                continue
            }
            let response = try await session.translate(request.text)
            try reply(["text": response.targetText])
        } catch {
            try reply(["error": "Apple translation failed (\((error as NSError).code))"])
        }
    }
}

if #available(macOS 26.0, *) {
    try await serve()
} else {
    try reply(["error": "macOS 26 or later required"])
}
