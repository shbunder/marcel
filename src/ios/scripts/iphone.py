"""Puts Marcel Test on the owner's iPhone (MAR-356): `make marcel-test-app`, from the top folder of the repository.

    1. finds the iPhone, by cable or over the home network, and stops with what to do when there is none, when it
       cannot be reached, or when Developer Mode is off;
    2. takes the newest `next` from GitHub, unpacked in src/ios/.build/marcel-test-app/ (the copy you work in is not
       touched, and no worktree is made);
    3. builds Marcel Test from it for the iPhone, signed by Xcode with the app's own Apple team;
    4. checks that what was built is Marcel Test and nothing else, and installs it. Installing again updates it; the
       pairing stays.

It can only ever install Marcel Test: a build whose identity is not Marcel Test's is refused before it reaches the
phone, so the family's Marcel is never touched. `MARCEL_REF=<branch or commit>` builds another commit than the newest
`next`, such as a branch before it lands. See src/ios/README.md, "Marcel Test".
"""

import json
import os
import plistlib
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

TEST_BUNDLE_ID = 'com.shbunder.marceltest'
"""Marcel Test's identity, as Config/MarcelTest.xcconfig gives it. Nothing else is ever installed."""
XCCONFIG = Path('src/ios/Config/MarcelTest.xcconfig')
"""In the commit that is built, from its top folder."""
DEFAULT_REF = 'origin/next'

IOS = Path(__file__).resolve().parent.parent
WORK = IOS / '.build' / 'marcel-test-app'

type Run = Callable[[Sequence[str]], subprocess.CompletedProcess[str]]


