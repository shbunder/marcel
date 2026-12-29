import fcntl
import json
import os
import stat
import tempfile
import threading
from collections.abc import Generator, Mapping, Sequence
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from marcel_agent.family import Assistant, Family, FamilyFile, Member, Phone, hash_token

ANN = Member('ann', 'Ann', 'owner', (Phone('1', hash_token('ann-token')),), None)
BEN = Member('ben', 'Ben', 'member', (Phone('1', hash_token('ben-token')),), Decimal('2.50'))


def test_a_token_is_stored_as_its_sha256() -> None:
    assert hash_token('abc') == 'ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad'


def test_a_member_is_found_by_their_app_token() -> None:
    family = Family([ANN, BEN])

    assert family.authenticate('ann-token') is ANN
    assert family.authenticate('ben-token') is BEN


def test_an_unknown_token_finds_nobody() -> None:
    assert Family([ANN, BEN]).authenticate('someone-else') is None


def test_the_stored_hash_is_not_accepted_as_a_token() -> None:
    assert Family([ANN]).authenticate(ANN.phones[0].token_sha256) is None


@given(st.text())
def test_no_token_gets_into_an_empty_family(token: str) -> None:
    assert Family([]).authenticate(token) is None


@pytest.mark.parametrize('role', ['owner', 'parent', 'member'])
def test_each_role_is_loaded_from_the_file(role: str) -> None:
    [member] = _load([{**_record(), 'role': role}])

    assert member.role == role


def test_a_family_is_loaded_from_a_json_file(tmp_path: Path) -> None:
    path = tmp_path / 'family.json'
    path.write_text(json.dumps([_record(), {**_record(), 'id': 'ben', 'daily_budget_usd': '2.50'}]))

    family = Family.from_file(path)

    assert family.authenticate('ann-token') == Member('ann', 'Ann', 'owner', (Phone('1', hash_token('ann-token')),))
    assert _members(family)[1].daily_budget_usd == Decimal('2.50')


def test_a_family_file_with_an_old_token_field_still_loads_and_the_field_is_dropped_at_the_next_write(
    tmp_path: Path,
) -> None:
    path = tmp_path / 'family.json'
    path.write_text(json.dumps([{**_record(), 'connections_token': 'an-old-value'}]))

    family = Family.from_file(path)
    assert family.authenticate('ann-token') == Member('ann', 'Ann', 'owner', (Phone('1', hash_token('ann-token')),))
    FamilyFile(path).add(name='Cas')

    assert 'connections_token' not in json.loads(path.read_text())[0]


def test_a_family_file_without_an_old_token_field_loads_the_same_way() -> None:
    record = _record()

    [member] = _load([record])

    assert member == Member('ann', 'Ann', 'owner', (Phone('1', hash_token('ann-token')),))


def test_a_missing_budget_means_no_limit() -> None:
    [member] = _load([_record()])

    assert member.daily_budget_usd is None


@pytest.mark.parametrize('key', ['name', 'role'])
def test_a_record_without_a_required_field_is_rejected_by_name(key: str) -> None:
    record = _record()
    del record[key]

    assert _refusal([record]) == f"family.json, member 1 ('ann'): {key!r} is missing"


def test_a_member_without_an_id_is_named_by_their_place_in_the_file() -> None:
    record = _record()
    del record['id']

    assert _refusal([_record(), record]) == "family.json, member 2: 'id' is missing"
    assert _refusal([_record(), {**_record(), 'id': ''}]) == "family.json, member 2: 'id' is missing"


def test_an_empty_field_counts_as_missing() -> None:
    assert (
        _refusal([_record(), {**_record(), 'id': 'ben', 'name': ''}])
        == "family.json, member 2 ('ben'): 'name' is missing"
    )


def test_an_unknown_role_is_rejected() -> None:
    assert _refusal([{**_record(), 'role': 'admin'}]) == (
        "family.json, member 1 ('ann'): unknown role 'admin': use owner, parent or member"
    )


@pytest.mark.parametrize(('limit', 'shown'), [('lots', "'lots'"), ([1], '[1]'), ({}, '{}')])
def test_a_daily_limit_that_is_not_an_amount_is_named(limit: object, shown: str) -> None:
    assert _refusal([{**_record(), 'daily_budget_usd': limit}]) == (
        f"family.json, member 1 ('ann'): the daily limit {shown} is not an amount"
    )


@pytest.mark.parametrize('pairing', [{}, {'code_sha256': 'x', 'expires': 'soon'}, 'yes'])
def test_a_pairing_that_cannot_be_read_is_named(pairing: object) -> None:
    assert _refusal([{**_record(), 'pairing': pairing}]) == "family.json, member 1 ('ann'): its pairing cannot be read"


@pytest.mark.parametrize('record', ['ann', ['ann'], None])
def test_an_entry_that_is_no_member_at_all_is_named_by_its_place(record: object) -> None:
    assert _refusal([_record(), record]) == "family.json, member 2: not a member's record"


def test_a_family_file_that_is_no_list_of_members_says_so() -> None:
    path = Path(tempfile.mkdtemp()) / 'family.json'
    path.write_text('{"id": "ann"}')

    with pytest.raises(ValueError) as refused:
        Family.from_file(path)

    assert str(refused.value) == 'family.json is not a list of members'


