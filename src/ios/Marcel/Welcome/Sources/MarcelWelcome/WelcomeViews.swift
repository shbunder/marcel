import AvatarKit
import PixelKit
import SwiftUI

extension EnvironmentValues {
    /// Snapshot tests draw text fields as plain text and the camera as an empty box (`ImageRenderer` can draw
    /// neither), and the avatar as one still frame.
    @Entry public var welcomeStill = false
}

/// The welcome screen (wireframes, Welcome): the avatar, "Welcome to Marcel" in bold, one grey line, and one thing at a
/// time: first "Scan the code", "Paste" and "Type the link", then the camera, or the link field with "Connect". "Back"
/// returns to the choices. `pair` gets what was scanned or pasted and throws the reason it did not work. "Paste" is the
/// system's paste button, which pairs at once with what is copied, with no question from iOS (MAR-209).
public struct WelcomeView: View {
    @State private var flow: WelcomeFlow
    private let note: String?

    /// After disconnecting from a home server that could not be reached (MAR-261).
    public static var serverNotTold: String {
        String(localized: "This phone is disconnected, but Marcel's server could not be told. Ask the person who runs Marcel at home to cut this phone off.",
               bundle: .module)
    }

    /// After Marcel's server refused this phone's sign-in (MAR-205). The same words as the conversation's.
    public static var noLongerConnected: String {
        String(localized: "This phone is no longer connected to Marcel. Ask for a new link to connect it again.", bundle: .module)
    }

    @Environment(\.colorScheme) private var scheme
    @Environment(\.welcomeStill) private var still
    @Environment(\.dynamicTypeSize) private var textSize

    /// `note`: one sentence shown under the grey line, such as `serverNotTold`.
    public init(note: String? = nil, pair: @escaping (String) async throws -> Void) {
        _flow = State(initialValue: WelcomeFlow(pair: pair))
        self.note = note
    }

    /// A given flow, for the snapshot tests of each step.
    init(flow: WelcomeFlow, note: String? = nil) {
        _flow = State(initialValue: flow)
        self.note = note
    }

    public var body: some View {
        Scrolling(still: still) {
            VStack(spacing: PixelMetrics.steps(5)) {
                WelcomeAvatar(still: still)
                WelcomeTitle(text: String(localized: "Welcome to Marcel", bundle: .module))
                Text(line)
                    .font(.subheadline)
                    .multilineTextAlignment(.center)
                    .foregroundStyle(Neutral.quiet(scheme).color)
                    .frame(maxWidth: 300)
                if let note {
                    Text(note)
                        .font(.subheadline)
                        .foregroundStyle(Neutral.text(scheme).color)
                        .multilineTextAlignment(.center)
                        .frame(maxWidth: 300)
                }
                step
                if let problem = flow.problem {
                    Text(problem)
                        .font(.subheadline)
                        .foregroundStyle(Neutral.text(scheme).color)
                        .multilineTextAlignment(.center)
                }
                if flow.step != .choose {
                    // Quiet grey words: going back should not compete with the step itself.
                    Button(String(localized: "Back", bundle: .module)) { flow.back() }
                        .font(.subheadline)
                        .foregroundStyle(Neutral.quiet(scheme).color)
                        .frame(minWidth: PixelMetrics.minTapTarget, minHeight: PixelMetrics.minTapTarget)
                        .buttonStyle(.plain)
                }
            }
            .padding(20)
            .frame(maxWidth: 360)
            .padding(.horizontal, 24)
            .padding(.vertical, 40)
            .frame(maxWidth: .infinity, maxHeight: .infinity)
        }
        // Plain, like the conversation: the avatar is the only ornament.
        .background(Neutral.background(scheme).color.ignoresSafeArea())
    }

    private var line: String {
        switch flow.step {
        case .choose:
            String(localized: "Where is your family's Marcel? Scan the code or paste the link you got from the person who runs it at home.", bundle: .module)
        case .scan: String(localized: "Point the camera at the code.", bundle: .module)
        case .paste: String(localized: "Paste the link you were sent.", bundle: .module)
        }
    }

