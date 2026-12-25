"""The signed proof marcel-agent sends a connection service with every call, and the key it is signed with."""

import base64
import hashlib
import json
import stat
from datetime import UTC, datetime
from pathlib import Path

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

from marcel_agent.proofs import KEY_FILE, Proofs

NOW = datetime(2026, 12, 13, 9, 0, tzinfo=UTC).timestamp()


def _read(proof: str, keys: dict[str, object], audience: str = 'our-family') -> dict[str, object]:
    """The proof read the way a connection service reads it: with the published public key alone."""
    key_set = jwt.PyJWKSet.from_dict(keys)
    [key] = key_set.keys
    return jwt.decode(
        proof,
        key,
        algorithms=['EdDSA'],
        audience=audience,
        options={'verify_exp': False, 'verify_iat': False},
    )


def test_the_key_is_made_on_first_use_and_only_its_owner_can_read_it(tmp_path: Path) -> None:
    Proofs.in_folder(tmp_path).public_keys()

    kept = tmp_path / KEY_FILE
    assert kept.is_file()
    assert stat.S_IMODE(kept.stat().st_mode) == 0o600


def test_the_same_key_is_used_after_a_restart(tmp_path: Path) -> None:
    proof = Proofs.in_folder(tmp_path).signed(member='ann', role='owner', audience='our-family', now=NOW)

    after_restart = Proofs.in_folder(tmp_path)

    assert _read(proof, after_restart.public_keys())['sub'] == 'ann'
    assert after_restart.public_keys() == Proofs.in_folder(tmp_path).public_keys()


def test_the_proof_says_who_is_calling_for_which_service_for_one_minute(tmp_path: Path) -> None:
    proofs = Proofs.in_folder(tmp_path)

    proof = proofs.signed(member='ben', role='member', audience='our-family', now=NOW)

    assert _read(proof, proofs.public_keys()) == {
        'iss': 'marcel-agent',
        'sub': 'ben',
        'role': 'member',
        'aud': 'our-family',
        'iat': int(NOW),
        'exp': int(NOW) + 60,
    }


def test_the_proof_is_signed_with_ed25519_and_names_its_key(tmp_path: Path) -> None:
    proofs = Proofs.in_folder(tmp_path)

    header = jwt.get_unverified_header(proofs.signed(member='ann', role='owner', audience='our-family', now=NOW))

    [key] = proofs.public_keys()['keys']
    assert header == {'alg': 'EdDSA', 'typ': 'JWT', 'kid': key['kid']}


def test_only_the_public_half_of_the_key_is_published(tmp_path: Path) -> None:
    [key] = Proofs.in_folder(tmp_path).public_keys()['keys']

    assert set(key) == {'kty', 'crv', 'x', 'kid', 'alg', 'use'}
    assert (key['kty'], key['crv'], key['alg'], key['use']) == ('OKP', 'Ed25519', 'EdDSA', 'sig')


def test_the_keys_name_is_its_standard_thumbprint(tmp_path: Path) -> None:
    [key] = Proofs.in_folder(tmp_path).public_keys()['keys']

    # RFC 7638: the hash of the key's required members in a fixed order, so the name changes only with the key.
    required = json.dumps({'crv': 'Ed25519', 'kty': 'OKP', 'x': key['x']}, separators=(',', ':'))
    assert key['kid'] == base64.urlsafe_b64encode(hashlib.sha256(required.encode()).digest()).decode().rstrip('=')


def test_a_proof_for_one_service_is_not_accepted_as_one_for_another(tmp_path: Path) -> None:
    proofs = Proofs.in_folder(tmp_path)
    proof = proofs.signed(member='ann', role='owner', audience='our-family', now=NOW)

    with pytest.raises(jwt.InvalidAudienceError):
        _read(proof, proofs.public_keys(), audience='another-family')


def test_two_families_keys_are_not_the_same(tmp_path: Path) -> None:
    (tmp_path / 'one').mkdir()
    (tmp_path / 'two').mkdir()
    assert Proofs.in_folder(tmp_path / 'one').public_keys() != Proofs.in_folder(tmp_path / 'two').public_keys()


def test_a_key_file_that_holds_another_kind_of_key_stops_the_start(tmp_path: Path) -> None:
    other = ec.generate_private_key(ec.SECP256R1()).private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    )
    (tmp_path / KEY_FILE).write_bytes(other)

    with pytest.raises(ValueError) as stopped:
        Proofs.in_folder(tmp_path).public_keys()

    assert str(stopped.value) == f'{tmp_path / KEY_FILE} does not hold an Ed25519 key'
