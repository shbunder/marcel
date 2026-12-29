"""`make marcel-test-app` (scripts/iphone.py): which iPhone it uses, what it says when it cannot, and that it installs
nothing but Marcel Test. Nothing here reaches a phone, GitHub or Xcode: the commands it runs are stand-ins.
"""

from __future__ import annotations

import json
import plistlib
import subprocess
import tempfile
import unittest
from pathlib import Path

import iphone
from iphone import IPhone, Stop


def device(name='iPhone van Ann', reality='physical', state='connected', developer='enabled', paired='paired'):
    """One entry of `devicectl list devices --json-output`, in the shape Xcode 27 writes it."""
    return {
        'identifier': f'id-{name}',
        'deviceProperties': {'name': name, 'developerModeStatus': developer},
        'properties': {
            'connection': {'pairingState': paired, 'state': state},
            'hardware': {'reality': reality, 'deviceType': 'iPhone', 'marketingName': 'iPhone 17 Pro'},
        },
    }


def listing(*devices):
    return {'result': {'devices': list(devices)}}


def done(code=0, out='', err=''):
    return subprocess.CompletedProcess([], code, out, err)


class WhichIPhone(unittest.TestCase):
    def test_simulators_and_unpaired_phones_do_not_count(self):
        found = iphone.iphones(listing(device('Sim', reality='simulated'), device('Other', paired='unpaired')))
        self.assertEqual(found, [])

    def test_without_an_iphone_it_says_how_to_connect_one(self):
        with self.assertRaises(Stop) as stop:
            iphone.choose(iphone.iphones(listing(device('Sim', reality='simulated'))))
        self.assertEqual(str(stop.exception), iphone.NO_IPHONE)
        self.assertIn('Connect your iPhone to this Mac with a cable', iphone.NO_IPHONE)
        self.assertIn('make marcel-test-app', iphone.NO_IPHONE)

    def test_a_known_iphone_out_of_reach_is_named(self):
        with self.assertRaises(Stop) as stop:
            iphone.choose(iphone.iphones(listing(device(state='unavailable'))))
        self.assertIn('iPhone van Ann is known to this Mac but cannot be reached now', str(stop.exception))

    def test_developer_mode_off_says_where_to_turn_it_on(self):
        with self.assertRaises(Stop) as stop:
            iphone.choose(iphone.iphones(listing(device(developer='disabled'))))
        self.assertIn('Settings, Privacy & Security, Developer Mode', str(stop.exception))

    def test_the_reachable_iphone_with_developer_mode_is_chosen(self):
        found = iphone.iphones(listing(device('Far', state='unavailable'), device('Near')))
        self.assertEqual(iphone.choose(found), IPhone('id-Near', 'Near', reachable=True, developer_mode=True))

    def test_the_older_shape_of_the_listing_is_read_too(self):
        old = {
            'identifier': 'x',
            'deviceProperties': {'name': 'Old', 'developerModeStatus': 'enabled'},
            'hardwareProperties': {'reality': 'physical', 'deviceType': 'iPhone'},
            'connectionProperties': {'pairingState': 'paired', 'tunnelState': 'connected'},
        }
        self.assertEqual(iphone.iphones(listing(old)), [IPhone('x', 'Old', reachable=True, developer_mode=True)])

    def test_when_devicectl_fails_it_says_no_iphone(self):
        with self.assertRaises(Stop) as stop:
            iphone.find_iphone(lambda command: done(1))
        self.assertEqual(str(stop.exception), iphone.NO_IPHONE)

    def test_find_reads_what_devicectl_wrote(self):
        def devicectl(command):
            Path(command[-1]).write_text(json.dumps(listing(device('Mine'))))
            return done()

        self.assertEqual(iphone.find_iphone(devicectl).name, 'Mine')


    def test_an_iphone_on_the_home_network_with_its_connection_asleep_is_woken_and_used(self):
        """Over Wi-Fi devicectl lists a paired iPhone as "disconnected" until something asks for it; asking for its
        details brings the connection up (seen on the owner's iPhone, 29 December 2026)."""
        asked = []

        def devicectl(command):
            asked.append(list(command[:4]))
            woken = ['xcrun', 'devicectl', 'device', 'info'] in asked
            Path(command[-1]).write_text(json.dumps(listing(device('Mine', state='connected' if woken else
                                                                    'disconnected'))))
            return done()

        def runner(command):
            if command[2:4] == ['device', 'info']:
                asked.append(list(command[:4]))
                self.assertIn('id-Mine', command)
                self.assertIn('--timeout', command)
                return done()
            return devicectl(command)

        self.assertEqual(iphone.find_iphone(runner).name, 'Mine')

    def test_an_iphone_that_does_not_wake_is_named_as_out_of_reach(self):
        def runner(command):
            if command[2:4] == ['device', 'info']:
                return done(1, err='timed out')
            Path(command[-1]).write_text(json.dumps(listing(device('Mine', state='disconnected'))))
            return done()

        with self.assertRaises(Stop) as stop:
            iphone.find_iphone(runner)
        self.assertIn('Mine is known to this Mac but cannot be reached now', str(stop.exception))

