import SwiftUI
import UIKit

/// The conversation and the side chats list as two pages in iOS's own page view (SIDE-1b, ADR-025). Only the page shown
/// is on screen, so the other is out of VoiceOver's reach. Nothing swipes between the pages: the page view has no data
/// source, and the bar switches them (swiping is MAR-168).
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

    func makeUIViewController(context: Context) -> UIPageViewController {
        let page = UIPageViewController(transitionStyle: .scroll, navigationOrientation: .horizontal)
        page.view.backgroundColor = .clear
        page.setViewControllers([context.coordinator.conversation], direction: .forward, animated: false)
        return page
    }

    func updateUIViewController(_ page: UIPageViewController, context: Context) {
        let pages = context.coordinator
        pages.conversation.rootView = conversation
        pages.sides.rootView = sides
        // What SwiftUI counts beyond what UIKit already gives the page: added to each page, so both count it alike.
        let extra = UIEdgeInsets(top: max(0, insets.top - page.view.safeAreaInsets.top), left: 0,
                                 bottom: max(0, insets.bottom - page.view.safeAreaInsets.bottom), right: 0)
        pages.conversation.additionalSafeAreaInsets = extra
        pages.sides.additionalSafeAreaInsets = extra
        let shown = section == .conversation ? pages.conversation : pages.sides
        let hidden = section == .conversation ? pages.sides : pages.conversation
        // The page not shown is out of VoiceOver's reach. It is only taken out of VoiceOver, not hidden: a hidden view
        // stops laying out its list, so the messages that came meanwhile would not be there when it shows again. It stays
        // alive, so the conversation keeps its place and what arrives meanwhile (SIDE-1b).
        hidden.view.accessibilityElementsHidden = true
        shown.view.accessibilityElementsHidden = false
        guard page.viewControllers?.first !== shown else { return }
        page.setViewControllers([shown], direction: section == .sides ? .forward : .reverse, animated: false)    }
}
