import SwiftUI
import XCTest
@testable import PixelKit

/// The pieces the other screens use to speak the chat's language (S-18.6): their colours reach 4.5:1, the tracker button
/// shows only for a web address, the composer sends only real text, and how they look (light, dark, largest text).
@MainActor
final class ChatScreensTests: XCTestCase {
    func testEveryTextPairReachesFourAndAHalfToOne() {
        for palette in [ChatPalette.light, ChatPalette.dark] {
            for pair in palette.screenTextPairs {
                XCTAssertGreaterThanOrEqual(pair.text.contrast(with: pair.on), 4.5,
                                            "\(pair.name) in \(palette == .dark ? "dark" : "light")")
            }
        }
    }

    func testTheTrackerShowsOnlyForAWebAddress() {
        XCTAssertEqual(TrackerButton.url("https://example.com/tracker/abc")?.host, "example.com")
        XCTAssertNotNil(TrackerButton.url("http://home.example/tracker"))
        for nothing in [nil, "", "not a url", "javascript:alert(1)", "file:///etc/passwd", "marcel://project/x",
                        "https://"] {
            XCTAssertNil(TrackerButton.url(nothing), "\(nothing ?? "nil") should show no tracker")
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

    /// MAR-346, the owner on question 82 (and 62): in a sheet the message box has the same space left, right and below,
    /// and its round ends follow the sheet's rounded corners: the space is the sheet's corner radius less the box's.
    func testInASheetTheMessageBoxHasTheSameSpaceOnThreeSidesAndFollowsTheCorners() {
        let room = ChatComposerField<EmptyView>.padding(in: .sheet)
        XCTAssertEqual(room.leading, room.trailing)
        XCTAssertEqual(room.bottom, room.leading, "below as at the sides")
        XCTAssertEqual(room.bottom + ChatComposerField<EmptyView>.fieldRadius, ChatScreenMetrics.sheetCorner,
                       "the box's curve is concentric with the sheet's")

        let onScreen = ChatComposerField<EmptyView>.padding(in: .screen)
        XCTAssertEqual(onScreen.leading, ChatScreenMetrics.inset, "on the screen it stays as it was")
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
                                         look: MemberLook.standIn, send: {})
        let image = try XCTUnwrap(Snapshot.render(composer, variant: .largestText, padding: 0))
        let bytes = Snapshot.rgba(image)
        let scale = Int(Snapshot.scale)
        func pixel(_ x: Int, _ y: Int) -> ArraySlice<UInt8> {
            let start = (y * image.width + x) * 4
            return bytes[start..<start + 4]
        }
        let background = Array(pixel(0, 0))
        let right = image.width - Int(ChatScreenMetrics.inset) * scale
        let bottom = image.height - 8 * scale
        let button = Int(PixelMetrics.minTapTarget) * scale
        let outside = Array(0..<bottom - button) + Array(bottom..<image.height)
        XCTAssertGreaterThan(bottom - button, 8 * scale, "the field should be taller than the button here")
        let stray = outside.reduce(0) { count, y in
            count + (right - button..<right).filter { Array(pixel($0, y)) != background }.count
        }
        XCTAssertEqual(stray, 0, "pixels of the arrow outside its circle")
    }

    func testThePieces() {
        Snapshot.assert(
            VStack(spacing: 0) {
                ChatHeader("Projects") {
                    PixelText("+ NEW", role: .smallLabel)
                }
                ChatHeader("Recipe app", subtitle: "Cook from what's in the fridge", back: {})
                VStack(alignment: .leading, spacing: ChatScreenMetrics.gap) {
                    ChatSectionTitle("TODAY")
                    Text("A plain card").padding(ChatScreenMetrics.padding)
                        .frame(maxWidth: .infinity, alignment: .leading).chatSurface()
                    Text("Needs you").padding(ChatScreenMetrics.padding)
                        .frame(maxWidth: .infinity, alignment: .leading).chatSurface(.framed(.needsYou))
                    Text("Working").padding(ChatScreenMetrics.padding)
                        .frame(maxWidth: .infinity, alignment: .leading).chatSurface(.framed(.started))
                    Text("+ New").padding(ChatScreenMetrics.padding)
                        .frame(maxWidth: .infinity, alignment: .leading).chatSurface(.dashed)
                    HStack {
                        ChatBadge("1 NEEDS YOU")
                        ChatBadge("UPDATED", kind: .done)
                    }
                    FlowRow {
                        TrackerButton(url: URL(string: "https://example.com/tracker/abc")!)
                        ChatPillButton("Ask about this", kind: .started) {}
                    }
                }
                .padding(ChatScreenMetrics.content)
                ChatComposerField(text: .constant(""), placeholder: "Tell Marcel about Recipe app…",
                                  fieldLabel: "Message", still: true, send: {})
            },
            named: "ChatScreens", padding: 0)
    }
}