def test_a_family_file_that_is_no_json_says_where() -> None:
    path = Path(tempfile.mkdtemp()) / 'family.json'
    path.write_text('[{"id": "ann",}]')

    with pytest.raises(ValueError) as refused:
        Family.from_file(path)

    assert (
        str(refused.value)
        == 'family.json is not JSON: Expecting property name enclosed in double quotes, line 1, column 15'
    )


def _refusal(records: Sequence[object]) -> str:
    with pytest.raises(ValueError) as refused:
        Family.from_file(_file(records))  # type: ignore[arg-type]  # deliberately not records
    return str(refused.value)


def _record() -> dict[str, str | None]:
    return {
        'id': 'ann',
        'name': 'Ann',
        'role': 'owner',
        'token_sha256': hash_token('ann-token'),
    }


def _load(records: Sequence[Mapping[str, object]]) -> list[Member]:
    return _members(Family.from_file(_file(records)))


def _file(records: Sequence[Mapping[str, object]]) -> Path:
    path = Path(tempfile.mkdtemp()) / 'family.json'
    path.write_text(json.dumps(list(records)))
    return path


def _members(family: Family) -> list[Member]:
    return list(family.members)


# ---- a member who has no phone yet ----------------------------------------------------------


def test_a_member_whose_phone_has_not_paired_yet_is_let_in_by_no_token() -> None:
    record = _record()
    del record['token_sha256']
    family = Family.from_file(_file([record]))

    assert family.authenticate('') is None
    assert family.authenticate('ann-token') is None
    assert [member.phones for member in family.members] == [()]


def test_a_member_just_added_has_no_app_token_on_file(tmp_path: Path) -> None:
    path = tmp_path / 'family.json'

    FamilyFile(path).add(name='Cas')

    [record] = json.loads(path.read_text())
    assert (record['token_sha256'], record['phones']) == ('', [])


# ---- the family file: adding a member, pairing a phone --------------------------------------

NOON = datetime(2026, 12, 13, 12, 0, tzinfo=UTC)


class Clock:
    def __init__(self) -> None:
        self.now = NOON

    def __call__(self) -> datetime:
        return self.now


def test_a_backend_with_no_family_file_yet_has_no_members(tmp_path: Path) -> None:
    family = FamilyFile(tmp_path / 'family.json')

    assert family.authenticate('anything') is None
    assert not (tmp_path / 'family.json').exists()


def test_the_first_member_added_is_the_owner_and_the_next_ones_are_members(tmp_path: Path) -> None:
    family = FamilyFile(tmp_path / 'family.json')

    family.add(name='Ann')
    family.add(name='Ben')

    assert [(m.id, m.name, m.role) for m in family.members()] == [('ann', 'Ann', 'owner'), ('ben', 'Ben', 'member')]


def test_a_member_can_be_added_as_a_parent_with_a_daily_limit_and_a_chosen_id(tmp_path: Path) -> None:
    family = FamilyFile(tmp_path / 'family.json')
    family.add(name='Ann')

    family.add(name='Dé Vos', role='parent', daily_budget_usd=Decimal('3.50'), member_id='dee')

    [_, dee] = family.members()
    assert (dee.id, dee.name, dee.role, dee.daily_budget_usd) == ('dee', 'Dé Vos', 'parent', Decimal('3.50'))


@pytest.mark.parametrize(
    ('name', 'member_id'), [('Cas', 'cas'), ('Jan-Willem de Vos', 'jan-willem-de-vos'), (' Zoë ', 'zoë')]
)
def test_a_members_id_is_made_from_their_name(tmp_path: Path, name: str, member_id: str) -> None:
    family = FamilyFile(tmp_path / 'family.json')

    family.add(name=name)

    assert [m.id for m in family.members()] == [member_id]


def test_two_members_cannot_share_an_id(tmp_path: Path) -> None:
    family = FamilyFile(tmp_path / 'family.json')
    family.add(name='Cas')

    with pytest.raises(ValueError, match="there is already a member with the id 'cas'; choose another id"):
        family.add(name='cas')

    assert len(family.members()) == 1


def test_a_name_with_nothing_to_make_an_id_from_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="cannot make an id from the name '!!!'; choose an id"):
        FamilyFile(tmp_path / 'family.json').add(name='!!!')


def test_the_phone_that_brings_the_pairing_code_gets_an_app_token_that_lets_it_in(tmp_path: Path) -> None:
    family = FamilyFile(tmp_path / 'family.json')
    code = family.add(name='Cas')

    paired = family.pair(code)

    assert paired is not None
    member, app_token = paired
    assert member.id == 'cas'
    assert family.authenticate(app_token) == member


def test_a_pairing_code_works_once(tmp_path: Path) -> None:
    family = FamilyFile(tmp_path / 'family.json')
    code = family.add(name='Cas')
    first = family.pair(code)

    assert family.pair(code) is None
    # And the phone that did pair is still let in.
    assert first is not None
    assert family.authenticate(first[1]) is not None


