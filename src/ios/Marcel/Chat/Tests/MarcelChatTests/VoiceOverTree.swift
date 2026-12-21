import SwiftUI
import UIKit
import XCTest

/// What VoiceOver reads on a screen: the accessibility elements SwiftUI makes, read in a real window, in reading order,
/// each with its name (label), value, hint and traits. The same reading as PixelKit's `AccessibilityAuditTests`.
///
/// Read inside the test runner, SwiftUI's tree has no text fields (UIKit draws them) and nothing inside an element; AXe
/// (`scripts/hands.py screen`) reads the running app and sees both. So these tests pin down what each element says, and
/// `hands.py screen` shows what sits inside what.
@MainActor
enum VoiceOverTree {
    struct Element: CustomStringConvertible {
        var label: String
        var value: String
        var hint: String
        var traits: UIAccessibilityTraits
        /// The element itself, to activate it as a VoiceOver double tap does.
        var object: NSObject
        /// The names of the element's custom actions, as the rotor and the actions menu list them.
        var actions: [String] = []

        /// A VoiceOver double tap. False when the element has nothing to do.
        @MainActor @discardableResult func activate() -> Bool { object.accessibilityActivate() }

        var isButton: Bool { traits.contains(.button) }
        var isHeader: Bool { traits.contains(.header) }
        var isSelected: Bool { traits.contains(.selected) }

        var description: String {
            var line = "\"\(label)\""
            if !value.isEmpty { line += " = \"\(value)\"" }
            if isButton { line += " button" }
            if isHeader { line += " heading" }
            if isSelected { line += " selected" }
            if !hint.isEmpty { line += " (\(hint))" }
            return line
        }
    }

    private static var windows: [UIWindow] = []
    private static var switchedOn = false

    /// Shows `view` in a window and returns its accessibility elements.
    static func elements<V: View>(of view: V) -> [Element] {
        switchOn()
        windows.forEach { $0.isHidden = true }
        windows = []
        let host = UIHostingController(rootView: view)
        let window = UIWindow(frame: CGRect(x: 0, y: 0, width: 390, height: 1200))
        window.rootViewController = host
        window.makeKeyAndVisible()
        windows.append(window)
        host.view.layoutIfNeeded()
        RunLoop.main.run(until: Date().addingTimeInterval(0.3))
        return onScreen()
    }

    /// The text fields of the view shown last, top to bottom, inside a scroll view too.
    static func textFields() -> [UITextField] {
        func fields(in view: UIView) -> [UITextField] {
            view.subviews.flatMap { [$0 as? UITextField].compactMap { $0 } + fields(in: $0) }
        }
        guard let window = windows.last else { return [] }
        return fields(in: window).sorted { $0.convert($0.bounds, to: window).minY < $1.convert($1.bounds, to: window).minY }
    }

    /// Whether iOS's own navigation bar shows over the view shown last.
    static func showsNavigationBar() -> Bool {
        func bar(in view: UIView) -> Bool {
            !view.isHidden && view.alpha > 0 && (view is UINavigationBar || view.subviews.contains(where: bar))
        }
        return windows.last.map(bar) ?? false
    }

    /// The accessibility elements of the view shown last, as it is now: after a tap, for example. What is inside a
    /// scroll view is not among them: the test runner does not get to see it.
    static func onScreen() -> [Element] {
        guard let shown = windows.last?.rootViewController?.view else { return [] }
        return elements(in: shown)
    }

    /// The accessibility elements of a view a test shows in a window of its own.
    static func elements(in root: UIView) -> [Element] {
        switchOn()
        var found: [Element] = []
        func walk(_ object: NSObject, depth: Int) {
            guard depth < 40 else { return }
            // VoiceOver reads nothing under a view that is hidden or hidden from accessibility (SIDE-1b).
            if let view = object as? UIView, view.isHidden || view.accessibilityElementsHidden { return }
            if object.isAccessibilityElement {
                found.append(Element(label: object.accessibilityLabel ?? "", value: object.accessibilityValue ?? "",
                                     hint: object.accessibilityHint ?? "", traits: object.accessibilityTraits,
                                     object: object, actions: (object.accessibilityCustomActions ?? []).map(\.name)))
            }
            if let children = object.accessibilityElements as? [NSObject], !children.isEmpty {
                children.forEach { walk($0, depth: depth + 1) }
            } else if let view = object as? UIView {
                view.subviews.forEach { walk($0, depth: depth + 1) }
            }
        }
        walk(root, depth: 0)
        return found
    }

    /// Outside an app, UIKit builds no accessibility tree unless accessibility is switched on for the process (what
    /// VoiceOver or AXe do in a real run).
    private static func switchOn() {
        guard !switchedOn else { return }
        switchedOn = true
        let handle = dlopen("/usr/lib/libAccessibility.dylib", RTLD_NOW)
        typealias Enable = @convention(c) (Bool) -> Void
        if let symbol = dlsym(handle, "_AXSApplicationAccessibilitySetEnabled") {
            unsafeBitCast(symbol, to: Enable.self)(true)
        }
    }
}
