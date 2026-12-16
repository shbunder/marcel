import XCTest
@testable import AvatarKit

final class AvatarLookTests: XCTestCase {
    func testACodeIsReadAndWrittenTheSame() throws {
        let look = try XCTUnwrap(AvatarLook(code: "giraffe-00k8-0jeq"))
        XCTAssertEqual(look, AvatarLook(species: .giraffe, form: 728, tint: 25_154))
        XCTAssertEqual(look.code, "giraffe-00k8-0jeq")
        XCTAssertEqual(AvatarLook(code: "  Narwhal-ZZZZ-0000 \n")?.code, "narwhal-zzzz-0000")
    }

    func testAWrongCodeIsRefused() {
        for code in ["", "giraffe", "fox-00k8-0jeq", "giraffe-00k8", "giraffe-0k8-0jeq", "giraffe-00k8-0jeq-1",
                     "giraffe-+0k8-0jeq", "giraffe--0k8-0jeq", "giraffe-00k8-0jé1", "giraffe-00k8-0jeqq"] {
            XCTAssertNil(AvatarLook(code: code), code)
        }
    }

    func testShufflingReachesEveryAnimalAndManyColours() {
        var generator = Generator(state: 1)
        let looks = (0..<600).map { _ in AvatarLook.shuffled(using: &generator) }
        XCTAssertEqual(Set(looks.map(\.species)), Set(AvatarSpecies.allCases))
        XCTAssertEqual(Set(looks.map { [$0.main, $0.second] }).count, 66, "every colour pair turns up")
        XCTAssertEqual(Set(looks.map(\.temperament.name)).count, 7)
        for look in looks { XCTAssertEqual(AvatarLook(code: look.code), look) }
    }

    func testShufflingCanKeepTheAnimalOrTheColours() throws {
        var generator = Generator(state: 2)
        let start = try XCTUnwrap(AvatarLook(code: "bat-00k8-0jeq"))
        let bats = (0..<500).map { _ in start.shuffled(keeping: .animal, using: &generator) }
        XCTAssertEqual(Set(bats.map(\.species)), [.bat])
        XCTAssertEqual(Set(bats.map { [$0.main, $0.second] }).count, 65, "every colour pair but its own")
        XCTAssertFalse(bats.contains { $0.main == start.main && $0.second == start.second })
        let pinks = (0..<200).map { _ in start.shuffled(keeping: .colours, using: &generator) }
        XCTAssertEqual(Set(pinks.map(\.tint)), [start.tint])
        XCTAssertEqual(Set(pinks.map(\.species)), Set(AvatarSpecies.allCases).subtracting([.bat]))
    }

    func testTheDefaultGiraffesTwoColoursAreTheOnesInTheLookDecision() throws {
        let look = try XCTUnwrap(AvatarLook(code: "giraffe-00k8-0jeq"))
        XCTAssertEqual(look.main.hex, "#e57fab")
        XCTAssertEqual(look.second.hex, "#49d1ae")
    }

    /// A repeatable source of random numbers (SplitMix64).
    private struct Generator: RandomNumberGenerator {
        var state: UInt64
        mutating func next() -> UInt64 {
            state &+= 0x9E37_79B9_7F4A_7C15
            var z = state
            z = (z ^ (z >> 30)) &* 0xBF58_476D_1CE4_E5B9
            z = (z ^ (z >> 27)) &* 0x94D0_49BB_1331_11EB
            return z ^ (z >> 31)
        }
    }
}
