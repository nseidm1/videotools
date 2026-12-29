// Cuts everything that stands out from the background of one picture into masks of its own.
// Usage: cut-out PICTURE PREFIX        Writes PREFIX-1.png, PREFIX-2.png and so on: white is the thing.
import CoreImage
import Foundation
import Vision

func fail(_ message: String) -> Never {
    FileHandle.standardError.write(Data((message + "\n").utf8))
    exit(1)
}

let arguments = CommandLine.arguments
guard arguments.count > 2 else { fail("usage: cut-out PICTURE PREFIX") }
let handler = VNImageRequestHandler(url: URL(fileURLWithPath: arguments[1]))
let request = VNGenerateForegroundInstanceMaskRequest()
try handler.perform([request])
guard let result = request.results?.first else { fail("nothing stands out from the background") }

let context = CIContext()
let gray = CGColorSpace(name: CGColorSpace.linearGray)!
for instance in result.allInstances {
    let mask = try result.generateScaledMaskForImage(forInstances: IndexSet(integer: instance), from: handler)
    let target = URL(fileURLWithPath: "\(arguments[2])-\(instance).png")
    try context.writePNGRepresentation(of: CIImage(cvPixelBuffer: mask), to: target, format: .L8, colorSpace: gray)
    print(target.path)
}
