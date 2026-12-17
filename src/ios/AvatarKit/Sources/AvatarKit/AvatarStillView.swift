import SwiftUI

extension EnvironmentValues {
    /// The avatar of the member this phone belongs to. Before a member is known, or until they pick one, the first
    /// Marcel: the pink giraffe.
    @Entry public var memberAvatar: AvatarLook = .pinkGiraffe
}

/// An avatar as one still picture, its resting face: where it is a sign or a choice rather than Marcel at work.
/// VoiceOver skips it; what it stands next to says what it is.
public struct AvatarStillView: View {
    let look: AvatarLook
    /// The square box, in points.
    let box: CGFloat

    @Environment(\.colorScheme) private var scheme
    @Environment(\.displayScale) private var displayScale

    public init(look: AvatarLook, box: CGFloat) {
        self.look = look
        self.box = box
    }

    public var body: some View {
        let zoom = AvatarSize.zoom(box: box, frameWidth: PixelCanvas.size, frameHeight: PixelCanvas.size,
                                   displayScale: displayScale)
        let side = CGFloat(PixelCanvas.size * zoom) / displayScale
        Image(decorative: AvatarArtist(look: look).image(AvatarBrain.still(.idle, look.temperament), in: scheme),
              scale: displayScale)
            .interpolation(.none)
            .antialiased(false)
            .resizable()
            .frame(width: side, height: side)
            .frame(width: box, height: box)
    }
}
