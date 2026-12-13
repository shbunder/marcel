"""Capabilities are found, read and registered — and core learns none of their names.

Every fixture here is a real folder under `tests/fixtures/capabilities/`, copied into a
temporary root. They are not in `.harry/` because `make lint` validates everything there,
and a folder with unclosed frontmatter parked in the repository would fail the gate on
every run, forever. `tests/fixtures/capabilities/README.md` says the same thing next to
the fixtures themselves.
"""

from __future__ import annotations

import ast
import logging
import shutil
from pathlib import Path

import pytest

from marcel_conn.loader import load

FIXTURES = Path(__file__).parent / 'fixtures' / 'capabilities'
REPO = Path(__file__).parent.parent


def root_with(where: Path, *capabilities: str) -> Path:
    """A capability root holding exactly the fixtures a test is about.

    `capabilities` are paths inside the fixture tree: `connectors/weather`.
    """
    where.mkdir(parents=True, exist_ok=True)
    for capability in capabilities:
        destination = where / capability
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(FIXTURES / capability, destination)
    return where


def capability_names() -> set[str]:
    """Every capability name this repository knows about — the fixtures and the real tree.

    `.harry/` is empty today. When it is not, the names in it are exactly the ones core
    must not learn, so the roster has to grow with the tree rather than with the fixtures.
    """
    roots = (FIXTURES, REPO / '.harry', REPO / 'marcel_conn' / 'capabilities')
    return {
        folder.name
        for root in roots
        if root.is_dir()
        for kind in root.iterdir()
        if kind.is_dir()
        for folder in kind.iterdir()
        if folder.is_dir()
    }


def reasons(catalogue) -> dict[str, str]:
    return {capability.name: capability.reason for capability in catalogue.skipped}


# ---------------------------------------------------------------------------
# Three kinds load, and core names none of them
# ---------------------------------------------------------------------------


def test_a_connector_a_tool_and_a_job_all_load(tmp_path):
    root = root_with(tmp_path / 'root', 'connectors/weather', 'tools/weather_forecast', 'jobs/refresh')

    catalogue = load([root])

    assert sorted(c.name for c in catalogue.loaded) == ['refresh', 'weather', 'weather_forecast']
    assert catalogue.skipped == []


def test_what_each_kind_handed_over_is_what_gets_used(tmp_path):
    """Registration is not a tick in a list — the thing registered is the thing the MCP
    server and the scheduler will call, so the test calls it."""
    root = root_with(tmp_path / 'root', 'connectors/weather', 'tools/weather_forecast', 'jobs/refresh')

    catalogue = load([root])

    connector = catalogue.get('connector', 'weather')
    assert connector is not None and connector.target is not None
    assert connector.target.today() == {'place': 'Leuven', 'summary': 'grey, as ever'}

    tool = catalogue.get('tool', 'weather_forecast')
    assert tool is not None and tool.target is not None
    assert tool.target()['summary'] == 'grey, as ever'

    job = catalogue.get('job', 'refresh')
    assert job is not None and job.target is not None
    assert job.target() == 'refreshed'


def test_core_names_no_capability():
    """The property the whole design rests on: adding a capability is a folder, and the
    moment core knows one by name that stops being true.

    It compares whole names rather than searching for the text, and it skips docstrings.
    `if name == 'weather'` is the violation and is caught; the sentence "one broken
    connector is logged and skipped" is prose, and a substring search would fail on the
    word `broken` for a reason that has nothing to do with the rule.

    The names come from the real tree as well as the fixtures. Checking fixtures alone
    passes today only because `.harry/` is empty — the first real connector would not be
    covered, silently, which is the failure this check exists to prevent.
    """
    capabilities = capability_names()
    assert capabilities, 'no capabilities to check against'

    offences = [
        f'{source.relative_to(REPO)} names {named}'
        for source in sorted((REPO / 'marcel_conn').rglob('*.py'))
        for named in sorted(_names_in_code(source) & capabilities)
    ]

    assert offences == []


