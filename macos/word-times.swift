// Prints when each word of a recording is spoken, as JSON that `videotools timeline --words` reads.
// Usage: word-times FILE [LOCALE]        Needs macOS 26, whose recognizer runs on the Mac itself.
import AVFoundation
import Foundation
import Speech

struct Word: Encodable {
    let start: Double
    let end: Double
    let word: String
}

func fail(_ message: String) -> Never {
    FileHandle.standardError.write(Data((message + "\n").utf8))
    exit(1)
}

@main
struct WordTimes {
    static func main() async throws {
        let arguments = CommandLine.arguments
        guard arguments.count > 1 else { fail("usage: word-times FILE [LOCALE]") }
        let locale = Locale(identifier: arguments.count > 2 ? arguments[2] : "en-US")
        let transcriber = SpeechTranscriber(
            locale: locale, transcriptionOptions: [], reportingOptions: [], attributeOptions: [.audioTimeRange])
        // macOS keeps one speech model per language: the first use may download it, later ones only switch it on.
        if let install = try await AssetInventory.assetInstallationRequest(supporting: [transcriber]) {
            try await install.downloadAndInstall()
        }

        let file = try AVAudioFile(forReading: URL(fileURLWithPath: arguments[1]))
        let analyzer = SpeechAnalyzer(modules: [transcriber])
        let collecting = Task { () -> [Word] in
            var words: [Word] = []
            for try await result in transcriber.results {
                for run in result.text.runs {
                    guard let time = run.audioTimeRange else { continue }
                    let text = String(result.text[run.range].characters).trimmingCharacters(in: .whitespaces)
                    if text.isEmpty { continue }
                    words.append(Word(start: time.start.seconds, end: time.end.seconds, word: text))
                }
            }
            return words
        }
        if let last = try await analyzer.analyzeSequence(from: file) {
            try await analyzer.finalizeAndFinish(through: last)
        } else {
            await analyzer.cancelAndFinishNow()
        }
        let encoder = JSONEncoder()
        encoder.outputFormatting = [.prettyPrinted, .sortedKeys]
        print(String(decoding: try encoder.encode(await collecting.value), as: UTF8.self))
    }
}
