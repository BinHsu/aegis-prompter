// No asset installation or microphone access. Report only the two languages under test.
import Foundation
import Speech

if #available(macOS 26.0, *) {
    let locales = await SpeechTranscriber.installedLocales
    let names = locales.map { $0.identifier }.filter {
        $0.hasPrefix("zh") || $0.hasPrefix("en")
    }.sorted()
    FileHandle.standardOutput.write(try JSONEncoder().encode(names))
} else {
    throw NSError(domain: "SpeechTranscriber requires macOS 26", code: 1)
}
