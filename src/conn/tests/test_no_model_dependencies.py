"""Harry's own code never calls a model, asserted rather than believed.

`.claude/rules/no-model-calls.md` is the rule; this file is what makes breaking it fail,
because a boundary that only exists in prose is the control
`.claude/rules/inert-controls.md` describes.

One thing may start a model: the claude-code connector, which runs a job's brief through the
Claude Code CLI on the host. Everything else — core, and every other capability — may not,
and no model client library may reach the dependency tree at all.

Each check is cheap and reads the real artifact — the dependency tree as resolved, the
image as it will be built, the compose file as it will be run.
"""

from __future__ import annotations

import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent

# Clients that reach a model provider. Not an exhaustive list of every library in the
# world — an exhaustive list of the ones somebody would plausibly reach for here.
MODEL_CLIENTS = (
    'anthropic',
    'openai',
    'google-generativeai',
    'google-genai',
    'mistralai',
    'cohere',
    'ollama',
    'litellm',
    'langchain',
    'llama-index',
    'pydantic-ai',
    'transformers',
    'claude-agent-sdk',
    'claude-code-sdk',
)

PROVIDER_CREDENTIALS = ('ANTHROPIC_API_KEY', 'OPENAI_API_KEY', 'ANTHROPIC_AUTH_TOKEN')


def declared_dependencies() -> list[str]:
    """Every dependency Harry declares, normalised to a bare package name."""
    root = tomllib.loads((ROOT / 'pyproject.toml').read_text())

    raw = list(root['project'].get('dependencies', []))
    for group in root.get('dependency-groups', {}).values():
        raw += [entry for entry in group if isinstance(entry, str)]

    names = []
    for entry in raw:
        # Strip the version pin, the extras bracket and any environment marker, so
        # entries shaped like fastapi>=0.115 and coverage[toml]>=7.6 both reduce to a
        # bare name.
        name = entry.split(';')[0].strip()
        for separator in ('>=', '<=', '==', '!=', '~=', '>', '<', '['):
            name = name.split(separator)[0]
        names.append(name.strip().lower())
    return names


def test_harry_declares_no_model_client():
    declared = declared_dependencies()
    found = [name for name in declared if name in MODEL_CLIENTS]
    assert not found, (
        f'Harry declares a model client: {found}. Claude has the LLM; Harry performs '
        f'heuristic work only. See .claude/rules/no-model-calls.md.'
    )


def test_no_model_client_reaches_the_resolved_lockfile():
    """The declared list is what somebody typed. The lockfile is what actually installs.

    A model client arriving as a transitive dependency of something innocent is the case
    the declaration check cannot see, and it is the one that would go unnoticed.
    """
    lock = (ROOT / 'uv.lock').read_text()
    locked = {line.split('"')[1] for line in lock.splitlines() if line.startswith('name = "')}
    found = sorted(locked & set(MODEL_CLIENTS))
    assert not found, f'a model client is in the resolved dependency tree: {found}'


def test_config_declares_no_provider_credential():
    source = (ROOT / 'marcel_conn' / 'config.py').read_text()
    for credential in PROVIDER_CREDENTIALS:
        assert credential not in source, f'{credential} is declared in config.py. Harry holds no provider credential.'


# How a process gets started. Naming the model is only a problem next to one of these.
EXEC = ('subprocess', 'os.system', 'os.popen', 'os.exec', 'shutil.which', 'asyncio.create_subprocess')

# What gives the CLI away when its name comes from a setting rather than the source: the
# flags that only a headless Claude Code session is started with.
CLI_FLAGS = ("'--print'", "'-p'", "'--mcp-config'", "'--strict-mcp-config'")

ALLOWED = ('.harry/connectors/claude-code/connector.py',)
"""The one file that may start a model: the runner a job's brief goes through."""


def shells_out_to_a_model(text: str) -> bool:
    """The model's name or its flags next to a way of starting a process, or the invocation.

    Matching the bare word would flag `declaration.get('trigger') != 'claude'` — a job
    declaring that something outside Harry fires it, which is the opposite of Harry calling
    a model. So this asks for the behaviour and not the name.
    """
    if 'claude -p' in text:
        return True
    named = "'claude'" in text or '"claude"' in text or any(flag in text for flag in CLI_FLAGS)
    return named and any(mechanism in text for mechanism in EXEC)


def shelling_out(root: Path) -> list[str]:
    """Every Python file under `src/` and `.harry/` in this tree that starts a model."""
    return sorted(
        str(path.relative_to(root))
        for folder in ('src', '.harry')
        for path in (root / folder).rglob('*.py')
        if shells_out_to_a_model(path.read_text(encoding='utf-8'))
    )


def test_only_the_claude_code_connector_starts_a_model():
    """Shelling out to the CLI is how a model gets inside Harry by the side door. It has one
    door now, and this is where it is counted."""
    offenders = [path for path in shelling_out(ROOT) if path not in ALLOWED]
    assert not offenders, f'these start a model, and only {ALLOWED} may: {offenders}'


def test_the_one_allowed_file_is_actually_caught_by_the_guard():
    """An allowance for a file the guard does not detect is a dead entry, and a dead entry
    hides the day the detection stops working."""
    assert shelling_out(ROOT) == list(ALLOWED)


def test_a_second_capability_starting_a_model_would_fail(tmp_path):
    """Delete the allowance's narrowness and which test goes red — this one."""
    (tmp_path / 'src').mkdir()
    second = tmp_path / '.harry' / 'jobs' / 'digest-helper' / 'job.py'
    second.parent.mkdir(parents=True)
    second.write_text("import subprocess\nsubprocess.run(['claude', '--print', 'rank these'])\n")

    found = shelling_out(tmp_path)

    assert found == ['.harry/jobs/digest-helper/job.py']
    assert [path for path in found if path not in ALLOWED] == found


def test_the_guard_catches_a_source_file_that_actually_shells_out():
    """Delete the guard and which test goes red — asked of the guard itself, because it was
    just narrowed and a narrowed guard is one that can stop catching things."""
    assert shells_out_to_a_model("subprocess.run(['claude', '--print', prompt])")
    assert shells_out_to_a_model('os.system("claude -p " + prompt)')
    assert shells_out_to_a_model("shutil.which('claude')")
    assert shells_out_to_a_model("subprocess.run([binary, '--print', '--output-format', 'json'])")
    assert not shells_out_to_a_model("if declaration.get('trigger') != 'claude':")
    assert not shells_out_to_a_model('# A Claude scheduled task owns the clock.')


@pytest.mark.parametrize(
    'needle, why',
    [
        ('claude-code', 'the Claude Code CLI has no place in the image'),
        ('claude-agent-sdk', 'an agent SDK in the image means Harry runs a model'),
        ('ANTHROPIC_API_KEY', 'Harry holds no provider credential'),
    ],
)
def test_the_image_installs_no_model_tooling(needle: str, why: str):
    assert needle not in (ROOT / 'Dockerfile').read_text(), f'Dockerfile: {why}'


def test_compose_mounts_nobody_s_claude_credentials():
    """Mounting `~/.claude` into the container is how a personal token gets in."""
    compose = (ROOT / 'docker-compose.yml').read_text()
    assert '/root/.claude' not in compose
    assert '.claude:ro' not in compose