def run(command: Sequence[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(command, capture_output=True, text=True)


class Stop(Exception):
    """Stops the command with one plain message for the owner."""


# What to do, in the owner's words. Each ends with what to run then.
AGAIN = 'Then run `make marcel-test-app` again.'
NO_IPHONE = (
    'No iPhone found. Connect your iPhone to this Mac with a cable, unlock it, and tap "Trust" if it asks. '
    'After that first time it also works over the home network, as long as the iPhone is unlocked and on the same '
    'Wi-Fi as this Mac. ' + AGAIN
)
CANNOT_REACH = (
    '{name} is known to this Mac but cannot be reached now. Unlock it and connect it with a cable, or put it on the '
    'same Wi-Fi as this Mac and keep it unlocked. ' + AGAIN
)
DEVELOPER_MODE = (
    'Developer Mode is off on {name}, so it takes no app from this Mac. On the iPhone: Settings, Privacy & Security, '
    'Developer Mode, turn it on, restart the iPhone and confirm with "Turn On" after it starts. ' + AGAIN
)
LOCKED = 'Your iPhone is locked. Unlock it and keep it unlocked until the command is done. ' + AGAIN
NOT_SIGNED_IN = (
    "Xcode cannot sign Marcel Test for the iPhone: it is not signed in to the Apple account of the app's team, or "
    'Apple asks for something first. Open Xcode, Settings, Accounts, and sign in with that Apple account; then open '
    'the Apple Developer website and accept any new agreement it shows. ' + AGAIN
)
NO_MARCEL_TEST = (
    'The commit {ref} has no Marcel Test in it yet ({xcconfig} is missing): Marcel Test arrives on `next` with '
    'MAR-356. Wait until it has landed, or build a branch that has it: MARCEL_REF=<branch> make marcel-test-app.'
)


@dataclass(frozen=True)
class IPhone:
    id: str
    name: str
    reachable: bool
    developer_mode: bool


def iphones(devices_json: dict) -> list[IPhone]:
    """The real iPhones paired with this Mac, from `devicectl list devices --json-output`. Simulators do not count."""
    found = []
    for device in devices_json.get('result', {}).get('devices', []):
        properties = device.get('properties', {})
        hardware = properties.get('hardware') or device.get('hardwareProperties', {})
        if hardware.get('reality') != 'physical' or hardware.get('deviceType') != 'iPhone':
            continue
        connection = properties.get('connection') or device.get('connectionProperties', {})
        if connection.get('pairingState') != 'paired':
            continue
        state = connection.get('state') or connection.get('tunnelState', '')
        details = device.get('deviceProperties', {})
        found.append(
            IPhone(
                id=device.get('identifier', ''),
                name=details.get('name') or hardware.get('marketingName', 'Your iPhone'),
                reachable=state not in ('unavailable', 'disconnected', ''),
                developer_mode=details.get('developerModeStatus', 'enabled') != 'disabled',
            )
        )
    return found


def choose(found: list[IPhone]) -> IPhone:
    """The iPhone to install on: the one that can be reached and takes apps, or the reason none can."""
    if not found:
        raise Stop(NO_IPHONE)
    reachable = [phone for phone in found if phone.reachable]
    if not reachable:
        raise Stop(CANNOT_REACH.format(name=found[0].name))
    ready = [phone for phone in reachable if phone.developer_mode]
    if not ready:
        raise Stop(DEVELOPER_MODE.format(name=reachable[0].name))
    return ready[0]


WAKE_SECONDS = 30
"""How long an iPhone on the home network gets to bring its connection up."""


def listed(runner: Run) -> list[IPhone]:
    with tempfile.TemporaryDirectory() as folder:
        out = Path(folder) / 'devices.json'
        result = runner(['xcrun', 'devicectl', 'list', 'devices', '--json-output', str(out)])
        if result.returncode != 0 or not out.exists():
            raise Stop(NO_IPHONE)
        return iphones(json.loads(out.read_text()))


def find_iphone(runner: Run = run) -> IPhone:
    """The iPhone to install on. Over Wi-Fi devicectl lists a paired iPhone as disconnected until something asks for
    it, so each one that is not connected is asked for its details first, which brings its connection up."""
    found = listed(runner)
    if found and not any(phone.reachable for phone in found):
        woken = [
            runner(['xcrun', 'devicectl', 'device', 'info', 'details', '--device', phone.id, '--quiet', '--timeout',
                    str(WAKE_SECONDS)]).returncode == 0
            for phone in found
        ]
        if any(woken):
            found = listed(runner)
    return choose(found)


def identities(app: Path) -> list[str]:
    """The bundle ids of a built app and of every extension in it."""
    ids = [plistlib.loads((app / 'Info.plist').read_bytes())['CFBundleIdentifier']]
    for extension in sorted((app / 'PlugIns').glob('*.appex')):
        ids.append(plistlib.loads((extension / 'Info.plist').read_bytes())['CFBundleIdentifier'])
    return ids


def only_marcel_test(app: Path) -> None:
    """Refuses a build that is not Marcel Test through and through: the family's Marcel is never touched."""
    ids = identities(app)
    wrong = [i for i in ids if i != TEST_BUNDLE_ID and not i.startswith(TEST_BUNDLE_ID + '.')]
    if wrong or ids[0] != TEST_BUNDLE_ID:
        raise Stop(f'What was built is not Marcel Test ({", ".join(ids)}), so it is not installed. Nothing changed.')


def install_failure(output: str) -> str:
    """The plain sentence for what `devicectl device install app` said."""
    lowered = output.lower()
    if 'locked' in lowered:
        return LOCKED
    if 'developer mode' in lowered:
        return DEVELOPER_MODE.format(name='your iPhone')
    if 'unavailable' in lowered or 'not connected' in lowered or 'timed out' in lowered:
        return CANNOT_REACH.format(name='Your iPhone')
    return 'The iPhone did not take Marcel Test. What it said:\n' + output.strip() + '\n' + AGAIN


def build_failure(output: str) -> str:
    lowered = output.lower()
    if any(words in lowered for words in ('no account', 'not signed in', 'sign in', 'agreement', 'no profiles')):
        return NOT_SIGNED_IN
    return 'Marcel Test did not build. The last lines Xcode wrote:\n' + '\n'.join(output.strip().splitlines()[-25:])


def unpack(repo: Path, ref: str, into: Path, runner: Run = run) -> str:
    """The app's code at `ref`, in `into`, from GitHub's newest when it is `origin/...`. Gives the commit."""
    if ref.startswith('origin/'):
        fetched = runner(['git', '-C', str(repo), 'fetch', '--quiet', 'origin', ref.removeprefix('origin/')])
        if fetched.returncode != 0:
            raise Stop(f'Could not fetch {ref} from GitHub: {fetched.stderr.strip()} Check the network. ' + AGAIN)
    resolved = runner(['git', '-C', str(repo), 'rev-parse', '--short', f'{ref}^{{commit}}'])
    if resolved.returncode != 0:
        raise Stop(f'There is no commit {ref} in this copy of the code.')
    commit = resolved.stdout.strip()
    if runner(['git', '-C', str(repo), 'cat-file', '-e', f'{commit}:{XCCONFIG}']).returncode != 0:
        raise Stop(NO_MARCEL_TEST.format(ref=ref, xcconfig=XCCONFIG))
    shutil.rmtree(into, ignore_errors=True)
    into.mkdir(parents=True)
    archive = subprocess.run(
        f'git -C "{repo}" archive {commit} src/ios | tar -x -C "{into}"', shell=True, capture_output=True, text=True
    )
    if archive.returncode != 0:
        raise Stop(f'Could not unpack {ref}: {archive.stderr.strip()}')
    return commit


def build(source: Path, out: Path, runner: Run = run) -> Path:
    ios = source / 'src' / 'ios'
    result = runner([
        'xcodebuild', 'build', '-quiet', '-project', str(ios / 'Marcel.xcodeproj'), '-target', 'Marcel',
        '-sdk', 'iphoneos', '-configuration', 'Debug', '-xcconfig', str(source / XCCONFIG),
        '-allowProvisioningUpdates', f'SYMROOT={out / "products"}', f'OBJROOT={out / "objects"}',
        'SWIFT_ENABLE_EXPLICIT_MODULES=NO', 'COMPILER_INDEX_STORE_ENABLE=NO',
    ])  # fmt: skip
    app = out / 'products' / 'Debug-iphoneos' / 'Marcel.app'
    if result.returncode != 0 or not app.exists():
        raise Stop(build_failure(result.stdout + result.stderr))
    return app


def install(phone: IPhone, app: Path, runner: Run = run) -> None:
    only_marcel_test(app)
    result = runner(['xcrun', 'devicectl', 'device', 'install', 'app', '--device', phone.id, str(app)])
    if result.returncode != 0:
        raise Stop(install_failure(result.stdout + result.stderr))


def main(argv: Sequence[str] = ()) -> int:
    repo = IOS.parent.parent
    ref = os.environ.get('MARCEL_REF') or DEFAULT_REF
    try:
        phone = find_iphone()
        print(f'iPhone: {phone.name}')
        commit = unpack(repo, ref, WORK / 'source')
        print(f'Building Marcel Test from {ref} ({commit}). The first time takes a few minutes.')
        app = build(WORK / 'source', WORK)
        install(phone, app)
    except Stop as stop:
        print(stop, file=sys.stderr)
        return 1
    print(f"Marcel Test ({commit}) is on {phone.name}. The family's Marcel was not touched.")
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
