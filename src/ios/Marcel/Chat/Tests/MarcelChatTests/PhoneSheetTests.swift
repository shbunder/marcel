import Foundation
import MarcelCore
import XCTest

@testable import MarcelChat

/// The sheet behind the avatar (wireframe A): one card of rows, each with a sign, a title, a grey second line, and a
/// chevron where the row opens something.
final class PhoneSheetTests: XCTestCase {
    private let brussels = TimeZone(identifier: "Europe/Brussels")!
    private let british = Locale(identifier: "en_GB")
    /// 12 December 2026, 10:00 in Brussels.
    private let pairedAt = Date(timeIntervalSince1970: 1_797_066_000)

    private func rows(_ phone: PairedBackend?, connections: String? = "Your sign-ins") -> [PhoneSheetRow] {
        PhoneSheetRow.rows(phone: phone, connectionsLine: connections, locale: british, timeZone: brussels)
    }

    func testTheRowsConnectionsSettingsThisPhoneAndDisconnect() {
        let phone = PairedBackend(address: URL(string: "https://marcel.example")!, pairedAt: pairedAt)
        XCTAssertEqual(rows(phone), [
            PhoneSheetRow(id: .connections, sign: "link", title: "Connections", line: "Your sign-ins", opens: true),
            PhoneSheetRow(id: .settings, sign: "gearshape", title: "Settings", line: "Avatar, name and tone", opens: true),
            PhoneSheetRow(id: .thisPhone, sign: "iphone", title: "This phone",
                          line: "marcel.example · since 12 December 2026", opens: false),
            PhoneSheetRow(id: .disconnect, sign: "iphone.slash", title: "Disconnect this phone",
                          line: "You need a new link to connect again", opens: true),
        ])
    }

    func testTheConnectionsLineSaysWhatNeedsYou() {
        let phone = PairedBackend(address: URL(string: "https://marcel.example")!)
        XCTAssertEqual(rows(phone, connections: "1 needs signing in again").first?.line, "1 needs signing in again")
    }

    func testWithoutConnectionsThereIsNoConnectionsRow() {
        let phone = PairedBackend(address: URL(string: "https://marcel.example")!)
        XCTAssertEqual(rows(phone, connections: nil).map(\.id), [.settings, .thisPhone, .disconnect])
    }

    func testThisPhoneShowsTheAddressAloneWithoutAPairingTimeAndNotConnectedWithoutAPhone() {
        let local = PairedBackend(address: URL(string: "http://127.0.0.1:7420")!)
        XCTAssertEqual(rows(local).first { $0.id == .thisPhone }?.line, "http://127.0.0.1:7420")
        XCTAssertEqual(rows(nil).first { $0.id == .thisPhone }?.line, "Not connected")
    }
}

/// The band over the top of the conversation that blurs the messages scrolling behind the avatar (APP-4, ADR-015).
final class BlurBandTests: XCTestCase {
    func testTheBandIs112PointsAndFadesSoftlyOverItsLast48() {
        XCTAssertEqual(BlurBand.height, 112)
        XCTAssertEqual(BlurBand.fade, 48)
    }

    func testTheMaskIsFullUntilTheFadeThenGoesToNothing() {
        XCTAssertEqual(BlurBand.mask(total: 112), [
            BlurBand.Stop(strength: 1, location: 0),
            BlurBand.Stop(strength: 1, location: 64.0 / 112),
            BlurBand.Stop(strength: 0, location: 1),
        ])
    }

    /// Under the status bar the band grows upward; the fade stays 48 points at its foot.
    func testTheFadeKeepsItsLengthWhenTheBandIsTaller() {
        XCTAssertEqual(BlurBand.mask(total: 174)[1], BlurBand.Stop(strength: 1, location: 126.0 / 174))
    }

    func testABandShorterThanTheFadeFadesFromTheTop() {
        XCTAssertEqual(BlurBand.mask(total: 40)[1], BlurBand.Stop(strength: 1, location: 0))
    }
}
