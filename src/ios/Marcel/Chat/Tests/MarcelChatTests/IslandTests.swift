import Foundation
import MarcelCore
import XCTest

@testable import MarcelChat

/// MAR-372: Marcel in the Dynamic Island and on the lock screen, while the app is open. It starts anew each time the
/// app comes to the front, follows what Marcel does, goes with the switch under "This phone", and does nothing where
/// iOS does not allow Live Activities.
@MainActor
final class IslandTests: XCTestCase {
    private final class Activities: LiveActivities {
        var allowed = true
        var said: [String] = []

        func start(_ state: MarcelIsland.ContentState) async { said.append("start \(state.doing.rawValue)") }
        func update(_ state: MarcelIsland.ContentState) async { said.append("update \(state.doing.rawValue)") }
        func endAll() async { said.append("end") }
    }

    private let free = MarcelIsland.ContentState(name: "Juno", avatar: "frog", doing: .free)
    private let working = MarcelIsland.ContentState(name: "Juno", avatar: "frog", doing: .working)

    func testEachTimeTheAppOpensTheIslandStartsAnewSoApplesHoursStartAgain() async {
        let activities = Activities()
        let island = IslandModel(on: true, activities: activities)

        await island.opened(free)
        await island.opened(free)

        XCTAssertEqual(activities.said, ["start free", "start free"])
    }

    func testWhileOpenItFollowsWhatMarcelDoesAndSaysNothingTwice() async {
        let activities = Activities()
        let island = IslandModel(on: true, activities: activities)

        await island.opened(free)
        await island.show(working)
        await island.show(working)
        await island.show(free)

        XCTAssertEqual(activities.said, ["start free", "update working", "update free"])
    }

    func testANewNameShowsTooAndNothingIsChangedBeforeTheIslandStarted() async {
        let activities = Activities()
        let island = IslandModel(on: true, activities: activities)

        await island.show(working)
        XCTAssertEqual(activities.said, [], "no island runs yet: the app starts it when the conversation shows")

        await island.opened(free)
        await island.show(MarcelIsland.ContentState(name: "Max", avatar: "frog"))
        XCTAssertEqual(activities.said, ["start free", "update free"])
    }

    func testTheSwitchOffEndsItAtOnceAndKeepsItOffUntilItIsTurnedOnAgain() async {
        let activities = Activities()
        var kept: [Bool] = []
        let island = IslandModel(on: true, activities: activities) { kept.append($0) }
        await island.opened(free)

        await island.turn(on: false, showing: free)
        await island.opened(free)
        await island.show(working)
        XCTAssertEqual(activities.said, ["start free", "end"])
        XCTAssertFalse(island.on)
        XCTAssertNil(island.shown)

        await island.turn(on: true, showing: working)
        XCTAssertEqual(activities.said, ["start free", "end", "start working"])
        XCTAssertEqual(kept, [false, true], "the switch is kept on the phone")
    }

    func testWithLiveActivitiesSwitchedOffInIOSNothingHappensAndNothingBreaks() async {
        let activities = Activities()
        activities.allowed = false
        let island = IslandModel(on: true, activities: activities)

        await island.opened(free)
        await island.show(working)

        XCTAssertEqual(activities.said, [])
        XCTAssertTrue(island.on, "the switch stays as the member left it")
    }

    func testADisconnectedPhoneKeepsNothingOfTheMemberOnTheLockScreen() async {
        let activities = Activities()
        let island = IslandModel(on: true, activities: activities)
        await island.opened(working)

        await island.gone()

        XCTAssertEqual(activities.said, ["start working", "end"])
        XCTAssertNil(island.shown)
    }

    func testTheIslandOpensTheConversationReadyToTypeOrAsItIs() {
        let family = AppEdition.family
        XCTAssertEqual(ChatLink(URL(string: "marcel://ask")!, edition: family), .ask)
        XCTAssertEqual(ChatLink(URL(string: "marcel://conversation")!, edition: family), .conversation)
        XCTAssertNil(ChatLink(URL(string: "marcel://share")!, edition: family))
        XCTAssertNil(ChatLink(URL(string: "marcel-test://ask")!, edition: family), "never the other Marcel's link")
    }

    func testTheChatSaysWorkingWhileAReplyArrivesThenTheSignWhileACardWaits() async {
        let transport = HandTransport()
        let model = ChatModel(transport: transport, assistant: Assistant(name: "Juno", avatar: "frog"))
        XCTAssertEqual(model.island, free)

        model.draft = "Mail Ann"
        let turn = model.send()
        await until("the message was sent") { transport.sent.last == "Mail Ann" }
        XCTAssertEqual(model.island.doing, .working)
        transport.say("Here it is.")
        transport.useTool("send_mail")
        transport.askApproval()
        await turn?.value

        XCTAssertEqual(model.island, MarcelIsland.ContentState(name: "Juno", avatar: "frog", doing: .needs))
    }

    private func until(_ what: String, _ condition: () -> Bool, file: StaticString = #filePath,
                       line: UInt = #line) async {
        for _ in 0..<2000 {
            if condition() { return }
            try? await Task.sleep(for: .milliseconds(1))
        }
        XCTFail("never happened: \(what)", file: file, line: line)
    }
}