def _names_in_code(path: Path) -> set[str]:
    """Every name the code itself uses: string literals, identifiers, attributes, imports.

    Docstrings are left out. A capability's name in prose cannot make core depend on it —
    only a literal, an identifier or an import can.
    """
    tree = ast.parse(path.read_text(encoding='utf-8'))
    prose = {
        id(node.body[0].value)
        for node in ast.walk(tree)
        if isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef)
        and node.body
        and isinstance(node.body[0], ast.Expr)
        and isinstance(node.body[0].value, ast.Constant)
    }

    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in prose:
            found.add(node.value)
        elif isinstance(node, ast.Name):
            found.add(node.id)
        elif isinstance(node, ast.Attribute):
            found.add(node.attr)
        elif isinstance(node, ast.Import):
            found |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            found.add(node.module or '')
            found |= {alias.name for alias in node.names}
    return found


def test_the_check_would_catch_core_naming_one(tmp_path):
    """Delete the check and which test goes red — asked of the check itself. A capability
    name in a docstring passes; the same name in a branch does not."""
    innocent = tmp_path / 'innocent.py'
    innocent.write_text(
        '"""An instance drops its own weather beside a bundled one."""\n\nVALUE = 1\n', encoding='utf-8'
    )
    guilty = tmp_path / 'guilty.py'
    guilty.write_text("def pick(name):\n    if name == 'weather':\n        return 1\n", encoding='utf-8')

    assert 'weather' not in _names_in_code(innocent)
    assert 'weather' in _names_in_code(guilty)


# ---------------------------------------------------------------------------
# Reading a declaration
# ---------------------------------------------------------------------------


def test_a_folder_with_no_declaration_is_skipped(tmp_path):
    """The failure the filesystem format adds: it looks present and does nothing, where
    an import would have raised."""
    root = root_with(tmp_path / 'root', 'connectors/orphan', 'connectors/weather')

    catalogue = load([root])

    assert [c.name for c in catalogue.loaded] == ['weather']
    assert reasons(catalogue)['orphan'] == 'no CONNECTOR.md, so nothing here is loaded'


def test_a_declaration_that_does_not_parse_is_skipped_not_raised(tmp_path):
    """`make lint` catches this before it ships. Run time still has to survive one,
    because a third party's folder never passed your gate."""
    root = root_with(tmp_path / 'root', 'connectors/unparseable', 'connectors/weather')

    catalogue = load([root])

    assert [c.name for c in catalogue.loaded] == ['weather']
    assert 'never closed' in reasons(catalogue)['unparseable']


def test_a_name_that_disagrees_with_its_folder_is_skipped(tmp_path):
    """Guessing which one is right is how the wrong connector answers."""
    catalogue = load([root_with(tmp_path / 'root', 'connectors/mismatched')])

    assert catalogue.loaded == []
    assert reasons(catalogue)['mismatched'] == (
        "its declaration is named 'something-else' but the folder is 'mismatched'"
    )


def test_a_disabled_capability_is_skipped_before_its_code_runs(tmp_path):
    """`enabled: false` is how you switch one off without deleting the folder, so nothing
    in it may run — including whatever its module does at import."""
    root = root_with(tmp_path / 'root', 'connectors/disabled')

    catalogue = load([root])

    assert catalogue.loaded == []
    assert reasons(catalogue)['disabled'] == 'disabled in its declaration'
    assert not (root / 'connectors' / 'disabled' / 'IT-RAN').exists(), 'the disabled module was imported'


def test_the_declaration_and_its_body_reach_the_capability_verbatim(tmp_path):
    """Harry serves the body and never reads it. What it hands over has to be the file,
    not a cleaned-up version of the file."""
    root = root_with(tmp_path / 'root', 'connectors/weather')

    module = root / 'connectors' / 'weather' / 'connector.py'
    module.write_text(
        'from marcel_conn.sdk import Context, Registry\n\n\n'
        'def register(registry: Registry, context: Context) -> None:\n'
        "    registry.connector({'body': context.body, 'expires': context.declaration['expires']})\n",
        encoding='utf-8',
    )

    catalogue = load([root])
    weather = catalogue.get('connector', 'weather')

    assert weather is not None and weather.target is not None
    seen = weather.target
    assert seen['expires'] == 'never'
    assert seen['body'].startswith('**Not the weather connector.**')
    assert '---' not in seen['body']


