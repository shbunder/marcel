import SwiftUI
#if canImport(UIKit)
import UIKit
#endif

/// The band over the top of the conversation (ADR-015): older messages scroll up behind the avatar and go blurry there,
/// as under the Claude app's top bar. It blurs what is behind it over the top 112 points, counted from the top of the
/// safe area, and fades out softly over its last 48 (owner, 2026-12-14: keep as much of the conversation visible as
/// possible), so messages are sharp again just below the avatar. Above the safe area
/// (behind the status bar) it carries on at full strength. The avatar and its status word are drawn over it, sharp.
struct BlurBand: View {
    /// The height of the status bar above the safe area, which the band also covers.
    var statusBar: CGFloat

    nonisolated static let height: CGFloat = 112
    nonisolated static let fade: CGFloat = 48

    /// How strong the blur is at a point of the band: 1 is full, 0 is none. `location` runs from 0 (top) to 1 (foot).
    struct Stop: Equatable {
        var strength: Double
        var location: Double
    }

    /// Full strength down to the fade, then nothing at the foot, for a band `total` points tall.
    nonisolated static func mask(total: CGFloat) -> [Stop] {
        let start = total > fade ? Double((total - fade) / total) : 0
        return [Stop(strength: 1, location: 0), Stop(strength: 1, location: start), Stop(strength: 0, location: 1)]
    }

    var body: some View {
        PlainBlur()
            .frame(height: Self.height + statusBar)
            .offset(y: -statusBar)
            .allowsHitTesting(false)
            .accessibilityHidden(true)
    }
}

#if canImport(UIKit)
/// The system's blur view, with its fade and without its tint. A SwiftUI material drew a grey band at the top in dark
/// mode, and a mask over the whole blur view (SwiftUI's or UIKit's) stopped the blur; the fade is a mask on the layer
/// that blurs instead.
struct PlainBlur: UIViewRepresentable {
    func makeUIView(context: Context) -> PlainBlurView { PlainBlurView() }
    func updateUIView(_ view: PlainBlurView, context: Context) { view.setNeedsLayout() }
}

final class PlainBlurView: UIVisualEffectView {
    private let fade = CAGradientLayer()

    init() {
        super.init(effect: UIBlurEffect(style: .systemUltraThinMaterial))
        // Switching between light and dark puts the tint filters back; take them off again.
        registerForTraitChanges([UITraitUserInterfaceStyle.self]) { (view: PlainBlurView, _) in
            Self.keepOnlyTheBlur(view)
        }
    }

    @available(*, unavailable)
    required init?(coder: NSCoder) { nil }

    override func layoutSubviews() {
        super.layoutSubviews()
        fade.frame = bounds
        let stops = BlurBand.mask(total: bounds.height)
        fade.colors = stops.map { UIColor.black.withAlphaComponent($0.strength).cgColor }
        fade.locations = stops.map { NSNumber(value: $0.location) }
        Self.keepOnlyTheBlur(self)
        subviews.first?.layer.mask = fade
    }

    /// The blur view's inner layer carries three filters: the blur, a brightness curve and a colour boost. The last two
    /// tint the band; only the blur is kept. Should a later iOS name them differently, nothing is removed.
    static func keepOnlyTheBlur(_ view: UIView) {
        for inner in view.subviews {
            guard let filters = inner.layer.filters as? [NSObject] else { continue }
            let blur = filters.filter { ($0.value(forKey: "name") as? String) == "gaussianBlur" }
            if !blur.isEmpty, blur.count < filters.count { inner.layer.filters = blur }
        }
    }
}
#else
struct PlainBlur: View {
    var body: some View { Rectangle().fill(.ultraThinMaterial) }
}
#endif
