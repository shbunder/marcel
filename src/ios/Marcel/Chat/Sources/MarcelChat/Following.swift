import SwiftUI

/// Whether the conversation follows its newest words (MAR-100): it does while the member is at the bottom. Scrolled up,
/// it stays where they are reading until they go back to the bottom or send a message.
struct Following: Equatable {
    /// Where the conversation stands on screen.
    struct Place: Equatable {
        /// How far down the conversation is scrolled.
        var top: CGFloat
        /// How much of it is below the screen.
        var below: CGFloat
        /// How much of it the screen shows at once: less while the keyboard is up.
        var shown: CGFloat
        /// How much the avatar and the word under it cover at the top.
        var covered: CGFloat

        init(top: CGFloat, below: CGFloat, shown: CGFloat, covered: CGFloat = 0) {
            self.top = top
            self.below = below
            self.shown = shown
            self.covered = covered
        }

        init(_ geometry: ScrollGeometry) {
            self.init(top: geometry.contentOffset.y,
                      below: geometry.contentSize.height + geometry.contentInsets.bottom
                          - geometry.visibleRect.maxY,
                      // Without what the avatar, the composer and the keyboard cover.
                      shown: geometry.containerSize.height, covered: geometry.contentInsets.top)
        }

        /// Only the space under the last message may be below the screen.
        var isTheEnd: Bool { below <= FeedMetrics.inset + 1 }

        /// More than the whole conversation is above the bottom of the screen: a gap that belongs to nothing.
        var isPastTheEnd: Bool { below < -1 }

        /// Whether only the place changed, not the length of the conversation or the room for it.
        func isScrolled(from old: Place) -> Bool {
            abs(length - old.length) < 1 && abs(shown - old.shown) < 1
        }

        /// Whether it went up though there is more below: growing only pushes the end down. A list learns how long its
        /// rows are as they come on screen.
        func isScrolledUpAsItGrew(from old: Place) -> Bool {
            length > old.length && top < old.top - FeedMetrics.inset - 1 && abs(shown - old.shown) < 1
        }

        private var length: CGFloat { top + below }
    }

    /// Whether this is the member's finger, or the conversation rolling on after it. Not a move the app or iOS makes.
    static func isByTheMember(_ phase: ScrollPhase) -> Bool { phase.isScrolling && phase != .animating }

    private var follows = true
    /// The member's finger is on the conversation, or it is still rolling on.
    private var isMoving = false
    private var missedSome = false
    /// How far down the bottom was when last there.
    private var bottom: CGFloat?
    /// The text size changed while at the end (MAR-180): until the member moves the conversation, only they stop it
    /// following. Every row takes its new height in several passes, and the list even jumps to its top on the way.
    private var resized = false

    /// The conversation moved or grew. Growing puts its end below the screen, and SwiftUI may shift it a little as it
    /// does: only the member going up stops following, with a finger, the status bar or VoiceOver. Up is above where the
    /// bottom last was: iOS bounces back to it from below.
    mutating func moved(from old: Place, to new: Place) {
        if new.isTheEnd {
            follows = true
            bottom = new.top + new.below
        } else if let bottom, !resized || isMoving, new.top < min(old.top, bottom - FeedMetrics.inset - 1),
                  isMoving || new.isScrolled(from: old)
                      || new.isScrolledUpAsItGrew(from: old) {
            follows = false
        }
    }

    /// Whether the conversation is being kept at its end at this moment.
    var isFollowingNow: Bool { follows && !isMoving }

    /// Something new arrived. Whether to go to it now: never under the member's finger.
    mutating func shouldShowNews() -> Bool {
        if isMoving { missedSome = true }
        return follows && !isMoving
    }

    /// The member started or stopped scrolling. Whether to go to what arrived meanwhile.
    mutating func scrolling(_ isMoving: Bool) -> Bool {
        self.isMoving = isMoving
        if isMoving { resized = false }
        guard !isMoving else { return false }
        defer { missedSome = false }
        return missedSome && follows
    }

    /// The conversation was taken to an older reply ("Show in the conversation", MAR-240): stay there.
    mutating func jumped() {
        follows = false
        resized = false
    }

    /// The member sent a message: show it, wherever they were.
    mutating func sent() { self = Following() }

    /// The text size changed (MAR-180). Every row gets a new height, and iOS keeps the list's offset, not its end: a
    /// member who was at the end stays there until they move the conversation themselves. A member reading further up
    /// stays where they are.
    mutating func textSizeChanged() {
        if follows { resized = true }
    }
}