def test_a_capability_with_no_python_is_a_whole_capability(tmp_path):
    """A `trigger: claude` job is one markdown file, because Claude runs the half of it
    that needs a mind."""
    catalogue = load([root_with(tmp_path / 'root', 'jobs/morning-page')])

    page = catalogue.get('job', 'morning-page')
    assert page is not None
    assert page.status == 'loaded'
    assert page.target is None


def test_python_with_no_register_is_skipped(tmp_path):
    """Otherwise the folder looks installed and hands over nothing, which is the same
    outcome as a typo and reads like success."""
    catalogue = load([root_with(tmp_path / 'root', 'connectors/noregister')])

    assert catalogue.loaded == []
    assert reasons(catalogue)['noregister'] == 'connector.py has no register(registry, context)'


def test_a_capability_may_keep_its_client_in_a_second_file(tmp_path):
    """A capability is a folder. If the entry module could not import a sibling, every
    connector would have to be one file."""
    catalogue = load([root_with(tmp_path / 'root', 'connectors/layered')])

    layered = catalogue.get('connector', 'layered')
    assert layered is not None, 'the relative import failed'
    assert layered.status == 'loaded'
    assert layered.target is not None
    assert layered.target.fetch() == 'from the sibling module'


# ---------------------------------------------------------------------------
# More than one root: later wins, loudly
# ---------------------------------------------------------------------------


def test_a_later_root_replaces_an_earlier_capability_of_the_same_name(tmp_path, caplog):
    """The swap mechanism, and the reason the roots are a list: an instance drops its own
    folder beside a bundled one and takes over, with no fork and no patch."""
    bundled = root_with(tmp_path / 'bundled', 'connectors/weather')
    instance = root_with(tmp_path / 'instance', 'connectors/weather')
    (instance / 'connectors' / 'weather' / 'connector.py').write_text(
        'from marcel_conn.sdk import Context, Registry\n\n\n'
        'def register(registry: Registry, context: Context) -> None:\n'
        "    registry.connector('the instance version')\n",
        encoding='utf-8',
    )

    with caplog.at_level(logging.WARNING, logger='marcel_conn.loader'):
        catalogue = load([bundled, instance])

    weather = catalogue.get('connector', 'weather')
    assert weather is not None
    assert weather.target == 'the instance version'
    assert weather.root == instance

    shadowed = [c for c in catalogue.skipped if c.shadowed_by is not None]
    assert len(shadowed) == 1
    assert shadowed[0].folder == bundled / 'connectors' / 'weather'
    assert shadowed[0].shadowed_by == instance / 'connectors' / 'weather'

    expected = (
        f'weather: replaced by {instance / "connectors" / "weather"}, shadowing {bundled / "connectors" / "weather"}'
    )
    assert expected in caplog.text


def test_the_shadowed_one_is_never_loaded(tmp_path):
    """Running code that is about to be discarded means its side effects happen and its
    failures get reported, for a version nobody is using."""
    bundled = root_with(tmp_path / 'bundled', 'connectors/broken')
    instance = root_with(tmp_path / 'instance', 'connectors/broken')
    (instance / 'connectors' / 'broken' / 'connector.py').write_text(
        'from marcel_conn.sdk import Context, Registry\n\n\n'
        'def register(registry: Registry, context: Context) -> None:\n'
        "    registry.connector('this one works')\n",
        encoding='utf-8',
    )

    catalogue = load([bundled, instance])

    broken = catalogue.get('connector', 'broken')
    assert broken is not None and broken.status == 'loaded'
    assert [c.reason for c in catalogue.skipped] == [f'replaced by {instance / "connectors" / "broken"}']


def test_a_tool_and_a_connector_of_the_same_name_do_not_shadow_each_other(tmp_path):
    """Shadowing is per kind. Two folders called `weather` under different kinds are two
    different things."""
    root = root_with(tmp_path / 'root', 'connectors/weather')
    shutil.copytree(FIXTURES / 'tools/weather_forecast', root / 'tools' / 'weather')
    declaration = root / 'tools' / 'weather' / 'TOOL.md'
    declaration.write_text(
        declaration.read_text(encoding='utf-8')
        .replace('name: weather_forecast', 'name: weather')
        .replace('requires: [weather]', 'requires: []'),
        encoding='utf-8',
    )

    catalogue = load([root])

    assert catalogue.get('connector', 'weather') is not None
    assert catalogue.get('tool', 'weather') is not None
    assert len(catalogue.loaded) == 2


