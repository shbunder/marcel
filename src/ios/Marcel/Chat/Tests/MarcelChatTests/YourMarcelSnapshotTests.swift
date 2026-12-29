import AvatarKit
import MarcelCore
import PixelKit
import SwiftUI
import XCTest

@testable import MarcelChat

/// The look of "Create your Marcel" and Settings, light and dark, compared with the PNGs in `__Snapshots__`.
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

    /// "Look" from Settings, with the member's own avatar chosen.
    func testTheLookFromSettings() {
        let model = YourMarcelModel(assistant: Assistant(name: "Juno", tone: "warm", avatar: "axolotl"),
                                    client: client) { _ in }
        Snapshot.assert(Screen(avatar: model.avatar) {
            ScreenHeader(title: YourMarcelModel.Part.avatar.title(model), back: {})
            PartContent(part: .avatar, model: model)
            PartButtons(part: .avatar, model: model, title: "Save") {}
        }, named: "SettingsLook", variants: [.light, .dark, .largestText], padding: 0)
    }

    func testSettings() {
        let juno = Assistant(name: "Juno", tone: "warm", avatar: "axolotl")
        Snapshot.assert(Screen(avatar: juno.look) { SettingsContent(assistant: juno, back: {}, open: { _ in }) },
                        named: "Settings", variants: [.light, .dark, .largestText], padding: 0)
    }

    /// How to add the Home Screen widget, behind its row in Settings (APP-WIDGET).
    func testTheWidgetHowTo() {
        let juno = Assistant(name: "Juno", tone: "warm", avatar: "frog")
        Snapshot.assert(Screen(avatar: juno.look) { WidgetHowToContent(assistant: juno, back: {}) },
                        named: "WidgetHowTo", variants: [.light, .dark, .largestText], padding: 0)
    }
}
