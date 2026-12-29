import AvatarKit
import MarcelCore
import PixelKit
import SwiftUI
import XCTest

@testable import MarcelChat

/// The look of the conversation's small labels and of the avatar's menu mark, compared with the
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

    /// APP-4c (ADR-025): the avatar and its word stand on the plain ground, with no blur and no glow, and full lines of
    /// text scrolled up behind them fade out just under the avatar. The word reads without a plate of its own. On the
    /// still avatar: the living one moves with the clock.
    func testTheTopOfTheChatOverFullLinesOfText() {
        let giraffe = AvatarLook(code: "giraffe")!
        Snapshot.assert(Ground(content: ZStack(alignment: .top) {
            VStack(alignment: .leading, spacing: 14) {
                ForEach(0..<4, id: \.self) { _ in
                    Text("Your message is here, a full line of text that runs right across the place the word stands.")
                        .font(.body)
                }
            }
            .padding(.horizontal, 16)
            .frame(maxWidth: .infinity, alignment: .leading)
            VStack(spacing: 0) {
                AvatarStillView(look: giraffe, box: FeedMetrics.avatar)
                    .frame(width: FeedMetrics.avatar, height: FeedMetrics.avatar)
                    .menuMark(needsYou: false)
                StatusWord(text: "out of reach")
            }
            .frame(maxWidth: .infinity)
            .padding(.bottom, 4)
            .onPlainGround()
        }), named: "ChatTopOverText", variants: [.light, .dark, .largestText, .darkLargestText], padding: 0)
    }

    /// MAR-208: out of reach, in plain words above the composer, readable at every text size.
    func testOutOfReachInPlainWords() {
        Snapshot.assert(Ground(content: OutOfReachLine(text: "Can't reach Marcel at home. Your messages are safe. Trying again.")),
                        named: "ChatOutOfReach", variants: Snapshot.Variant.allCases, padding: 0)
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