def test_a_code_nobody_was_given_pairs_nothing(tmp_path: Path) -> None:
    family = FamilyFile(tmp_path / 'family.json')
    family.add(name='Cas')

    assert family.pair('not-the-code') is None
    assert family.pair('') is None


def test_what_is_kept_on_file_for_a_code_does_not_pair_a_phone(tmp_path: Path) -> None:
    family = FamilyFile(tmp_path / 'family.json')
    code = family.add(name='Cas')

    assert family.pair(hash_token(code)) is None
    assert family.pair(code) is not None


def test_a_member_waiting_for_their_phone_is_kept_on_file_like_this(tmp_path: Path) -> None:
    """Written out in full, so that a change to how it is kept is a decision and not an accident:
    a family file with someone waiting has to keep working after an update."""
    path = tmp_path / 'family.json'
    code = FamilyFile(path, clock=Clock()).add(name='Cas')

    assert json.loads(path.read_text()) == [
        {
            'id': 'cas',
            'name': 'Cas',
            'role': 'owner',
            'token_sha256': '',
            'phones': [],
            'daily_budget_usd': None,
            'pairing': {'code_sha256': hash_token(code), 'expires': '2026-12-14T12:00:00+00:00'},
            'assistant': {'name': 'Marcel', 'tone': 'plain', 'avatar': None},
            'web': True,
        }
    ]


def test_a_member_kept_on_file_like_that_can_pair(tmp_path: Path) -> None:
    waiting = {'code_sha256': hash_token('the-code'), 'expires': '2026-12-14T12:00:00+00:00'}
    record = {**_record(), 'token_sha256': '', 'pairing': waiting}
    family = FamilyFile(_file([record]), clock=Clock())

    paired = family.pair('the-code')

    assert paired is not None
    assert paired[0].id == 'ann'


@pytest.mark.parametrize('name', ['', '   '])
def test_a_member_needs_a_name_even_when_an_id_is_given(tmp_path: Path, name: str) -> None:
    family = FamilyFile(tmp_path / 'family.json')
    family.add(name='Ann')

    with pytest.raises(ValueError, match='a member needs a name'):
        family.add(name=name, member_id='nameless')

    # The file is as it was, and still readable.
    assert [member.id for member in family.members()] == ['ann']


def test_a_pairing_code_is_good_for_a_day_and_not_a_moment_longer(tmp_path: Path) -> None:
    clock = Clock()
    family = FamilyFile(tmp_path / 'family.json', clock=clock)
    late = family.add(name='Late')
    in_time = family.add(name='In Time')

    clock.now = NOON + timedelta(hours=24)
    assert family.pair(in_time) is not None

    clock.now = NOON + timedelta(hours=24, seconds=1)
    assert family.pair(late) is None


def test_each_phone_gets_its_own_code_and_its_own_token(tmp_path: Path) -> None:
    family = FamilyFile(tmp_path / 'family.json')
    cas_code = family.add(name='Cas')
    dee_code = family.add(name='Dee')

    dee = family.pair(dee_code)
    cas = family.pair(cas_code)

    assert cas is not None and dee is not None
    # Each token lets in the member it was made for, and nobody else.
    assert family.authenticate(cas[1]) == cas[0]
    assert family.authenticate(dee[1]) == dee[0]
    assert cas_code != dee_code
    assert cas[1] != dee[1]
    assert (cas[0].id, dee[0].id) == ('cas', 'dee')
    assert len(cas_code) >= 40 and len(cas[1]) >= 40, 'too short to be safe from guessing'


def test_the_file_never_holds_a_pairing_code_or_an_app_token_as_given(tmp_path: Path) -> None:
    path = tmp_path / 'family.json'
    family = FamilyFile(path)
    code = family.add(name='Cas')
    assert code not in path.read_text()

    paired = family.pair(code)

    assert paired is not None
    assert paired[1] not in path.read_text()
    assert hash_token(paired[1]) in path.read_text()
    assert hash_token(code) not in path.read_text(), 'a used code is forgotten'


@pytest.fixture
def ordinary_permissions() -> Generator[None]:
    """New files open to everyone to read, as on most machines, whatever this machine is set to."""
    before = os.umask(0o022)
    yield
    os.umask(before)


@pytest.mark.usefixtures('ordinary_permissions')
def test_the_file_is_readable_by_its_owner_only(tmp_path: Path) -> None:
    path = tmp_path / 'family.json'

    FamilyFile(path).add(name='Cas')

    assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_a_member_added_by_another_program_is_known_at_once(tmp_path: Path) -> None:
    """The backend keeps running while the owner's command adds someone."""
    path = tmp_path / 'family.json'
    backend = FamilyFile(path)
    assert backend.authenticate('anything') is None

    code = FamilyFile(path).add(name='Cas')
    paired = backend.pair(code)

    assert paired is not None
    assert FamilyFile(path).authenticate(paired[1]) == paired[0]


def test_adding_a_member_keeps_everything_about_the_others(tmp_path: Path) -> None:
    path = _file([{**_record(), 'daily_budget_usd': '2.50'}])
    family = FamilyFile(path)

    family.add(name='Cas')

    ann = family.authenticate('ann-token')
    assert ann == Member('ann', 'Ann', 'owner', (Phone('1', hash_token('ann-token')),), Decimal('2.50'))
    assert [m.role for m in family.members()] == ['owner', 'member']