    @ViewBuilder private var step: some View {
        switch flow.step {
        case .choose:
            VStack(spacing: PixelMetrics.steps(3)) {
                WelcomeButton(title: String(localized: "Scan the code", bundle: .module), fills: true, enabled: true) { flow.scan() }
                WelcomePasteButton(still: still, enabled: !flow.working) { copied in
                    Task { await flow.paste(copied) }
                }
                // Quiet grey words, as "Back": for a link that cannot be copied, or nothing is copied yet (iOS greys
                // "Paste" out then).
                Button(String(localized: "Type the link", bundle: .module)) { flow.type() }
                    .font(.subheadline)
                    .foregroundStyle(Neutral.quiet(scheme).color)
                    .frame(minWidth: PixelMetrics.minTapTarget, minHeight: PixelMetrics.minTapTarget)
                    .buttonStyle(.plain)
            }
        case .scan:
            Group {
                if still {
                    Neutral.field(scheme).color
                } else {
                    QRScannerView { code in await flow.scanned(code) }
                }
            }
            // With large text the box takes the full width and more height, for the note that there is no camera.
            .frame(maxWidth: textSize.isAccessibilitySize ? .infinity : 220)
            .frame(height: textSize.isAccessibilitySize ? 340 : 220)
            .clipShape(RoundedRectangle(cornerRadius: 16, style: .continuous))
            .overlay(RoundedRectangle(cornerRadius: 16, style: .continuous)
                .strokeBorder(Neutral.quiet(scheme).color, style: StrokeStyle(lineWidth: 1, dash: [6, 4])))
            .accessibilityLabel(String(localized: "Camera, looking for the code", bundle: .module))
        case .paste:
            VStack(spacing: PixelMetrics.steps(3)) {
                WelcomeField(name: String(localized: "Link to your family's Marcel", bundle: .module),
                             placeholder: "https://…/pair#…", text: $flow.pasted,
                             still: still) {
                    Task { await flow.connect() }
                }
                WelcomeButton(title: flow.buttonTitle, fills: true, enabled: flow.canConnect) {
                    Task { await flow.connect() }
                }
            }
        }
    }
}

/// Over everything while the app is locked: the avatar and "Unlock". Face ID is asked for as soon as it shows.
public struct LockView: View {
    var lock: AppLock

    @Environment(\.colorScheme) private var scheme
    @Environment(\.welcomeStill) private var still

    public init(lock: AppLock) {
        self.lock = lock
    }

    public var body: some View {
        VStack(spacing: PixelMetrics.steps(5)) {
            Spacer()
            WelcomeAvatar(still: still)
            WelcomeTitle(text: String(localized: "Marcel is locked", bundle: .module))
            if let problem = lock.problem {
                Text(problem)
                    .font(.subheadline)
                    .foregroundStyle(Neutral.text(scheme).color)
            }
            WelcomeButton(title: String(localized: "Unlock", bundle: .module), enabled: true) { Task { await lock.unlock() } }
                .frame(maxWidth: 240)
            Spacer()
        }
        .padding(PixelMetrics.padding)
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .background(Neutral.background(scheme).color.ignoresSafeArea())
        .task { if !still { await lock.unlock() } }
    }
}

/// A scroll view in the app; the plain content in snapshots (`ImageRenderer` does not draw a scroll view's content).
struct Scrolling<Content: View>: View {
    var still: Bool
    @ViewBuilder var content: Content

    var body: some View {
        if still { content } else { ScrollView { content } }
    }
}

/// The member's avatar; before a member is known, the stand-in (the two eyes on gold).
struct WelcomeAvatar: View {
    var still: Bool
    @Environment(\.memberAvatar) private var avatar

    var body: some View {
        Group {
            if still {
                AvatarStillView(look: avatar, box: 120)
            } else {
                LivingAvatarView(look: avatar, state: .idle, box: 120)
            }
        }
        .accessibilityHidden(true)
    }
}

/// A screen's title in bold, centred (wireframe Q6: "Welcome to Marcel").
struct WelcomeTitle: View {
    var text: String

    @Environment(\.colorScheme) private var scheme

    var body: some View {
        Text(text)
            .font(.title3.weight(.bold))
            .foregroundStyle(Neutral.text(scheme).color)
            .multilineTextAlignment(.center)
            .frame(maxWidth: .infinity)
            .accessibilityAddTraits(.isHeader)
    }
}