def app(folder: Path, app_id: str, *extensions: str) -> Path:
    """A built app with its Info.plist, and one extension for each id."""
    bundle = folder / 'Marcel.app'
    (bundle / 'PlugIns').mkdir(parents=True)
    (bundle / 'Info.plist').write_bytes(plistlib.dumps({'CFBundleIdentifier': app_id}))
    for number, extension in enumerate(extensions):
        appex = bundle / 'PlugIns' / f'E{number}.appex'
        appex.mkdir()
        (appex / 'Info.plist').write_bytes(plistlib.dumps({'CFBundleIdentifier': extension}))
    return bundle


class OnlyMarcelTest(unittest.TestCase):
    phone = IPhone('id', 'Mine', reachable=True, developer_mode=True)

    def test_marcel_test_is_installed_on_the_chosen_iphone(self):
        asked = []
        with tempfile.TemporaryDirectory() as folder:
            bundle = app(Path(folder), 'com.shbunder.marceltest', 'com.shbunder.marceltest.widget')
            iphone.install(self.phone, bundle, lambda command: asked.append(command) or done())
        self.assertEqual(asked, [['xcrun', 'devicectl', 'device', 'install', 'app', '--device', 'id', str(bundle)]])

    def test_the_familys_marcel_is_never_installed(self):
        for ids in (
            ('com.shbunder.marcel', 'com.shbunder.marcel.widget'),
            ('com.shbunder.marceltest', 'com.shbunder.marcel.share'),
            ('com.shbunder.marceltestx',),
        ):
            asked = []
            with self.subTest(ids=ids), tempfile.TemporaryDirectory() as folder:
                with self.assertRaises(Stop) as stop:
                    iphone.install(self.phone, app(Path(folder), *ids), lambda command: asked.append(command) or done())
                self.assertIn('is not Marcel Test', str(stop.exception))
                self.assertEqual(asked, [])

    def test_a_locked_iphone_says_unlock_it(self):
        with tempfile.TemporaryDirectory() as folder, self.assertRaises(Stop) as stop:
            bundle = app(Path(folder), 'com.shbunder.marceltest')
            iphone.install(self.phone, bundle, lambda command: done(1, err='ERROR: The device is locked.'))
        self.assertEqual(str(stop.exception), iphone.LOCKED)

    def test_other_install_failures_show_what_the_iphone_said(self):
        self.assertIn('Something odd', iphone.install_failure('Something odd'))
        self.assertIn('Developer Mode is off', iphone.install_failure('Developer Mode is disabled'))
        self.assertIn('cannot be reached', iphone.install_failure('The device is unavailable'))

    def test_signing_without_an_account_says_how_to_sign_in(self):
        self.assertEqual(iphone.build_failure('error: No Accounts: Add a new account'), iphone.NOT_SIGNED_IN)
        self.assertIn('did not build', iphone.build_failure('error: something else'))


class WhatIsBuilt(unittest.TestCase):
    def test_a_commit_without_marcel_test_is_refused_before_anything_is_unpacked(self):
        asked = []

        def git(command):
            asked.append(command)
            return done(1) if 'cat-file' in command else done(out='abc123\n')

        with tempfile.TemporaryDirectory() as folder, self.assertRaises(Stop) as stop:
            iphone.unpack(Path(folder), 'origin/next', Path(folder) / 'source', git)
        self.assertIn('has no Marcel Test in it yet', str(stop.exception))
        self.assertEqual(asked[0][-3:], ['--quiet', 'origin', 'next'])
        self.assertFalse((Path(folder) / 'source').exists())

    def test_a_failed_fetch_says_so(self):
        with self.assertRaises(Stop) as stop:
            iphone.unpack(Path('.'), 'origin/next', Path('.'), lambda command: done(1, err='no network.'))
        self.assertIn('Could not fetch origin/next', str(stop.exception))

    def test_a_branch_of_this_copy_is_not_fetched(self):
        asked = []
        with self.assertRaises(Stop):
            iphone.unpack(Path('.'), 'story/x', Path('.'), lambda command: asked.append(command) or done(1))
        self.assertNotIn('fetch', asked[0])

    def test_the_build_is_marcel_test_for_the_iphone_and_may_register_its_identities(self):
        asked = []
        with tempfile.TemporaryDirectory() as folder, self.assertRaises(Stop):
            iphone.build(Path('/src'), Path(folder), lambda command: asked.append(command) or done(1, out='boom'))
        command = asked[0]
        self.assertIn('iphoneos', command)
        self.assertEqual(command[command.index('-xcconfig') + 1], '/src/src/ios/Config/MarcelTest.xcconfig')
        self.assertIn('-allowProvisioningUpdates', command)


if __name__ == '__main__':
    unittest.main()
