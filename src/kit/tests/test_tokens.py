"""Personal tokens for a member's own Claude Code or Claude Desktop: made, listed and removed with
`python -m marcel_kit.tokens`.

The command never writes a file. It reads the tokens the service has now from
`MARCEL_KIT_PERSONAL_TOKENS` and prints the whole new setting, to put in place of the old one.
A token is shown once, when it is made; listing shows only a fingerprint of it.
"""

import hashlib
import json
import os
import runpy
import shlex
import subprocess
import sys
from pathlib import Path

import pytest

from marcel_kit import Caller
from marcel_kit.caller import door, hashed
from marcel_kit.tokens import main

pytestmark = pytest.mark.anyio

SETTING = 'MARCEL_KIT_PERSONAL_TOKENS'
ANNS = {'ann-old-token': {'member': 'ann', 'role': 'owner'}}
# KIT-5b: what the command writes for Ann's token, so the setting holds nothing a caller could send.
ANNS_KEPT = {hashed('ann-old-token'): {'member': 'ann', 'role': 'owner'}}


def run(capsys: pytest.CaptureFixture[str], *argv: str, tokens: dict[str, dict[str, str]] | None = None):
    environ = {} if tokens is None else {SETTING: json.dumps(tokens)}
    code = main(list(argv), environ)
    out, err = capsys.readouterr()
    return code, out, err


def setting_from(out: str) -> dict[str, dict[str, str]]:
    """The tokens in the one line of the output that sets the setting, read the way a shell reads it."""
    [line] = [line for line in out.splitlines() if line.startswith(f'{SETTING}=')]
    [assignment] = shlex.split(line)
    return json.loads(assignment.removeprefix(f'{SETTING}='))


def made_token(out: str) -> str:
    [token] = [line.strip() for line in out.splitlines() if line.startswith('    ')]
    return token


