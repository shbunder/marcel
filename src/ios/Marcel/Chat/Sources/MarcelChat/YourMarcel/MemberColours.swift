import AvatarKit
import PixelKit
import SwiftUI

extension MemberLook {
    /// The colours of an avatar, for the bubbles and the buttons (ADR-015).
    public init(_ avatar: AvatarLook) {
        self.init(main: PixelColor(avatar.main), second: PixelColor(avatar.second))
    }
}

extension PixelColor {
    init(_ colour: AvatarColour) {
        self.init(UInt32(colour.red) << 16 | UInt32(colour.green) << 8 | UInt32(colour.blue))
    }
}

extension View {
    /// Everything in this view has this avatar and its colours.
    public func memberAvatar(_ avatar: AvatarLook) -> some View {
        environment(\.memberAvatar, avatar).environment(\.memberLook, MemberLook(avatar))
    }
}
