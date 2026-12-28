"""Move main to the commit that `make prove` passed, and to no other.

    make promote              main becomes the proven commit of next
    make promote COMMIT=1a2b  refused unless 1a2b is that commit

Forward only: main must be an ancestor of the proven commit. What came to `next` after the proof stays on
`next` for the next round. After main moved, the image of the live Marcel is built from main (factory/image.py).
"""

import argparse
import re
import sys
from collections.abc import Sequence
from pathlib import Path

from factory import image
from factory.land import MAIN, _landing_folder, _one_at_a_time, _try_git, home_of, newest
from factory.prove import UnreadableProofsError, read_proven, remember

_COMMIT = re.compile(r'[0-9a-f]{7,40}')


def promote(start: Path, asked: str | None = None) -> int:
    home = home_of(start)
    with _one_at_a_time(home):
        try:
            remember(home)
        except UnreadableProofsError as error:
            print(f'{error} make deploy-prod will refuse every version until it is repaired.')  # noqa: T201
        tree = _landing_folder(home)
        record = read_proven(home)
        if record is None:
            print('Nothing is proven yet. make prove first.')  # noqa: T201
            return 1
        proven = str(record['commit'])
        if asked and (not _COMMIT.fullmatch(asked) or not proven.startswith(asked)):
            print(f'Refused: {asked} is not the commit make prove passed, {proven[:8]}. Only that goes to {MAIN}.')  # noqa: T201
            return 1
        main = newest(tree, MAIN)
        if main == proven:
            print(f'{MAIN} is {proven[:8]} already. Nothing to promote.')  # noqa: T201
            return 0
        if _try_git(tree, 'merge-base', '--is-ancestor', main, proven).returncode != 0:
            print(f'Refused: {MAIN} has commits that {proven[:8]} does not have. Promotion only moves {MAIN} forward.')  # noqa: T201
            return 1
        pushed = _try_git(tree, 'push', 'origin', f'{proven}:refs/heads/{MAIN}')
        if pushed.returncode != 0:
            print(f'Refused by GitHub: {pushed.stderr.strip()}')  # noqa: T201
            return 1
        print(f'{MAIN} is {proven[:8]}, the commit make prove passed.')  # noqa: T201
    return image.main(['--after-landing'])


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('commit', nargs='?')
    asked = parser.parse_args(argv).commit
    # Not mutated: without a folder, git runs in this same one. MAR-224.
    here = Path.cwd()  # pragma: no mutate
    # Not mutated: without a folder, git runs in this same one. MAR-224.
    return promote(here, asked)  # pragma: no mutate


if __name__ == '__main__':  # pragma: no cover
    sys.exit(main())
