import XCTest
@testable import AvatarKit

/// The reader: a recipe becomes an avatar, or the stand-in (the two square eyes on gold). Never a crash.
final class AvatarRecipeTests: XCTestCase {
    /// A small valid recipe: a head, a body, a tail that moves, a bow of 18 accessory pixels, two eyes on the head.
    private let valid = """
    {"version": 1, "name": "test", "words": "a test animal with a bow",
     "colours": {"main": "#e8b450", "extra": {"e": "#9c5a2c"}, "app": {"wheel": 45, "shift": 0}},
     "mouth": "drawn",
     "face": {"eyeL": [12, 4], "eyeR": [18, 4], "mouth": [16, 9]},
     "parts": [
       {"x": 22, "y": 20, "rows": ["b.", "b.", "b.", "ee", "ee"], "tag": "tail"},
       {"x": 10, "y": 11, "blob": {"w": 12, "h": 9, "letter": "b", "top": [1], "bottom": [1]}, "group": "body"},
       {"x": 9, "y": 0, "blob": {"w": 14, "h": 14, "letter": "b", "top": [3, 1, 0], "bottom": [0, 1, 2, 4]}, "group": "head"}
     ],
     "accessory": {"kind": "bow", "w": 6, "x": 13, "y": 18}}
    """

    private func replaced(_ text: String, _ old: String, _ new: String) -> String {
        XCTAssertTrue(text.contains(old), "the test recipe has no \(old)")
        return text.replacingOccurrences(of: old, with: new)
    }

    func testAValidRecipeIsAnAvatar() {
        XCTAssertNoThrow(try AvatarRecipe.read(Data(valid.utf8)))
        let look = AvatarLook.read(recipeJSON: valid)
        XCTAssertFalse(look.isStandIn)
        XCTAssertEqual(look.code, "test")
        XCTAssertEqual(look.inWords, "A test animal with a bow")
    }

    /// Every file in the bundle is a recipe the reader accepts, and says which rule it breaks when it does not.
    func testEveryBundledRecipeIsRead() throws {
        let folder = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
            .appendingPathComponent("../Sources/AvatarKit/Resources/recipes").standardized
        let files = try FileManager.default.contentsOfDirectory(atPath: folder.path).filter { $0.hasSuffix(".json") }
        XCTAssertEqual(files.count, 15)
        for file in files {
            XCTAssertNoThrow(try AvatarRecipe.read(Data(contentsOf: folder.appendingPathComponent(file))), file)
        }
    }

    func testBrokenRecipesGiveTheStandIn() {
        let broken: [(String, String)] = [
            ("nonsense JSON", "{not json"),
            ("empty data", ""),
            ("the wrong version", replaced(valid, "\"version\": 1", "\"version\": 2")),
            ("a bad letter", replaced(valid, "\"letter\": \"b\", \"top\": [3", "\"letter\": \"Q\", \"top\": [3")),
            ("a piece off the canvas", replaced(valid, "\"x\": 22, \"y\": 20", "\"x\": 40, \"y\": 20")),
            ("two islands", replaced(valid, "\"parts\": [", "\"parts\": [{\"x\": 0, \"y\": 0, \"rows\": [\"b\"]},")),
            ("no eye", replaced(valid, "\"eyeL\": [12, 4], ", "")),
            ("a low-contrast main colour", replaced(valid, "#e8b450", "#2c2a2c")),
            ("no accessory", replaced(valid, "\"kind\": \"bow\"", "\"kind\": \"fishing rod\"")),
            ("a negative top", replaced(valid, "\"top\": [3, 1, 0]", "\"top\": [-1, 1, 0]")),
            ("a negative bottom", replaced(valid, "\"bottom\": [0, 1, 2, 4]", "\"bottom\": [-3, 1, 2, 4]")),
            ("a huge x", replaced(valid, "\"x\": 22, \"y\": 20", "\"x\": 9223372036854775807, \"y\": 20")),
            ("a huge negative y", replaced(valid, "\"x\": 22, \"y\": 20", "\"x\": 22, \"y\": -9223372036854775808")),
            ("a huge accessory x", replaced(valid, "\"x\": 13, \"y\": 18", "\"x\": 9223372036854775807, \"y\": 18")),
            ("a huge eye", replaced(valid, "\"eyeL\": [12, 4]", "\"eyeL\": [9223372036854775807, 4]")),
            ("a huge block width", replaced(valid, "\"w\": 14, \"h\": 14", "\"w\": 9223372036854775807, \"h\": 14")),
            ("a part with nothing drawn", replaced(valid, "\"rows\": [\"b.\", \"b.\", \"b.\", \"ee\", \"ee\"]", "\"rows\": [\"..\", \"..\"]")),
            ("a minus sign in a colour", replaced(valid, "#e8b450", "#-fffff")),
        ]
        for (what, json) in broken {
            let look = AvatarLook.read(recipeJSON: json)
            XCTAssertTrue(look.isStandIn, "\(what) should give the stand-in")
        }
    }

