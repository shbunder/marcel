import AvatarKit
import Foundation
import MarcelCore
import SwiftUI
import XCTest

@testable import MarcelChat

/// "Your Marcel", the page behind the avatar (PROFILE-1, ADR-030): the animal and its name, then rows of one line.
/// "Look and name" saves both in one go; "This phone" has notifications, Face ID, the widget and disconnecting.
@MainActor
final class YourMarcelPageTests: XCTestCase {
    private let juno = Assistant(name: "Juno", tone: "warm", avatar: "duck")
    private let phone = PairedBackend(address: URL(string: "https://marcel.example")!)

    // MARK: The rows

    func testTheRowsAreLookAndNameBehaviourConnectionsAndThisPhoneEachOnOneLine() {
        let rows = YourMarcelRow.rows(juno, needsYou: 0)
        XCTAssertEqual(rows.map(\.title), ["Look and name", "Behaviour", "Connections", "This phone"])
        XCTAssertEqual(rows.map(\.value), ["Duck", "Warm", "", ""])
        XCTAssertEqual(rows.map(\.needsYou), [false, false, false, false])
        XCTAssertFalse(rows.contains { $0.value.contains("\n") || $0.title.contains("\n") })
    }

    /// Memory and Family have no page yet, so they have no row; there are never more than six.
    func testNoRowLeadsToAPageThatDoesNotExistYet() {
        let titles = YourMarcelRow.rows(juno, needsYou: 0).map(\.title)
        XCTAssertFalse(titles.contains("Memory"))
        XCTAssertFalse(titles.contains("Family"))
        XCTAssertFalse(titles.contains("Settings"))
        XCTAssertLessThanOrEqual(titles.count, 6)
    }

    func testConnectionsSaysInOrangeHowManyNeedYou() {
        let one = YourMarcelRow.rows(juno, needsYou: 1).first { $0.id == .connections }
        XCTAssertEqual(one?.value, "1 needs you")
        XCTAssertEqual(one?.needsYou, true)
        XCTAssertEqual(YourMarcelRow.rows(juno, needsYou: 2).first { $0.id == .connections }?.value, "2 need you")
    }

    func testWithoutConnectionsThereIsNoConnectionsRow() {
        XCTAssertEqual(YourMarcelRow.rows(juno, needsYou: nil).map(\.id), [.lookAndName, .behaviour, .thisPhone])
    }

    /// A member who never picked an animal sees no animal's name on the row.
    func testLookAndNameShowsNoAnimalForTheStandIn() {
        XCTAssertEqual(YourMarcelRow.rows(Assistant(name: "Marcel"), needsYou: nil).first?.value, "")
    }

    func testEachRowOpensItsOwnPlace() {
        XCTAssertEqual(YourMarcelScreen.place(of: .lookAndName), .page(.lookAndName))
        XCTAssertEqual(YourMarcelScreen.place(of: .behaviour), .page(.behaviour))
        XCTAssertEqual(YourMarcelScreen.place(of: .connections), .connections)
        XCTAssertEqual(YourMarcelScreen.place(of: .thisPhone), .thisPhone)
    }

    // MARK: Look and name, Behaviour

    func testLookAndNameSavesTheNameAndTheAnimalInOneRequest() async {
        let client = HandAssistant(juno)
        var saved: [Assistant] = []
        let model = YourMarcelModel(assistant: juno, client: client) { saved.append($0) }
        model.name = " Pip "
        model.choose(AvatarLook(code: "frog")!)

        let went = await model.save(.lookAndName)

        XCTAssertTrue(went)
        XCTAssertEqual(client.asked, [AssistantChange(name: "Pip", avatar: "frog")])
        XCTAssertEqual(saved.last?.name, "Pip")
        XCTAssertEqual(saved.last?.avatar, "frog")
        XCTAssertEqual(model.name, "Pip")
    }

    func testLookAndNameUnchangedAsksNothing() async {
        let client = HandAssistant(juno)
        let model = YourMarcelModel(assistant: juno, client: client) { _ in }
        let went = await model.save(.lookAndName)
        XCTAssertTrue(went)
        XCTAssertEqual(client.asked, [])
    }

