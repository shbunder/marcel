"""Every text the app shows has Dutch (MAR-250). Run after the app and the packages are built: `make -C src/ios strings`.

Three checks, each a list of what is wrong, with file and line:

1. Each String Catalog (`Localizable.xcstrings`, `InfoPlist.xcstrings`) has a Dutch translation for every entry, and for
   every plural form of it.
2. Each text the compiler marked for translation (the `.stringsdata` files the build writes, one per Swift file) is in
   its own package's catalog. That is every literal handed to `Text`, `Button`, `String(localized:)`,
   `LocalizedStringResource`, `accessibilityLabel` and the like. In a package the literal must be followed by
   `bundle: .module`: without it iOS looks in the app's own catalog, misses, and shows the English.
   The phrases of an App Shortcut (what Siri and Spotlight offer) are marked apart, and belong in the target's
   `AppShortcuts.xcstrings`.
3. A sentence or a word in the code that the compiler did not mark: an English text passed around as a plain `String`
   never reaches a catalog and would show in English. Text that is not shown to the member (a log line, a header, words
   for the model) carries the comment `// not shown: <why>` on its line, or on the line above a literal that spans
   several lines. `#Preview` blocks are left out: they are not in the app.

Without arguments it checks every package of the app; `--root` checks another folder laid out the same way (the tests).
`--sync` first adds each newly marked text to its catalog (Apple's `xcstringstool sync`), for you to give it its Dutch.
`--fill <catalog> <dutch.json>` writes Dutch into a catalog from a file of `{"English key": "Dutch"}`; a plural is
`{"one": "…", "other": "…"}`, and `null` marks a text that is the same in every language (a name, a sign).
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

IOS = Path(__file__).resolve().parents[1]
LANGUAGE = "nl"
NOT_SHOWN = "// not shown:"

# Each part of the app with text: its Swift sources and its catalogs. An InfoPlist catalog holds what iOS shows from a
# target's Info.plist: the app's name and the reasons iOS gives when it asks a permission, the share sheet's name.
PARTS = {
    "PixelKit": ("PixelKit/Sources/PixelKit", ["Localizable.xcstrings"]),
    "AvatarKit": ("AvatarKit/Sources/AvatarKit", ["Localizable.xcstrings"]),
    "MarcelCore": ("MarcelCore/Sources/MarcelCore", ["Localizable.xcstrings"]),
    "MarcelChat": ("Marcel/Chat/Sources/MarcelChat", ["Localizable.xcstrings"]),
    "MarcelWelcome": ("Marcel/Welcome/Sources/MarcelWelcome", ["Localizable.xcstrings"]),
    "MarcelWidget": ("Marcel/Widget/Sources/MarcelWidget", ["Localizable.xcstrings"]),
    "Marcel": ("Marcel/App", ["Localizable.xcstrings", "InfoPlist.xcstrings", "AppShortcuts.xcstrings"]),
    "MarcelWidgetExtension": ("Marcel/WidgetExtension", ["Localizable.xcstrings"]),
    # TestOnly/: Marcel Test's own share-sheet name (MAR-356), in its build instead of the family's.
    "MarcelShareExtension": (
        "Marcel/ShareExtension",
        ["Localizable.xcstrings", "InfoPlist.xcstrings", "TestOnly/InfoPlist.xcstrings"],
    ),
}

# What iOS shows from each target's Info.plist: each must be in its InfoPlist.xcstrings, in Dutch. The app's own name is
# not: it is "Marcel" in every language, and Marcel Test's Info.plist gives "Marcel Test", which a catalog would hide.
INFO_PLIST_KEYS = {
    "Marcel": [
        "NSCalendarsFullAccessUsageDescription",
        "NSCameraUsageDescription",
        "NSContactsUsageDescription",
        "NSFaceIDUsageDescription",
        "NSLocationWhenInUseUsageDescription",
        "NSRemindersFullAccessUsageDescription",
    ],
    "MarcelShareExtension": ["CFBundleDisplayName"],
}
# What must stay out of a target's InfoPlist.xcstrings, so that each version's Info.plist gives it (MAR-356).
NOT_IN_INFO_PLIST = {"Marcel": ["CFBundleDisplayName"]}

# The Xcode targets (the app and its extensions) look texts up in their own bundle; every package in its own
# (`bundle: .module`).
TARGETS = {"Marcel", "MarcelWidgetExtension", "MarcelShareExtension"}
BUNDLE_AFTER = re.compile(r"\s*,\s*(?:table(?:Name)?:\s*[^,]+,\s*)?bundle:")

# On a line with one of these, a literal is a name for a machine, not text for the member.
MACHINE_CONTEXT = re.compile(
    r"forHTTPHeaderField|accessibilityIdentifier\(|Logger\(|\blog\.|\blogger\.|fatalError\(|preconditionFailure\(|"
    r"precondition\(|assert(ionFailure)?\(|\bprint\(|NSPredicate\(|UserDefaults|forResource:|systemName:|"
    r"Notification\.Name\(|DateFormatter|dateFormat|\.custom\(|setValue\(|tableName:|table:"
)


@dataclass(frozen=True)
class Problem:
    where: str
    what: str

    def __str__(self) -> str:
        return f"{self.where}: {self.what}"


@dataclass(frozen=True)
class Literal:
    line: int
    column: int
    text: str  # the literal's content with each interpolation replaced by %@
    end_line: int
    end: int  # where in the source the literal ends, after its closing quote


# ---------------------------------------------------------------------------------------------------------------------
# 1. The catalogs


def _translated(unit: dict | None) -> bool:
    return bool(unit) and unit.get("state") in ("translated", None) and bool(unit.get("value", "").strip())


def _complete(localization: dict) -> bool:
    """Whether one language's entry is translated, in every plural or device form it has."""
    if "stringUnit" in localization and not _translated(localization["stringUnit"]):
        return False
    if "stringSet" in localization:  # the phrases of an App Shortcut
        phrases = localization["stringSet"]
        return phrases.get("state") in ("translated", None) and any(v.strip() for v in phrases.get("values", []))
    for forms in localization.get("variations", {}).values():
        for form in forms.values():
            if not _complete(form):
                return False
    if "substitutions" in localization:
        for substitution in localization["substitutions"].values():
            if not _complete(substitution):
                return False
    return "stringUnit" in localization or "variations" in localization


