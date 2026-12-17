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
        model.shows(AvatarLook(code: "frog-00k8-0jeq")!,
                    others: ["duck-0000-0001", "bat-0000-0002", "narwhal-0000-0005"].map { AvatarLook(code: $0)! })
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
        create.model.keep(.animal)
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

    func testSettings() {
        let juno = Assistant(name: "Juno", tone: "warm", avatar: "axolotl-0000-0004")
        Snapshot.assert(Screen(avatar: juno.look) { SettingsContent(assistant: juno, back: {}, open: { _ in }) },
                        named: "Settings", variants: [.light, .dark, .largestText], padding: 0)
    }
}
