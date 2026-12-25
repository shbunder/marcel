"""The signed proof that tells a connection service who is calling.

For every call to a service built with the connection kit, marcel-agent signs a short proof: which
member, their role, which service it is for, and when it runs out (a minute after it was made).
It is a standard JSON Web Token (RFC 7519) signed with Ed25519 (EdDSA), sent as the call's bearer
token. The service checks it with marcel-agent's public key, which marcel-agent publishes as a
standard key set (JWKS, RFC 7517) at /.well-known/jwks.json. No password is shared.

The private key is made the first time it is needed and kept in the data folder, readable by
the service user only. It is never logged, sent anywhere, or shown to the model.
"""

import base64
import hashlib
import json
import os
from functools import cached_property
from pathlib import Path
from typing import Any

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from jwt.algorithms import OKPAlgorithm

KEY_FILE = 'caller-key.pem'
ISSUER = 'marcel-agent'
LASTS = 60
"""Seconds a proof is valid for."""


class Proofs:
    """Signs the proofs. One key per family's marcel-agent, kept in its data folder."""

    def __init__(self, key_file: Path) -> None:
        self._key_file = key_file

    @classmethod
    def in_folder(cls, data_dir: Path) -> 'Proofs':
        return cls(data_dir / KEY_FILE)

    @cached_property
    def _key(self) -> Ed25519PrivateKey:
        if not self._key_file.exists():
            _make(self._key_file)
        key = serialization.load_pem_private_key(self._key_file.read_bytes(), password=None)
        if not isinstance(key, Ed25519PrivateKey):
            raise ValueError(f'{self._key_file} does not hold an Ed25519 key')
        return key

    @cached_property
    def _public(self) -> dict[str, Any]:
        jwk = OKPAlgorithm.to_jwk(self._key.public_key(), as_dict=True)
        required = json.dumps({'crv': jwk['crv'], 'kty': jwk['kty'], 'x': jwk['x']}, separators=(',', ':'))
        thumbprint = base64.urlsafe_b64encode(hashlib.sha256(required.encode()).digest()).decode().rstrip('=')
        return {'kty': jwk['kty'], 'crv': jwk['crv'], 'x': jwk['x'], 'kid': thumbprint, 'alg': 'EdDSA', 'use': 'sig'}

    def public_keys(self) -> dict[str, Any]:
        """The public half, as a standard key set. Safe to publish; a service checks proofs with it."""
        return {'keys': [dict(self._public)]}

    def signed(self, *, member: str, role: str, audience: str, now: float) -> str:
        """A proof for one call, made at `now` (seconds since 1970, as time.time() gives): this member,
        with this role, to the service named `audience`."""
        issued = int(now)
        claims = {
            'iss': ISSUER,
            'sub': member,
            'role': role,
            'aud': audience,
            'iat': issued,
            'exp': issued + LASTS,
        }
        return jwt.encode(claims, self._key, algorithm='EdDSA', headers={'kid': self._public['kid']})


def _make(key_file: Path) -> None:
    """A new key, written so that it is never readable by anyone but the service user."""
    pem = Ed25519PrivateKey.generate().private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    )
    with os.fdopen(os.open(key_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'wb') as file:
        file.write(pem)
        file.flush()
        os.fsync(file.fileno())
