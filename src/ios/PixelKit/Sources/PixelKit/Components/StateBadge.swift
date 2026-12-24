import SwiftUI

/// A small filled tag with a thread's state ("Working", "Your OK", "Done"). Its colours are the same in both
/// themes: the tag brings its own background.
public struct StateBadge: View {
    /// The states a thread can be in (the app API's `TaskState`, plus "ready" for work waiting for review).
    public enum Kind: String, Sendable, CaseIterable {
        case queued, starting, working, needsYou, ready, done, failed, stopped, silent, unknown

        /// What the badge shows (drawn in capitals).
        public var title: String {
            switch self {
            case .queued: String(localized: "Queued", bundle: .module)
            case .starting: String(localized: "Starting", bundle: .module)
            case .working: String(localized: "Working", bundle: .module)
            case .needsYou: String(localized: "Your OK", bundle: .module)
            case .ready: String(localized: "Ready", bundle: .module)
            case .done: String(localized: "Done", bundle: .module)
            case .failed: String(localized: "Failed", bundle: .module)
            case .stopped: String(localized: "Stopped", bundle: .module)
            case .silent: String(localized: "Quiet", bundle: .module)
            case .unknown: String(localized: "Unknown", bundle: .module)
            }
        }

        /// What VoiceOver says.
        public var spokenTitle: String {
            switch self {
            case .needsYou: String(localized: "Needs your OK", bundle: .module)
            case .ready: String(localized: "Ready for review", bundle: .module)
            case .silent: String(localized: "Gone quiet", bundle: .module)
            case .unknown: String(localized: "State unknown", bundle: .module)
            default: title
            }
        }

        public var background: PixelColor {
            switch self {
            // The wireframes print white on rose and on sky blue; both fail AA (2.9:1), so those tags use ink.
            case .starting, .working: .rose
            case .needsYou: .gold
            case .ready: PixelColor(0x6A9BCC)
            case .done: .teal
            case .failed: .deep
            case .queued: PixelColor(0xE9DCCD)
            case .stopped, .silent, .unknown: PixelColor(0x6F5F63)
            }
        }

        public var foreground: PixelColor {
            switch self {
            case .starting, .working, .needsYou, .ready, .queued: .ink
            case .done, .failed, .stopped, .silent, .unknown: PixelColor(0xFFFFFF)
            }
        }
    }

    public var kind: Kind
    public var text: String?

    /// - Parameter text: replaces the state's own title, e.g. "1 needs you" on a project tile.
    public init(_ kind: Kind, text: String? = nil) {
        self.kind = kind
        self.text = text
    }

    public var accessibilityText: String { text ?? kind.spokenTitle }

    public var body: some View {
        PixelText(text ?? kind.title, role: .smallLabel)
            .foregroundStyle(kind.foreground.color)
            .lineLimit(1)
            .padding(.horizontal, PixelMetrics.steps(3))
            .padding(.vertical, PixelMetrics.steps(2))
            .background(Rectangle().fill(kind.background.color))
            .fixedSize()
            .accessibilityElement(children: .ignore)
            .accessibilityLabel(accessibilityText)
    }
}

#Preview("State badges") {
    PixelPreview { _ in
        VStack(alignment: .leading, spacing: 8) {
            ForEach(StateBadge.Kind.allCases, id: \.self) { StateBadge($0) }
        }
    }
}
