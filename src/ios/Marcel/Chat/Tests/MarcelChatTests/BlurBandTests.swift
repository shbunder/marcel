import XCTest

@testable import MarcelChat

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
