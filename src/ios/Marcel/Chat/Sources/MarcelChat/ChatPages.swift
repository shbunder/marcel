import SwiftUI
import UIKit

/// The conversation and the side chats list as two pages (SIDE-1b, ADR-025). Only the page shown is on screen and in
/// VoiceOver's reach; the other is kept in the hierarchy, transparent, so it keeps its layout. Nothing swipes between
/// the pages: the bar switches them (swiping is MAR-168).
///
/// Both pages stay in the view hierarchy for good. A page view (UIPageViewController) takes the page not shown out of
/// the hierarchy, and a SwiftUI list brought back that way came up blank (SIDE-1b): the conversation kept no place and
/// no messages when the member went back to it from the list.
struct ChatPages: UIViewControllerRepresentable {
    var section: ChatSection
    /// The room the avatar above and the bar below take, as SwiftUI counts it. UIKit does not pass that room to a
    /// page, so each page is given it, or a conversation shorter than the screen stands off the bottom.
    var insets: EdgeInsets
    var conversation: AnyView
    var sides: AnyView

    /// The two pages are made once and kept, so the conversation keeps its scroll place and its state while the list
    /// shows.
    @MainActor final class Pages {
        let conversation = UIHostingController(rootView: AnyView(EmptyView()))
        let sides = UIHostingController(rootView: AnyView(EmptyView()))
    }

    func makeCoordinator() -> Pages { Pages() }

    func makeUIViewController(context: Context) -> UIViewController {
        let container = UIViewController()
        container.view.backgroundColor = .clear
        for page in [context.coordinator.conversation, context.coordinator.sides] {
            container.addChild(page)
            let view = page.view!
            view.backgroundColor = .clear
            view.translatesAutoresizingMaskIntoConstraints = false
            container.view.addSubview(view)
            NSLayoutConstraint.activate([
                view.topAnchor.constraint(equalTo: container.view.topAnchor),
                view.bottomAnchor.constraint(equalTo: container.view.bottomAnchor),
                view.leadingAnchor.constraint(equalTo: container.view.leadingAnchor),
                view.trailingAnchor.constraint(equalTo: container.view.trailingAnchor),
            ])
            page.didMove(toParent: container)
        }
        return container
    }

    func updateUIViewController(_ container: UIViewController, context: Context) {
        let pages = context.coordinator
        pages.conversation.rootView = conversation
        pages.sides.rootView = sides
        // What SwiftUI counts beyond what UIKit already gives the page: added to each page, so both count it alike.
        let extra = UIEdgeInsets(top: max(0, insets.top - container.view.safeAreaInsets.top), left: 0,
                                 bottom: max(0, insets.bottom - container.view.safeAreaInsets.bottom), right: 0)
        pages.conversation.additionalSafeAreaInsets = extra
        pages.sides.additionalSafeAreaInsets = extra
        let shown = section == .conversation ? pages.conversation : pages.sides
        let hidden = section == .conversation ? pages.sides : pages.conversation
        // The page not shown is transparent and out of VoiceOver's reach. It is not removed or hidden, so it keeps its
        // layout and what arrives meanwhile (SIDE-1b). A transparent view takes no touch.
        hidden.view.alpha = 0
        hidden.view.accessibilityElementsHidden = true
        shown.view.alpha = 1
        shown.view.accessibilityElementsHidden = false
    }
}
