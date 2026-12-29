// Says what a recording sounds like, window by window, with the sound classifier built into macOS.
// Usage: sound-tags FILE [SECONDS PER WINDOW]        sound-tags --labels lists every sound it knows.
import AVFoundation
import SoundAnalysis

func fail(_ message: String) -> Never {
    FileHandle.standardError.write(Data((message + "\n").utf8))
    exit(1)
}

final class Printer: NSObject, SNResultsObserving {
    func request(_ request: SNRequest, didProduce result: SNResult) {
        guard let result = result as? SNClassificationResult else { return }
        let likely = result.classifications.prefix(6).filter { $0.confidence > 0.04 }
        let labels = likely.map { "\($0.identifier) \(String(format: "%.2f", $0.confidence))" }
        print(String(format: "%7.2f", result.timeRange.start.seconds), labels.joined(separator: ", "))
    }

    func request(_ request: SNRequest, didFailWithError error: Error) {
        fail(error.localizedDescription)
    }
}

let arguments = CommandLine.arguments
guard arguments.count > 1 else { fail("usage: sound-tags FILE [SECONDS PER WINDOW]") }
let request = try SNClassifySoundRequest(classifierIdentifier: .version1)
if arguments[1] == "--labels" {
    print(request.knownClassifications.joined(separator: "\n"))
    exit(0)
}
let window = arguments.count > 2 ? Double(arguments[2]) ?? 3 : 3
request.windowDuration = CMTime(seconds: window, preferredTimescale: 48000)
request.overlapFactor = 0
let analyzer = try SNAudioFileAnalyzer(url: URL(fileURLWithPath: arguments[1]))
let printer = Printer()
try analyzer.add(request, withObserver: printer)
analyzer.analyze()
