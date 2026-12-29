"""The family's Marcel and Marcel Test share nothing (MAR-356): no identity of the app, the widget or the share
extension, no App Group, no Keychain service, no link scheme or URL name, no name on the home screen or icon.

Reads the names the way Xcode does: the project's own settings (MARCEL_* in Marcel.xcodeproj) for the family's Marcel,
with Config/MarcelTest.xcconfig over them for Marcel Test, then every `$(...)` in the targets' settings, the
entitlements and the Info.plists filled in. `xcodebuild -showBuildSettings` gives the same, but takes a minute.
"""

from __future__ import annotations

import fnmatch
import json
import plistlib
import re
import unittest
from pathlib import Path

IOS = Path(__file__).resolve().parents[1]
PROJECT = IOS / 'Marcel.xcodeproj' / 'project.pbxproj'
TEST_XCCONFIG = IOS / 'Config' / 'MarcelTest.xcconfig'
TARGETS = ('Marcel', 'MarcelWidgetExtension', 'MarcelShareExtension')
# The folder whose files each target is built from (its synchronized group).
FOLDERS = {'Marcel': 'Marcel/App', 'MarcelWidgetExtension': 'Marcel/WidgetExtension',
           'MarcelShareExtension': 'Marcel/ShareExtension'}
LANGUAGES = ('en', 'nl')


def settings_blocks(text: str) -> dict[str, dict[str, str]]:
    """Each build configuration's settings, by its id."""
    blocks = {}
    block = r'(\w+) /\* \w+ \*/ = \{\s*isa = XCBuildConfiguration;\s*buildSettings = \{(.*?)\n\t\t\t\};'
    for match in re.finditer(block, text, re.S):
        values = {}
        for line in match.group(2).splitlines():
            found = re.match(r'\s*([A-Za-z_]+) = (.*);$', line)
            if found:
                values[found.group(1)] = found.group(2).strip().strip('"')
        blocks[match.group(1)] = values
    return blocks


def configuration_lists(text: str) -> dict[str, list[str]]:
    """The build configurations of the project and of each target, by name ("Marcel" for both the project and the app
    is told apart as "project")."""
    lists = {}
    owner = r'/\* Build configuration list for (PBXProject|PBXNativeTarget) "(\w+)" \*/ = \{\s*'
    configurations = r'isa = XCConfigurationList;\s*buildConfigurations = \((.*?)\);'
    for match in re.finditer(owner + configurations, text, re.S):
        name = 'project' if match.group(1) == 'PBXProject' else match.group(2)
        lists[name] = re.findall(r'(\w+) /\*', match.group(3))
    return lists


def xcconfig(path: Path) -> dict[str, str]:
    values = {}
    for line in path.read_text().splitlines():
        line = line.split('//')[0].strip()
        if '=' in line:
            key, value = line.split('=', 1)
            values[key.strip()] = value.strip()
    return values


def expand(value: str, settings: dict[str, str]) -> str:
    for _ in range(5):
        value = re.sub(r'\$\((\w+)\)', lambda m: settings.get(m.group(1), m.group(0)), value)
    return value


def edition(test: bool, configuration: int = 0) -> dict[str, dict[str, str]]:
    """Each target's settings, as Xcode resolves them for one edition: project, then target, then the xcconfig on the
    command line. `configuration`: 0 is Debug, 1 Release."""
    text = PROJECT.read_text()
    blocks, lists = settings_blocks(text), configuration_lists(text)
    over = xcconfig(TEST_XCCONFIG) if test else {}
    resolved = {}
    for target in TARGETS:
        settings = {**blocks[lists['project'][configuration]], **blocks[lists[target][configuration]], **over}
        resolved[target] = {key: expand(value, settings) for key, value in settings.items()}
    return resolved


def plist(path: Path, settings: dict[str, str]):
    """A plist from the repository, with its `$(...)` filled in as the build fills them in."""
    return plistlib.loads(expand(path.read_text(), settings).encode())