def test_the_family_file_is_made_in_a_data_folder_that_does_not_exist_yet(tmp_path: Path) -> None:
    path = tmp_path / 'not' / 'there' / 'yet' / 'family.json'

    FamilyFile(path).add(name='Cas')

    assert [m.id for m in FamilyFile(path).members()] == ['cas']


def test_what_an_interrupted_write_left_behind_does_not_stop_the_next_one(tmp_path: Path) -> None:
    path = tmp_path / 'family.json'
    (tmp_path / 'family.json.new').write_text('half a fam')

    FamilyFile(path).add(name='Cas')

    assert [m.id for m in FamilyFile(path).members()] == ['cas']
    assert not (tmp_path / 'family.json.new').exists()


# ---- two changes at the same moment ---------------------------------------------------------


def _while_someone_else_is_changing_the_file(folder: Path, change: threading.Thread) -> bool:
    """Start a change while another program holds the family file. True if the change waited."""
    with open(folder / 'family.json.lock', 'w') as someone_else:
        fcntl.flock(someone_else, fcntl.LOCK_EX)
        change.start()
        change.join(timeout=0.3)
        waited = change.is_alive()
    change.join(timeout=5)
    assert not change.is_alive(), 'the change never went through'
    return waited


def test_adding_a_member_waits_for_a_change_that_is_under_way(tmp_path: Path) -> None:
    """The owner's command and a phone pairing can come at the same moment. One of them
    writing over what the other just wrote would bring a used code back to life."""
    family = FamilyFile(tmp_path / 'family.json')
    family.add(name='Ann')
    adding = threading.Thread(target=lambda: family.add(name='Cas'))

    assert _while_someone_else_is_changing_the_file(tmp_path, adding)
    assert [member.id for member in family.members()] == ['ann', 'cas']


def test_pairing_waits_for_a_change_that_is_under_way(tmp_path: Path) -> None:
    family = FamilyFile(tmp_path / 'family.json')
    code = family.add(name='Ann')
    pairing = threading.Thread(target=lambda: family.pair(code))

    assert _while_someone_else_is_changing_the_file(tmp_path, pairing)
    assert family.pair(code) is None, 'the phone had paired'


def test_a_member_changing_their_assistant_waits_for_a_change_that_is_under_way(tmp_path: Path) -> None:
    family = FamilyFile(tmp_path / 'family.json')
    family.add(name='Ann')
    changing = threading.Thread(target=lambda: family.change_assistant('ann', avatar='frog-00k8-0jeq'))

    assert _while_someone_else_is_changing_the_file(tmp_path, changing)
    assert [member.assistant.avatar for member in family.members()] == ['frog-00k8-0jeq']


# ---- a lost phone, and leaving the family ----------------------------------------------------


def test_a_new_link_cuts_the_old_phone_off_and_pairs_the_next_one(tmp_path: Path) -> None:
    family = FamilyFile(tmp_path / 'family.json')
    family.add(name='Ann')
    lost = family.pair(family.add(name='Cas'))
    assert lost is not None

    code = family.relink('cas')

    assert family.authenticate(lost[1]) is None, 'the lost phone is still let in'
    found = family.pair(code)
    assert found is not None
    assert found[0].id == 'cas'
    assert found[1] != lost[1]
    assert family.authenticate(found[1]) == found[0]
    assert [member.id for member in family.members()] == ['ann', 'cas']


def test_a_member_given_a_new_link_has_no_app_token_on_file(tmp_path: Path) -> None:
    path = tmp_path / 'family.json'
    family = FamilyFile(path)
    paired = family.pair(family.add(name='Cas'))
    assert paired is not None

    family.relink('cas')

    [record] = json.loads(path.read_text())
    assert (record['token_sha256'], record['phones']) == ('', [])
    assert hash_token(paired[1]) not in path.read_text()


def test_a_new_link_replaces_one_that_was_never_used(tmp_path: Path) -> None:
    family = FamilyFile(tmp_path / 'family.json')
    first = family.add(name='Cas')

    second = family.relink('cas')

    assert family.pair(first) is None
    assert family.pair(second) is not None


def test_a_new_link_is_good_for_a_day_from_when_it_was_made(tmp_path: Path) -> None:
    clock = Clock()
    family = FamilyFile(tmp_path / 'family.json', clock=clock)
    family.add(name='Cas')
    clock.now = NOON + timedelta(days=3)

    code = family.relink('cas')

    clock.now = NOON + timedelta(days=4)
    assert family.pair(code) is not None


def test_a_member_who_is_removed_is_let_in_no_longer_and_the_others_still_are(tmp_path: Path) -> None:
    family = FamilyFile(tmp_path / 'family.json')
    ann = family.pair(family.add(name='Ann'))
    cas = family.pair(family.add(name='Cas'))
    assert ann is not None and cas is not None

    removed = family.remove('cas')

    assert removed.name == 'Cas'
    assert family.authenticate(cas[1]) is None
    assert family.authenticate(ann[1]) == ann[0]
    assert [member.id for member in family.members()] == ['ann']


