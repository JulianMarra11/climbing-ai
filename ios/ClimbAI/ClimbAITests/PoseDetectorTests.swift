import AVFoundation
import Testing
@testable import ClimbAI

/// Runs the real MediaPipe model (bundled by ios/get_pose_model.sh) on a video made
/// on the spot, so no video files live in the repo.
struct PoseDetectorTests {
    @Test func blankSidewaysClipAt30fpsGives15UprightFramesWithNoClimber() async throws {
        // Stored 640×360 with a quarter turn, the way the camera saves portrait video.
        let video = try await makeGreyVideo(frames: 30, fps: 30, width: 640, height: 360, quarterTurn: true)
        defer { try? FileManager.default.removeItem(at: video) }

        let clip = try await PoseDetector.extractPoses(from: video)

        #expect(clip.fps == 15)
        #expect(clip.width == 360)   // upright: the turn is applied
        #expect(clip.height == 640)
        #expect(clip.poses.map(\.index) == Array(stride(from: 0, to: 30, by: 2)))
        #expect(clip.poses.prefix(4).map(\.tMs) == [0, 67, 133, 200])
        #expect(clip.poses.allSatisfy { $0.landmarks == nil })  // nobody in a grey video
    }

    @Test func everyFrameWhenThereIsNoTarget() async throws {
        let video = try await makeGreyVideo(frames: 10, fps: 30, width: 320, height: 240, quarterTurn: false)
        defer { try? FileManager.default.removeItem(at: video) }

        let clip = try await PoseDetector.extractPoses(from: video, targetFPS: nil)

        #expect(clip.fps == 30)
        #expect(clip.width == 320)
        #expect(clip.height == 240)
        #expect(clip.poses.map(\.index) == Array(0..<10))
    }

    @Test func aFileThatIsNotAVideoIsRejected() async throws {
        let file = FileManager.default.temporaryDirectory.appending(path: "not-a-video-\(UUID().uuidString).mov")
        try Data("hello".utf8).write(to: file)
        defer { try? FileManager.default.removeItem(at: file) }

        await #expect(throws: (any Error).self) {
            try await PoseDetector.extractPoses(from: file)
        }
    }

    /// Writes an H.264 video of plain grey frames to a temporary file.
    private func makeGreyVideo(frames: Int, fps: Int32, width: Int, height: Int, quarterTurn: Bool) async throws -> URL {
        let url = FileManager.default.temporaryDirectory.appending(path: "grey-\(UUID().uuidString).mov")
        let writer = try AVAssetWriter(outputURL: url, fileType: .mov)
        let input = AVAssetWriterInput(mediaType: .video, outputSettings: [
            AVVideoCodecKey: AVVideoCodecType.h264,
            AVVideoWidthKey: width,
            AVVideoHeightKey: height,
        ])
        input.expectsMediaDataInRealTime = false
        if quarterTurn {
            input.transform = CGAffineTransform(rotationAngle: .pi / 2)
        }
        let adaptor = AVAssetWriterInputPixelBufferAdaptor(assetWriterInput: input, sourcePixelBufferAttributes: [
            kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_32BGRA,
            kCVPixelBufferWidthKey as String: width,
            kCVPixelBufferHeightKey as String: height,
        ])
        writer.add(input)
        #expect(writer.startWriting())
        writer.startSession(atSourceTime: .zero)

        for frame in 0..<frames {
            while !input.isReadyForMoreMediaData {
                try await Task.sleep(for: .milliseconds(5))
            }
            var buffer: CVPixelBuffer?
            CVPixelBufferPoolCreatePixelBuffer(nil, try #require(adaptor.pixelBufferPool), &buffer)
            let pixels = try #require(buffer)
            CVPixelBufferLockBaseAddress(pixels, [])
            memset(CVPixelBufferGetBaseAddress(pixels), 128, CVPixelBufferGetBytesPerRow(pixels) * height)
            CVPixelBufferUnlockBaseAddress(pixels, [])
            adaptor.append(pixels, withPresentationTime: CMTime(value: CMTimeValue(frame), timescale: fps))
        }
        input.markAsFinished()
        await writer.finishWriting()
        try #require(writer.status == .completed)
        return url
    }
}