def names(test: bool) -> dict[str, set[str]]:
    """Everything that tells one edition apart, from what its build is given."""
    targets = edition(test)
    app = targets['Marcel']
    info = plist(IOS / app['INFOPLIST_FILE'], app)
    groups, ids = set(), set()
    for settings in targets.values():
        ids.add(settings['PRODUCT_BUNDLE_IDENTIFIER'])
        groups |= set(
            plist(IOS / settings['CODE_SIGN_ENTITLEMENTS'], settings)['com.apple.security.application-groups']
        )
        groups.add(plist(IOS / settings['INFOPLIST_FILE'], settings)['MarcelAppGroup'])
    url_types = info['CFBundleURLTypes']
    return {
        'identity': ids,
        'app group': groups,
        'keychain service': {info['MarcelKeychainService']},
        'url name': {t['CFBundleURLName'] for t in url_types}
        | {s for t in url_types for s in t['CFBundleURLSchemes']}
        | {info['MarcelURLScheme']},
        'name': {s['INFOPLIST_KEY_CFBundleDisplayName'] for s in targets.values()},
        'icon': set(info['CFBundleIcons']['CFBundlePrimaryIcon']['CFBundleIconFiles']),
    }


def built_from(target: str, settings: dict[str, str], pattern: str) -> list[Path]:
    """The files of a target's folder matching `pattern` that its build takes: not left out by
    EXCLUDED_SOURCE_FILE_NAMES. Xcode matches a pattern with a `/` in it against the file's whole path, and one
    without against its name only: `*TestOnly*` does not leave out `TestOnly/InfoPlist.xcstrings`, `*/TestOnly/*` does."""
    excluded = settings.get('EXCLUDED_SOURCE_FILE_NAMES', '').split()
    return [
        path
        for path in sorted((IOS / FOLDERS[target]).glob(f'**/{pattern}'))
        if not any(fnmatch.fnmatch(str(path) if '/' in p else path.name, p) for p in excluded)
    ]


def shown_names(test: bool) -> dict[str, dict[str, str]]:
    """The name each target shows on a phone in each language: the one its InfoPlist catalog gives, which iOS takes
    over the Info.plist's, or else the Info.plist's own."""
    shown: dict[str, dict[str, str]] = {}
    for target, settings in edition(test).items():
        catalogs = built_from(target, settings, 'InfoPlist.xcstrings')
        assert len(catalogs) <= 1, (test, target, catalogs)
        entry = json.loads(catalogs[0].read_text())['strings'].get('CFBundleDisplayName', {}) if catalogs else {}
        given = entry.get('localizations', {})
        if entry.get('shouldTranslate') is False and 'en' in given:
            given = {language: given['en'] for language in LANGUAGES}
        shown[target] = {
            language: given[language]['stringUnit']['value']
            if language in given
            else settings['INFOPLIST_KEY_CFBundleDisplayName']
            for language in LANGUAGES
        }
    return shown


