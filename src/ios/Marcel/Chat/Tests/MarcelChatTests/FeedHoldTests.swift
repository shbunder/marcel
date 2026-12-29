import SwiftUI
import UIKit
import XCTest

@testable import MarcelChat

/// Putting the conversation back at a height (SIDE-1b): never past the end of what it holds, and nothing at all while the
/// list is in no window or has no height, as when it is laid out off screen.
@MainActor
final class FeedHoldTests: XCTestCase {
    private var window: UIWindow?

    override func tearDown() {
        window?.isHidden = true
        window = nil
    }

    /// A list 400 high holding 1,000, with the probe beside it, as `FeedProbe` puts it. In a window, or not.
    private func list(height: CGFloat = 400, inWindow: Bool = true) -> (FeedHold, UICollectionView) {
        let around = UIView(frame: CGRect(x: 0, y: 0, width: 390, height: height))
        let list = UICollectionView(frame: around.bounds, collectionViewLayout: UICollectionViewFlowLayout())
        list.contentSize = CGSize(width: 390, height: 1000)
        list.contentInsetAdjustmentBehavior = .never
        list.contentInset = UIEdgeInsets(top: 20, left: 0, bottom: 30, right: 0)
        around.addSubview(list)
        let hold = FeedHold()
        let probe = FeedProbe(hold: hold).makeProbe()
        around.addSubview(probe)
        if inWindow {
            let window = UIWindow(frame: CGRect(x: 0, y: 0, width: 390, height: 800))
            window.addSubview(around)
            window.makeKeyAndVisible()
            self.window = window
        }
        list.contentOffset = CGPoint(x: 0, y: 100)
        return (hold, list)
    }

    func testItPutsTheListAtTheHeightAsked() {
        let (hold, list) = list()
        hold.stay(at: 250)
        XCTAssertEqual(list.contentOffset.y, 250)
    }

    func testItNeverGoesPastTheEndOfTheContent() {
        let (hold, list) = list()
        hold.stay(at: 5000)
        // The end: all of the content and the room under it, shown above the list's bottom edge.
        XCTAssertEqual(list.contentOffset.y, 1000 + 30 - 400)
    }

    func testItNeverGoesAboveTheTop() {
        let (hold, list) = list()
        hold.stay(at: -500)
        XCTAssertEqual(list.contentOffset.y, -20)
    }

    func testAShortListStaysAtItsTop() {
        let (hold, list) = list()
        list.contentSize = CGSize(width: 390, height: 100)
        hold.stay(at: 300)
        XCTAssertEqual(list.contentOffset.y, -20)
    }

    func testItDoesNothingOutsideAWindow() {
        let (hold, list) = list(inWindow: false)
        hold.stay(at: 250)
        XCTAssertEqual(list.contentOffset.y, 100)
    }

    func testItDoesNothingWhileTheListHasNoHeight() {
        let (hold, list) = list(height: 0)
        hold.stay(at: 250)
        XCTAssertEqual(list.contentOffset.y, 100)
    }
}
