import AvatarKit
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

    /// MAR-108: the status word under the avatar stays readable with a full line of text behind it, as the blur band
    /// leaves it at its foot. The text here is sharp, which is the case that failed.
    func testTheStatusWordReadsOverAFullLineOfText() {
        Snapshot.assert(Ground(content: ZStack {
            VStack(alignment: .leading, spacing: 14) {
                ForEach(0..<5, id: \.self) { _ in
                    Text("Your message is here, a full line of text that runs right across the place the word stands.")
                        .font(.body)
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            StatusWord(text: "out of reach")
        }.padding(16)), named: "ChatStatusOverText", padding: 0)
    }

    /// MAR-208: out of reach, in plain words above the composer, readable at every text size.
    func testOutOfReachInPlainWords() {
        Snapshot.assert(Ground(content: OutOfReachLine(text: "Can't reach Marcel at home. Your messages are safe. Trying again.")),
                        named: "ChatOutOfReach", variants: Snapshot.Variant.allCases, padding: 0)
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

    /// MAR-210: the small mark on the avatar that says it opens the menu, quiet, and orange when a connection needs
    /// the member. On the still avatar: the living one moves with the clock, so its picture differs between runs.
    func testTheAvatarsMenuMark() {
        let giraffe = AvatarLook(code: "giraffe")!
        Snapshot.assert(Ground(content: HStack(spacing: 0) {
            ForEach([false, true], id: \.self) { needsYou in
                AvatarStillView(look: giraffe, box: FeedMetrics.avatar)
                    .frame(width: FeedMetrics.avatar, height: FeedMetrics.avatar)
                    .menuMark(needsYou: needsYou)
                    .frame(maxWidth: .infinity)
            }
        }.padding(.bottom, 4)), named: "AvatarMark", variants: Snapshot.Variant.allCases, padding: 0)
    }
}