    func testTheStandInIsGoldWithBlueButtons() {
        XCTAssertEqual(AvatarLook.standIn.main.hex, "#ebc141")
        XCTAssertEqual(AvatarLook.standIn.second.hex, "#8faffc")
    }

    func testAnOldCodeAndAnUnknownOneGiveTheStandIn() {
        XCTAssertNil(AvatarLook(code: "giraffe-00k8-0jeq"))
        XCTAssertNil(AvatarLook(code: "unicorn-00k8-0jeq"))
        XCTAssertNil(AvatarLook(code: ""))
        XCTAssertTrue(AvatarLook.forCode("giraffe-00k8-0jeq").isStandIn)
        XCTAssertTrue(AvatarLook.forCode("no-such-animal").isStandIn)
        XCTAssertTrue(AvatarLook.forCode(nil).isStandIn)
    }

    func testTheFifteenReadyMadeAvatarsAreAvatarsNotStandIns() {
        let rows = AvatarLook.readyMade.map { $0.map(\.code) }
        XCTAssertEqual(rows, [
            ["giraffe", "elephant", "rhino", "lion", "tiger"],
            ["duck", "frog", "axolotl", "crocodile", "narwhal"],
            ["hedgehog", "raccoon", "owl", "bat", "unicorn"],
        ])
        for look in rows.flatMap({ $0 }).map({ AvatarLook.forCode($0) }) {
            XCTAssertFalse(look.isStandIn, look.code)
        }
    }

    /// The seven whose drawing has its own mouth get no mouth from the app: the approved picture has none extra.
    func testTheSevenWithTheirOwnMouthGetNoExtraOne() {
        for code in ["elephant", "duck", "frog", "axolotl", "crocodile", "owl", "bat"] {
            guard let mouth = AvatarLook(code: code)?.recipe?.animal.mouth else {
                return XCTFail("\(code) is not an avatar")
            }
            if case .inDrawing = mouth {} else { XCTFail("\(code) still draws an extra mouth") }
        }
    }

    /// A mirrored piece whose rows differ in length: each row turns over inside the piece's width, so a short row stays
    /// on its own line instead of moving to the other side.
    func testAMirroredPieceWithRowsOfDifferentLengthsMirrorsRight() throws {
        let text = replaced(valid, #"{"x": 22, "y": 20, "rows": ["b.", "b.", "b.", "ee", "ee"], "tag": "tail"},"#,
            #"{"x": 22, "y": 20, "rows": ["b.", "b.", "b.", "ee", "ee"], "tag": "tail"}, {"x": 8, "y": 10, "rows": ["bb", "b"], "mirror": true, "group": "body"},"#)
        let recipe = try AvatarRecipe.read(Data(text.utf8))
        let mirrored = recipe.animal.parts.filter { $0.side == .right && $0.pixels.count == 2 }
        let piece = try XCTUnwrap(mirrored.first)
        let b = try XCTUnwrap(recipeInk("b"))
        XCTAssertEqual(piece.pixels, [[b, b], [empty, b]], "the short row is on the right of the mirror image")
    }

    /// The eyes of `valid` are at (12, 4) and (18, 4); a piece added to the head lies under the left one.
    private func withHeadPiece(_ piece: String) -> String {
        replaced(valid, anchor, anchor + ", " + piece)
    }

    private let anchor = #"{"x": 9, "y": 0, "blob": {"w": 14, "h": 14, "letter": "b", "top": [3, 1, 0], "bottom": [0, 1, 2, 4]}, "group": "head"}"#

    /// An eye may run over hair (owner, 2026-12-21): a hair piece under the left eye, and the body under the rest of it.
    func testAnEyeMayRunOverHair() {
        let look = AvatarLook.read(recipeJSON: withHeadPiece(#"{"x": 11, "y": 3, "rows": ["ee", "ee", "ee"], "outline": "none", "hair": true, "group": "head"}"#))
        XCTAssertFalse(look.isStandIn, "an eye over hair is allowed")
    }

    /// Still refused: an eye over two body colours, and an eye over the outline of a hair piece.
    func testAnEyeOverTwoBodyColoursOrHairOutlineIsStillRefused() {
        let twoColours = AvatarLook.read(recipeJSON: withHeadPiece(#"{"x": 13, "y": 4, "rows": ["c", "c", "c"], "outline": "none"}"#))
        XCTAssertTrue(twoColours.isStandIn, "an eye over two body colours")
        let hairOutline = AvatarLook.read(recipeJSON: withHeadPiece(#"{"x": 11, "y": 3, "rows": ["ee", "ee", "ee"], "hair": true, "group": "head"}"#))
        XCTAssertTrue(hairOutline.isStandIn, "an eye over the outline of hair")
    }
}
