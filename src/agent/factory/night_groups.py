"""Split the full run of planted bugs into groups of product files, so GitHub runs them side by side at night.

    python -m factory.night_groups 2 6      the files of group 2 of 6, on one line

One job for every file came near GitHub's limit of 6 hours (MAR-197). Every product file is in exactly one
group: there is no list to keep, so a new file is placed by itself. Each job works out the same split, and
`make mutation-group` plants bugs in the files of its own group. Run it from the package's folder.
"""

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from factory.plant import _product_files


def _lines(file: Path) -> int:
    return len(file.read_text().splitlines())


def groups(folder: Path, count: int) -> list[tuple[str, ...]]:
    """The heaviest file first, each to the group that has the least so far. A file weighs its number of lines."""
    weights = {file: _lines(folder / file) for file in _product_files(folder)}
    split: list[list[str]] = [[] for _ in range(count)]
    for file in sorted(weights, key=lambda file: (-weights[file], file)):
        min(split, key=lambda group: sum(weights[each] for each in group)).append(file)
    return [tuple(group) for group in split]


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('group', type=int, help='which group, counted from 1')
    parser.add_argument('count', type=int, help='how many groups there are')
    args = parser.parse_args(argv)
    if not 1 <= args.group <= args.count:
        parser.error(f'there is no group {args.group} of {args.count}')
    split = groups(Path(), args.count)
    if not all(split):
        parser.error(f'{args.count} groups is too many: there are {sum(map(len, split))} product files')
    print(' '.join(split[args.group - 1]))  # noqa: T201
    return 0


if __name__ == '__main__':  # pragma: no cover
    sys.exit(main())
