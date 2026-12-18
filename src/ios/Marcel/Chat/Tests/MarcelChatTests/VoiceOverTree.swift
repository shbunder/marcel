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
        return elements(in: host.view)
    }

    /// The accessibility elements of a view a test shows in a window of its own.
    static func elements(in root: UIView) -> [Element] {
        switchOn()
        var found: [Element] = []
        func walk(_ object: NSObject, depth: Int) {
            guard depth < 40 else { return }
            if object.isAccessibilityElement {
                found.append(Element(label: object.accessibilityLabel ?? "", value: object.accessibilityValue ?? "",
                                     hint: object.accessibilityHint ?? "", traits: object.accessibilityTraits,
                                     object: object))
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
