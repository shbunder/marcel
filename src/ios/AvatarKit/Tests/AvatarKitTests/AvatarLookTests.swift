import XCTest
@testable import AvatarKit

final class AvatarLookTests: XCTestCase {
    func testACodeIsTheAnimalsNameAndIsReadWhateverItsSpelling() throws {
        XCTAssertEqual(try XCTUnwrap(AvatarLook(code: "giraffe")).code, "giraffe")
        XCTAssertEqual(try XCTUnwrap(AvatarLook(code: "  Narwhal \n")).code, "narwhal")
    }

    func testOnlyTheFifteenAreKnown() {
        for code in ["giraffe-00k8-0jeq", "rabbit", "octopus", "pink-giraffe", "", "dragon"] {
            XCTAssertNil(AvatarLook(code: code), code)
        }
    }

    func testTheStandInHasNoNameAndNoPicture() {
        XCTAssertTrue(AvatarLook.standIn.isStandIn)
        XCTAssertEqual(AvatarLook.standIn.code, "")
        XCTAssertEqual(AvatarLook.standIn.inWords, "No avatar picked yet")
    }

    func testAnimalsAreNotTheStandIn() throws {
        XCTAssertFalse(try XCTUnwrap(AvatarLook(code: "owl")).isStandIn)
    }

    /// What a person reads of an avatar is its recipe's words, with a capital.
    func testTheWordsComeFromTheRecipe() throws {
        XCTAssertEqual(try XCTUnwrap(AvatarLook(code: "giraffe")).inWords, "A golden giraffe with chestnut patches and a bow")
    }

    func testTheBubbleAndTheButtonsAreOppositeColours() throws {
        let giraffe = try XCTUnwrap(AvatarLook(code: "giraffe"))
        XCTAssertNotEqual(giraffe.main, giraffe.second)
        XCTAssertEqual(AvatarLook.standIn.main.hex, "#ebc141")
    }
}
