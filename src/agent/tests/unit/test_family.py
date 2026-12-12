import json
import tempfile
from decimal import Decimal
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from marcel_agent.family import Family, Member, hash_token

ANN = Member('ann', 'Ann', 'owner', hash_token('ann-token'), 'ann-gateway', None)
BEN = Member('ben', 'Ben', 'member', hash_token('ben-token'), 'ben-gateway', Decimal('2.50'))


def test_a_token_is_stored_as_its_sha256() -> None:
    assert hash_token('abc') == 'ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad'


def test_a_member_is_found_by_their_app_token() -> None:
    family = Family([ANN, BEN])

    assert family.authenticate('ann-token') is ANN
    assert family.authenticate('ben-token') is BEN


def test_an_unknown_token_finds_nobody() -> None:
    assert Family([ANN, BEN]).authenticate('someone-else') is None


def test_the_stored_hash_is_not_accepted_as_a_token() -> None:
    assert Family([ANN]).authenticate(ANN.token_sha256) is None


@given(st.text())
def test_no_token_gets_into_an_empty_family(token: str) -> None:
    assert Family([]).authenticate(token) is None


@pytest.mark.parametrize(('role', 'manages'), [('owner', True), ('parent', True), ('member', False)])
def test_owners_and_parents_manage_the_family(role: str, manages: bool) -> None:
    [member] = _load([{**_record(), 'role': role}])

    assert member.can_manage_family is manages


def test_a_family_is_loaded_from_a_json_file(tmp_path: Path) -> None:
    path = tmp_path / 'family.json'
    path.write_text(json.dumps([_record(), {**_record(), 'id': 'ben', 'daily_budget_usd': '2.50'}]))

    family = Family.from_file(path)

    assert family.authenticate('ann-token') == Member('ann', 'Ann', 'owner', hash_token('ann-token'), 'ann-gateway')
    assert _members(family)[1].daily_budget_usd == Decimal('2.50')


def test_a_missing_budget_means_no_limit() -> None:
    [member] = _load([_record()])

    assert member.daily_budget_usd is None


@pytest.mark.parametrize('key', ['id', 'name', 'role', 'token_sha256', 'connections_token'])
def test_a_record_without_a_required_field_is_rejected_by_name(key: str) -> None:
    record = _record()
    del record[key]

    with pytest.raises(ValueError, match=f"family member is missing '{key}'"):
        _load([record])


def test_an_empty_field_counts_as_missing() -> None:
    with pytest.raises(ValueError, match="family member is missing 'name'"):
        _load([{**_record(), 'name': ''}])


def test_an_unknown_role_is_rejected() -> None:
    with pytest.raises(ValueError, match="unknown role 'admin': use owner, parent or member"):
        _load([{**_record(), 'role': 'admin'}])


def _record() -> dict[str, str | None]:
    return {
        'id': 'ann',
        'name': 'Ann',
        'role': 'owner',
        'token_sha256': hash_token('ann-token'),
        'connections_token': 'ann-gateway',
    }


def _load(records: list[dict[str, str | None]]) -> list[Member]:
    return _members(Family.from_file(_file(records)))


def _file(records: list[dict[str, str | None]]) -> Path:
    path = Path(tempfile.mkdtemp()) / 'family.json'
    path.write_text(json.dumps(records))
    return path


def _members(family: Family) -> list[Member]:
    return list(family.members)
