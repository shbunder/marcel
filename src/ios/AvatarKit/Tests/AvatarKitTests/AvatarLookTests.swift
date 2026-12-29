import XCTest
@testable import AvatarKit

final class AvatarLookTests: XCTestCase {
    func testACodeIsTheAnimalsNameAndIsReadWhateverItsSpelling() throws {
        XCTAssertEqual(try XCTUnwrap(AvatarLook(code: "giraffe")).code, "giraffe")
        XCTAssertEqual(try XCTUnwrap(AvatarLook(code: "  Narwhal \n")).code, "narwhal")
    }

    func testOnlyTheFifteenAreKnown() {
        for code in ["giraffe-00k8-0jeq", "rabbit", "octopus", "", "dragon"] {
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

    /// Each of the fifteen has its sentence in the catalog (MAR-250); in English it is the recipe's own words.
    func testEachReadyMadeSentenceIsItsRecipesWords() throws {
        for look in AvatarLook.readyMade.joined() {
            let words = try XCTUnwrap(look.recipe?.words, look.code)
            XCTAssertEqual(AvatarLook.sentence(look.code), words.prefix(1).uppercased() + words.dropFirst(), look.code)
            XCTAssertEqual(AvatarLook.animal(look.code), look.code)
            XCTAssertEqual(look.shortName, look.code)
        }
        XCTAssertEqual(AvatarLook.standIn.shortName, "")
    }

    func testTheBubbleAndTheButtonsAreOppositeColours() throws {
        let giraffe = try XCTUnwrap(AvatarLook(code: "giraffe"))
        XCTAssertNotEqual(giraffe.main, giraffe.second)
        XCTAssertEqual(AvatarLook.standIn.main.hex, "#ebc141")
    }
}