    func testLookAndNameWithANameTooLongCannotBeSaved() async {
        let client = HandAssistant(juno)
        let model = YourMarcelModel(assistant: juno, client: client) { _ in }
        model.name = String(repeating: "a", count: 31)
        XCTAssertFalse(model.canSave(.lookAndName))
        let went = await model.save(.lookAndName)
        XCTAssertFalse(went)
        XCTAssertEqual(client.asked, [])
    }

    /// A member without an animal can still rename; no stand-in is ever saved as their look.
    func testANameAloneIsSavedForAMemberWithoutAnAnimal() async {
        let client = HandAssistant(.marcel)
        let model = YourMarcelModel(assistant: .marcel, client: client) { _ in }
        model.name = "Pip"
        XCTAssertTrue(model.canSave(.lookAndName))
        _ = await model.save(.lookAndName)
        XCTAssertEqual(client.asked, [AssistantChange(name: "Pip")])
    }

    func testBehaviourSavesTheTone() async {
        let client = HandAssistant(juno)
        let model = YourMarcelModel(assistant: juno, client: client) { _ in }
        model.tone = .playful
        model.name = "Not this"
        let went = await model.save(.behaviour)
        XCTAssertTrue(went)
        XCTAssertEqual(client.asked, [AssistantChange(tone: "playful")])
    }

    func testAPageThatCouldNotBeSavedSaysWhy() async {
        let client = HandAssistant(juno)
        client.fails(.outOfReach)
        let model = YourMarcelModel(assistant: juno, client: client) { _ in }
        model.tone = .plain
        let went = await model.save(.behaviour)
        XCTAssertFalse(went)
        XCTAssertNotNil(model.problem)
        XCTAssertEqual(model.assistant, juno)
    }

    func testThePagesAreCalledLookAndNameAndBehaviour() {
        XCTAssertEqual(YourMarcelModel.Page.lookAndName.title, "Look and name")
        XCTAssertEqual(YourMarcelModel.Page.behaviour.title, "Behaviour")
    }

    // MARK: This phone

    func testThisPhoneHasNotificationsFaceIDTheDynamicIslandTheWidgetAndTheHomeServer() {
        let rows = ThisPhoneRow.rows(notifications: .on, phone: phone)
        XCTAssertEqual(rows.map(\.title),
                       ["Notifications", "Face ID", "Dynamic Island", "Home Screen widget", "Home server"])
        XCTAssertEqual(rows.map(\.value), ["On", "", "", "", "marcel.example"])
    }

    func testTheDynamicIslandSwitchIsOnUntilTurnedOffAndSaysEachChangeOnce() {
        var switched: [Bool] = []
        let settings = PhoneSettings(faceID: true, lock: { _ in }, notifications: { .on }, openNotifications: {},
                                     switchIsland: { switched.append($0) })
        XCTAssertTrue(settings.island)
        settings.island = false
        settings.island = false
        settings.island = true
        XCTAssertEqual(switched, [false, true])
    }

    func testNotificationsSayWhatIOSSays() {
        func value(_ shown: PhoneSettings.Notifications?) -> String? {
            ThisPhoneRow.rows(notifications: shown, phone: phone).first?.value
        }
        XCTAssertEqual(value(.on), "On")
        XCTAssertEqual(value(.off), "Off")
        XCTAssertEqual(value(.notAsked), "Not asked yet")
        XCTAssertEqual(value(nil), "", "nothing until iOS has answered")
    }

    func testTheHomeServerIsNotConnectedWithoutAPhone() {
        XCTAssertEqual(ThisPhoneRow.rows(notifications: nil, phone: nil).last?.value, "Not connected")
    }

    func testTheHomeServersAddressAsAPersonReadsIt() {
        XCTAssertEqual(ThisPhoneRow.address(URL(string: "https://marcel.example.org")!), "marcel.example.org")
        XCTAssertEqual(ThisPhoneRow.address(URL(string: "http://127.0.0.1:7499")!), "http://127.0.0.1:7499")
        XCTAssertEqual(ThisPhoneRow.address(URL(string: "https://example.org:8443/marcel")!), "example.org:8443/marcel")
    }

