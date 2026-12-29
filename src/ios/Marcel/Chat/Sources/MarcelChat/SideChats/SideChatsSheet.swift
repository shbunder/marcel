import MarcelCore
import PixelKit
import SwiftUI

/// The side chats, as a sheet over the conversation (ADR-025, ADR-027): the list first, and a side chat opened from it on
/// top, each with its own way back. The conversation underneath is left as it is.
struct SideChatsSheet: View {
    var sides: SideChatsModel
    /// The side chat open over the list, if one is.
    @Binding var path: [SideChat]
    /// Back to the conversation.
    var close: () -> Void

    /// How tall the sheet is: up to just under the avatar, so the avatar stays in view above it (ADR-025). Never less
    /// than half the screen, should the avatar's line grow very tall at the largest text size.
    static func height(screen: CGFloat, avatarEnd: CGFloat) -> CGFloat {
        max(screen - avatarEnd, screen / 2)
    }

    var body: some View {
        // One or the other, not a navigation stack: pushing a side chat with its list in a navigation stack inside this
        // sheet kept iOS laying it out for ever, and the app hung (SIDE-1b).
        Group {
            if let chat = path.last {
                SideChatSheet(chat: chat, model: sides.chat(chat), sides: sides) { path = [] }
                    .transition(.move(edge: .trailing))
            } else {
                SideChatsList(sides: sides, open: { path = [$0] }, close: close)
                    .transition(.move(edge: .leading))
            }
        }
        .animation(.easeOut(duration: 0.25), value: path.last?.id)
        // The list is up to date when it shows: loaded again when the sheet opens, and when a side chat goes back to it
        // (its title may have come).
        .task { await sides.reload() }
        .onChange(of: path.isEmpty) { _, onTheList in
            if onTheList { Task { await sides.reload() } }
        }
    }
}

/// Where the header of the list and of a side chat stands in the sheet: what is at the left and what is at the right
/// as far from their edge, and as far from the top, so both sit inside the sheet's rounded corners, on one line (the
/// owner, question 62).
enum SheetHeader {
    /// From the left and the right edge of the sheet to the title or button glyph at either end.
    static let inset: CGFloat = PixelMetrics.steps(10)
    /// From the top of the sheet to the row the header stands on.
    static let top: CGFloat = PixelMetrics.steps(8)
}
