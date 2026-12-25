"""How the nightly run of planted bugs is split: each product file in exactly one group, whatever files there are."""

import sys
from pathlib import Path

import pytest

from factory.night_groups import groups, main

HERE = Path(__file__).parents[2]


@pytest.fixture(autouse=True)
def command_line_is_not_ours(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, 'argv', ['not-ours', '--not-an-option'])


def product(folder: Path, **lines: int) -> Path:
    """A package with product files of so many lines, and a file outside the product."""
    (folder / 'pyproject.toml').write_text('[tool.mutmut]\nsource_paths = ["product"]\n')
    (folder / 'product/deep').mkdir(parents=True)
    (folder / 'other.py').write_text('x = 1\n' * 500)
    for name, count in lines.items():
        (folder / f'product/{name}.py').write_text('x = 1\n' * count)
    return folder


def test_every_file_is_in_exactly_one_group(tmp_path: Path) -> None:
    folder = product(tmp_path, a=5, b=4, c=3, d=2, e=0)
    for count in range(1, 6):
        split = groups(folder, count)
        assert len(split) == count
        assert sorted(file for group in split for file in group) == [f'product/{name}.py' for name in 'abcde']


def test_the_groups_are_about_equally_heavy(tmp_path: Path) -> None:
    """The heaviest file first, each to the group that has the least so far."""
    folder = product(tmp_path, a=50, b=40, c=30, d=20, e=10)
    assert groups(folder, 2) == [
        ('product/a.py', 'product/d.py', 'product/e.py'),
        ('product/b.py', 'product/c.py'),
    ]


def test_files_of_the_same_size_are_split_the_same_way_in_every_job(tmp_path: Path) -> None:
    folder = product(tmp_path, d=7, b=7, a=7, c=7)
    assert groups(folder, 2) == [('product/a.py', 'product/c.py'), ('product/b.py', 'product/d.py')]


def test_a_new_file_is_placed_without_editing_a_list(tmp_path: Path) -> None:
    folder = product(tmp_path, a=50, b=40)
    (folder / 'product/deep/new.py').write_text('x = 1\n')
    assert groups(folder, 2) == [('product/a.py',), ('product/b.py', 'product/deep/new.py')]


def test_the_groups_of_marcel_agent_hold_every_product_file_once() -> None:
    there = sorted(file.relative_to(HERE).as_posix() for file in (HERE / 'marcel_agent').rglob('*.py'))
    split = groups(HERE, 6)
    assert sorted(file for group in split for file in group) == there
    assert all(split)


def test_one_job_gets_the_files_of_its_own_group(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(product(tmp_path, a=50, b=40, c=30, d=20, e=10))
    assert main(['1', '2']) == 0
    assert capsys.readouterr().out == 'product/a.py product/d.py product/e.py\n'
    assert main(['2', '2']) == 0
    assert capsys.readouterr().out == 'product/b.py product/c.py\n'


@pytest.mark.parametrize('asked', [['0', '2'], ['3', '2'], ['1', '0'], ['-1', '2']])
def test_a_group_that_does_not_exist_is_an_error(
    asked: list[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(product(tmp_path, a=1, b=1))
    with pytest.raises(SystemExit) as stopped:
        main(asked)
    assert stopped.value.code == 2
    assert capsys.readouterr().out == ''


def test_more_groups_than_files_is_an_error_not_a_job_that_checks_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(product(tmp_path, a=1, b=1))
    with pytest.raises(SystemExit) as stopped:
        main(['3', '3'])
    assert stopped.value.code == 2
    assert '2 product files' in capsys.readouterr().err
