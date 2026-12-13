"""The scaffolding is wired.

Cheap checks that catch the failure where a package is declared and never installed, or
a version drifts between two files that both claim it.
"""

from __future__ import annotations

import json
import tomllib
from pathlib import Path

import marcel_conn

ROOT = Path(__file__).parent.parent


def test_the_package_imports_and_carries_a_version():
    assert marcel_conn.__version__


def test_the_declared_version_and_the_package_version_agree():
    declared = tomllib.loads((ROOT / 'pyproject.toml').read_text())
    assert declared['project']['version'] == marcel_conn.__version__


def test_the_package_is_where_every_tool_is_told_it_is():
    """Four path rosters name the source directory — the build, ruff, coverage and
    pyright. They disagreed once already, and a disagreement is silent: one tool simply
    stops looking at a file."""
    root = tomllib.loads((ROOT / 'pyproject.toml').read_text())
    assert root['tool']['hatch']['build']['targets']['wheel']['packages'] == ['marcel_conn']
    assert '.' in root['tool']['ruff']['src']
    assert 'marcel_conn' in root['tool']['coverage']['run']['source']

    pyright = json.loads((ROOT / 'pyrightconfig.json').read_text())
    assert 'marcel_conn' in pyright['include'] and '.' in pyright['extraPaths']

    assert (ROOT / 'marcel_conn' / '__init__.py').is_file()