def catalog_gaps(catalog: Path) -> list[Problem]:
    """Each entry of the catalog without a complete Dutch translation."""
    data = json.loads(catalog.read_text())
    gaps = []
    for key, entry in data.get("strings", {}).items():
        if entry.get("shouldTranslate") is False:
            continue
        dutch = entry.get("localizations", {}).get(LANGUAGE)
        if not dutch or not _complete(dutch):
            gaps.append(Problem(str(catalog), f"no Dutch for {key!r}"))
    return gaps


def catalog_keys(catalog: Path) -> set[str]:
    """The keys still in use: an entry the last sync marked stale is no longer in the code."""
    entries = json.loads(catalog.read_text()).get("strings", {})
    return {key for key, entry in entries.items() if entry.get("extractionState") != "stale"}


def stale(catalog: Path) -> list[Problem]:
    entries = json.loads(catalog.read_text()).get("strings", {})
    return [
        Problem(str(catalog), f"{key!r} is no longer in the code: remove it")
        for key, entry in entries.items()
        if entry.get("extractionState") == "stale"
    ]


# ---------------------------------------------------------------------------------------------------------------------
# 2. What the compiler marked


def newest_data(build: Path, sources: Path) -> dict[Path, Path]:
    """For each Swift file under `sources` that was built, the `.stringsdata` of its newest build."""
    newest: dict[Path, Path] = {}
    for data in build.rglob("*.stringsdata"):
        if data.name.startswith(SHORTCUTS_DATA):
            continue
        try:
            source = Path(json.loads(data.read_text())["source"]).resolve()
        except (ValueError, KeyError, OSError):
            continue
        # By when the file was last compiled, not when its .stringsdata was written: the compiler leaves that alone
        # when the texts did not change, so an older build elsewhere (a package's tests) could look newer.
        if source.is_relative_to(sources) and (source not in newest or _built_at(data) > _built_at(newest[source])):
            newest[source] = data
    return newest


# The build writes the phrases of the app's App Shortcuts (Siri, Spotlight) to a file of their own, beside the one for
# the Swift file they are in; they belong in the AppShortcuts catalog, not in Localizable.
SHORTCUTS_DATA = "ExtractedAppShortcutsMetadata"