def test_a_root_that_does_not_exist_is_not_an_error(tmp_path):
    """Bundled is empty today and `$HARRY_CAPABILITIES_DIR` is usually unset."""
    catalogue = load([tmp_path / 'nowhere', root_with(tmp_path / 'root', 'connectors/weather')])

    assert [c.name for c in catalogue.loaded] == ['weather']


def test_nothing_on_disk_is_a_valid_start(tmp_path, caplog):
    """A fresh install is not an error — but a Harry that found nothing and a Harry that
    failed to look are identical unless one of them says so."""
    with caplog.at_level(logging.INFO, logger='marcel_conn.loader'):
        catalogue = load([tmp_path / 'empty'])

    assert len(catalogue) == 0
    assert 'no capabilities found' in caplog.text


# ---------------------------------------------------------------------------
# Out of tree: a capability that is not in this repository at all
# ---------------------------------------------------------------------------


@pytest.fixture
def settings(monkeypatch):
    def build(**kwargs):
        import marcel_conn.config

        made = marcel_conn.config.Settings(**kwargs)
        monkeypatch.setattr(marcel_conn.config, 'get_settings', lambda: made)
        return made

    return build


def test_a_capability_outside_the_repository_loads_identically(tmp_path, settings, monkeypatch):
    """A contract that only works in-tree is not a contract. This goes through
    `capability_roots()` rather than passing a path, because that resolution is the part
    that would break."""
    import marcel_conn.config

    instance = tmp_path / 'instance'
    (instance / '.harry').mkdir(parents=True)
    elsewhere = root_with(tmp_path / 'elsewhere', 'connectors/weather')

    settings(capabilities_dir=elsewhere)
    monkeypatch.setattr(marcel_conn.config, 'BUNDLED_CAPABILITIES', tmp_path / 'no-bundled')
    monkeypatch.chdir(instance)

    catalogue = load()

    weather = catalogue.get('connector', 'weather')
    assert weather is not None and weather.status == 'loaded'
    assert weather.root == elsewhere.resolve()


def test_an_out_of_tree_capability_reads_its_settings_from_its_own_folder(tmp_path, settings, monkeypatch):
    """Not from the repository's. The folder is the namespace, wherever the folder is."""
    import marcel_conn.config

    monkeypatch.delenv('HARRY_WEATHER_PLACE', raising=False)
    instance = tmp_path / 'instance'
    (instance / '.harry').mkdir(parents=True)
    elsewhere = root_with(tmp_path / 'elsewhere', 'connectors/weather')
    (elsewhere / 'connectors' / 'weather' / '.env.local').write_text('PLACE=Ghent\n', encoding='utf-8')

    settings(capabilities_dir=elsewhere)
    monkeypatch.setattr(marcel_conn.config, 'BUNDLED_CAPABILITIES', tmp_path / 'no-bundled')
    monkeypatch.chdir(instance)

    weather = load().get('connector', 'weather')

    assert weather is not None and weather.target is not None
    assert weather.target.place == 'Ghent'


# ---------------------------------------------------------------------------
# The contract, as the loader builds it
# ---------------------------------------------------------------------------


