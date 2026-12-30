"""The check that every text the app shows has Dutch (strings.py): it fails for each way a text can lack it.

Each test lays out a small package in a temporary folder: a Swift file, the `.stringsdata` a build would have written
for it, and a catalog. No build and no simulator.
"""

from __future__ import annotations

import json
import os
import tempfile
import time
import unittest
from pathlib import Path

import strings

PARTS = {"Kit": ("Kit/Sources/Kit", ["Localizable.xcstrings"])}


def entry(dutch: str | None = None, **extra: object) -> dict:
    localizations = {} if dutch is None else {"nl": {"stringUnit": {"state": "translated", "value": dutch}}}
    return {"localizations": localizations, **extra}


class Package:
    """A package folder with one Swift file, as a build left it."""

    def __init__(self, folder: str, swift: str, marks: list[tuple[str, int, int]], catalog: dict[str, dict]):
        self.root = Path(folder)
        self.sources = self.root / "Kit/Sources/Kit"
        self.sources.mkdir(parents=True)
        self.swift = self.sources / "View.swift"
        self.swift.write_text(swift)
        (self.sources / "Localizable.xcstrings").write_text(
            json.dumps({"sourceLanguage": "en", "strings": catalog, "version": "1.0"})
        )
        self.build = self.root / ".build/x"
        self.build.mkdir(parents=True)
        tables = {"Localizable": [{"key": k, "location": {"startingLine": l, "startingColumn": c}} for k, l, c in marks]}
        data = self.build / "View.stringsdata"
        data.write_text(json.dumps({"source": str(self.swift), "tables": tables, "version": 1}))
        later = time.time() + 5
        os.utime(data, (later, later))

    def problems(self) -> list[str]:
        return [p.what for p in strings.check(self.root, self.root / ".build", PARTS)]