def shortcut_phrases(build: Path, sources: Path) -> list[tuple[Path, str, int, list[str]]]:
    """Each App Shortcut under `sources`, from the newest phrases file the build wrote: (file, key, line, phrases)."""
    newest: dict[Path, tuple[Path, dict]] = {}
    for data in build.rglob(f"{SHORTCUTS_DATA}*.stringsdata"):
        try:
            content = json.loads(data.read_text())
            source = Path(content["source"]).resolve()
        except (ValueError, KeyError, OSError):
            continue
        if source.is_relative_to(sources) and (
            source not in newest or data.stat().st_mtime > newest[source][0].stat().st_mtime
        ):
            newest[source] = (data, content)
    return [
        (source, entry["key"], entry["location"]["startingLine"], entry.get("values", [entry["key"]]))
        for source, (_, content) in sorted(newest.items())
        for table in content.get("tables", {}).values()
        for entry in table
    ]


def _built_at(data: Path) -> float:
    """When the file was last compiled. The compiler leaves a `.stringsdata` alone when its texts did not change, but
    writes the files beside it with the same name (`.d`, `.dia`) each time."""
    return max(sibling.stat().st_mtime for sibling in data.parent.glob(f"{data.stem}.*"))


def marked(build: Path, sources: Path) -> tuple[dict[Path, list[tuple[str, int, int]]], list[Problem]]:
    """For each Swift file under `sources`, the texts the compiler marked for translation: (key, line, column).

    Read from the newest `.stringsdata` the build wrote for the file. A file without one, or with one older than the
    file, has not been built since it changed: that is a problem too, as the check cannot see its texts.
    """
    newest = newest_data(build, sources)
    found: dict[Path, list[tuple[str, int, int]]] = {}
    problems = []
    for swift in sorted(sources.rglob("*.swift")):
        data = newest.get(swift.resolve())
        if data is None:
            problems.append(Problem(str(swift), "not built, so its texts cannot be checked: build first"))
            continue
        if _built_at(data) < swift.stat().st_mtime:
            problems.append(Problem(str(swift), "changed since it was built: build again"))
        entries = json.loads(data.read_text()).get("tables", {})
        found[swift.resolve()] = [
            (entry["key"], entry["location"]["startingLine"], entry["location"]["startingColumn"])
            for table in entries.values()
            for entry in table
        ]
    return found, problems


# ---------------------------------------------------------------------------------------------------------------------
# 3. Text the compiler did not mark


def literals(source: str) -> tuple[list[Literal], list[tuple[int, int]]]:
    """The string literals in Swift source, outside comments, and the line spans of `#Preview` blocks."""
    found: list[Literal] = []
    previews: list[tuple[int, int]] = []
    i, line, column = 0, 1, 1
    n = len(source)
    depth = 0
    preview_at: list[tuple[int, int]] = []  # (brace depth when the preview's block opened, first line)
    waiting_preview = False

    def advance(count: int) -> None:
        nonlocal i, line, column
        for _ in range(count):
            if source[i] == "\n":
                line += 1
                column = 1
            else:
                # The compiler counts columns in UTF-8 bytes: "…" is three.
                column += len(source[i].encode())
            i += 1

    def read_string() -> Literal:
        """Reads the literal starting at i (at its `#`s or quote), returning it with interpolations as %@."""
        start_line, start_column = line, column
        hashes = 0
        while source[i] == "#":
            hashes += 1
            advance(1)
        multi = source.startswith('"""', i)
        quote = '"""' if multi else '"'
        advance(len(quote))
        closing = quote + "#" * hashes
        escape = "\\" + "#" * hashes
        text = []
        while i < n:
            if source.startswith(closing, i):
                advance(len(closing))
                break
            if source.startswith(escape, i):
                advance(len(escape))
                if i < n and source[i] == "(":
                    advance(1)
                    read_interpolation()
                    text.append("%@")
                elif i < n:
                    text.append({"n": "\n", "t": "\t"}.get(source[i], source[i]))
                    advance(1)
                continue
            text.append(source[i])
            advance(1)
        content = "".join(text)
        if multi:
            content = content.strip("\n")
        return Literal(start_line, start_column, content, line, i)

    def read_interpolation() -> None:
        """Skips an interpolation's expression up to its closing parenthesis, strings inside it included."""
        parens = 1
        while i < n and parens:
            c = source[i]
            if c == '"' or (c == "#" and source[i:].lstrip("#").startswith('"')):
                read_string()
                continue
            if c == "(":
                parens += 1
            elif c == ")":
                parens -= 1
            advance(1)

    while i < n:
        c = source[i]
        if source.startswith("//", i):
            while i < n and source[i] != "\n":
                advance(1)
            continue
        if source.startswith("/*", i):
            nesting = 0
            while i < n:
                if source.startswith("/*", i):
                    nesting += 1
                    advance(2)
                elif source.startswith("*/", i):
                    nesting -= 1
                    advance(2)
                    if not nesting:
                        break
                else:
                    advance(1)
            continue
        if source.startswith("#Preview", i):
            waiting_preview = True
            advance(len("#Preview"))
            continue
        if c == '"' or (c == "#" and source[i:].lstrip("#").startswith('"')):
            literal = read_string()
            if not preview_at and not waiting_preview:
                found.append(literal)
            continue
        if c == "{":
            if waiting_preview:
                preview_at.append((depth, line))
                waiting_preview = False
            depth += 1
        elif c == "}":
            depth -= 1
            if preview_at and preview_at[-1][0] == depth:
                previews.append((preview_at.pop()[1], line))
        advance(1)
    return found, previews