def test_a_member_who_was_removed_cannot_pair_with_a_link_they_still_had(tmp_path: Path) -> None:
    family = FamilyFile(tmp_path / 'family.json')
    family.add(name='Ann')
    code = family.add(name='Cas')

    family.remove('cas')

    assert family.pair(code) is None


def test_the_only_owner_cannot_be_removed(tmp_path: Path) -> None:
    family = FamilyFile(tmp_path / 'family.json')
    family.add(name='Ann')
    family.add(name='Ben')

    with pytest.raises(ValueError, match='Ann is the only owner, and a family needs one'):
        family.remove('ann')

    assert [member.id for member in family.members()] == ['ann', 'ben']


def test_one_of_two_owners_can_be_removed(tmp_path: Path) -> None:
    family = FamilyFile(tmp_path / 'family.json')
    family.add(name='Ann')
    family.add(name='Ben', role='owner')

    family.remove('ann')

    assert [(member.id, member.role) for member in family.members()] == [('ben', 'owner')]


# ---- several phones of one member (MAR-306) ---------------------------------------------------


def _paired(family: FamilyFile, code: str) -> str:
    found = family.pair(code)
    assert found is not None
    return found[1]


def test_a_member_paired_before_phones_were_kept_one_by_one_stays_paired(tmp_path: Path) -> None:
    path = tmp_path / 'family.json'
    path.write_text(json.dumps([_record(), {**_record(), 'id': 'ben', 'token_sha256': hash_token('ben-token')}]))
    family = FamilyFile(path, clock=Clock())

    family.add(name='Cas')
    ipad = _paired(family, family.another_phone('ann'))

    assert [getattr(family.authenticate(token), 'id', None) for token in ['ann-token', ipad, 'ben-token']] == [
        'ann',
        'ann',
        'ben',
    ]
    ann = json.loads(path.read_text())[0]
    assert ann['phones'] == [
        {'id': '1', 'token_sha256': hash_token('ann-token'), 'paired': None},
        {'id': '2', 'token_sha256': hash_token(ipad), 'paired': '2026-12-13T12:00:00+00:00'},
    ]


def test_the_first_phones_token_is_still_written_where_an_older_version_reads_it(tmp_path: Path) -> None:
    path = tmp_path / 'family.json'
    family = FamilyFile(path)
    first = _paired(family, family.add(name='Ann'))
    _paired(family, family.another_phone('ann'))

    assert json.loads(path.read_text())[0]['token_sha256'] == hash_token(first)


def test_pairing_one_more_phone_leaves_the_members_other_phones_on(tmp_path: Path) -> None:
    family = FamilyFile(tmp_path / 'family.json')
    phone = _paired(family, family.add(name='Ann'))

    ipad = _paired(family, family.another_phone('ann'))
    third = _paired(family, family.another_phone('ann'))

    assert len({phone, ipad, third}) == 3
    assert {getattr(family.authenticate(token), 'id', None) for token in (phone, ipad, third)} == {'ann'}
    assert [kept.id for kept in family.members()[0].phones] == ['1', '2', '3']


def test_a_link_for_one_more_phone_works_once_and_replaces_one_not_used(tmp_path: Path) -> None:
    family = FamilyFile(tmp_path / 'family.json')
    _paired(family, family.add(name='Ann'))
    unused = family.another_phone('ann')

    code = family.another_phone('ann')

    assert family.pair(unused) is None
    _paired(family, code)
    assert family.pair(code) is None


def test_the_owners_command_cuts_off_every_phone_of_the_member_and_no_one_elses(tmp_path: Path) -> None:
    family = FamilyFile(tmp_path / 'family.json')
    bens = _paired(family, family.add(name='Ben'))
    cas = [_paired(family, family.add(name='Cas')), _paired(family, family.another_phone('cas'))]

    family.relink('cas')

    assert [family.authenticate(token) for token in cas] == [None, None]
    assert getattr(family.authenticate(bens), 'id', None) == 'ben'


def test_a_lost_phone_named_in_the_owners_command_is_refused_and_the_members_other_phone_is_not(
    tmp_path: Path,
) -> None:
    family = FamilyFile(tmp_path / 'family.json')
    bens = _paired(family, family.add(name='Ben'))
    phone = _paired(family, family.add(name='Cas'))
    lost = _paired(family, family.another_phone('cas'))

    code = family.relink('cas', phone='2')

    assert family.authenticate(lost) is None, 'the lost phone is still let in'
    assert getattr(family.authenticate(phone), 'id', None) == 'cas'
    assert getattr(family.authenticate(bens), 'id', None) == 'ben'
    # Its number is not given again while a phone of hers holds the one before it.
    assert family.pair(code) is not None
    assert [kept.id for kept in family.members()[1].phones] == ['1', '2']


def test_a_phone_the_member_does_not_have_cannot_be_cut_off(tmp_path: Path) -> None:
    family = FamilyFile(tmp_path / 'family.json')
    phone = _paired(family, family.add(name='Cas'))

    with pytest.raises(ValueError, match="Cas has no paired phone '2'"):
        family.relink('cas', phone='2')

    assert getattr(family.authenticate(phone), 'id', None) == 'cas'
    assert family.members()[0].pairing is None


