import SwiftUI
import UIKit

/// Puts the conversation back at a given height. `List` ignores SwiftUI's own way to do that (`ScrollPosition`), so
/// this asks the collection view iOS draws a `List` with. Should iOS ever draw it with something else, nothing happens.
@MainActor
final class FeedHold {
    fileprivate weak var probe: UIView?

    func stay(at top: CGFloat) {
        var place = probe?.superview
        while let around = place {
            if let list = Self.list(in: around) { return list.contentOffset.y = top }
            place = around.superview
        }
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

    func makeUIView(context: Context) -> UIView {
        let view = UIView()
        view.isUserInteractionEnabled = false
        hold.probe = view
        return view
    }

    func updateUIView(_ view: UIView, context: Context) {}
}