def test_the_context_the_loader_builds_carries_all_eight_fields(tmp_path, monkeypatch):
    """Checked on a Context the loader produced, not one a test wrote.

    `config_for()` resolves from `self.folder` and `self.name`, so a wrong folder does not
    raise — it quietly reads somebody else's directory, finds nothing, and falls back to
    the defaults. That is the seam the whole multi-person design rests on, and it fails
    silently in exactly the way nobody notices.
    """
    import marcel_conn.config

    monkeypatch.delenv('HARRY_INTROSPECT_PLACE', raising=False)
    made = marcel_conn.config.Settings(data_dir=tmp_path / 'data')
    monkeypatch.setattr(marcel_conn.config, 'get_settings', lambda: made)

    root = root_with(tmp_path / 'root', 'connectors/introspect')
    folder = root / 'connectors' / 'introspect'

    renee = marcel_conn.config.Principal(id='renee', name='Renée')
    hers = marcel_conn.config.user_data_dir(renee) / 'connectors'
    hers.mkdir(parents=True)
    (hers / 'introspect.env').write_text('PLACE=Ghent\n', encoding='utf-8')

    capability = load([root]).get('connector', 'introspect')
    assert capability is not None and capability.status == 'loaded'
    context = capability.target
    assert context is not None

    assert context.name == 'introspect'
    assert context.kind == 'connector'
    assert context.folder == folder
    assert context.declaration['expires'] == 'never'
    assert context.body.startswith('The eight fields on Context')
    assert context.config == {'place': 'Leuven'}
    assert context.log.name == 'marcel_conn.capability.introspect'
    assert context.config_for(renee) == {'place': 'Ghent'}


def test_loading_the_same_name_twice_does_not_reuse_the_first_ones_sibling_module(tmp_path):
    """Every module under a capability's name is dropped before it is loaded again.

    Without that, Python's cache answers for the second one: the entry module is rebuilt
    but `<name>.client` is not, so the code that runs is the first root's. A shadowed
    capability and its replacement share a name by definition, which is how a swap would
    quietly do nothing.
    """

    def a_root(at: str, answer: str) -> Path:
        root = root_with(tmp_path / at, 'connectors/layered')
        (root / 'connectors' / 'layered' / 'client.py').write_text(
            f'class Client:\n    def fetch(self) -> str:\n        return {answer!r}\n',
            encoding='utf-8',
        )
        return root

    first = load([a_root('first', 'the first root')]).get('connector', 'layered')
    second = load([a_root('second', 'the second root')]).get('connector', 'layered')

    assert first is not None and first.target is not None
    assert second is not None and second.target is not None
    assert first.target.fetch() == 'the first root'
    assert second.target.fetch() == 'the second root'


def test_a_capability_that_fails_leaves_nothing_behind_in_the_import_cache(tmp_path):
    """A half-executed module left under its own name is one a later load would find and
    trust. Nothing reloads today, so this costs nothing today — which is the whole reason
    it would go unnoticed."""
    import sys

    load([root_with(tmp_path / 'root', 'connectors/broken')])

    assert not [name for name in sys.modules if name.startswith('harry_capabilities.connector.broken')]


def test_python_that_does_not_parse_is_skipped_like_anything_else(tmp_path):
    """The most ordinary way for a capability to be broken: saved mid-sentence. The import
    check reads the file first, so this is where it surfaces."""
    root = root_with(tmp_path / 'root', 'connectors/halfwritten', 'connectors/weather')

    catalogue = load([root])

    assert [c.name for c in catalogue.loaded] == ['weather']
    assert 'SyntaxError' in reasons(catalogue)['halfwritten']


def test_the_summary_says_how_many_loaded_and_how_many_did_not(tmp_path, caplog):
    """One line on a restart, so the damage shows without anyone asking for it."""
    root = root_with(tmp_path / 'root', 'connectors/weather', 'connectors/broken')

    with caplog.at_level(logging.INFO, logger='marcel_conn.loader'):
        load([root])

    assert '1 capability loaded, 1 skipped' in caplog.text


# ---------------------------------------------------------------------------
# The other half of `requires:`
# ---------------------------------------------------------------------------


def test_a_tool_is_handed_the_connector_it_declared(tmp_path):
    """`requires:` decided whether a capability loaded and handed it nothing. A tool that
    cannot reach the connector it declared has to import it, and two folders that import
    each other are two folders that cannot be swapped."""
    root = root_with(tmp_path / 'root', 'connectors/weather', 'tools/weather_report')

    tool = load([root]).get('tool', 'weather_report')

    assert tool is not None and tool.status == 'loaded', tool.reason if tool else 'not found'
    assert tool.target is not None
    assert tool.target() == {'today': {'place': 'Leuven', 'summary': 'grey, as ever'}, 'declared': ['weather']}