def test_which_phone_sends_a_token_is_known(tmp_path: Path) -> None:
    family = FamilyFile(tmp_path / 'family.json')
    _paired(family, family.add(name='Cas'))
    ipad = _paired(family, family.another_phone('cas'))

    found = Family(family.members()).phone(ipad)

    assert found is not None
    assert (found[0].id, found[1].id, found[1].token_sha256) == ('cas', '2', hash_token(ipad))
    assert family.phones_of('cas') == {phone.token_sha256 for phone in family.members()[0].phones}
    assert family.phones_of('nobody') == frozenset()


@pytest.mark.parametrize(
    'phones',
    [
        'not a list',
        [{'id': '1'}],
        [{'token_sha256': 'x'}],
        [{'id': 'one', 'token_sha256': 'x'}],
        [{'id': 1, 'token_sha256': 'x'}],
        [{'id': '-1', 'token_sha256': 'x'}],
        [{'id': '1', 'token_sha256': 'x', 'paired': 'yesterday'}],
        ['x'],
    ],
)
def test_phones_that_cannot_be_read_are_named(phones: object) -> None:
    assert _refusal([{**_record(), 'phones': phones}]) == "family.json, member 1 ('ann'): its phones cannot be read"


@pytest.mark.parametrize('change', ['relink', 'another_phone', 'remove'])
def test_someone_who_is_not_in_the_family_cannot_be_given_a_link_or_removed(tmp_path: Path, change: str) -> None:
    family = FamilyFile(tmp_path / 'family.json')
    family.add(name='Ann')

    with pytest.raises(ValueError, match="there is no member with the id 'nobody'"):
        getattr(family, change)('nobody')

    assert [member.id for member in family.members()] == ['ann']


# ---- changing a member's role or daily limit ------------------------------------------------


def test_a_members_role_and_daily_limit_can_be_changed(tmp_path: Path) -> None:
    family = FamilyFile(tmp_path / 'family.json')
    family.add(name='Ann')
    ben = family.pair(family.add(name='Ben'))
    assert ben is not None

    changed = family.change('ben', role='parent', daily_budget_usd=Decimal('4.00'))

    assert (changed.role, changed.daily_budget_usd) == ('parent', Decimal('4.00'))
    assert family.authenticate(ben[1]) == changed, 'their phone is still let in'


def test_a_daily_limit_can_be_taken_away(tmp_path: Path) -> None:
    family = FamilyFile(tmp_path / 'family.json')
    family.add(name='Ann', daily_budget_usd=Decimal('2'))

    family.change('ann', no_daily_limit=True)

    assert family.members()[0].daily_budget_usd is None


def test_what_is_not_mentioned_stays_as_it_was(tmp_path: Path) -> None:
    family = FamilyFile(tmp_path / 'family.json')
    family.add(name='Ann')
    family.add(name='Ben', role='parent', daily_budget_usd=Decimal('3'))

    family.change('ben', daily_budget_usd=Decimal('5'))
    family.change('ben', role='member')

    ann, ben = family.members()
    assert (ben.role, ben.daily_budget_usd) == ('member', Decimal('5'))
    assert (ann.id, ann.role, ann.daily_budget_usd) == ('ann', 'owner', None), 'another member was changed too'


def test_the_only_owner_cannot_stop_being_one(tmp_path: Path) -> None:
    family = FamilyFile(tmp_path / 'family.json')
    family.add(name='Ann')

    with pytest.raises(ValueError, match='Ann is the only owner, and a family needs one'):
        family.change('ann', role='parent')

    assert family.members()[0].role == 'owner'


def test_someone_who_is_not_in_the_family_cannot_be_changed(tmp_path: Path) -> None:
    family = FamilyFile(tmp_path / 'family.json')

    with pytest.raises(ValueError, match="there is no member with the id 'nobody'"):
        family.change('nobody', role='parent')


def test_a_daily_limit_can_be_set_to_nothing_at_all(tmp_path: Path) -> None:
    family = FamilyFile(tmp_path / 'family.json')
    family.add(name='Ann', daily_budget_usd=Decimal('3'))

    family.change('ann', daily_budget_usd=Decimal('0'))

    assert family.members()[0].daily_budget_usd == Decimal('0')


# ---- the member's own assistant: its name and tone ------------------------------------------


def test_a_family_file_from_before_assistants_had_names_still_loads_with_marcel_in_a_plain_tone() -> None:
    [member] = _load([_record()])

    assert (member.assistant.name, member.assistant.tone) == ('Marcel', 'plain')


def test_the_assistants_name_and_tone_are_loaded_from_the_file() -> None:
    [member] = _load([{**_record(), 'assistant': {'name': 'Juno', 'tone': 'playful'}}])

    assert (member.assistant.name, member.assistant.tone) == ('Juno', 'playful')


def test_an_unknown_tone_in_the_file_is_rejected() -> None:
    with pytest.raises(ValueError, match="unknown tone 'grumpy': use plain, warm or playful"):
        _load([{**_record(), 'assistant': {'tone': 'grumpy'}}])


