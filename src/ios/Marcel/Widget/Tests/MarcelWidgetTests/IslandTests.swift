import MarcelCore
import SwiftUI
import XCTest

@testable import MarcelWidget

/// Marcel in the Dynamic Island and on the lock screen (MAR-372): one thing at a time, and never what a question is
/// about.
@MainActor
final class IslandTests: XCTestCase {
    private func juno(_ doing: MarcelIsland.Doing) -> MarcelIsland.ContentState {
        MarcelIsland.ContentState(name: "Juno", avatar: "frog", doing: doing)
    }

    func testSmallItSaysTheNameWhileFreeWorkingWhileItWorksAndTheSignWhenItWaits() {
        XCTAssertEqual(IslandWords.small(juno(.free)), "Juno")
        XCTAssertEqual(IslandWords.small(juno(.working)), "Working")
        XCTAssertEqual(IslandWords.small(juno(.asks)), "?")
        XCTAssertEqual(IslandWords.small(juno(.needs)), "!")
    }

    func testHeldDownItHasOneLineASecondUnderItAndOneButton() {
        XCTAssertEqual(IslandWords.line(juno(.free)), "Juno is here for you")
        XCTAssertEqual(IslandWords.button(juno(.free)), "Ask Juno")
        XCTAssertEqual(IslandWords.button(juno(.working)), "Open")
        XCTAssertEqual(IslandWords.button(juno(.asks)), "Look at it")
        XCTAssertEqual(IslandWords.button(juno(.needs)), "Look at it")
        for doing in MarcelIsland.Doing.allCases {
            XCTAssertFalse(IslandWords.secondLine(juno(doing)).isEmpty)
        }
    }

    func testTheLockScreenSaysWhatMarcelDoesNeverWhatAbout() {
        XCTAssertEqual(IslandWords.line(juno(.asks)), "Juno asks you something")
        XCTAssertEqual(IslandWords.line(juno(.needs)), "Juno needs you")
        XCTAssertEqual(IslandWords.line(juno(.working)), "Juno is working on it")
        // The state holds nothing else to say: no question, no mail, no event.
        let keys = Mirror(reflecting: juno(.needs)).children.compactMap(\.label)
        XCTAssertEqual(Set(keys), ["name", "avatar", "doing"])
    }

    func testTheButtonOpensMarcelWhereTheTapDoes() {
        XCTAssertEqual(IslandExpanded(state: juno(.free)).link, URL(string: "marcel://ask"))
        XCTAssertEqual(IslandExpanded(state: juno(.needs)).link, URL(string: "marcel://conversation"))
    }

    // MARK: Pictures

    func testFreeLightAndDark() {
        Snapshot.assert(IslandPreview(state: juno(.free)), named: "IslandFree", variants: [.light, .dark],
                        width: IslandPreview.width + 32)
    }

    func testWorking() {
        Snapshot.assert(IslandPreview(state: juno(.working)), named: "IslandWorking", variants: [.light],
                        width: IslandPreview.width + 32)
    }

    func testAQuestionAndANeedLightAndDark() {
        Snapshot.assert(IslandPreview(state: juno(.asks)), named: "IslandAsks", variants: [.light, .dark],
                        width: IslandPreview.width + 32)
        Snapshot.assert(IslandPreview(state: juno(.needs)), named: "IslandNeeds", variants: [.light],
                        width: IslandPreview.width + 32)
    }

    func testThePhoneWithoutAnAvatarAndALongName() {
        let state = MarcelIsland.ContentState(name: "Bartholomew the Third", avatar: nil, doing: .free)
        Snapshot.assert(IslandPreview(state: state), named: "IslandStandInLongName", variants: [.light],
                        width: IslandPreview.width + 32)
    }
}
