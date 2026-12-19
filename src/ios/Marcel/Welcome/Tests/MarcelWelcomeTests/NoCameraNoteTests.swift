import SwiftUI
import UIKit
import XCTest

@testable import MarcelWelcome

/// "No camera here. Paste the link instead." where the phone has no camera, as in the simulator (MAR-99).
@MainActor
final class NoCameraNoteTests: XCTestCase {
    /// The note as it stands on the scan step at this text size.
    private func note(_ size: DynamicTypeSize) throws -> (label: UILabel, box: CGRect) {
        let flow = WelcomeFlow { _ in }
        flow.scan()
        let host = UIHostingController(rootView: WelcomeView(flow: flow).dynamicTypeSize(size))
        let window = UIWindow(frame: CGRect(x: 0, y: 0, width: 390, height: 1200))
        window.rootViewController = host
        window.makeKeyAndVisible()
        defer { window.isHidden = true }
        host.view.layoutIfNeeded()
        RunLoop.main.run(until: Date().addingTimeInterval(0.3))
        func find(_ view: UIView) -> UILabel? {
            (view as? UILabel) ?? view.subviews.lazy.compactMap(find).first
        }
        let label = try XCTUnwrap(find(host.view), "no note")
        return (label, try XCTUnwrap(label.superview).bounds)
    }

    func testTheNoteGrowsWithTheTextSizeAndFitsItsBox() throws {
        XCTAssertEqual(try note(.large).label.font.pointSize, 17)
        XCTAssertEqual(try note(.large).box.size, CGSize(width: 220, height: 220))

        var last: CGFloat = 0
        for size in DynamicTypeSize.allCases {
            let (label, box) = try note(size)
            XCTAssertGreaterThan(label.font.pointSize, last, "\(size): the note did not grow")
            last = label.font.pointSize
            XCTAssertTrue(box.contains(label.frame), "\(size): \(label.frame) sticks out of \(box)")
            let needed = label.sizeThatFits(CGSize(width: label.frame.width, height: .greatestFiniteMagnitude))
            XCTAssertLessThanOrEqual(needed.height, label.frame.height + 1, "\(size): the note is cut off")
        }
    }
}
