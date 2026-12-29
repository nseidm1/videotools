// Follows the largest face in a video: head rotation and the outlines of eyes, brows, nose and lips in every frame.
// Usage: face-track VIDEO [START] [SECONDS]        Prints JSON. Points are shares of the frame, y pointing down.
import AVFoundation
import Vision

func fail(_ message: String) -> Never {
    FileHandle.standardError.write(Data((message + "\n").utf8))
    exit(1)
}

let arguments = CommandLine.arguments
guard arguments.count > 1 else { fail("usage: face-track VIDEO [START] [SECONDS]") }
let start = arguments.count > 2 ? Double(arguments[2]) ?? 0 : 0
let asset = AVURLAsset(url: URL(fileURLWithPath: arguments[1]))
guard let track = try await asset.loadTracks(withMediaType: .video).first else { fail("no video stream") }
let reader = try AVAssetReader(asset: asset)
let length = arguments.count > 3 ? CMTime(seconds: Double(arguments[3]) ?? 0, preferredTimescale: 600) : .positiveInfinity
reader.timeRange = CMTimeRange(start: CMTime(seconds: start, preferredTimescale: 600), duration: length)
let format = [kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_32BGRA]
let output = AVAssetReaderTrackOutput(track: track, outputSettings: format)
reader.add(output)
guard reader.startReading() else { fail("could not read the video") }

func measure(_ image: CVPixelBuffer) -> [String: Any] {
    let handler = VNImageRequestHandler(cvPixelBuffer: image, options: [:])
    let search = VNDetectFaceRectanglesRequest()
    search.revision = VNDetectFaceRectanglesRequestRevision3  // the revision that reports pitch
    try? handler.perform([search])
    guard let face = search.results?.max(by: { $0.boundingBox.width < $1.boundingBox.width }) else { return [:] }

    let request = VNDetectFaceLandmarksRequest()
    request.inputFaceObservations = [face]
    try? handler.perform([request])
    let box = face.boundingBox
    var found: [String: Any] = [
        "box": [box.minX, 1 - box.maxY, box.width, box.height],
        "roll": face.roll?.doubleValue ?? 0,
        "yaw": face.yaw?.doubleValue ?? 0,
        "pitch": face.pitch?.doubleValue ?? 0,
    ]
    guard let marks = request.results?.first?.landmarks else { return found }
    let parts: [(String, VNFaceLandmarkRegion2D?)] = [
        ("leftEye", marks.leftEye), ("rightEye", marks.rightEye),
        ("leftPupil", marks.leftPupil), ("rightPupil", marks.rightPupil),
        ("leftBrow", marks.leftEyebrow), ("rightBrow", marks.rightEyebrow),
        ("nose", marks.nose), ("outerLips", marks.outerLips), ("innerLips", marks.innerLips),
        ("jaw", marks.faceContour),
    ]
    for (name, region) in parts {
        found[name] = region?.normalizedPoints.map {
            [box.minX + $0.x * box.width, 1 - box.minY - $0.y * box.height]
        }
    }
    return found
}

var frames: [[String: Any]] = []
while let sample = output.copyNextSampleBuffer() {
    autoreleasepool {
        guard let image = CMSampleBufferGetImageBuffer(sample) else { return }
        var frame = measure(image)
        frame["time"] = CMSampleBufferGetPresentationTimeStamp(sample).seconds
        frames.append(frame)
    }
}
let json = try JSONSerialization.data(withJSONObject: ["frames": frames], options: [.sortedKeys])
print(String(decoding: json, as: UTF8.self))
