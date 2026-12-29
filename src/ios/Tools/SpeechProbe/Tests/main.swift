// The word-error measure's tests. Run with `make -C src/ios/Tools/SpeechProbe test` on a Mac.
import Foundation

var failures = 0
func expect(_ got: Double, _ want: Double, _ what: String) {
    if abs(got - want) > 0.0001 { failures += 1; print("FAIL \(what): got \(got), want \(want)") }
}
func expect(_ got: [String], _ want: [String], _ what: String) {
    if got != want { failures += 1; print("FAIL \(what): got \(got), want \(want)") }
}

expect(WordError.words("Kun je mijn Meeting, van morgen verzetten?"),
       ["kun", "je", "mijn", "meeting", "van", "morgen", "verzetten"], "lower case, no punctuation")
expect(WordError.words("Één café"), ["een", "cafe"], "accents do not count")
expect(WordError.words("  what's   on\nmy calendar "), ["what's", "on", "my", "calendar"], "spaces and apostrophes")
expect(WordError.words("e-mail"), ["e-mail"], "a hyphen stays inside a word")

expect(WordError.rate(expected: "kun je mijn meeting verzetten", heard: "kun je mijn meeting verzetten"), 0, "same")
expect(WordError.rate(expected: "kun je mijn meeting verzetten", heard: "kun je mijn mieting verzetten"), 0.2, "one swapped")
expect(WordError.rate(expected: "kun je mijn meeting verzetten", heard: "kun je meeting verzetten"), 0.2, "one dropped")
expect(WordError.rate(expected: "kun je mijn meeting verzetten", heard: "kun je mijn meeting even verzetten"), 0.2, "one added")
expect(WordError.rate(expected: "a b c d", heard: ""), 1, "nothing heard")
expect(WordError.rate(expected: "a b", heard: "x y z w"), 2, "more noise than words")

if failures > 0 { print("\(failures) failed"); exit(1) }
print("all word-error tests pass")