def fingerprint(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()[:8]


# --- new ------------------------------------------------------------------------------------


def test_new_prints_a_token_and_the_setting_that_lets_that_member_in(capsys: pytest.CaptureFixture[str]) -> None:
    code, out, err = run(capsys, 'new', 'ben', 'member')

    assert (code, err) == (0, '')
    token = made_token(out)
    assert setting_from(out) == {hashed(token): {'member': 'ben', 'role': 'member'}}
    assert token not in out.split('\n\n', 2)[2]


async def test_the_printed_setting_opens_the_services_door_for_that_member(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    _, out, _ = run(capsys, 'new', 'ben', 'parent', tokens=ANNS)
    monkeypatch.setenv(SETTING, json.dumps(setting_from(out)))
    monkeypatch.delenv('MARCEL_KIT_AGENT_KEYS', raising=False)

    the_door = door('our-family')
    for token, caller in [(made_token(out), Caller('ben', 'parent')), ('ann-old-token', Caller('ann', 'owner'))]:
        access = await the_door.verify_token(token)
        assert access is not None
        assert (access.claims['sub'], access.claims['role']) == (caller.member, caller.role)


def test_new_keeps_every_token_there_was(capsys: pytest.CaptureFixture[str]) -> None:
    _, out, _ = run(capsys, 'new', 'ann', 'owner', tokens=ANNS)

    token = made_token(out)
    assert setting_from(out) == {**ANNS_KEPT, hashed(token): {'member': 'ann', 'role': 'owner'}}
    assert token != 'ann-old-token'


def test_each_token_is_new_random_and_long(capsys: pytest.CaptureFixture[str]) -> None:
    tokens = {made_token(run(capsys, 'new', 'ben', 'member')[1]) for _ in range(20)}

    assert len(tokens) == 20
    # 32 random bytes, written in URL-safe base64: 43 characters, nothing a shell or JSON needs to escape.
    assert all(len(token) == 43 for token in tokens)
    assert all(token.replace('-', '').replace('_', '').isalnum() for token in tokens)


def test_new_says_the_token_is_shown_once_and_where_the_setting_goes(capsys: pytest.CaptureFixture[str]) -> None:
    _, out, _ = run(capsys, 'new', 'ben', 'member')

    token = made_token(out)
    assert out == (
        'A new personal token for ben (member). It is shown this once: copy it now.\n'
        '\n'
        f'    {token}\n'
        '\n'
        'Put this line in .env.local in place of the one there, then restart the service:\n'
        '\n'
        f"{SETTING}='{json.dumps({hashed(token): {'member': 'ben', 'role': 'member'}})}'\n"
    )


@pytest.mark.parametrize('role', ['owner', 'parent', 'member', 'child'])
def test_new_takes_every_role_the_kit_knows(capsys: pytest.CaptureFixture[str], role: str) -> None:
    code, out, _ = run(capsys, 'new', 'ben', role)

    assert code == 0
    assert setting_from(out)[hashed(made_token(out))] == {'member': 'ben', 'role': role}


def test_new_refuses_a_role_the_kit_does_not_know(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as stopped:
        main(['new', 'ben', 'admin'], {})

    assert stopped.value.code == 2
    assert "invalid choice: 'admin'" in capsys.readouterr().err


@pytest.mark.parametrize('member', ['', 'Ben', 'ben smith', "o'brien", 'ben-', 'ben.s', 'ben_s', 'ben--s'])
def test_new_refuses_a_member_id_marcel_would_not_make(capsys: pytest.CaptureFixture[str], member: str) -> None:
    code, out, err = run(capsys, 'new', member, 'member')

    assert (code, out) == (1, '')
    assert err == (
        f'{member!r} is not a member id. Use the id `members list` shows: lower case letters and digits, '
        'words joined by a dash.\n'
    )


@pytest.mark.parametrize('member', ['ben', 'ann-marie', 'cas2', 'zoë'])
def test_new_takes_a_member_id_as_marcel_makes_them(capsys: pytest.CaptureFixture[str], member: str) -> None:
    code, out, _ = run(capsys, 'new', member, 'member')

    assert code == 0
    assert setting_from(out)[hashed(made_token(out))]['member'] == member


# --- list -----------------------------------------------------------------------------------


def test_list_shows_each_tokens_member_role_and_fingerprint_never_the_token(
    capsys: pytest.CaptureFixture[str],
) -> None:
    tokens = {
        'ben-laptop-token': {'member': 'ben', 'role': 'member'},
        'ann-old-token': {'member': 'ann', 'role': 'owner'},
        'ben-desktop-token': {'member': 'ben', 'role': 'member'},
    }
    code, out, err = run(capsys, 'list', tokens=tokens)

    assert (code, err) == (0, '')
    bens = sorted(fingerprint(token) for token in ('ben-laptop-token', 'ben-desktop-token'))
    assert out == (
        'member  role    fingerprint\n'
        f'ann     owner   {fingerprint("ann-old-token")}\n'
        f'ben     member  {bens[0]}\n'
        f'ben     member  {bens[1]}\n'
    )
    assert 'token' not in out


def test_list_shows_the_same_fingerprint_for_a_token_kept_as_its_hash(capsys: pytest.CaptureFixture[str]) -> None:
    tokens = {**ANNS_KEPT, 'ben-laptop-token': {'member': 'ben', 'role': 'member'}}

    assert run(capsys, 'list', tokens=tokens) == (
        0,
        'member  role    fingerprint\n'
        f'ann     owner   {fingerprint("ann-old-token")}\n'
        f'ben     member  {fingerprint("ben-laptop-token")}\n',
        '',
    )


def test_list_with_no_tokens_says_so(capsys: pytest.CaptureFixture[str]) -> None:
    for tokens in (None, {}):
        assert run(capsys, 'list', tokens=tokens) == (0, f'No personal tokens: {SETTING} is empty.\n', '')


# --- remove ---------------------------------------------------------------------------------


def test_remove_prints_the_setting_without_any_of_that_members_tokens(capsys: pytest.CaptureFixture[str]) -> None:
    tokens = {
        **ANNS,
        'ben-laptop-token': {'member': 'ben', 'role': 'member'},
        'ben-desktop-token': {'member': 'ben', 'role': 'member'},
    }
    code, out, err = run(capsys, 'remove', 'ben', tokens=tokens)

    assert (code, err) == (0, '')
    assert out == (
        'Removed 2 personal tokens of ben.\n'
        '\n'
        'Put this line in .env.local in place of the one there, then restart the service:\n'
        '\n'
        f"{SETTING}='{json.dumps(ANNS_KEPT)}'\n"
    )


def test_removing_the_last_token_prints_an_empty_setting(capsys: pytest.CaptureFixture[str]) -> None:
    _, out, _ = run(capsys, 'remove', 'ann', tokens=ANNS)

    assert out.startswith('Removed 1 personal token of ann.\n')
    assert setting_from(out) == {}


def test_remove_says_so_when_the_member_has_no_token(capsys: pytest.CaptureFixture[str]) -> None:
    assert run(capsys, 'remove', 'ben', tokens=ANNS) == (1, '', 'ben has no personal token. Nothing was changed.\n')


# --- hash ---------------------------------------------------------------------------------


def test_hash_prints_the_setting_with_each_token_kept_as_its_hash(capsys: pytest.CaptureFixture[str]) -> None:
    tokens = {**ANNS, hashed('ben-laptop-token'): {'member': 'ben', 'role': 'member'}}

    assert run(capsys, 'hash', tokens=tokens) == (
        0,
        'Each personal token is now kept as its hash only; the tokens themselves keep working.\n'
        '\n'
        'Put this line in .env.local in place of the one there, then restart the service:\n'
        '\n'
        f"{SETTING}='{json.dumps({**ANNS_KEPT, hashed('ben-laptop-token'): {'member': 'ben', 'role': 'member'}})}'\n",
        '',
    )


def test_hash_with_no_tokens_says_so(capsys: pytest.CaptureFixture[str]) -> None:
    assert run(capsys, 'hash') == (0, f'No personal tokens: {SETTING} is empty.\n', '')


# --- a setting that cannot be read ----------------------------------------------------------


@pytest.mark.parametrize('command', [['list'], ['new', 'ben', 'member'], ['remove', 'ben'], ['hash']])
def test_a_setting_that_cannot_be_read_is_said_plainly_and_nothing_is_printed(
    capsys: pytest.CaptureFixture[str], command: list[str]
) -> None:
    code, out, err = run(capsys, *command, tokens={'a-token': {'member': 'ann'}})

    assert (code, out) == (1, '')
    assert err == f'{SETTING} must map each token to {{"member": ..., "role": ...}}\n'


def test_a_setting_that_is_not_json_is_said_plainly(capsys: pytest.CaptureFixture[str]) -> None:
    code = main(['list'], {SETTING: '{"a-token": '})

    assert (code, *capsys.readouterr()) == (
        1,
        '',
        f'{SETTING} is not JSON. Put back the line this command printed last.\n',
    )


def test_main_reads_the_services_own_environment_when_given_none(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(SETTING, json.dumps(ANNS))

    assert main(['list']) == 0
    assert 'ann     owner' in capsys.readouterr().out


# --- help -----------------------------------------------------------------------------------


def helped(capsys: pytest.CaptureFixture[str], *argv: str) -> str:
    with pytest.raises(SystemExit) as stopped:
        main(list(argv), {})
    assert stopped.value.code == 0
    # Spaces collapsed: how wide argparse sets its columns depends on the terminal.
    return ' '.join(capsys.readouterr().out.split())


def test_help_names_the_command_and_what_each_part_does(capsys: pytest.CaptureFixture[str]) -> None:
    out = helped(capsys, '--help')

    assert out.startswith(
        'usage: python -m marcel_kit.tokens [-h] {new,list,remove,hash} ... Personal tokens for Claude '
    )
    assert ' new make a token for a member; it is shown this once ' in out
    assert ' list who has a token, with a fingerprint of each ' in out
    assert " remove take away all of a member's tokens " in out
    assert ' hash keep each token in the setting as its hash only, so the file holds none of them' in out


def test_help_for_new_says_which_member_id_and_which_roles(capsys: pytest.CaptureFixture[str]) -> None:
    out = helped(capsys, 'new', '--help')

    assert out.startswith('usage: python -m marcel_kit.tokens new [-h] member {owner,parent,member,child} ')
    assert ' member the member id, as `members list` shows it ' in out


def test_help_for_remove_names_the_member(capsys: pytest.CaptureFixture[str]) -> None:
    assert helped(capsys, 'remove', '--help').startswith('usage: python -m marcel_kit.tokens remove [-h] member ')


def test_without_a_command_it_says_one_is_needed(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as stopped:
        main([], {SETTING: json.dumps(ANNS)})

    assert stopped.value.code == 2
    out, err = capsys.readouterr()
    assert out == ''
    assert err.endswith('error: the following arguments are required: command\n')


# --- as a command ---------------------------------------------------------------------------


def test_it_runs_as_a_command_in_the_services_environment(tmp_path: Path) -> None:
    environ = {**os.environ, SETTING: json.dumps(ANNS)}
    done = subprocess.run(
        [sys.executable, '-m', 'marcel_kit.tokens', 'list'],
        capture_output=True,
        text=True,
        env=environ,
        cwd=tmp_path,
        check=False,
    )

    assert (done.returncode, done.stderr) == (0, '')
    assert done.stdout == f'member  role    fingerprint\nann     owner   {fingerprint("ann-old-token")}\n'


def test_as_a_command_it_ends_with_the_answers_exit_code(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(SETTING, json.dumps(ANNS))
    monkeypatch.setattr(sys, 'argv', ['marcel_kit.tokens', 'remove', 'ben'])
    # Run afresh, as `python -m` does, not on top of the copy this test file imported.
    monkeypatch.delitem(sys.modules, 'marcel_kit.tokens')

    with pytest.raises(SystemExit) as ended:
        runpy.run_module('marcel_kit.tokens', run_name='__main__')

    assert ended.value.code == 1
    assert capsys.readouterr().err == 'ben has no personal token. Nothing was changed.\n'
