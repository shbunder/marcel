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


def test_the_command_does_five_things_and_no_others(data_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        main(['rename', 'Cas'], ask=asked([]))

    assert "cannot 'rename': use add, list, change, relink or remove" in capsys.readouterr().err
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


def _link_shown(capsys: pytest.CaptureFixture[str]) -> str:
    [link] = [line.strip() for line in capsys.readouterr().out.splitlines() if '/pair#' in line]
    return link.partition('#')[2]


def test_a_new_link_for_a_lost_phone(data_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    family = FamilyFile(data_dir / 'family.json')
    main(['add', 'Cas'], ask=asked([]))
    lost = family.pair(_link_shown(capsys))
    assert lost is not None

    main(['relink', 'cas'])

    shown = capsys.readouterr().out.splitlines()
    assert shown[0] == "Cas's phone is cut off."
    assert shown[1] == 'Pairing link for their next phone. It works once, and for 24 hours:'
    assert shown[2].startswith('  https://marcel.example.org/pair#')
    assert shown[3] == 'Open the Marcel app on that phone and scan or paste it.'
    assert len(shown) == 4
    assert family.authenticate(lost[1]) is None
    assert family.pair(shown[2].partition('#')[2]) is not None


def test_removing_a_member(data_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    main(['add', 'Ann'], ask=asked([]))
    main(['add', 'Cas'], ask=asked([]))
    capsys.readouterr()

    main(['remove', 'cas'])

    assert capsys.readouterr().out.splitlines() == [
        'Removed Cas. Their phone is cut off.',
        'Their conversation and what Marcel remembers about them are still on the server.',
    ]
    assert [member.id for member in FamilyFile(data_dir / 'family.json').members()] == ['ann']


def test_listing_the_family(data_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    family = FamilyFile(data_dir / 'family.json')
    main(['add', 'Ann'], ask=asked([]))
    family.pair(_link_shown(capsys))
    main(['add', 'Dee de Vos', '--role', 'parent', '--daily-budget', '3.50', '--id', 'dee'], ask=asked([]))
    capsys.readouterr()

    main(['list'])

    assert capsys.readouterr().out.splitlines() == [
        'ann: Ann, owner, no daily limit, phone paired, assistant Marcel (plain)',
        'dee: Dee de Vos, parent, $3.50 a day, waiting for their phone, assistant Marcel (plain)',
    ]


def test_an_empty_family_is_listed_as_such(data_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    main(['list'])

    assert capsys.readouterr().out == 'Nobody yet. Add the first member: python -m marcel_agent.members add "<name>"\n'


@pytest.mark.parametrize(
    ('action', 'refusal'),
    [
        ('relink', "No new link: there is no member with the id 'nobody'"),
        ('remove', "Not removed: there is no member with the id 'nobody'"),
    ],
)
def test_someone_who_is_not_in_the_family_is_explained_in_one_line(data_dir: Path, action: str, refusal: str) -> None:
    main(['add', 'Ann'], ask=asked([]))

    with pytest.raises(SystemExit) as stopped:
        main([action, 'nobody'])

    assert str(stopped.value) == refusal


def test_the_only_owner_is_not_removed(data_dir: Path) -> None:
    main(['add', 'Ann'], ask=asked([]))

    with pytest.raises(SystemExit) as stopped:
        main(['remove', 'ann'])

    assert str(stopped.value) == 'Not removed: Ann is the only owner, and a family needs one'


@pytest.mark.parametrize('action', ['add', 'change', 'relink', 'remove'])
def test_the_command_must_be_told_who(data_dir: Path, capsys: pytest.CaptureFixture[str], action: str) -> None:
    with pytest.raises(SystemExit):
        main([action], ask=asked([]))

    assert f'say who: {action} <name or id>' in capsys.readouterr().err


def test_listing_and_removing_need_no_public_address(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    main(['add', 'Ann'], ask=asked([]))
    main(['add', 'Cas'], ask=asked([]))
    monkeypatch.delenv('MARCEL_PUBLIC_URL')

    main(['remove', 'cas'])
    main(['list'])

    assert 'ann: Ann, owner' in capsys.readouterr().out


def test_a_new_link_needs_the_public_address_and_cuts_nobody_off_without_it(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    family = FamilyFile(data_dir / 'family.json')
    main(['add', 'Cas'], ask=asked([]))
    paired = family.pair(_link_shown(capsys))
    assert paired is not None
    monkeypatch.delenv('MARCEL_PUBLIC_URL')

    with pytest.raises(SystemExit) as stopped:
        main(['relink', 'cas'])

    assert str(stopped.value).startswith('Set MARCEL_PUBLIC_URL to the address phones reach Marcel at')
    assert family.authenticate(paired[1]) is not None, 'the phone was cut off although no link could be made'


def test_changing_a_members_role_and_limit(data_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    main(['add', 'Ann'], ask=asked([]))
    main(['add', 'Ben', '--daily-budget', '2'], ask=asked([]))
    capsys.readouterr()

    main(['change', 'ben', '--role', 'parent', '--daily-budget', '4.50'])

    assert capsys.readouterr().out == 'Ben is now a parent, $4.50 a day, assistant Marcel (plain).\n'
    ben = FamilyFile(data_dir / 'family.json').members()[1]
    assert (ben.role, str(ben.daily_budget_usd)) == ('parent', '4.50')


def test_taking_a_limit_away(data_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    main(['add', 'Ann', '--daily-budget', '2'], ask=asked([]))
    capsys.readouterr()

    main(['change', 'ann', '--no-daily-limit'])

    assert capsys.readouterr().out == 'Ann is now the owner, no daily limit, assistant Marcel (plain).\n'


def test_a_change_must_say_what_changes(data_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    main(['add', 'Ann'], ask=asked([]))

    with pytest.raises(SystemExit):
        main(['change', 'ann'])

    assert capsys.readouterr().err.endswith(
        ': error: say what changes: --role, --daily-budget, --no-daily-limit, --assistant-name or --tone\n'
    )


def test_a_limit_and_no_limit_at_once_is_refused(data_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    main(['add', 'Ann'], ask=asked([]))

    with pytest.raises(SystemExit):
        main(['change', 'ann', '--daily-budget', '2', '--no-daily-limit'])

    assert capsys.readouterr().err.endswith(': error: a daily limit, or no daily limit: not both\n')
    assert FamilyFile(data_dir / 'family.json').members()[0].daily_budget_usd is None


def test_a_change_that_cannot_be_made_is_explained_in_one_line(data_dir: Path) -> None:
    main(['add', 'Ann'], ask=asked([]))

    with pytest.raises(SystemExit) as stopped:
        main(['change', 'ann', '--role', 'member'])

    assert str(stopped.value) == 'Not changed: Ann is the only owner, and a family needs one'


def test_changing_needs_no_public_address(data_dir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    main(['add', 'Ann'], ask=asked([]))
    monkeypatch.delenv('MARCEL_PUBLIC_URL')

    main(['change', 'ann', '--daily-budget', '1'])

    assert str(FamilyFile(data_dir / 'family.json').members()[0].daily_budget_usd) == '1'


def test_the_command_takes_the_name_and_tone_of_the_members_assistant(
    data_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    main(['add', 'Ann', '--assistant-name', 'Juno', '--tone', 'warm'], ask=asked([]))
    capsys.readouterr()

    main(['list'])

    assert (
        capsys.readouterr().out == 'ann: Ann, owner, no daily limit, waiting for their phone, assistant Juno (warm)\n'
    )


def test_renaming_a_members_assistant(data_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    main(['add', 'Ann', '--daily-budget', '2'], ask=asked([]))
    capsys.readouterr()

    main(['change', 'ann', '--assistant-name', 'Juno'])
    main(['change', 'ann', '--tone', 'playful'])

    assert capsys.readouterr().out.splitlines() == [
        'Ann is now the owner, $2 a day, assistant Juno (plain).',
        'Ann is now the owner, $2 a day, assistant Juno (playful).',
    ]


@pytest.mark.parametrize('tone', ['plain', 'warm', 'playful'])
def test_every_tone_can_be_asked_for(data_dir: Path, tone: str) -> None:
    main(['add', 'Ann', '--tone', tone], ask=asked([]))

    assert FamilyFile(data_dir / 'family.json').members()[0].assistant.tone == tone


def test_a_tone_that_does_not_exist_is_refused(data_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        main(['add', 'Ann', '--tone', 'grumpy'], ask=asked([]))

    assert "invalid choice: 'grumpy'" in capsys.readouterr().err
    assert FamilyFile(data_dir / 'family.json').members() == ()


def test_an_assistants_name_that_breaks_the_rules_is_explained_in_one_line(data_dir: Path) -> None:
    with pytest.raises(SystemExit) as not_added:
        main(['add', 'Ann', '--assistant-name', 'x' * 31], ask=asked([]))
    main(['add', 'Ann'], ask=asked([]))
    with pytest.raises(SystemExit) as not_changed:
        main(['change', 'ann', '--assistant-name', ' '])

    assert str(not_added.value) == "Not added: an assistant's name is at most 30 characters"
    assert str(not_changed.value) == 'Not changed: an assistant needs a name'


def test_an_empty_assistants_name_counts_as_a_change_to_refuse_not_as_no_change(data_dir: Path) -> None:
    main(['add', 'Ann'], ask=asked([]))

    with pytest.raises(SystemExit) as stopped:
        main(['change', 'ann', '--assistant-name', ''])

    assert str(stopped.value) == 'Not changed: an assistant needs a name'
