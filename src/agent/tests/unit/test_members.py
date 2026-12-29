"""The owner's command for adding a family member."""

import io
import logging
import os
import re
import sys
from pathlib import Path

import pytest
import zxingcpp

from marcel_agent.family import FamilyFile
from marcel_agent.members import main, pairing_link


@pytest.fixture
def data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv('MARCEL_DATA_DIR', str(tmp_path))
    monkeypatch.setenv('MARCEL_PUBLIC_URL', 'https://marcel.example.org')
    return tmp_path


def test_the_command_adds_the_member_and_shows_a_link_that_pairs_their_phone(
    data_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    main(['add', 'Cas'])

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
    assert (paired[0].name, paired[0].role) == ('Cas', 'owner')


def test_a_second_member_with_the_same_id_is_refused(data_dir: Path) -> None:
    main(['add', 'cas'])

    with pytest.raises(SystemExit) as stopped:
        main(['add', 'Cas'])

    assert str(stopped.value) == "Not added: there is already a member with the id 'cas'; choose another id"


def test_the_command_takes_a_role_a_daily_limit_and_an_id(data_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    main(['add', 'Ann'])

    main(['add', 'Dee de Vos', '--role', 'parent', '--daily-budget', '3.50', '--id', 'dee'])

    assert 'Added Dee de Vos as a parent.' in capsys.readouterr().out
    [_, dee] = FamilyFile(data_dir / 'family.json').members()
    assert (dee.id, dee.role, str(dee.daily_budget_usd)) == ('dee', 'parent', '3.50')


def test_the_second_member_is_a_plain_member_unless_told_otherwise(
    data_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    main(['add', 'Ann'])

    main(['add', 'Ben'])

    assert 'Added Ben as a member.' in capsys.readouterr().out


def test_without_the_backends_public_address_no_link_can_be_made_and_nobody_is_added(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv('MARCEL_PUBLIC_URL')

    with pytest.raises(SystemExit) as stopped:
        main(['add', 'Cas'])

    assert str(stopped.value) == (
        'Set MARCEL_PUBLIC_URL to the address phones reach Marcel at, for example https://marcel.example.org'
    )
    assert capsys.readouterr().out == ''
    assert FamilyFile(data_dir / 'family.json').members() == ()


def test_a_member_who_cannot_be_added_is_explained_in_one_line(
    data_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    main(['add', 'Cas'])

    with pytest.raises(SystemExit) as stopped:
        main(['add', 'cas'])

    assert str(stopped.value) == "Not added: there is already a member with the id 'cas'; choose another id"


@pytest.mark.parametrize('address', ['https://marcel.example.org', 'https://marcel.example.org/'])
def test_the_link_is_the_backends_address_with_the_code_kept_out_of_what_servers_log(address: str) -> None:
    # The part after # is never sent to a server, so the code does not end up in an access log.
    assert pairing_link(address, 'the-code') == 'https://marcel.example.org/pair#the-code'


@pytest.mark.parametrize('role', ['owner', 'parent', 'member'])
def test_every_role_can_be_asked_for(data_dir: Path, role: str) -> None:
    main(['add', 'Ann'])

    main(['add', 'Second', '--role', role])

    assert FamilyFile(data_dir / 'family.json').members()[1].role == role


def test_a_role_that_does_not_exist_is_refused(data_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        main(['add', 'Cas', '--role', 'admin'])

    assert "invalid choice: 'admin'" in capsys.readouterr().err
    assert FamilyFile(data_dir / 'family.json').members() == ()


def test_a_daily_limit_that_is_not_an_amount_is_refused_before_anyone_is_added(
    data_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit):
        main(['add', 'Cas', '--daily-budget', 'plenty'])

    assert "'plenty' is not an amount" in capsys.readouterr().err
    assert FamilyFile(data_dir / 'family.json').members() == ()


def test_the_command_does_six_things_and_no_others(data_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        main(['rename', 'Cas'])

    assert "cannot 'rename': use add, list, change, another-phone, relink or remove" in capsys.readouterr().err
    assert FamilyFile(data_dir / 'family.json').members() == ()


@pytest.mark.parametrize('amount', ['-1', 'nan', 'inf', '-0.01'])
def test_a_daily_limit_must_be_an_ordinary_amount_of_zero_or_more(
    data_dir: Path, capsys: pytest.CaptureFixture[str], amount: str
) -> None:
    with pytest.raises(SystemExit):
        main(['add', 'Cas', f'--daily-budget={amount}'])

    assert f"'{amount}' is not an amount" in capsys.readouterr().err
    assert FamilyFile(data_dir / 'family.json').members() == ()


def test_a_daily_limit_of_nothing_at_all_is_allowed(data_dir: Path) -> None:
    main(['add', 'Cas', '--daily-budget', '0'])

    assert str(FamilyFile(data_dir / 'family.json').members()[0].daily_budget_usd) == '0'


@pytest.mark.parametrize('address', ['marcel.example.org', 'ftp://marcel.example.org', 'https//marcel.example.org'])
def test_an_address_that_would_not_make_a_working_link_is_refused(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch, address: str
) -> None:
    monkeypatch.setenv('MARCEL_PUBLIC_URL', address)

    with pytest.raises(SystemExit) as stopped:
        main(['add', 'Cas'])

    assert str(stopped.value) == (
        'Set MARCEL_PUBLIC_URL to the address phones reach Marcel at, for example https://marcel.example.org'
    )
    assert FamilyFile(data_dir / 'family.json').members() == ()


def test_an_address_on_this_machine_is_fine_for_trying_things_out(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv('MARCEL_PUBLIC_URL', 'http://127.0.0.1:7420')

    main(['add', 'Cas'])

    assert '  http://127.0.0.1:7420/pair#' in capsys.readouterr().out


def test_a_member_with_no_name_is_refused_in_one_line(data_dir: Path) -> None:
    with pytest.raises(SystemExit) as stopped:
        main(['add', ' ', '--id', 'nameless'])

    assert str(stopped.value) == 'Not added: a member needs a name'


def _link_shown(capsys: pytest.CaptureFixture[str]) -> str:
    [link] = [line.strip() for line in capsys.readouterr().out.splitlines() if '/pair#' in line]
    return link.partition('#')[2]


def test_a_new_link_for_a_lost_phone(data_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    family = FamilyFile(data_dir / 'family.json')
    main(['add', 'Cas'])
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


def test_a_link_for_one_more_phone_leaves_the_members_phone_on(
    data_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    family = FamilyFile(data_dir / 'family.json')
    main(['add', 'Cas'])
    phone = family.pair(_link_shown(capsys))
    assert phone is not None

    main(['another-phone', 'cas'])

    shown = capsys.readouterr().out.splitlines()
    assert shown[0] == 'One more phone for Cas; what is paired stays so (phone 1 paired).'
    assert shown[1] == 'Pairing link for that phone. It works once, and for 24 hours:'
    assert shown[2].startswith('  https://marcel.example.org/pair#')
    assert len(shown) == 4
    ipad = family.pair(shown[2].partition('#')[2])
    assert ipad is not None
    assert family.authenticate(phone[1]) is not None
    assert family.authenticate(ipad[1]) is not None

    main(['list'])
    assert capsys.readouterr().out == 'cas: Cas, owner, no daily limit, phones 1, 2 paired, assistant Marcel (plain)\n'


def test_the_lost_phone_alone_is_cut_off_when_it_is_named(data_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    family = FamilyFile(data_dir / 'family.json')
    main(['add', 'Cas'])
    phone = family.pair(_link_shown(capsys))
    main(['another-phone', 'cas'])
    lost = family.pair(_link_shown(capsys))
    assert phone is not None and lost is not None

    main(['relink', 'cas', '--phone', '2'])

    shown = capsys.readouterr().out.splitlines()
    assert shown[0] == "Cas's phone 2 is cut off; phone 1 paired."
    assert shown[1] == 'Pairing link for their next phone. It works once, and for 24 hours:'
    assert family.authenticate(lost[1]) is None
    assert family.authenticate(phone[1]) is not None

    main(['list'])
    assert 'phone 1 paired, waiting for one more' in capsys.readouterr().out


def test_a_member_whose_only_phone_is_cut_off_by_its_number_has_none_left(
    data_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    main(['add', 'Cas'])
    assert FamilyFile(data_dir / 'family.json').pair(_link_shown(capsys)) is not None

    main(['relink', 'cas', '--phone', '1'])

    assert capsys.readouterr().out.splitlines()[0] == "Cas's phone 1 is cut off; no phone paired."


def test_every_phone_of_the_member_is_cut_off_when_none_is_named(
    data_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    family = FamilyFile(data_dir / 'family.json')
    main(['add', 'Cas'])
    phones = [family.pair(_link_shown(capsys))]
    main(['another-phone', 'cas'])
    phones.append(family.pair(_link_shown(capsys)))

    main(['relink', 'cas'])

    assert capsys.readouterr().out.splitlines()[0] == "Cas's phones are cut off."
    assert [family.authenticate(found[1]) for found in phones if found is not None] == [None, None]


def test_a_phone_the_member_does_not_have_is_not_cut_off(data_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    main(['add', 'Cas'])
    capsys.readouterr()

    with pytest.raises(SystemExit) as stopped:
        main(['relink', 'cas', '--phone', '3'])

    assert str(stopped.value) == "No new link: Cas has no paired phone '3'; members list shows their phones"


@pytest.mark.parametrize('action', ['add', 'another-phone', 'change', 'remove'])
def test_a_phone_is_named_only_to_cut_it_off(data_dir: Path, capsys: pytest.CaptureFixture[str], action: str) -> None:
    main(['add', 'Cas'])

    with pytest.raises(SystemExit):
        main([action, 'cas', '--phone', '1', '--web', 'off'])

    refusal = ' error: --phone names the one phone relink cuts off; it goes with relink only\n'
    assert capsys.readouterr().err.endswith(refusal)


def test_removing_a_member(data_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    main(['add', 'Ann'])
    main(['add', 'Cas'])
    capsys.readouterr()

    main(['remove', 'cas'])

    assert capsys.readouterr().out.splitlines() == [
        'Removed Cas. Their phone is cut off.',
        'Their conversation and what Marcel remembers about them are still on the server.',
    ]
    assert [member.id for member in FamilyFile(data_dir / 'family.json').members()] == ['ann']


def test_someone_who_left_nothing_on_the_server_cannot_come_back(data_dir: Path) -> None:
    main(['add', 'Ann'])

    with pytest.raises(SystemExit) as stopped:
        main(['add', 'Ben', '--same-person'])

    assert str(stopped.value) == (
        "Not added: nothing of an earlier member with the id 'ben' is on the server; "
        'give the id they had with --id, or leave out --same-person'
    )
    assert [member.id for member in FamilyFile(data_dir / 'family.json').members()] == ['ann']


def test_someone_who_is_still_in_the_family_is_not_added_as_coming_back(data_dir: Path) -> None:
    main(['add', 'Ann'])
    (data_dir / 'members/ann').mkdir(parents=True)

    with pytest.raises(SystemExit) as stopped:
        main(['add', 'Ann', '--same-person'])

    assert str(stopped.value) == "Not added: there is already a member with the id 'ann'; choose another id"


def test_listing_the_family(data_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    family = FamilyFile(data_dir / 'family.json')
    main(['add', 'Ann'])
    family.pair(_link_shown(capsys))
    main(['add', 'Dee de Vos', '--role', 'parent', '--daily-budget', '3.50', '--id', 'dee'])
    capsys.readouterr()

    main(['list'])

    assert capsys.readouterr().out.splitlines() == [
        'ann: Ann, owner, no daily limit, phone 1 paired, assistant Marcel (plain)',
        'dee: Dee de Vos, parent, $3.50 a day, waiting for their phone, assistant Marcel (plain)',
    ]


def test_an_empty_family_is_listed_as_such(data_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    main(['list'])

    assert capsys.readouterr().out == 'Nobody yet. Add the first member: python -m marcel_agent.members add "<name>"\n'


@pytest.mark.parametrize(
    ('action', 'refusal'),
    [
        ('relink', "No new link: there is no member with the id 'nobody'"),
        ('another-phone', "No new link: there is no member with the id 'nobody'"),
        ('remove', "Not removed: there is no member with the id 'nobody'"),
    ],
)
def test_someone_who_is_not_in_the_family_is_explained_in_one_line(data_dir: Path, action: str, refusal: str) -> None:
    main(['add', 'Ann'])

    with pytest.raises(SystemExit) as stopped:
        main([action, 'nobody'])

    assert str(stopped.value) == refusal


def test_the_only_owner_is_not_removed(data_dir: Path) -> None:
    main(['add', 'Ann'])

    with pytest.raises(SystemExit) as stopped:
        main(['remove', 'ann'])

    assert str(stopped.value) == 'Not removed: Ann is the only owner, and a family needs one'


@pytest.mark.parametrize('action', ['add', 'change', 'another-phone', 'relink', 'remove'])
def test_the_command_must_be_told_who(data_dir: Path, capsys: pytest.CaptureFixture[str], action: str) -> None:
    with pytest.raises(SystemExit):
        main([action])

    assert f'say who: {action} <name or id>' in capsys.readouterr().err


def test_listing_and_removing_need_no_public_address(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    main(['add', 'Ann'])
    main(['add', 'Cas'])
    monkeypatch.delenv('MARCEL_PUBLIC_URL')

    main(['remove', 'cas'])
    main(['list'])

    assert 'ann: Ann, owner' in capsys.readouterr().out


def test_a_new_link_needs_the_public_address_and_cuts_nobody_off_without_it(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    family = FamilyFile(data_dir / 'family.json')
    main(['add', 'Cas'])
    paired = family.pair(_link_shown(capsys))
    assert paired is not None
    monkeypatch.delenv('MARCEL_PUBLIC_URL')

    with pytest.raises(SystemExit) as stopped:
        main(['relink', 'cas'])

    assert str(stopped.value).startswith('Set MARCEL_PUBLIC_URL to the address phones reach Marcel at')
    assert family.authenticate(paired[1]) is not None, 'the phone was cut off although no link could be made'


def test_changing_a_members_role_and_limit(data_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    main(['add', 'Ann'])
    main(['add', 'Ben', '--daily-budget', '2'])
    capsys.readouterr()

    main(['change', 'ben', '--role', 'parent', '--daily-budget', '4.50'])

    assert capsys.readouterr().out == 'Ben is now a parent, $4.50 a day, assistant Marcel (plain).\n'
    ben = FamilyFile(data_dir / 'family.json').members()[1]
    assert (ben.role, str(ben.daily_budget_usd)) == ('parent', '4.50')


def test_taking_a_limit_away(data_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    main(['add', 'Ann', '--daily-budget', '2'])
    capsys.readouterr()

    main(['change', 'ann', '--no-daily-limit'])

    assert capsys.readouterr().out == 'Ann is now the owner, no daily limit, assistant Marcel (plain).\n'


def test_a_change_must_say_what_changes(data_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    main(['add', 'Ann'])

    with pytest.raises(SystemExit):
        main(['change', 'ann'])

    assert capsys.readouterr().err.endswith(
        ': error: say what changes: --role, --daily-budget, --no-daily-limit, --web, --assistant-name or --tone\n'
    )


def test_a_limit_and_no_limit_at_once_is_refused(data_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    main(['add', 'Ann'])

    with pytest.raises(SystemExit):
        main(['change', 'ann', '--daily-budget', '2', '--no-daily-limit'])

    assert capsys.readouterr().err.endswith(': error: a daily limit, or no daily limit: not both\n')
    assert FamilyFile(data_dir / 'family.json').members()[0].daily_budget_usd is None


def test_a_change_that_cannot_be_made_is_explained_in_one_line(data_dir: Path) -> None:
    main(['add', 'Ann'])

    with pytest.raises(SystemExit) as stopped:
        main(['change', 'ann', '--role', 'member'])

    assert str(stopped.value) == 'Not changed: Ann is the only owner, and a family needs one'


def test_changing_needs_no_public_address(data_dir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    main(['add', 'Ann'])
    monkeypatch.delenv('MARCEL_PUBLIC_URL')

    main(['change', 'ann', '--daily-budget', '1'])

    assert str(FamilyFile(data_dir / 'family.json').members()[0].daily_budget_usd) == '1'


def test_the_command_takes_the_name_and_tone_of_the_members_assistant(
    data_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    main(['add', 'Ann', '--assistant-name', 'Juno', '--tone', 'warm'])
    capsys.readouterr()

    main(['list'])

    assert (
        capsys.readouterr().out == 'ann: Ann, owner, no daily limit, waiting for their phone, assistant Juno (warm)\n'
    )


def test_renaming_a_members_assistant(data_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    main(['add', 'Ann', '--daily-budget', '2'])
    capsys.readouterr()

    main(['change', 'ann', '--assistant-name', 'Juno'])
    main(['change', 'ann', '--tone', 'playful'])

    assert capsys.readouterr().out.splitlines() == [
        'Ann is now the owner, $2 a day, assistant Juno (plain).',
        'Ann is now the owner, $2 a day, assistant Juno (playful).',
    ]


@pytest.mark.parametrize('tone', ['plain', 'warm', 'playful'])
def test_every_tone_can_be_asked_for(data_dir: Path, tone: str) -> None:
    main(['add', 'Ann', '--tone', tone])

    assert FamilyFile(data_dir / 'family.json').members()[0].assistant.tone == tone


def test_a_tone_that_does_not_exist_is_refused(data_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        main(['add', 'Ann', '--tone', 'grumpy'])

    assert "invalid choice: 'grumpy'" in capsys.readouterr().err
    assert FamilyFile(data_dir / 'family.json').members() == ()


def test_an_assistants_name_that_breaks_the_rules_is_explained_in_one_line(data_dir: Path) -> None:
    with pytest.raises(SystemExit) as not_added:
        main(['add', 'Ann', '--assistant-name', 'x' * 31])
    main(['add', 'Ann'])
    with pytest.raises(SystemExit) as not_changed:
        main(['change', 'ann', '--assistant-name', ' '])

    assert str(not_added.value) == "Not added: an assistant's name is at most 30 characters"
    assert str(not_changed.value) == 'Not changed: an assistant needs a name'


def test_an_empty_assistants_name_counts_as_a_change_to_refuse_not_as_no_change(data_dir: Path) -> None:
    main(['add', 'Ann'])

    with pytest.raises(SystemExit) as stopped:
        main(['change', 'ann', '--assistant-name', ''])

    assert str(stopped.value) == 'Not changed: an assistant needs a name'


class Terminal(io.TextIOWrapper):
    """Stands in for the owner's terminal, and draws what is printed as the pixels a camera sees."""

    def __init__(self, encoding: str = 'utf-8') -> None:
        self._kept = io.BytesIO()
        super().__init__(self._kept, encoding=encoding, newline='')

    def isatty(self) -> bool:
        return True

    def lines(self) -> list[str]:
        self.flush()
        return self._kept.getvalue().decode(self.encoding).splitlines()

    def picture(self, text: int, background: int) -> list[list[int]]:
        """Rows of grey values, two rows for each line and one column for each character, with the
        terminal's own colours wherever the printed text sets none."""
        rows: list[list[int]] = []
        colours = [text, background]
        for line in self.lines():
            top: list[int] = []
            bottom: list[int] = []
            for style, character in re.findall(r'\x1b\[([\d;]*)m|(.)', line):
                if not character:
                    colours = _after(style, colours, [text, background])
                    continue
                ink, paper = colours
                # Any other character is text: half covered, so the camera sees something there.
                upper, lower = {' ': (paper, paper), '▀': (ink, paper), '▄': (paper, ink), '█': (ink, ink)}.get(
                    character, (ink, paper)
                )
                top.append(upper)
                bottom.append(lower)
            rows += [top, bottom]
        width = max(len(row) for row in rows) + 8
        return [row + [background] * (width - len(row)) for row in rows]


def _after(style: str, colours: list[int], own: list[int]) -> list[int]:
    """The text and background colour after one colour command; an unknown command fails the test."""
    known = {'0': own, '38;5;16;48;5;231': [0, 255]}
    assert style in known, f'a colour command this terminal does not know: {style!r}'
    return known[style]


def _read_back(picture: list[list[int]]) -> list[str]:
    """What a separate QR reader makes of the picture. Light on dark does not count: not every camera reads it."""
    size = 6
    pixels = b''.join(bytes(grey for grey in row for _ in range(size)) * size for row in picture)
    image = memoryview(pixels).cast('B', shape=[len(picture) * size, len(picture[0]) * size])
    return [
        found.text
        for found in zxingcpp.read_barcodes(
            image, zxingcpp.BarcodeFormats(zxingcpp.BarcodeFormat.QRCode), try_invert=False
        )
    ]


def _in_a_terminal(monkeypatch: pytest.MonkeyPatch, terminal: Terminal, columns: int = 80) -> Terminal:
    # Called in the test, not as a fixture: pytest puts its own output back in between.
    monkeypatch.setenv('TERM', 'xterm')
    # The width comes from the terminal itself: shells do not pass COLUMNS on to programs.
    monkeypatch.delenv('COLUMNS', raising=False)
    monkeypatch.setattr(os, 'get_terminal_size', lambda _: os.terminal_size((columns, 24)))
    monkeypatch.setattr(sys, 'stdout', terminal)
    return terminal


def _run(action: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """Only what this action prints reaches the terminal: for `relink`, the member is added out of sight."""
    if action == 'relink':
        with monkeypatch.context() as out_of_sight:
            out_of_sight.setattr(sys, 'stdout', io.StringIO())
            main(['add', 'Cas'])
        main(['relink', 'cas'])
    else:
        main(['add', 'Cas'])


DARK = (230, 20)
LIGHT = (20, 250)


@pytest.mark.parametrize('action', ['add', 'relink'])
@pytest.mark.parametrize('colours', [DARK, LIGHT], ids=['dark', 'light'])
def test_the_link_can_be_scanned_from_the_terminal(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch, action: str, colours: tuple[int, int]
) -> None:
    terminal = _in_a_terminal(monkeypatch, Terminal())
    _run(action, monkeypatch)

    shown = terminal.lines()
    assert shown[2].startswith('  https://marcel.example.org/pair#'), 'the link stays on its own line, for copying'
    assert _read_back(terminal.picture(*colours)) == [shown[2].strip()]
    assert shown[-1] == 'Open the Marcel app on that phone and scan or paste it.'
    assert sorted(kept.name for kept in data_dir.iterdir()) == ['family.json', 'family.json.lock'], 'no picture is kept'


def test_the_link_goes_to_the_terminal_and_nowhere_else(
    data_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.NOTSET)
    _in_a_terminal(monkeypatch, Terminal())

    main(['add', 'Cas'])

    assert caplog.records == []
    assert capsys.readouterr() == ('', '')


def test_the_code_has_the_empty_border_a_camera_needs_and_leaves_the_terminals_colours_alone(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    terminal = _in_a_terminal(monkeypatch, Terminal())
    main(['add', 'Cas'])

    code = terminal.lines()[3:-1]
    assert all(line.startswith('\x1b[38;5;16;48;5;231m') and line.endswith('\x1b[0m') for line in code)
    drawn = [re.sub(r'\x1b\[[\d;]*m', '', line) for line in code]
    assert {len(line) for line in drawn} == {45}
    # Four squares on every side; a line is two squares high.
    assert [line.strip() for line in drawn[:2] + drawn[-2:]] == [''] * 4
    assert all(line[:4] == line[-4:] == ' ' * 4 for line in drawn)
    assert drawn[2][4:11] == '█▀▀▀▀▀█', 'the corner starts right after the border'


def _can_be_scanned(terminal: Terminal) -> bool:
    return _read_back(terminal.picture(*DARK)) == [terminal.lines()[2].strip()]


def _only_the_link(shown: list[str]) -> bool:
    return (
        len(shown) == 4
        and shown[2].startswith('  http')
        and '/pair#' in shown[2]
        and shown[3] == 'Open the Marcel app on that phone and scan or paste it.'
    )


@pytest.mark.parametrize('action', ['add', 'relink'])
def test_piped_into_a_file_or_another_program_only_the_link_is_printed(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch, action: str
) -> None:
    terminal = _in_a_terminal(monkeypatch, Terminal())
    monkeypatch.setattr(terminal, 'isatty', lambda: False)

    _run(action, monkeypatch)

    assert _only_the_link(terminal.lines())


@pytest.mark.parametrize(('columns', 'fits'), [(45, True), (44, False)])
def test_a_code_wider_than_the_terminal_is_left_out(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch, columns: int, fits: bool
) -> None:
    terminal = _in_a_terminal(monkeypatch, Terminal(), columns)

    main(['add', 'Cas'])

    assert _can_be_scanned(terminal) is fits
    assert _only_the_link(terminal.lines()) is not fits


def test_a_link_too_long_for_any_code_is_still_printed(data_dir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv('MARCEL_PUBLIC_URL', f'https://marcel.example.org/{"a" * 3000}')
    terminal = _in_a_terminal(monkeypatch, Terminal(), columns=10_000)

    main(['add', 'Cas'])

    assert _only_the_link(terminal.lines())


# GBK, the older Chinese encoding, has two of the three block characters.
@pytest.mark.parametrize('encoding', ['ascii', 'gbk'])
def test_a_terminal_that_cannot_show_the_characters_gets_only_the_link(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch, encoding: str
) -> None:
    terminal = _in_a_terminal(monkeypatch, Terminal(encoding))

    main(['add', 'Cas'])

    assert _only_the_link(terminal.lines())


def test_a_terminal_without_colours_gets_only_the_link(data_dir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    terminal = _in_a_terminal(monkeypatch, Terminal())
    monkeypatch.setenv('TERM', 'dumb')

    main(['add', 'Cas'])

    assert _only_the_link(terminal.lines())


def test_a_terminal_that_does_not_say_what_it_is_gets_the_code(data_dir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    terminal = _in_a_terminal(monkeypatch, Terminal())
    monkeypatch.delenv('TERM')

    main(['add', 'Cas'])

    assert _can_be_scanned(terminal)


@pytest.mark.parametrize('action', ['add', 'change'])
def test_the_web_is_on_or_off_and_any_other_word_is_refused_and_changes_nothing(
    data_dir: Path, capsys: pytest.CaptureFixture[str], action: str
) -> None:
    main(['add', 'Ann'])
    before = (data_dir / 'family.json').read_bytes()

    with pytest.raises(SystemExit) as refused:
        main([action, 'ann' if action == 'change' else 'Cas', '--web', 'of'])

    assert refused.value.code == 2
    said = capsys.readouterr().err
    assert "argument --web: invalid choice: 'of'" in said
    assert (data_dir / 'family.json').read_bytes() == before


def test_the_web_can_be_switched_off_for_a_member_and_on_again(
    data_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    main(['add', 'Ann'])
    main(['add', 'Cas', '--web', 'off'])
    main(['add', 'Dee', '--web', 'on'])
    assert [member.web for member in FamilyFile(data_dir / 'family.json').members()] == [True, False, True]

    capsys.readouterr()
    main(['list'])
    assert 'cas: Cas, member, no daily limit, web off, waiting for their phone' in capsys.readouterr().out

    # Another change leaves it as it was.
    main(['change', 'cas', '--tone', 'warm'])
    assert capsys.readouterr().out == 'Cas is now a member, no daily limit, web off, assistant Marcel (warm).\n'
    main(['change', 'cas', '--web', 'on'])
    assert capsys.readouterr().out == 'Cas is now a member, no daily limit, assistant Marcel (warm).\n'
    main(['change', 'ann', '--web', 'off'])
    assert [member.web for member in FamilyFile(data_dir / 'family.json').members()] == [False, True, True]
