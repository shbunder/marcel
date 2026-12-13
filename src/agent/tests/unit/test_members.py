"""The owner's command for adding a family member."""

import getpass
import inspect
from pathlib import Path

import pytest

from marcel_agent.family import FamilyFile
from marcel_agent.members import main, pairing_link


@pytest.fixture
def data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv('MARCEL_DATA_DIR', str(tmp_path))
    monkeypatch.setenv('MARCEL_PUBLIC_URL', 'https://marcel.example.org')
    return tmp_path


def asked(answers: list[str]):
    """Stands in for the hidden prompt, and remembers what was asked."""

    def ask(question: str) -> str:
        answers.append(question)
        return 'the-gateway-token'

    return ask


def test_the_command_adds_the_member_and_shows_a_link_that_pairs_their_phone(
    data_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    questions: list[str] = []

    main(['add', 'Cas'], ask=asked(questions))

    shown = capsys.readouterr().out.splitlines()
    assert shown[0] == 'Added Cas as the owner.'
    assert shown[1] == 'Pairing link for their phone. It works once, and for 24 hours:'
    link = shown[2].strip()
    assert link.startswith('https://marcel.example.org/pair#')
    assert shown[3] == 'Open the Marcel app on that phone and scan or paste it.'
    assert len(shown) == 4

    # Exact name: the Mac's file system ignores letter case, the server's does not.
    assert sorted(kept.name for kept in data_dir.iterdir()) == ['family.json', 'family.json.lock']
    paired = FamilyFile(data_dir / 'family.json').pair(link.partition('#')[2])
    assert paired is not None
    assert (paired[0].name, paired[0].role, paired[0].connections_token) == ('Cas', 'owner', 'the-gateway-token')
    assert questions == ['Connections token for Cas (what you type stays hidden): ']


def test_what_the_owner_types_for_the_connections_token_is_not_shown() -> None:
    # The command is always run without `ask` outside the tests, so this is what it uses.
    assert inspect.signature(main).parameters['ask'].default is getpass.getpass


def test_the_command_takes_a_role_a_daily_limit_and_an_id(data_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    main(['add', 'Ann'], ask=asked([]))

    main(['add', 'Dee de Vos', '--role', 'parent', '--daily-budget', '3.50', '--id', 'dee'], ask=asked([]))

    assert 'Added Dee de Vos as a parent.' in capsys.readouterr().out
    [_, dee] = FamilyFile(data_dir / 'family.json').members()
    assert (dee.id, dee.role, str(dee.daily_budget_usd)) == ('dee', 'parent', '3.50')


def test_the_second_member_is_a_plain_member_unless_told_otherwise(
    data_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    main(['add', 'Ann'], ask=asked([]))

    main(['add', 'Ben'], ask=asked([]))

    assert 'Added Ben as a member.' in capsys.readouterr().out


def test_without_the_backends_public_address_no_link_can_be_made_and_nobody_is_added(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv('MARCEL_PUBLIC_URL')

    with pytest.raises(SystemExit) as stopped:
        main(['add', 'Cas'], ask=asked([]))

    assert str(stopped.value) == (
        'Set MARCEL_PUBLIC_URL to the address phones reach Marcel at, for example https://marcel.example.org'
    )
    assert capsys.readouterr().out == ''
    assert FamilyFile(data_dir / 'family.json').members() == ()


def test_a_member_who_cannot_be_added_is_explained_in_one_line(
    data_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    main(['add', 'Cas'], ask=asked([]))

    with pytest.raises(SystemExit) as stopped:
        main(['add', 'cas'], ask=asked([]))

    assert str(stopped.value) == "Not added: there is already a member with the id 'cas'; choose another id"


def test_a_member_needs_a_connections_token(data_dir: Path) -> None:
    with pytest.raises(SystemExit) as stopped:
        main(['add', 'Cas'], ask=lambda _: '  ')

    assert str(stopped.value) == 'Not added: a member needs a connections token'
    assert FamilyFile(data_dir / 'family.json').members() == ()


@pytest.mark.parametrize('address', ['https://marcel.example.org', 'https://marcel.example.org/'])
def test_the_link_is_the_backends_address_with_the_code_kept_out_of_what_servers_log(address: str) -> None:
    # The part after # is never sent to a server, so the code does not end up in an access log.
    assert pairing_link(address, 'the-code') == 'https://marcel.example.org/pair#the-code'


@pytest.mark.parametrize('role', ['owner', 'parent', 'member'])
def test_every_role_can_be_asked_for(data_dir: Path, role: str) -> None:
    main(['add', 'Ann'], ask=asked([]))

    main(['add', 'Second', '--role', role], ask=asked([]))

    assert FamilyFile(data_dir / 'family.json').members()[1].role == role


def test_a_role_that_does_not_exist_is_refused(data_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        main(['add', 'Cas', '--role', 'admin'], ask=asked([]))

    assert "invalid choice: 'admin'" in capsys.readouterr().err
    assert FamilyFile(data_dir / 'family.json').members() == ()


def test_a_daily_limit_that_is_not_an_amount_is_refused_before_anyone_is_added(
    data_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit):
        main(['add', 'Cas', '--daily-budget', 'plenty'], ask=asked([]))

    assert "'plenty' is not an amount" in capsys.readouterr().err
    assert FamilyFile(data_dir / 'family.json').members() == ()


def test_the_only_thing_the_command_does_is_add(data_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        main(['remove', 'Cas'], ask=asked([]))

    assert "cannot 'remove': the one thing this command does is 'add'" in capsys.readouterr().err
    assert FamilyFile(data_dir / 'family.json').members() == ()


@pytest.mark.parametrize('amount', ['-1', 'nan', 'inf', '-0.01'])
def test_a_daily_limit_must_be_an_ordinary_amount_of_zero_or_more(
    data_dir: Path, capsys: pytest.CaptureFixture[str], amount: str
) -> None:
    with pytest.raises(SystemExit):
        main(['add', 'Cas', f'--daily-budget={amount}'], ask=asked([]))

    assert f"'{amount}' is not an amount" in capsys.readouterr().err
    assert FamilyFile(data_dir / 'family.json').members() == ()


def test_a_daily_limit_of_nothing_at_all_is_allowed(data_dir: Path) -> None:
    main(['add', 'Cas', '--daily-budget', '0'], ask=asked([]))

    assert str(FamilyFile(data_dir / 'family.json').members()[0].daily_budget_usd) == '0'


@pytest.mark.parametrize('address', ['marcel.example.org', 'ftp://marcel.example.org', 'https//marcel.example.org'])
def test_an_address_that_would_not_make_a_working_link_is_refused(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch, address: str
) -> None:
    monkeypatch.setenv('MARCEL_PUBLIC_URL', address)

    with pytest.raises(SystemExit) as stopped:
        main(['add', 'Cas'], ask=asked([]))

    assert str(stopped.value) == (
        'Set MARCEL_PUBLIC_URL to the address phones reach Marcel at, for example https://marcel.example.org'
    )
    assert FamilyFile(data_dir / 'family.json').members() == ()


def test_an_address_on_this_machine_is_fine_for_trying_things_out(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv('MARCEL_PUBLIC_URL', 'http://127.0.0.1:7420')

    main(['add', 'Cas'], ask=asked([]))

    assert '  http://127.0.0.1:7420/pair#' in capsys.readouterr().out


def test_a_member_with_no_name_is_refused_in_one_line(data_dir: Path) -> None:
    with pytest.raises(SystemExit) as stopped:
        main(['add', ' ', '--id', 'nameless'], ask=asked([]))

    assert str(stopped.value) == 'Not added: a member needs a name'
