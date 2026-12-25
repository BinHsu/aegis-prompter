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
    guard await availability.status(from: english, to: chinese) == .installed,
          await availability.status(from: chinese, to: english) == .installed else {
        try reply(["error": "Install English and Simplified Chinese in macOS first"])
        return
    }
    let toEnglish = TranslationSession(installedSource: chinese, target: english)
    let toChinese = TranslationSession(installedSource: english, target: chinese)
    let traditional = Locale.Language(identifier: "zh-Hant")
    var toTraditional: TranslationSession?
    try reply(["status": "ready"])
    while let line = readLine() {
        do {
            let request = try JSONDecoder().decode(Request.self, from: Data(line.utf8))
            if request.target == "zh-TW" {
                if toTraditional == nil,
                   await availability.status(from: english, to: traditional) == .installed {
                    toTraditional = TranslationSession(installedSource: english, target: traditional)
                }
                guard let session = toTraditional else {
                    try reply(["error": "Install Traditional Chinese first"])
                    continue
                }
                let response = try await session.translate(request.text)
                try reply(["text": response.targetText])
                continue
            }
            guard request.target == "zh-CN" || request.target == "en" else {
                try reply(["error": "Unsupported target"])
                continue
            }
            let session = request.target == "en" ? toEnglish : toChinese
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
