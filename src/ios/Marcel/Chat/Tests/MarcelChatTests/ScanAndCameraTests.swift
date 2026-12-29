#if canImport(UIKit)
import MarcelCore
import PDFKit
import UIKit
import XCTest

@testable import MarcelChat

/// What the camera and the scanner give, turned into what is sent (MAR-242). The simulator has no camera picture and no
/// scanner, so these start from what they hand over (a picture, a scan's pages); trying them for real is MAR-334.
@MainActor
final class ScanAndCameraTests: XCTestCase {
    private var transport: HandTransport!
    private var model: ChatModel!

    override func setUp() async throws {
        transport = HandTransport()
        model = ChatModel(transport: transport, unsent: MemoryUnsentStore())
    }

    /// A page of one colour, of this size: the sizes tell the pages apart once they are in the PDF.
    private func page(_ width: CGFloat, _ height: CGFloat, _ colour: UIColor = .white) -> UIImage {
        let format = UIGraphicsImageRendererFormat()
        format.scale = 1
        return UIGraphicsImageRenderer(size: CGSize(width: width, height: height), format: format).image { context in
            colour.setFill()
            context.fill(CGRect(x: 0, y: 0, width: width, height: height))
        }
    }

    /// A page of random dots, which a JPEG cannot make small.
    private func noisyPage(_ side: Int) -> UIImage {
        var bytes = [UInt8](repeating: 0, count: side * side * 4)
        bytes.withUnsafeMutableBytes { arc4random_buf($0.baseAddress, $0.count) }
        let context = CGContext(data: &bytes, width: side, height: side, bitsPerComponent: 8, bytesPerRow: side * 4,
                                space: CGColorSpaceCreateDeviceRGB(),
                                bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue)!
        return UIImage(cgImage: context.makeImage()!)
    }

    private func until(_ what: String, _ condition: () -> Bool, file: StaticString = #filePath,
                       line: UInt = #line) async {
        for _ in 0..<2000 {
            if condition() { return }
            try? await Task.sleep(for: .milliseconds(1))
        }
        XCTFail("never happened: \(what)", file: file, line: line)
    }

    func testAScanOfSeveralPagesIsOnePDFWithItsPagesInOrder() throws {
        // Three pages of three shapes: tall, square, wide. Each PDF page is 612 points wide, so its height tells which.
        let scan = try XCTUnwrap(AttachmentMaking.scan([page(1000, 2000), page(1500, 1500), page(2000, 1000)]))

        XCTAssertEqual(scan.mediaType, "application/pdf")
        XCTAssertEqual(scan.name, "Scan")
        XCTAssertNil(scan.refusal)
        let document = try XCTUnwrap(PDFDocument(data: try XCTUnwrap(scan.data)))
        XCTAssertEqual(document.pageCount, 3)
        let heights = (0..<3).map { document.page(at: $0)!.bounds(for: .mediaBox).height.rounded() }
        XCTAssertEqual(heights, [1224, 612, 306])
    }

    func testAScanOfTenPagesStaysWithinTheLimit() throws {
        let pages = (0..<10).map { _ in page(2480, 3508, .lightGray) }  // ten A4 pages at 300 dpi

        let scan = try XCTUnwrap(AttachmentMaking.scan(pages))

        XCTAssertLessThan(try XCTUnwrap(scan.data).count, Attachment.largest)
        model.add(scan)
        XCTAssertEqual(model.attachments.count, 1)
    }

    func testAScanTooLargeIsRefusedPlainly() throws {
        let scan = try XCTUnwrap(AttachmentMaking.scan((0..<8).map { _ in noisyPage(1600) }))
        XCTAssertGreaterThan(try XCTUnwrap(scan.data).count, Attachment.largest)

        model.add(scan)

        XCTAssertEqual(model.attachments, [])
        XCTAssertEqual(model.attachmentProblem, Attachment.tooLarge)
    }

    func testACancelledScanAddsNothing() {
        XCTAssertNil(AttachmentMaking.scan([]))
    }

    func testAPhotoFromTheCameraIsAJPEGNoLargerThanTheLongestSide() throws {
        let photo = try XCTUnwrap(AttachmentMaking.camera(page(4032, 3024, .orange)))

        XCTAssertEqual(photo.mediaType, "image/jpeg")
        XCTAssertNil(photo.refusal)
        let image = try XCTUnwrap(UIImage(data: try XCTUnwrap(photo.data)))
        XCTAssertEqual(image.size.width, AttachmentMaking.longestSide)
        XCTAssertEqual(image.size.height, 1536)
    }

    func testAScanAndACameraPhotoGoTheSameWayAsAChosenFile() async throws {
        let chosen = try XCTUnwrap(AttachmentMaking.file(Data("%PDF-1.4".utf8), type: .pdf, name: "letter.pdf"))
        let scan = try XCTUnwrap(AttachmentMaking.scan([page(600, 800), page(600, 800)]))
        let photo = try XCTUnwrap(AttachmentMaking.camera(page(400, 300)))

        model.draft = "What do these say?"
        for attachment in [chosen, scan, photo] { model.add(attachment) }
        model.send()
        await until("sent") { transport.sentAttachments.count == 1 }

        XCTAssertEqual(transport.sentAttachments, [[chosen, scan, photo]])
        XCTAssertEqual(model.messages.last?.attachments, [chosen, scan, photo])
    }
}
#endif