/// A text field in the chat look; plain text in snapshots. VoiceOver reads its name, then what is in it or, while it is
/// empty, its grey example.
struct WelcomeField: View {
    var name: String
    var placeholder: String
    @Binding var text: String
    var still: Bool
    var submit: () -> Void

    @Environment(\.colorScheme) private var scheme

    var body: some View {
        Group {
            if still {
                // One line, as the real field: the still drawing is laid out as the screen is (MAR-180).
                Text(text.isEmpty ? placeholder : text)
                    .lineLimit(1)
                    .foregroundStyle((text.isEmpty ? Neutral.quiet(scheme) : Neutral.text(scheme)).color)
                    .frame(maxWidth: .infinity, alignment: .leading)
            } else {
                TextField(placeholder, text: $text)
                    .textInputAutocapitalization(.never)
                    .autocorrectionDisabled()
                    .onSubmit(submit)
                    .foregroundStyle(Neutral.text(scheme).color)
            }
        }
        // On the Group, so the real field gets it, not only the still drawing the tests read.
        .accessibilityLabel(name)
        .padding(.horizontal, 14)
        .frame(minHeight: PixelMetrics.minTapTarget)
        .background(Capsule().fill(Neutral.field(scheme).color))
    }
}

/// "Paste": the system's paste button, so iOS asks nothing before it hands over what is copied (an app reading the
/// clipboard itself gets the "Allow Paste" question first). Its words and icon are the system's; it gets the colour and
/// shape of the screen's other buttons. Still, for the pictures, a stand-in of the same size and look: `ImageRenderer`
/// does not draw the system's button. The real one is in the simulator screenshots the owner approved (MAR-209).
struct WelcomePasteButton: View {
    var still: Bool
    var enabled: Bool
    var paste: ([String]) -> Void

    @Environment(\.memberLook) private var look
    @Environment(\.colorScheme) private var scheme
    @Environment(\.dynamicTypeSize) private var textSize

    var body: some View {
        Group {
            if still {
                // A filled system button, as the paste button is: the same room around its words and white words.
                Button {} label: { Label { Text("Paste", bundle: .module) } icon: { Image(systemName: "doc.on.clipboard") } }
                    .buttonStyle(.borderedProminent)
                    .buttonBorderShape(.capsule)
                    .tint(look.button.color)
                    // At xxxLarge the paste button stays about as small as at xxLarge (WelcomeLargeTextTests).
                    .dynamicTypeSize(textSize == .xxxLarge ? .xxLarge : textSize)
                    .frame(minHeight: PixelMetrics.minTapTarget)
            } else {
                PasteButton(payloadType: String.self, onPaste: paste)
                    .buttonBorderShape(.capsule)
                    .tint(look.button.color)
                    .frame(minHeight: PixelMetrics.minTapTarget)
                    .disabled(!enabled)
            }
        }
        .frame(maxWidth: .infinity)
    }
}

/// A button, at least 44 pt tall. The screen's main one is a pill in the member's second colour with bold dark words
/// (ADR-015: what you tap to act pops; before a member is known the stand-in's blue buttons stand in); any other is the
/// neutral field colour with normal words, so one thing pops.
struct WelcomeButton: View {
    var title: String
    var isMain = true
    /// Full width, for the choices and "Connect"; otherwise as wide as its words.
    var fills = false
    var enabled: Bool
    var action: () -> Void

    @Environment(\.memberLook) private var look
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        Button(action: action) {
            Text(title)
                .font(.body.weight(isMain ? .bold : .regular))
                .multilineTextAlignment(.center)
                .foregroundStyle((isMain ? look.buttonText : Neutral.text(scheme)).color)
                .padding(.horizontal, 24)
                .frame(maxWidth: fills ? .infinity : nil, minHeight: PixelMetrics.minTapTarget)
                .background((isMain ? look.button : Neutral.field(scheme)).color, in: Capsule())
                .opacity(enabled ? 1 : 0.5)
                .frame(maxWidth: .infinity)
        }
        .buttonStyle(.plain)
        .disabled(!enabled)
        .accessibilityLabel(title)
    }
}
