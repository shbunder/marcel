import SwiftUI
import XCTest
@testable import PixelKit

/// Every component in light, dark and the largest Dynamic Type size (Accessibility 5), compared with the reference
/// PNGs in `__Snapshots__/`. Changing how a component looks makes these fail until the images are re-recorded.
@MainActor
final class ComponentSnapshotTests: XCTestCase {
    func testProjectChip() {
        Snapshot.assert(
            VStack(alignment: .leading, spacing: 8) {
                ProjectChip("Home energy", tone: .teal)
                ProjectChip("Family", tone: .rose)
                ProjectChip("Marcel dev", tone: .blue)
                ProjectChip("Health", tone: .green)
                ProjectChip("Garden", tone: .gold)
            }
            .frame(maxWidth: .infinity, alignment: .leading),
            named: "ProjectChip")
    }

    func testStateBadge() {
        Snapshot.assert(
            FlowRow { ForEach(StateBadge.Kind.allCases, id: \.self) { StateBadge($0) } },
            named: "StateBadge")
    }

    func testHeartsHeader() {
        Snapshot.assert(
            HeartsHeader(title: "Marcel", subtitle: "Morning · nothing running", needsYou: 2) {
                PixelAvatarPlaceholder()
            },
            named: "HeartsHeader", padding: 0)
    }

    func testGallery() {
        Snapshot.assert(PixelGallery(), named: "Gallery", padding: 0)
    }
}

/// Real Dutch and French phrases, with every character that needs a fallback, in body text and in labels. Look at
/// `__Snapshots__/SampleSheet.*.png` after a font change: every phrase must read clearly.
@MainActor
final class SampleSheetSnapshotTests: XCTestCase {
    static let phrases = ["€486", "−€486/jaar", "l’été", "één", "Ça va", "Taak ✓", "Klaar ✔", "→ volgende",
                          "← terug", "ĳs", "« Oui » „ja” “yes” — 18° …", "Brûlé, naïef, œuvre"]

    func testSampleSheet() {
        Snapshot.assert(
            VStack(alignment: .leading, spacing: 6) {
                PixelText("Body", role: .smallLabel, capitals: true)
                ForEach(Self.phrases, id: \.self) { PixelText($0, role: .body) }
                PixelText("Labels", role: .smallLabel)
                ForEach(Self.phrases, id: \.self) { PixelText($0, role: .label) }
            }
            .frame(maxWidth: .infinity, alignment: .leading),
            named: "SampleSheet")
    }
}