def test_an_assistants_name_in_the_file_is_held_to_the_same_rules() -> None:
    with pytest.raises(ValueError, match="an assistant's name is one line"):
        _load([{**_record(), 'assistant': {'name': 'Ju\nno'}}])


def test_a_member_is_added_with_their_assistants_name_and_tone(tmp_path: Path) -> None:
    family = FamilyFile(tmp_path / 'family.json')

    family.add(name='Ann', assistant=Assistant('  Juno ', 'warm'))
    family.add(name='Ben')

    ann, ben = family.members()
    assert (ann.assistant.name, ann.assistant.tone) == ('Juno', 'warm')
    assert (ben.assistant.name, ben.assistant.tone) == ('Marcel', 'plain')


@pytest.mark.parametrize('name', ['J', 'Juno', 'x' * 30, 'Zoë the 2nd 🤖', ' ' + 'x' * 30 + ' '])
def test_an_assistants_name_is_one_to_thirty_characters_on_one_line(tmp_path: Path, name: str) -> None:
    family = FamilyFile(tmp_path / 'family.json')

    family.add(name='Ann', assistant=Assistant(name))

    assert family.members()[0].assistant.name == name.strip()


@pytest.mark.parametrize(
    ('name', 'refusal'),
    [
        ('', 'an assistant needs a name'),
        ('   ', 'an assistant needs a name'),
        ('x' * 31, "an assistant's name is at most 30 characters"),
        ('Ju\nno', "an assistant's name is one line of plain text"),
        ('Ju\rno', "an assistant's name is one line of plain text"),
        ('Ju\tno', "an assistant's name is one line of plain text"),
        ('Ju\u2028no', "an assistant's name is one line of plain text"),
        ('Ju\x00no', "an assistant's name is one line of plain text"),
        # NAME-3c: the name goes into the assistant's instructions, where a tag could pass for the system's.
        ('</system>', "an assistant's name cannot hold < or >"),
        ('Ju<no', "an assistant's name cannot hold < or >"),
        ('Ju>no', "an assistant's name cannot hold < or >"),
    ],
)
def test_an_assistants_name_that_breaks_the_rules_is_refused_and_nobody_is_added(
    tmp_path: Path, name: str, refusal: str
) -> None:
    family = FamilyFile(tmp_path / 'family.json')

    with pytest.raises(ValueError, match=f'^{refusal}$'):
        family.add(name='Ann', assistant=Assistant(name))

    assert family.members() == ()


def test_a_members_assistant_can_be_renamed_and_given_another_tone(tmp_path: Path) -> None:
    family = FamilyFile(tmp_path / 'family.json')
    family.add(name='Ann')
    ben = family.pair(family.add(name='Ben', daily_budget_usd=Decimal('2')))
    assert ben is not None

    family.change('ben', assistant_name=' Juno ')
    changed = family.change('ben', tone='playful')

    assert (changed.assistant.name, changed.assistant.tone) == ('Juno', 'playful')
    assert (changed.role, changed.daily_budget_usd) == ('member', Decimal('2')), 'the rest stays as it was'
    assert family.authenticate(ben[1]) == changed, 'their phone is still let in'
    assert family.members()[0].assistant.name == 'Marcel', 'another member was changed too'


def test_changing_the_role_leaves_the_assistant_as_it_was(tmp_path: Path) -> None:
    family = FamilyFile(tmp_path / 'family.json')
    family.add(name='Ann')
    family.add(name='Ben', assistant=Assistant('Juno', 'warm'))

    changed = family.change('ben', role='parent')

    assert (changed.assistant.name, changed.assistant.tone) == ('Juno', 'warm')


def test_a_rename_that_breaks_the_rules_is_refused_and_changes_nothing(tmp_path: Path) -> None:
    family = FamilyFile(tmp_path / 'family.json')
    family.add(name='Ann', assistant=Assistant('Juno'))

    with pytest.raises(ValueError, match="an assistant's name is at most 30 characters"):
        family.change('ann', assistant_name='x' * 31, tone='warm')

    assert (family.members()[0].assistant.name, family.members()[0].assistant.tone) == ('Juno', 'plain')


def test_the_assistants_name_and_tone_are_kept_on_file_and_read_back(tmp_path: Path) -> None:
    path = tmp_path / 'family.json'
    FamilyFile(path).add(name='Ann', assistant=Assistant('Juno', 'playful'))

    [record] = json.loads(path.read_text())

    assert record['assistant'] == {'name': 'Juno', 'tone': 'playful', 'avatar': None}
    assert FamilyFile(path).members()[0].assistant.tone == 'playful'


def test_an_assistant_with_an_unknown_tone_cannot_be_made() -> None:
    with pytest.raises(ValueError, match="unknown tone 'grumpy': use plain, warm or playful"):
        Assistant('Juno', 'grumpy')  # type: ignore[arg-type]  # what the type checker would refuse, checked at run time too


