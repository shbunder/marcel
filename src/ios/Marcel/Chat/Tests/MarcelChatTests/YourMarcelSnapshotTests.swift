import AvatarKit
import MarcelCore
import PixelKit
import SwiftUI
import XCTest

@testable import MarcelChat

/// The look of "Create your Marcel" and "Your Marcel", light and dark, compared with the PNGs in `__Snapshots__`.
@MainActor
final class YourMarcelSnapshotTests: XCTestCase {
    private struct Screen<Content: View>: View {
        var avatar: AvatarLook
        @ViewBuilder var content: Content
        @Environment(\.colorScheme) private var scheme

        var body: some View {
            VStack(spacing: 24) { content }
                .padding(ConnectionMetrics.inset)
                .frame(maxWidth: .infinity, alignment: .topLeading)
                .background(Neutral.background(scheme).color)
                .environment(\.fieldsDrawnStill, true)
                .memberAvatar(avatar)
        }
    }

    private let client = HandAssistant()

    /// Creating, with the same four avatars every time.
    private func create() -> CreateMarcel {
        let model = YourMarcelModel(assistant: .marcel, client: client) { _ in }
        model.choose(AvatarLook(code: "frog")!)
        return CreateMarcel(model: model)
    }

    private func check(_ create: CreateMarcel, _ name: String, variants: [Snapshot.Variant] = [.light, .dark]) {
        Snapshot.assert(Screen(avatar: create.model.avatar) {
            CreateStepContent(create: create)
            CreateStepButtons(create: create)
        }, named: name, variants: variants, padding: 0)
    }

    func testTheAvatarStep() {
        let create = create()
        check(create, "CreateAvatar", variants: [.light, .dark, .largestText])
    }

    func testTheNameStep() async {
        let create = create()
        await create.next()
        check(create, "CreateName", variants: [.light, .dark, .largestText])
    }

    func testTheToneStepWhenItCouldNotBeSaved() async {
        let create = create()
        await create.next()
        create.model.name = "Juno"
        await create.next()
        create.model.tone = .warm
        client.fails(.outOfReach)
        await create.next()
        check(create, "CreateTone", variants: [.light, .dark, .largestText])
    }

    /// The look step before a tap: the stand-in's colours, nothing chosen, "Continue" off.
    func testTheAvatarStepWithNothingChosen() {
        let model = YourMarcelModel(assistant: .marcel, client: client) { _ in }
        check(CreateMarcel(model: model), "CreateAvatarNothingChosen", variants: [.light, .dark])
    }

    /// "Your Marcel" behind the avatar (PROFILE-1): the animal, its name, and the rows, with a connection that needs
    /// the member.
    func testYourMarcel() {
        let juno = Assistant(name: "Juno", tone: "warm", avatar: "axolotl")
        Snapshot.assert(Screen(avatar: juno.look) { YourMarcelContent(assistant: juno, needsYou: 1, memory: true, back: {}) { _ in } },
                        named: "YourMarcel", variants: [.light, .dark, .largestText], padding: 0)
    }

    /// Look and name: the name on top, then the same chooser as at first start.
    func testLookAndName() {
        let model = YourMarcelModel(assistant: Assistant(name: "Juno", tone: "warm", avatar: "axolotl"),
                                    client: client) { _ in }
        Snapshot.assert(Screen(avatar: model.avatar) {
            ChoicePageContent(page: .lookAndName, model: model, back: {})
            PartButtons(model: model, title: "Save", canSave: model.canSave(.lookAndName)) {}
        }, named: "LookAndName", variants: [.light, .dark, .largestText], padding: 0)
    }

    /// Behaviour: today the tone.
    func testBehaviour() {
        let model = YourMarcelModel(assistant: Assistant(name: "Juno", tone: "warm", avatar: "axolotl"),
                                    client: client) { _ in }
        Snapshot.assert(Screen(avatar: model.avatar) {
            ChoicePageContent(page: .behaviour, model: model, back: {})
            PartButtons(model: model, title: "Save", canSave: model.canSave(.behaviour)) {}
        }, named: "Behaviour", variants: [.light, .dark, .largestText], padding: 0)
    }

    /// This phone: notifications, Face ID, the widget, the home server, and disconnecting.
    func testThisPhone() async {
        let juno = Assistant(name: "Juno", tone: "warm", avatar: "axolotl")
        let settings = PhoneSettings(faceID: true, lock: { _ in }, notifications: { .on }, openNotifications: {})
        await settings.refresh()
        let phone = PairedBackend(address: URL(string: "https://marcel.example")!)
        Snapshot.assert(Screen(avatar: juno.look) {
            ThisPhoneContent(settings: settings, phone: phone, back: {}, widget: {}, disconnect: {})
        }, named: "ThisPhone", variants: [.light, .dark, .largestText], padding: 0)
    }

    /// How to add the Home Screen widget, behind its row on "This phone" (APP-WIDGET).
    func testTheWidgetHowTo() {
        let juno = Assistant(name: "Juno", tone: "warm", avatar: "frog")
        Snapshot.assert(Screen(avatar: juno.look) { WidgetHowToContent(assistant: juno, back: {}) },
                        named: "WidgetHowTo", variants: [.light, .dark, .largestText], padding: 0)
    }
}