def test_a_capability_is_handed_nothing_it_did_not_declare(tmp_path):
    """Exactly what `requires:` named. A capability that could reach any connector would
    not have to declare what it needs, and then the loader could not refuse it at start-up
    when something is missing — the failure would move to the first call at 06:30."""
    root = root_with(tmp_path / 'root', 'connectors/weather', 'connectors/layered', 'tools/weather_report')

    tool = load([root]).get('tool', 'weather_report')

    assert tool is not None and tool.target is not None
    assert tool.target()['declared'] == ['weather'], 'a connector it never asked for was handed over'


def test_a_capability_with_no_requires_gets_an_empty_mapping(tmp_path):
    """Not an error, and not None. Most capabilities need nothing."""
    root = root_with(tmp_path / 'root', 'connectors/introspect')

    capability = load([root]).get('connector', 'introspect')

    assert capability is not None and capability.target is not None
    assert capability.target.connectors == {}


def test_a_connector_that_registered_nothing_is_refused_in_words(tmp_path):
    """`KeyError: 'slack'` is what an unhandled lookup would put in /health, in front of
    somebody who is not debugging. The loader says it instead."""
    root = root_with(tmp_path / 'root', 'connectors/quiet', 'tools/quiet_report', 'connectors/weather')

    catalogue = load([root])

    assert reasons(catalogue)['quiet_report'] == 'needs quiet, which registered nothing to use'
    assert catalogue.get('connector', 'quiet') is not None, 'the connector itself is fine'


def test_reaching_for_a_connector_it_never_declared_is_refused_in_words(tmp_path):
    """`KeyError: 'weather'` is a Python error class in front of somebody who is not
    debugging, and /health is where this lands."""
    root = root_with(tmp_path / 'root', 'connectors/weather', 'tools/weather_nosy')

    catalogue = load([root])

    reason = reasons(catalogue)['weather_nosy']
    assert 'weather' in reason
    assert 'did not declare' in reason and 'requires:' in reason
    assert 'KeyError' not in reason


# ---------------------------------------------------------------------------
# optional: — if this connector is missing, is there still something worth doing?
# ---------------------------------------------------------------------------


def reached_by(catalogue, name: str = 'hopeful_report') -> list[str]:
    """What the tool was handed, called the way production calls it."""
    found = catalogue.get('tool', name)
    assert found is not None and found.target is not None, [f'{c.name}: {c.reason}' for c in catalogue.skipped]
    return found.target()['reached']


def test_a_tool_declaring_a_connector_optional_loads_without_it(tmp_path):
    """The whole point. A lapsed calendar password should cost the agenda column, not the
    page — and the page can only be built at all if it loads with the calendar absent."""
    root = root_with(tmp_path / 'root', 'tools/hopeful_report')

    catalogue = load([root])

    assert reached_by(catalogue) == []


def test_an_optional_connector_that_did_load_is_handed_over(tmp_path):
    """Optional is not "ignored". When it is there, it is there."""
    root = root_with(tmp_path / 'root', 'tools/hopeful_report', 'connectors/weather')

    catalogue = load([root])

    assert reached_by(catalogue) == ['weather']


def test_an_optional_connector_that_did_not_load_is_simply_absent(tmp_path):
    """Absent rather than None. A capability asks `'weather' in context.connectors`, which is
    one question; a None that has to be checked for is two, and the second gets forgotten."""
    root = root_with(tmp_path / 'root', 'tools/hopeful_report')

    catalogue = load([root])

    assert reached_by(catalogue) == []


def test_an_optional_connector_that_broke_is_absent_rather_than_fatal(tmp_path):
    """`broken` raises on import. The capability that hoped for it still loads: a connector
    that is present and failing is the same answer as one that was never configured."""
    root = root_with(tmp_path / 'root', 'tools/hopeful_report', 'connectors/broken')

    catalogue = load([root])

    assert reached_by(catalogue) == [], 'a connector that raised was handed over anyway'
    broke = catalogue.get('connector', 'broken')
    assert broke is not None and broke.status == 'skipped', 'and it really did fail'