WORD = re.compile(r"[A-Za-zÀ-ÿ]{2,}")


def reads_as_text(text: str) -> bool:
    """Whether a literal looks like words for a person rather than a name for a machine."""
    bare = text.replace("%@", "")
    if not WORD.search(bare):
        return False
    # An address, a path, a file, a key or a format: no spaces and a dot, slash, colon or underscore in it.
    if " " not in bare.strip() and re.search(r"[./:_=@{}\[\]<>]", bare):
        return False
    # A plain identifier such as "username", "giraffe" or "needsYou": machine names are lower camel case.
    if re.fullmatch(r"[a-z][A-Za-z0-9-]*", bare):
        return False
    # A constant such as "SIGNED_OUT" or "GET".
    if re.fullmatch(r"[A-Z0-9_-]+", bare):
        return False
    return True


def unmarked(swift: Path, marks: list[tuple[str, int, int]], phrases: frozenset[str] = frozenset()) -> list[Problem]:
    """Each literal in the file that reads as text, is not marked for translation, and is not said to be not shown.
    `phrases` are the file's App Shortcut phrases, with the app's name as %@: the build marks them apart."""
    source = swift.read_text()
    lines = source.splitlines()
    at = {(line, column) for _, line, column in marks}
    found, _ = literals(source)
    problems = []
    for literal in found:
        if (literal.line, literal.column) in at or literal.text in phrases or not reads_as_text(literal.text):
            continue
        here = lines[literal.line - 1]
        above = lines[literal.line - 2] if literal.line > 1 else ""
        span = lines[literal.line - 1 : literal.end_line]
        if NOT_SHOWN in here or NOT_SHOWN in above.strip()[:len(NOT_SHOWN)] or any(NOT_SHOWN in s for s in span):
            continue
        if MACHINE_CONTEXT.search(here):
            continue
        problems.append(Problem(f"{swift}:{literal.line}", f"English not marked for translation: {literal.text!r}"))
    return problems


def without_bundle(swift: Path, marks: list[tuple[str, int, int]]) -> list[Problem]:
    """Each marked literal in a package's file that is not followed by `bundle:`, so is looked up in the app's bundle."""
    source = swift.read_text()
    found, _ = literals(source)
    by_start = {(literal.line, literal.column): literal for literal in found}
    problems = []
    for key, line, column in marks:
        literal = by_start.get((line, column))
        if literal is None:  # in a #Preview block
            continue
        if not BUNDLE_AFTER.match(source, literal.end):
            problems.append(Problem(f"{swift}:{line}", f"{key!r} is looked up in the app's bundle: add bundle: .module"))
    return problems


def in_preview(swift: Path, line: int, cache: dict[Path, list[tuple[int, int]]]) -> bool:
    if swift not in cache:
        cache[swift] = literals(swift.read_text())[1]
    return any(first <= line <= last for first, last in cache[swift])


# ---------------------------------------------------------------------------------------------------------------------


def shortcut_gaps(
    name: str, sources: Path, catalogs: list[str], shortcuts: list[tuple[Path, str, int, list[str]]]
) -> list[Problem]:
    """Each App Shortcut whose phrases are not in the part's AppShortcuts catalog (whose Dutch `catalog_gaps` checks)."""
    if not shortcuts:
        return []
    catalog = sources / "AppShortcuts.xcstrings"
    if "AppShortcuts.xcstrings" not in catalogs or not catalog.exists():
        return [Problem(str(catalog), f"{name} has App Shortcuts but no AppShortcuts catalog")]
    keys = catalog_keys(catalog)
    return [
        Problem(f"{swift}:{line}", f"{key!r} is not in {name}'s AppShortcuts catalog")
        for swift, key, line, _ in shortcuts
        if key not in keys
    ]


