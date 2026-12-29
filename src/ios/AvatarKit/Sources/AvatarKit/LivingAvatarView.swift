import SwiftUI

/// A member's own avatar, drawn from its code and alive: it breathes, blinks, glances around and shows what Marcel is
/// doing. Pauses while off screen or in the background; with Reduce Motion it shows the state's face and stands still.
public struct LivingAvatarView: View {
    let look: AvatarLook
    let state: AvatarState
    /// The square box, in points. The picture is the largest whole number of screen pixels per avatar pixel that fits.
    let box: CGFloat
    let name: String
    let dozes: Bool
    let taps: Int

    @State private var player: LivingAvatarPlayer
    @State private var onScreen = false
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.scenePhase) private var scenePhase
    @Environment(\.colorScheme) private var scheme
    @Environment(\.displayScale) private var displayScale

    /// `name` is the assistant's, for VoiceOver ("Marcel is thinking"). `dozes: false` keeps it awake when left alone.
    /// The avatar reacts to a tap each time `taps` changes.
    // not shown: a name, never translated
    public init(look: AvatarLook, state: AvatarState, box: CGFloat, name: String = "Marcel", dozes: Bool = true,
                taps: Int = 0) {
        self.look = look
        self.state = state
        self.box = box
        self.name = name
        self.dozes = dozes
        self.taps = taps
        _player = State(initialValue: LivingAvatarPlayer(look: look, state: state, dozes: dozes, at: Self.now))
    }

    /// Whether the timeline ticks. Off screen, in the background or with Reduce Motion, nothing redraws.
    static func animates(onScreen: Bool, reduceMotion: Bool, scenePhase: ScenePhase) -> Bool {
        onScreen && !reduceMotion && scenePhase == .active
    }

    public var body: some View {
        let zoom = AvatarSize.zoom(box: box, frameWidth: PixelCanvas.size, frameHeight: PixelCanvas.size,
                                   displayScale: displayScale)
        let side = CGFloat(PixelCanvas.size * zoom) / displayScale
        TimelineView(.animation(minimumInterval: 1.0 / 30,
                                paused: !LivingAvatarView.animates(onScreen: onScreen, reduceMotion: reduceMotion,
                                                             scenePhase: scenePhase))) { _ in
            Image(decorative: reduceMotion ? player.still(state, in: scheme) : player.image(at: Self.now, in: scheme),
                  scale: displayScale)
                .interpolation(.none)
                .antialiased(false)
                .resizable()
                .frame(width: side, height: side)
                .frame(width: box, height: box)
        }
        .onAppear { onScreen = true }
        .onDisappear { onScreen = false }
        .onChange(of: state) { _, new in player.set(new, at: Self.now) }
        .onChange(of: taps) { player.poke(at: Self.now) }
        .onChange(of: look) { restart() }
        .onChange(of: dozes) { restart() }
        .onChange(of: reduceMotion) { restart() }  // what happened while it stood still is not played afterwards
        .accessibilityElement()
        .accessibilityLabel(state.accessibilityDescription(name: name))
    }

    private func restart() {
        player = LivingAvatarPlayer(look: look, state: state, dozes: dozes, at: Self.now)
    }

    /// Seconds since the phone started. Unlike the time of day it never goes back, which the brain counts on.
    private static var now: TimeInterval { ProcessInfo.processInfo.systemUptime }
}

/// One avatar on screen: its brain, its artist and its last picture, which is drawn again only when the pose changes.
@MainActor
final class LivingAvatarPlayer {
    private let artist: AvatarArtist
    private let temperament: AvatarTemperament
    private let brain: AvatarBrain
    private var last: (pose: AvatarPose, scheme: ColorScheme, image: CGImage)?

    init(look: AvatarLook, state: AvatarState, dozes: Bool, at time: TimeInterval) {
        artist = AvatarArtist(look: look)
        temperament = look.temperament
        brain = AvatarBrain(look: look, state: state, at: Self.milliseconds(time), dozes: dozes)
    }

    func set(_ state: AvatarState, at time: TimeInterval) { brain.set(state, at: Self.milliseconds(time)) }
    func poke(at time: TimeInterval) { brain.poke(at: Self.milliseconds(time)) }

    func image(at time: TimeInterval, in scheme: ColorScheme) -> CGImage {
        picture(brain.pose(at: Self.milliseconds(time)), scheme)
    }

    /// Asked with the state itself, not the brain: with Reduce Motion no beat comes to show a change on.
    func still(_ state: AvatarState, in scheme: ColorScheme) -> CGImage {
        picture(AvatarBrain.still(state, temperament), scheme)
    }

    private func picture(_ pose: AvatarPose, _ scheme: ColorScheme) -> CGImage {
        if let last, last.pose == pose, last.scheme == scheme { return last.image }
        let image = artist.image(pose, in: scheme)
        last = (pose, scheme, image)
        return image
    }

    private static func milliseconds(_ time: TimeInterval) -> Int { Int((time * 1000).rounded()) }
}