def test_an_avatar_is_nobodys_until_it_is_chosen_and_is_kept_on_file(tmp_path: Path) -> None:
    path = tmp_path / 'family.json'
    family = FamilyFile(path)
    family.add(name='Ann')
    family.add(name='Ben', assistant=Assistant('Juno', 'warm'))
    assert [member.assistant.avatar for member in family.members()] == [None, None]

    changed = family.change_assistant('ben', avatar='frog-00k8-0jeq')

    assert changed.assistant == Assistant('Juno', 'warm', 'frog-00k8-0jeq'), 'the name and tone stay as they were'
    assert FamilyFile(path).members() == (family.members()[0], changed)
    assert family.members()[0].assistant.avatar is None, 'another member was changed too'


def test_a_chosen_avatar_stays_when_something_else_changes_and_can_be_chosen_again(tmp_path: Path) -> None:
    family = FamilyFile(tmp_path / 'family.json')
    family.add(name='Ann', assistant=Assistant(avatar='frog-00k8-0jeq'))

    assert family.change('ann', assistant_name='Juno', tone='warm').assistant.avatar == 'frog-00k8-0jeq'
    assert family.change_assistant('ann', avatar='duck-zzzz-0000').assistant == Assistant(
        'Juno', 'warm', 'duck-zzzz-0000'
    )


def test_a_family_file_from_before_avatars_still_loads() -> None:
    [member] = _load([{**_record(), 'assistant': {'name': 'Juno', 'tone': 'warm'}}])

    assert member.assistant == Assistant('Juno', 'warm', None)


# Which animals there are is the app's to know: a new one needs no new server.
@pytest.mark.parametrize('avatar', ['giraffe', 'x', 'x' * 20])
def test_an_avatar_is_an_animals_name(tmp_path: Path, avatar: str) -> None:
    path = tmp_path / 'family.json'
    family = FamilyFile(path)
    family.add(name='Ann')

    assert family.change_assistant('ann', avatar=avatar).assistant.avatar == avatar

    assert FamilyFile(path).members()[0].assistant.avatar == avatar


def test_a_family_file_with_an_avatar_from_before_the_ready_made_animals_still_loads() -> None:
    [member] = _load([{**_record(), 'assistant': {'name': 'Juno', 'tone': 'warm', 'avatar': 'frog-00k8-0jeq'}}])

    assert member.assistant.name == 'Juno'


@pytest.mark.parametrize(
    'avatar',
    [
        '',
        'Giraffe',
        'giraffe1',
        'giraffe\n',
        ' giraffe',
        'x' * 21,
        'giraffe-',
        'giraffe-00k8',
        'giraffe-00k8-0jeq-1',
        'giraffe-00k-0jeq',
        'giraffe-00k88-0jeq',
        'giraffe-00k8-0jeqq',
        'Giraffe-00k8-0jeq',
        'giraffe-00K8-0jeq',
        'giraffe-00k8-0je<',
        'giraffe-00k8-0jeq\n',
        ' giraffe-00k8-0jeq',
        'x' * 21 + '-0000-0000',
        '-0000-0000',
    ],
)
def test_anything_else_is_refused_as_an_avatar_and_changes_nothing(tmp_path: Path, avatar: str) -> None:
    family = FamilyFile(tmp_path / 'family.json')
    family.add(name='Ann', assistant=Assistant(avatar='frog-00k8-0jeq'))

    with pytest.raises(ValueError, match=r'^an avatar is a code like giraffe$'):
        family.change_assistant('ann', avatar=avatar)

    assert family.members()[0].assistant.avatar == 'frog-00k8-0jeq'


def test_a_member_on_file_from_before_the_web_may_use_it() -> None:
    [before] = Family.from_file(_file([_record()])).members
    [off] = Family.from_file(_file([{**_record(), 'web': False}])).members  # type: ignore[arg-type]  # as in the file
    assert (before.web, off.web) == (True, False)


def test_a_switch_for_the_web_that_is_not_yes_or_no_is_named() -> None:
    assert _refusal([{**_record(), 'web': 'false'}]) == (
        "family.json, member 1 ('ann'): web is 'false', and must be true or false"
    )


# ---- a phone that disconnects itself (MAR-261) -------------------------------------------------------


def test_a_phone_that_disconnects_alone_is_let_in_no_longer(tmp_path: Path) -> None:
    family = FamilyFile(tmp_path / 'family.json')
    phone = _paired(family, family.add(name='Ann'))
    ipad = _paired(family, family.another_phone('ann'))
    ben = _paired(family, family.add(name='Ben'))
    waiting = family.another_phone('ann')

    assert family.disconnect(hash_token(phone)) is True

    assert family.authenticate(phone) is None
    assert [getattr(family.authenticate(token), 'id', None) for token in (ipad, ben)] == ['ann', 'ben']
    assert [kept.id for kept in family.members()[0].phones] == ['2']
    # A link given out for one more of her phones still works.
    assert family.pair(waiting) is not None


def test_a_phone_no_member_has_disconnects_nothing(tmp_path: Path) -> None:
    path = tmp_path / 'family.json'
    family = FamilyFile(path)
    _paired(family, family.add(name='Ann'))
    before = path.read_text()

    assert family.disconnect(hash_token('nobodys-token')) is False
    assert path.read_text() == before