def test_an_optional_connector_that_registered_nothing_is_absent_too(tmp_path):
    """`quiet` loads and registers nothing — it is `LOADED` with no target, which is the one
    case `status` alone does not catch. Required, that is a skip; optional, it is the same as
    absent, because there is nothing to hand over either way."""
    root = root_with(tmp_path / 'root', 'tools/hopeful_report', 'connectors/quiet')
    catalogue = load([root])
    present = catalogue.get('connector', 'quiet')
    assert present is not None and present.status == 'loaded' and present.target is None

    assert reached_by(catalogue) == []


def test_required_is_not_weakened_by_the_arrival_of_optional(tmp_path):
    """The whole risk of this change: `requires:` still refuses."""
    root = root_with(tmp_path / 'root', 'tools/weather_forecast')

    catalogue = load([root])

    assert reasons(catalogue)['weather_forecast'] == 'needs weather, which did not load'


def test_the_two_lists_do_not_interfere(tmp_path):
    """One connector each way. The required one is guaranteed or the tool is skipped; the
    optional one is there only if it loaded."""
    root = root_with(tmp_path / 'root', 'tools/both_lists_report', 'connectors/weather')

    catalogue = load([root])

    assert reached_by(catalogue, 'both_lists_report') == ['weather']


def test_a_missing_required_connector_skips_even_when_the_optional_one_is_there(tmp_path):
    """`optional:` must not rescue a capability whose `requires:` cannot be met."""
    root = root_with(tmp_path / 'root', 'tools/both_lists_report', 'connectors/icloud')

    catalogue = load([root])

    assert reasons(catalogue)['both_lists_report'] == 'needs weather, which did not load'


def test_the_pages_say_how_to_choose_between_the_two_lists():
    """Two places a person looks, and the question is the same in each: if this connector
    is missing, is there still something worth doing?

    There was a third, Harry's "new tool" walkthrough for Claude. It stayed behind when
    Harry moved in as marcel-conn, so it is no longer read here.
    """
    repo = Path(__file__).parent.parent
    docs = repo.parent.parent / 'docs' / 'conn'
    pages = {
        'docs/conn/capabilities.md': ' '.join((docs / 'capabilities.md').read_text(encoding='utf-8').split()),
        '.harry/README.md': ' '.join((repo / '.harry' / 'README.md').read_text(encoding='utf-8').split()),
    }

    for name, prose in pages.items():
        assert 'optional:' in prose, f'{name} does not mention the second list'
    assert 'is there still something worth doing?' in pages['docs/conn/capabilities.md']


# ---------------------------------------------------------------------------
# A job that names a runner
# ---------------------------------------------------------------------------


def test_a_job_with_a_runner_loads_with_no_python_of_its_own(tmp_path):
    root = root_with(tmp_path / 'root', 'connectors/scribe', 'jobs/briefed')

    catalogue = load([root])

    job = catalogue.get('job', 'briefed')
    assert job is not None and job.status == 'loaded', job.reason if job else 'not found'
    runner = catalogue.get('connector', 'scribe')
    assert runner is not None and runner.runner is not None


@pytest.mark.parametrize(
    'capabilities, job, reason',
    [
        (('jobs/stranded',), 'stranded', 'it runs through nowhere, which did not load'),
        (('connectors/mute', 'jobs/misrouted'), 'misrouted', 'it runs through mute, which cannot run a brief'),
        (
            ('connectors/scribe', 'jobs/twofold'),
            'twofold',
            'it has a runner (scribe) and a job.py — one thing to run, not two',
        ),
    ],
)
def test_a_job_whose_runner_cannot_run_it_is_skipped_in_words(tmp_path, capabilities, job, reason):
    """At start-up, where the start-up alert names it, rather than at 06:30."""
    root = root_with(tmp_path / 'root', *capabilities)

    catalogue = load([root])

    assert reasons(catalogue) == {job: reason}


def test_a_runner_whose_connector_broke_skips_its_job(tmp_path):
    root = root_with(tmp_path / 'root', 'connectors/scribe', 'jobs/briefed')
    (root / 'connectors' / 'scribe' / 'connector.py').write_text('raise ImportError("no claude here")\n')

    catalogue = load([root])

    assert reasons(catalogue)['briefed'] == 'it runs through scribe, which did not load'