    func testTheFaceIDSwitchTurnsTheLockOnAndOff() {
        var locks: [Bool] = []
        let settings = PhoneSettings(faceID: true, lock: { locks.append($0) }, notifications: { .on },
                                     openNotifications: {})
        settings.faceID = false
        settings.faceID = false
        settings.faceID = true
        XCTAssertEqual(locks, [false, true])
    }

    func testNotificationsAreReadFromIOSWhenAsked() async {
        var answer = PhoneSettings.Notifications.notAsked
        let settings = PhoneSettings(faceID: true, lock: { _ in }, notifications: { answer }, openNotifications: {})
        XCTAssertNil(settings.notifications)
        await settings.refresh()
        XCTAssertEqual(settings.notifications, .notAsked)
        answer = .off
        await settings.refresh()
        XCTAssertEqual(settings.notifications, .off)
    }

    // MARK: VoiceOver

    /// What VoiceOver reads on the page, top to bottom: Back, the name as a heading, then each row with its value, as
    /// buttons; a double tap opens it.
    func testVoiceOverReadsTheNameThenEachRowAndOpensIt() {
        var opened: [YourMarcelRow.ID] = []
        let found = VoiceOverTree.elements(of: YourMarcelContent(assistant: juno, needsYou: 1, back: {}) { opened.append($0) }
            .memberAvatar(juno.look))
        XCTAssertEqual(found.map(\.label), ["Back", "Juno", "Look and name, Duck", "Behaviour, Warm",
                                            "Connections, 1 needs you", "This phone"])
        XCTAssertEqual(found.filter(\.isHeader).map(\.label), ["Juno"])
        XCTAssertEqual(found.filter(\.isButton).count, 5)
        for element in found.dropFirst(2) { XCTAssertTrue(element.activate(), element.label) }
        XCTAssertEqual(opened, [.lookAndName, .behaviour, .connections, .thisPhone])
    }

    /// The rows still open at the largest text, where the value goes under the title.
    func testEveryRowOpensAtTheLargestText() {
        var opened: [YourMarcelRow.ID] = []
        let found = VoiceOverTree.elements(of: YourMarcelContent(assistant: juno, needsYou: 0, back: {}) { opened.append($0) }
            .memberAvatar(juno.look).dynamicTypeSize(.accessibility5))
        for title in ["Look and name", "Behaviour", "Connections", "This phone"] {
            XCTAssertEqual(found.first { $0.isButton && $0.label.hasPrefix(title) }?.activate(), true, title)
        }
        XCTAssertEqual(opened, [.lookAndName, .behaviour, .connections, .thisPhone])
    }

    func testVoiceOverReadsThisPhone() {
        let settings = PhoneSettings.standIn()
        let found = VoiceOverTree.elements(of: ThisPhoneContent(settings: settings, phone: phone, back: {}, widget: {},
                                                                disconnect: {}).memberAvatar(juno.look))
        let labels = found.map(\.label)
        XCTAssertEqual(labels.first, "Back")
        XCTAssertTrue(labels.contains("This phone"))
        XCTAssertTrue(labels.contains("Notifications"), "\(found)")
        let faceID = found.first { $0.label == "Face ID" }
        XCTAssertEqual(faceID?.value, "On", "\(found)")
        XCTAssertEqual(faceID?.activate(), true)
        XCTAssertFalse(settings.faceID, "a double tap turns Face ID off")
        XCTAssertTrue(labels.contains("Home Screen widget"))
        XCTAssertTrue(labels.contains("Home server, marcel.example"), "\(found)")
        XCTAssertEqual(found.first { $0.label == "Disconnect this phone" }?.isButton, true)
    }

    /// The avatar says where it leads: no more menu or Settings.
    func testTheAvatarSaysItOpensYourMarcel() {
        let found = VoiceOverTree.elements(of: ChatAvatarButton(name: "Juno", avatar: .idle, word: nil) {})
        XCTAssertEqual(found.first?.hint, "Opens Your Marcel: look and name, behaviour, connections and this phone")
    }
}
