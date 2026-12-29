import SwiftUI
import UIKit

/// Puts the conversation back at a given height. `List` ignores SwiftUI's own way to do that (`ScrollPosition`), so
/// this asks the collection view iOS draws a `List` with. Should iOS ever draw it with something else, nothing happens.
///
/// Never above the top of what the list holds, nor past its end: a list left past its end shows nothing (SIDE-1b). And
/// nothing at all while the list is in no window or has no height yet: its end is not known then.
@MainActor
final class FeedHold {
    fileprivate weak var probe: UIView?

    func stay(at top: CGFloat) {
        guard let probe, probe.window != nil else { return }
        var place = probe.superview
        while let around = place {
            if let list = Self.list(in: around) { return Self.put(list, at: top) }
            place = around.superview
        }
    }

    private static func put(_ list: UICollectionView, at top: CGFloat) {
        guard list.window != nil, list.bounds.height > 0 else { return }
        let inset = list.adjustedContentInset
        let highest = -inset.top
        let lowest = max(highest, list.contentSize.height + inset.bottom - list.bounds.height)
        list.contentOffset.y = min(max(top, highest), lowest)
    }

    private static func list(in view: UIView) -> UICollectionView? {
        if let list = view as? UICollectionView { return list }
        for inside in view.subviews { if let list = list(in: inside) { return list } }
        return nil
    }
}

/// An empty view behind the list, to find it from.
struct FeedProbe: UIViewRepresentable {
    var hold: FeedHold

    func makeUIView(context: Context) -> UIView { makeProbe() }

    func makeProbe() -> UIView {
        let view = UIView()
        view.isUserInteractionEnabled = false
        hold.probe = view
        return view
    }

    func updateUIView(_ view: UIView, context: Context) {}
}