class TheCheck(unittest.TestCase):
    def package(self, swift: str, marks: list[tuple[str, int, int]], catalog: dict[str, dict]) -> Package:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        return Package(folder.name, swift, marks, catalog)

    def test_a_marked_text_with_dutch_passes(self) -> None:
        swift = 'Text("Close", bundle: .module)\n'
        self.assertEqual(self.package(swift, [("Close", 1, 6)], {"Close": entry("Sluiten")}).problems(), [])

    def test_a_package_text_looked_up_in_the_apps_bundle_fails(self) -> None:
        swift = 'Button("Close") {}\n'
        problems = self.package(swift, [("Close", 1, 8)], {"Close": entry("Sluiten")}).problems()
        self.assertEqual(problems, ["'Close' is looked up in the app's bundle: add bundle: .module"])

    def test_the_bundle_may_follow_a_table_or_a_new_line(self) -> None:
        swift = (
            'let a = String(localized: "Close \\(name)", bundle: .module)\n'
            'let b = Text("Back", tableName: "Localizable",\n    bundle: .module)\n'
            'let c = String(localized: """\n    Close\n    """, bundle: .module)\n'
        )
        marks = [("Close %@", 1, 27), ("Back", 2, 14), ("Close", 4, 27)]
        catalog = {"Close %@": entry("Sluit %@"), "Back": entry("Terug"), "Close": entry("Sluiten")}
        self.assertEqual(self.package(swift, marks, catalog).problems(), [])

    def test_the_apps_own_texts_need_no_bundle(self) -> None:
        package = self.package('Button("Close") {}\n', [("Close", 1, 8)], {"Close": entry("Sluiten")})
        problems = strings.check(package.root, package.root / ".build", {"Marcel": PARTS["Kit"]})
        self.assertEqual(problems, [])

    def test_an_entry_no_longer_in_the_code_fails(self) -> None:
        catalog = {"Old": {**entry("Oud"), "extractionState": "stale"}}
        self.assertEqual(self.package("let x = 1\n", [], catalog).problems(), ["'Old' is no longer in the code: remove it"])

    def test_a_marked_text_missing_from_the_catalog_fails(self) -> None:
        problems = self.package('Text("Close", bundle: .module)\n', [("Close", 1, 6)], {}).problems()
        self.assertEqual(problems, ["'Close' is not in Kit's catalog"])

    def test_a_catalog_entry_without_dutch_fails(self) -> None:
        problems = self.package('Text("Close", bundle: .module)\n', [("Close", 1, 6)], {"Close": entry()}).problems()
        self.assertEqual(problems, ["no Dutch for 'Close'"])

    def test_a_dutch_entry_still_to_be_translated_fails(self) -> None:
        unit = {"nl": {"stringUnit": {"state": "needs_review", "value": "Sluiten"}}}
        problems = self.package('Text("Close", bundle: .module)\n', [("Close", 1, 6)], {"Close": {"localizations": unit}}).problems()
        self.assertEqual(problems, ["no Dutch for 'Close'"])

    def test_every_plural_form_needs_dutch(self) -> None:
        forms = {
            "one": {"stringUnit": {"state": "translated", "value": "%lld stap"}},
            "other": {"stringUnit": {"state": "translated", "value": ""}},
        }
        catalog = {"%lld steps": {"localizations": {"nl": {"variations": {"plural": forms}}}}}
        problems = self.package('Text("\\(n) steps", bundle: .module)\n', [("%lld steps", 1, 6)], catalog).problems()
        self.assertEqual(problems, ["no Dutch for '%lld steps'"])

    def test_an_entry_that_is_never_translated_passes(self) -> None:
        catalog = {"%@%@": {"shouldTranslate": False, "localizations": {}}}
        self.assertEqual(self.package('Text("\\(a)\\(b)", bundle: .module)\n', [("%@%@", 1, 6)], catalog).problems(), [])

    def test_english_passed_as_a_plain_string_fails(self) -> None:
        swift = 'let reason = "This link no longer works."\n'
        problems = self.package(swift, [], {}).problems()
        self.assertEqual(problems, ["English not marked for translation: 'This link no longer works.'"])

    def test_one_capitalised_word_counts_as_english(self) -> None:
        problems = self.package('PixelText("Settings")\n', [], {}).problems()
        self.assertEqual(problems, ["English not marked for translation: 'Settings'"])

    def test_an_interpolated_sentence_is_found_too(self) -> None:
        problems = self.package('let s = "This message did not reach \\(name)."\n', [], {}).problems()
        self.assertEqual(problems, ["English not marked for translation: 'This message did not reach %@.'"])

    def test_text_said_to_be_not_shown_passes(self) -> None:
        swift = 'let e = "The phone could not tell where it is." // not shown: words for the model\n'
        self.assertEqual(self.package(swift, [], {}).problems(), [])

    def test_a_note_on_the_line_above_covers_a_literal_over_several_lines(self) -> None:
        swift = '// not shown: the canned reply of a debug build\nlet s = """\n  Hello there\n  """\n'
        self.assertEqual(self.package(swift, [], {}).problems(), [])

    def test_names_for_machines_pass(self) -> None:
        swift = (
            'let a = "application/json"\n'
            'let b = "needsYou"\n'
            'request.setValue("Bearer \\(token)", forHTTPHeaderField: "Authorization")\n'
            'let c = "https://marcel.example/pair"\n'
            'let d = "GET"\n'
            'let e = "pencil.circle"\n'
        )
        self.assertEqual(self.package(swift, [], {}).problems(), [])

    def test_comments_and_previews_are_left_out(self) -> None:
        swift = (
            '/// Shows "Try again" when it fails.\n'
            '// "Close" too\n'
            '/* "Back" */\n'
            '#Preview("Gallery") {\n'
            '    Text("Supplier A is cheapest")\n'
            '    VStack { PixelText("Home energy") }\n'
            '}\n'
        )
        self.assertEqual(self.package(swift, [("Supplier A is cheapest", 5, 10)], {}).problems(), [])

    def test_a_string_inside_an_interpolation_is_read_whole(self) -> None:
        swift = 'Text("\\(ok ? "yes" : "no") done", bundle: .module)\n'
        self.assertEqual(self.package(swift, [("%@ done", 1, 6)], {"%@ done": entry("%@ klaar")}).problems(), [])

    def test_the_newest_compile_counts_not_the_newest_stringsdata(self) -> None:
        # Another build (a package's tests) wrote its .stringsdata later, but the app's build compiled the file since,
        # leaving its own .stringsdata as it was because the texts did not change.
        package = self.package('Text("Close", bundle: .module)\n', [("Close", 1, 6)], {"Close": entry("Sluiten")})
        other = package.root / ".build/spm"
        other.mkdir(parents=True)
        (other / "View.stringsdata").write_text((package.build / "View.stringsdata").read_text())
        now = time.time()
        os.utime(other / "View.stringsdata", (now + 10, now + 10))
        os.utime(package.swift, (now + 20, now + 20))
        (package.build / "View.d").write_text("")
        os.utime(package.build / "View.d", (now + 30, now + 30))
        self.assertEqual(package.problems(), [])

    def test_a_file_changed_since_the_build_fails(self) -> None:
        package = self.package('Text("Close", bundle: .module)\n', [("Close", 1, 6)], {"Close": entry("Sluiten")})
        later = time.time() + 60
        os.utime(package.swift, (later, later))
        self.assertEqual(package.problems(), ["changed since it was built: build again"])

    def test_a_file_compiled_again_with_the_same_texts_is_up_to_date(self) -> None:
        package = self.package('Text("Close", bundle: .module)\n', [("Close", 1, 6)], {"Close": entry("Sluiten")})
        data = package.build / "View.stringsdata"
        later = time.time() + 60
        os.utime(package.swift, (later, later))
        (package.build / "View.d").write_text("")
        os.utime(package.build / "View.d", (later + 1, later + 1))
        self.assertEqual(package.problems(), [])
        self.assertTrue(data.exists())

    def test_columns_are_counted_in_bytes_as_the_compiler_does(self) -> None:
        swift = 'let t = ok ? String(localized: "Connecting…", bundle: .module) : String(localized: "Connect", bundle: .module)\n'
        marks = [("Connecting…", 1, 32), ("Connect", 1, 86)]
        catalog = {"Connecting…": entry("Verbinden…"), "Connect": entry("Verbinden")}
        self.assertEqual(self.package(swift, marks, catalog).problems(), [])

    def test_a_file_never_built_fails(self) -> None:
        package = self.package("let x = 1\n", [], {})
        (package.sources / "Other.swift").write_text("let x = 1\n")
        self.assertEqual(package.problems(), ["not built, so its texts cannot be checked: build first"])

    def test_a_part_without_a_catalog_fails(self) -> None:
        package = self.package("let x = 1\n", [], {})
        (package.sources / "Localizable.xcstrings").unlink()
        self.assertEqual(package.problems(), ["Kit has no catalog"])

    def test_the_permission_reasons_must_all_be_there(self) -> None:
        package = self.package("let x = 1\n", [], {})
        (package.sources / "InfoPlist.xcstrings").write_text(
            json.dumps({"strings": {"NSCameraUsageDescription": entry("De camera")}})
        )
        both = ("Kit/Sources/Kit", ["Localizable.xcstrings", "InfoPlist.xcstrings"])
        problems = [p.what for p in strings.check(package.root, package.root / ".build", {"Marcel": both})]
        self.assertIn("no NSFaceIDUsageDescription", problems)
        self.assertIn("no NSContactsUsageDescription", problems)
        self.assertNotIn("no NSCameraUsageDescription", problems)

    def test_the_share_sheet_needs_its_name_in_dutch(self) -> None:
        package = self.package("let x = 1\n", [], {})
        (package.sources / "InfoPlist.xcstrings").write_text(json.dumps({"strings": {}}))
        both = ("Kit/Sources/Kit", ["Localizable.xcstrings", "InfoPlist.xcstrings"])
        problems = [p.what for p in strings.check(package.root, package.root / ".build", {"MarcelShareExtension": both})]
        self.assertEqual(problems, ["no CFBundleDisplayName"])

    def test_the_apps_name_is_left_to_the_info_plist(self) -> None:
        """Each version has its own name (MAR-356): a name in the app's catalog would win over Marcel Test's."""
        package = self.package("let x = 1\n", [], {})
        (package.sources / "InfoPlist.xcstrings").write_text(
            json.dumps({"strings": {"CFBundleDisplayName": entry("Marcel")}})
        )
        both = ("Kit/Sources/Kit", ["Localizable.xcstrings", "InfoPlist.xcstrings"])
        problems = [p.what for p in strings.check(package.root, package.root / ".build", {"Marcel": both})]
        self.assertIn("CFBundleDisplayName must not be here: each version's Info.plist gives its own name", problems)

    def test_marcel_tests_share_sheet_name_needs_dutch_too(self) -> None:
        package = self.package("let x = 1\n", [], {})
        (package.sources / "InfoPlist.xcstrings").write_text(
            json.dumps({"strings": {"CFBundleDisplayName": entry("Vraag Marcel")}})
        )
        (package.sources / "TestOnly").mkdir()
        (package.sources / "TestOnly" / "InfoPlist.xcstrings").write_text(json.dumps({"strings": {}}))
        both = ("Kit/Sources/Kit", ["Localizable.xcstrings", "InfoPlist.xcstrings", "TestOnly/InfoPlist.xcstrings"])
        problems = [p.what for p in strings.check(package.root, package.root / ".build", {"MarcelShareExtension": both})]
        self.assertEqual(problems, ["no CFBundleDisplayName"])

    def test_the_extensions_own_texts_need_no_bundle_either(self) -> None:
        package = self.package('Button("Close") {}\n', [("Close", 1, 8)], {"Close": entry("Sluiten")})
        for target in ("MarcelWidgetExtension", "MarcelShareExtension"):
            problems = strings.check(package.root, package.root / ".build", {target: PARTS["Kit"]})
            self.assertEqual(problems, [], target)

    def test_dutch_is_filled_in_from_a_file_of_translations(self) -> None:
        package = self.package('Text("Close", bundle: .module)\n', [("Close", 1, 6)], {"Close": entry()})
        catalog = package.sources / "Localizable.xcstrings"
        strings.fill(catalog, {"Close": "Sluiten", "%lld steps": {"one": "%lld stap", "other": "%lld stappen"},
                               "‹": None})
        data = json.loads(catalog.read_text())["strings"]
        self.assertEqual(data["Close"]["localizations"]["nl"]["stringUnit"]["value"], "Sluiten")
        self.assertEqual(data["%lld steps"]["localizations"]["nl"]["variations"]["plural"]["other"]["stringUnit"]
                         ["value"], "%lld stappen")
        self.assertIs(data["‹"]["shouldTranslate"], False)
        self.assertEqual(package.problems(), [])

    def shortcut(self, package: Package, phrases: dict | None) -> list[str]:
        """The package with an App Shortcut on line 1 ("Ask ${applicationName}"), and an AppShortcuts catalog holding
        `phrases` as its Dutch (none when `phrases` is None)."""
        entry_ = {"key": "Ask ${applicationName}", "location": {"startingLine": 1, "startingColumn": 0},
                  "values": ["Ask ${applicationName}", "Tell ${applicationName}"]}
        data = package.build / "ExtractedAppShortcutsMetadata.stringsdata"
        data.write_text(json.dumps({"source": str(package.swift), "tables": {"AppShortcuts": [entry_]}, "version": 2}))
        if phrases is not None:
            (package.sources / "AppShortcuts.xcstrings").write_text(json.dumps({"strings": phrases}))
        three = ("Kit/Sources/Kit", ["Localizable.xcstrings", "AppShortcuts.xcstrings"])
        return [p.what for p in strings.check(package.root, package.root / ".build", {"Marcel": three})]

    def test_app_shortcut_phrases_with_dutch_pass_and_are_not_taken_for_english(self) -> None:
        package = self.package('let p = ["Ask \\(.applicationName)", "Tell \\(.applicationName)"]\n', [], {})
        dutch = {"nl": {"stringSet": {"state": "translated", "values": ["Vraag ${applicationName}"]}}}
        self.assertEqual(self.shortcut(package, {"Ask ${applicationName}": {"localizations": dutch}}), [])

    def test_app_shortcut_phrases_without_dutch_or_a_catalog_fail(self) -> None:
        package = self.package("let x = 1\n", [], {})
        self.assertIn("Marcel has App Shortcuts but no AppShortcuts catalog", self.shortcut(package, None))
        self.assertEqual(self.shortcut(package, {}), ["'Ask ${applicationName}' is not in Marcel's AppShortcuts catalog"])
        empty = {"nl": {"stringSet": {"state": "translated", "values": []}}}
        self.assertEqual(self.shortcut(package, {"Ask ${applicationName}": {"localizations": empty}}),
                         ["no Dutch for 'Ask ${applicationName}'"])

    def test_the_real_app_lists_each_of_its_parts(self) -> None:
        self.assertEqual(
            set(strings.PARTS),
            {"PixelKit", "AvatarKit", "MarcelCore", "MarcelChat", "MarcelWelcome", "MarcelWidget", "Marcel",
             "MarcelWidgetExtension", "MarcelShareExtension"},
        )


if __name__ == "__main__":
    unittest.main()
