// Runs a SwiftPM-built .xctest bundle inside the iOS simulator, with the Keychain entitlement an app would
// have (the stock `xctest` agent has none, so Keychain calls fail with -34018). Built and used by
// `make test`; see ../../README.md for why `xcodebuild test` is not used.
// XCTest prints each test and failure itself. Usage: SimTestRunner <bundle.xctest> [TestClass ...]
// The tests run in English whatever language the simulator is set to; MARCEL_LANGUAGE=nl runs them in Dutch, as on a
// phone set to Dutch (MAR-250). `simctl spawn` passes it on as SIMCTL_CHILD_MARCEL_LANGUAGE.
import Foundation
import XCTest

let language = ProcessInfo.processInfo.environment["MARCEL_LANGUAGE"] ?? "en"
// Before anything is looked up in a bundle: a bundle reads the preferred languages once.
// British English, as the simulators the reference pictures were drawn on: the language picks how a long word is split
// at the end of a line ("exam-ple" or "ex-ample"), so another English would change those pictures.
UserDefaults.standard.setVolatileDomain(
    ["AppleLanguages": [language == "nl" ? "nl" : "en-GB"], "AppleLocale": language == "nl" ? "nl_BE" : "en_US"],
    forName: UserDefaults.argumentDomain)
let arguments = CommandLine.arguments
guard arguments.count >= 2, let bundle = Bundle(path: arguments[1]), bundle.load() else {
    print("error: could not load the test bundle \(arguments.dropFirst().first ?? "(none)")")
    exit(2)
}
let all = XCTestSuite.default
let wanted = Set(arguments.dropFirst(2))
let suite: XCTestSuite
if wanted.isEmpty {
    suite = all
} else {
    suite = XCTestSuite(name: "Selected")
    func collect(_ test: XCTest) {
        if let group = test as? XCTestSuite, !wanted.contains(group.name) {
            group.tests.forEach(collect)
        } else if wanted.contains(test.name) || wanted.contains(String(describing: type(of: test))) {
            suite.addTest(test)
        }
    }
    collect(all)
}
suite.run()
let run = suite.testRun!
print("Executed \(run.executionCount) tests, with \(run.skipCount) skipped and \(run.totalFailureCount) failures.")
exit(run.hasSucceeded && run.executionCount > 0 ? 0 : 1)
