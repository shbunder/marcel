import MarcelCore
import PixelKit
import SwiftUI
import XCTest

@testable import MarcelChat

/// The look of the conversation's small labels and of the sheet behind the avatar, compared with the
/// PNGs in `__Snapshots__`.
@MainActor
final class ChatLookSnapshotTests: XCTestCase {
    private struct Ground<Content: View>: View {
        var content: Content
        @Environment(\.colorScheme) private var scheme

        var body: some View {
            content
                .frame(maxWidth: .infinity)
                .background(Neutral.background(scheme).color)
        }
    }

    /// The day line and the status word: small, grey, in the pixel font, in capitals.
    func testTheDayLineAndTheStatusWord() {
        Snapshot.assert(Ground(content: VStack(spacing: 24) {
            DayLineView(text: "Today")
            StatusWord(text: "answering")
            StatusWord(text: "ran into a problem")
        }.padding(16)), named: "ChatLabels", variants: [.light, .dark], padding: 0)
    }

    func testTheSheetBehindTheAvatar() {
        let phone = PairedBackend(address: URL(string: "https://marcel.example")!,
                                  pairedAt: Date(timeIntervalSince1970: 1_797_066_000))
        let rows = PhoneSheetRow.rows(phone: phone, connectionsLine: "1 needs signing in again",
                                      locale: Locale(identifier: "en_GB"),
                                      timeZone: TimeZone(identifier: "Europe/Brussels")!)
        Snapshot.assert(Ground(content: PhoneSheetContent(name: "Juno", rows: rows, close: {}, tap: { _ in })),
                        named: "PhoneSheet", variants: Snapshot.Variant.allCases + [.largestOrdinaryText, .firstLargeText],
                        padding: 0)
    }
}
