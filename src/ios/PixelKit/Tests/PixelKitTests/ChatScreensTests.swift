import SwiftUI
import XCTest
@testable import PixelKit

/// The chat's composer: its colours reach 4.5:1, it sends only real text, and its send arrow stays inside its circle at
/// the largest text.
@MainActor
final class ChatScreensTests: XCTestCase {
    func testEveryTextPairReachesFourAndAHalfToOne() {
        for palette in [ChatPalette.light, ChatPalette.dark] {
            for pair in palette.textPairs {
                XCTAssertGreaterThanOrEqual(pair.text.contrast(with: pair.on), 4.5,
                                            "\(pair.name) in \(palette == .dark ? "dark" : "light")")
            }
        }
    }

    func testTheComposerSendsOnlyRealText() {
        func field(_ text: String) -> ChatComposerField<EmptyView> {
            ChatComposerField(text: .constant(text), placeholder: "Tell Marcel…", fieldLabel: "Message", send: {})
        }
        XCTAssertFalse(field("").canSend)
        XCTAssertFalse(field("  \n ").canSend)
        XCTAssertTrue(field("Also check Safari").canSend)
    }

    func testTheComposerCanBeToldNotToSendYet() {
        // While a reply is arriving the field stays open for typing, but nothing can be sent.
        let waiting = ChatComposerField(text: .constant("Also check Safari"), placeholder: "Tell Marcel…",
                                        fieldLabel: "Message", sendEnabled: false, send: {})
        XCTAssertFalse(waiting.canSend)
    }

    /// The arrow stays inside its circle at the largest text (MAR-99): above and below the button there is only background.
    func testTheSendArrowStaysInItsCircleAtTheLargestText() throws {
        let composer = ChatComposerField(text: .constant("Hi"), placeholder: "", fieldLabel: "Message", still: true,
                                         look: .pinkGiraffe, send: {})
        let image = try XCTUnwrap(Snapshot.render(composer, variant: .largestText, padding: 0))
        let bytes = Snapshot.rgba(image)
        let scale = Int(Snapshot.scale)
        func pixel(_ x: Int, _ y: Int) -> ArraySlice<UInt8> {
            let start = (y * image.width + x) * 4
            return bytes[start..<start + 4]
        }
        let background = Array(pixel(0, 0))
        let right = image.width - Int(ChatComposerField<EmptyView>.inset) * scale
        let bottom = image.height - 8 * scale
        let button = Int(PixelMetrics.minTapTarget) * scale
        let outside = Array(0..<bottom - button) + Array(bottom..<image.height)
        XCTAssertGreaterThan(bottom - button, 8 * scale, "the field should be taller than the button here")
        let stray = outside.reduce(0) { count, y in
            count + (right - button..<right).filter { Array(pixel($0, y)) != background }.count
        }
        XCTAssertEqual(stray, 0, "pixels of the arrow outside its circle")
    }
}