def check(root: Path, build: Path, parts: dict[str, tuple[str, list[str]]] = PARTS) -> list[Problem]:
    problems: list[Problem] = []
    previews: dict[Path, list[tuple[int, int]]] = {}
    for name, (folder, catalogs) in parts.items():
        sources = (root / folder).resolve()
        paths = [sources / catalog for catalog in catalogs]
        for path in paths:
            if not path.exists():
                problems.append(Problem(str(path), f"{name} has no catalog"))
            else:
                problems += catalog_gaps(path)
        localizable = sources / "Localizable.xcstrings"
        keys = catalog_keys(localizable) if localizable.exists() else set()
        found, not_built = marked(build, sources)
        problems += not_built
        shortcuts = shortcut_phrases(build, sources)
        problems += shortcut_gaps(name, sources, catalogs, shortcuts)
        phrases: dict[Path, frozenset[str]] = {}
        for swift, _, _, values in shortcuts:
            phrases[swift] = phrases.get(swift, frozenset()) | {v.replace("${applicationName}", "%@") for v in values}
        for swift, marks in found.items():
            for key, line, _ in marks:
                if key not in keys and not in_preview(swift, line, previews):
                    problems.append(Problem(f"{swift}:{line}", f"{key!r} is not in {name}'s catalog"))
            problems += unmarked(swift, marks, phrases.get(swift, frozenset()))
            if name not in TARGETS:
                problems += without_bundle(swift, marks)
        if localizable.exists():
            problems += stale(localizable)
        for catalog in catalogs:
            info = sources / catalog
            if Path(catalog).name != "InfoPlist.xcstrings" or not info.exists():
                continue
            have = catalog_keys(info)
            problems += [Problem(str(info), f"no {key}") for key in INFO_PLIST_KEYS.get(name, []) if key not in have]
            problems += [
                Problem(str(info), f"{key} must not be here: each version's Info.plist gives its own name")
                for key in NOT_IN_INFO_PLIST.get(name, [])
                if key in have
            ]
    return problems


def sync(root: Path, build: Path, parts: dict[str, tuple[str, list[str]]] = PARTS) -> None:
    """Adds each text the compiler marked to its part's catalog, and marks the ones no longer in the code stale."""
    for folder, _ in parts.values():
        sources = (root / folder).resolve()
        data = [str(path) for path in newest_data(build, sources).values()]
        catalog = sources / "Localizable.xcstrings"
        if data and catalog.exists():
            subprocess.run(["xcrun", "xcstringstool", "sync", str(catalog), "--stringsdata", *data], check=True)


def fill(catalog: Path, dutch: dict[str, str | dict[str, str] | None]) -> None:
    """Writes Dutch into the catalog: a text, the plural forms of one, or None for a text never translated."""
    data = json.loads(catalog.read_text())
    entries = data.setdefault("strings", {})
    for key, value in dutch.items():
        entry = entries.setdefault(key, {})
        if entry.get("extractionState") == "stale":
            del entry["extractionState"]
        if value is None:
            entry["shouldTranslate"] = False
            entry.get("localizations", {}).pop(LANGUAGE, None)
            continue
        entry.pop("shouldTranslate", None)
        localizations = entry.setdefault("localizations", {})
        if isinstance(value, dict):
            forms = {form: {"stringUnit": {"state": "translated", "value": text}} for form, text in value.items()}
            localizations[LANGUAGE] = {"variations": {"plural": forms}}
        else:
            localizations[LANGUAGE] = {"stringUnit": {"state": "translated", "value": value}}
    catalog.write_text(json.dumps(data, indent=2, ensure_ascii=False, sort_keys=True) + "\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--root", type=Path, default=IOS)
    parser.add_argument("--build", type=Path, default=None, help="where the build wrote its .stringsdata")
    parser.add_argument("--sync", action="store_true", help="add newly marked texts to the catalogs first")
    parser.add_argument("--fill", nargs=2, type=Path, metavar=("CATALOG", "DUTCH_JSON"), help="write Dutch in")
    arguments = parser.parse_args(argv)
    if arguments.fill:
        fill(arguments.fill[0], json.loads(arguments.fill[1].read_text()))
        return 0
    build = arguments.build or arguments.root / ".build"
    if arguments.sync:
        sync(arguments.root, build)
    problems = check(arguments.root, build)
    for problem in problems:
        print(problem, file=sys.stderr)
    if problems:
        print(f"{len(problems)} texts without Dutch, see above. src/ios/README.md, 'Languages'.", file=sys.stderr)
        return 1
    print("strings: every text the app shows has Dutch")
    return 0


if __name__ == "__main__":
    sys.exit(main())
