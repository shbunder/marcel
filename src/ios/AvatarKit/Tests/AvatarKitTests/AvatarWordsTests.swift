import XCTest

@testable import AvatarKit

/// An avatar in words, for the line under it, the Settings row and VoiceOver.
final class AvatarWordsTests: XCTestCase {
    func testThePinkGiraffe() {
        XCTAssertEqual(AvatarLook.pinkGiraffe.code, "giraffe-00k8-0jeq")
        XCTAssertEqual(AvatarLook.pinkGiraffe.main.hex, "#e57fab")
        XCTAssertEqual(AvatarLook.pinkGiraffe.second.hex, "#49d1ae")
        XCTAssertEqual(AvatarLook.pinkGiraffe.shortName, "pink giraffe")
        XCTAssertEqual(AvatarLook.pinkGiraffe.inWords, "A pink giraffe with teal spots")
    }

    /// The second colour is named by where this animal wears it.
    func testEveryAnimalSaysWhereItsSecondColourIs() {
        let words = AvatarSpecies.allCases.map { AvatarLook(species: $0, form: 1, tint: AvatarLook.pinkGiraffe.tint).inWords }
        XCTAssertEqual(words, [
            "A pink giraffe with teal spots", "A pink crocodile with teal toes", "A pink frog with teal feet",
            "A pink rabbit with a teal scarf", "A pink narwhal with teal spots", "A pink axolotl with teal gills",
            "A pink octopus with teal spots", "A pink bat with teal wing tips", "A pink duck with a teal bill",
        ])
    }

    func testAnOrangeOneTakesAn() throws {
        let ducks = (0..<500).map { AvatarLook(species: .duck, form: 0, tint: $0) }
        let body = try XCTUnwrap(ducks.first { $0.shortName == "orange duck" })
        XCTAssertTrue(body.inWords.hasPrefix("An orange duck with a "), body.inWords)
        XCTAssertTrue(ducks.contains { $0.inWords.hasSuffix(" with an orange bill") })
    }

    /// Yellow is only ever a second colour: on a body it is gold.
    func testASecondColourCanBeYellow() {
        let looks = (0..<500).map { AvatarLook(species: .giraffe, form: 0, tint: $0) }
        let yellow = looks.filter { $0.inWords.hasSuffix(" with yellow spots") }.map(\.second.hex)
        XCTAssertEqual(Set(yellow), ["#dbdc63", "#e1dd62"])
    }

    /// Every body colour an avatar can have, with the word a person would use for it.
    func testTheWordFitsTheColour() {
        var words: [String: Set<String>] = [:]
        for tint in 0..<3000 {
            let look = AvatarLook(species: .duck, form: 0, tint: tint)
            words[look.shortName.replacingOccurrences(of: " duck", with: ""), default: []].insert(look.main.hex)
        }
        XCTAssertEqual(words.mapValues { $0.sorted() }, [
            "coral": ["#ed807a"], "orange": ["#df903e", "#eb8562"], "gold": ["#eab83d", "#ebc141"],
            "green": ["#4dbe82", "#63bb73", "#73c16f", "#7bc36e"], "teal": ["#22c7a3"], "turquoise": ["#09d8d9"],
            "sky blue": ["#0dbbea", "#5ea9f6"], "blue": ["#7ea1f9", "#8d9cf8"], "violet": ["#a295f4", "#b68eea"],
            "purple": ["#c689dd", "#d285cf"], "pink": ["#dc81c0", "#e57fab", "#eb7e93"],
        ])
    }
}