class TheTwoShareNothing(unittest.TestCase):
    def test_the_familys_marcel_keeps_the_names_it_always_had(self):
        family = names(test=False)
        self.assertEqual(
            family['identity'], {'com.shbunder.marcel', 'com.shbunder.marcel.widget', 'com.shbunder.marcel.share'}
        )
        self.assertEqual(family['app group'], {'group.com.shbunder.marcel'})
        self.assertEqual(family['keychain service'], {'com.shbunder.marcel.app-token'})
        self.assertEqual(family['url name'], {'com.shbunder.marcel', 'marcel'})
        self.assertEqual(family['name'], {'Marcel', 'Ask Marcel'})

    def test_marcel_test_has_names_of_its_own(self):
        test = names(test=True)
        self.assertEqual(
            test['identity'],
            {'com.shbunder.marceltest', 'com.shbunder.marceltest.widget', 'com.shbunder.marceltest.share'},
        )
        self.assertEqual(test['app group'], {'group.com.shbunder.marceltest'})
        self.assertEqual(test['url name'], {'com.shbunder.marceltest', 'marcel-test'})
        self.assertEqual(test['name'], {'Marcel Test', 'Ask Marcel Test'})

    def test_they_share_no_identity_app_group_keychain_service_url_name_or_icon(self):
        family, test = names(test=False), names(test=True)
        for kind in family:
            with self.subTest(kind=kind):
                self.assertTrue(family[kind] and test[kind], kind)
                self.assertEqual(family[kind] & test[kind], set(), kind)

    def test_on_the_phone_each_shows_its_own_name_in_every_language(self):
        """The String Catalogs (InfoPlist.xcstrings) win over the Info.plist on a phone: they must not give Marcel
        Test the family's name, on the home screen or in the share sheet."""
        family, test = shown_names(test=False), shown_names(test=True)
        self.assertEqual(family['Marcel'], {'en': 'Marcel', 'nl': 'Marcel'})
        self.assertEqual(family['MarcelShareExtension'], {'en': 'Ask Marcel', 'nl': 'Vraag Marcel'})
        self.assertEqual(test['Marcel'], {'en': 'Marcel Test', 'nl': 'Marcel Test'})
        self.assertEqual(test['MarcelShareExtension'], {'en': 'Ask Marcel Test', 'nl': 'Vraag Marcel Test'})
        for language in LANGUAGES:
            with self.subTest(language=language):
                ours = {names[language] for names in family.values()}
                theirs = {names[language] for names in test.values()}
                self.assertEqual(ours & theirs, set())

    def test_release_builds_are_given_the_same_names(self):
        for test in (False, True):
            debug, release = edition(test, 0), edition(test, 1)
            for target in TARGETS:
                for key in ('PRODUCT_BUNDLE_IDENTIFIER', 'CODE_SIGN_ENTITLEMENTS', 'MARCEL_APP_GROUP'):
                    self.assertEqual(debug[target][key], release[target][key], (test, target, key))

    def test_no_name_is_written_into_the_code_but_in_one_place(self):
        """The Swift code reads the names from the Info.plist (AppEdition); none is written out anywhere else."""
        allowed = IOS / 'MarcelCore' / 'Sources' / 'MarcelCore' / 'AppEdition.swift'
        for source in IOS.glob('**/Sources/**/*.swift'):
            if '.build' in source.parts or source == allowed:
                continue
            text = source.read_text()
            for name in ('group.com.shbunder', 'com.shbunder.marcel.app-token', '"marcel://'):
                self.assertNotIn(name, text, source)
        for folder in ('App', 'WidgetExtension', 'ShareExtension'):
            for source in (IOS / 'Marcel' / folder).glob('*.swift'):
                self.assertNotIn('marcel://', source.read_text(), source)


class WhatOnlyMarcelTestShows(unittest.TestCase):
    def test_the_familys_app_is_built_without_it(self):
        family, test = edition(False)['Marcel'], edition(True)['Marcel']
        self.assertIn('*TestOnly*', family['EXCLUDED_SOURCE_FILE_NAMES'].split())
        self.assertIn('*/TestOnly/*', family['EXCLUDED_SOURCE_FILE_NAMES'].split())
        self.assertNotIn('TestOnly', test['EXCLUDED_SOURCE_FILE_NAMES'])
        self.assertIn('MARCEL_TEST', test['SWIFT_ACTIVE_COMPILATION_CONDITIONS'].split())
        self.assertNotIn('MARCEL_TEST', family['SWIFT_ACTIVE_COMPILATION_CONDITIONS'])

    def test_each_has_its_own_icon_and_leaves_the_other_out(self):
        family, test = edition(False)['Marcel'], edition(True)['Marcel']
        self.assertIn('TestIcon*', family['EXCLUDED_SOURCE_FILE_NAMES'].split())
        self.assertIn('AppIcon*', test['EXCLUDED_SOURCE_FILE_NAMES'].split())
        icons = IOS / 'Marcel' / 'App' / 'AppIcon'
        for name in ('20x20@2x', '20x20@3x', '29x29@2x', '29x29@3x', '40x40@2x', '40x40@3x', '60x60@2x', '60x60@3x'):
            self.assertTrue((icons / f'AppIcon{name}.png').exists(), name)
            self.assertTrue((icons / f'TestIcon{name}.png').exists(), name)
            self.assertNotEqual(
                (icons / f'AppIcon{name}.png').read_bytes(), (icons / f'TestIcon{name}.png').read_bytes()
            )

    def test_marcel_test_asks_for_no_notifications(self):
        settings = edition(True)['Marcel']
        self.assertNotIn('aps-environment', plist(IOS / settings['CODE_SIGN_ENTITLEMENTS'], settings))
        family = edition(False)['Marcel']
        self.assertIn('aps-environment', plist(IOS / family['CODE_SIGN_ENTITLEMENTS'], family))


if __name__ == '__main__':
    unittest.main()
