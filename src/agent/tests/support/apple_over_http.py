"""Apple's push service, as the real sender reaches it: over HTTP, through a transport that stands in for Apple.

Unlike `StandInApple`, which answers the sender's own interface, this one lets `ApplePush` run as it does in
production, so what Apple being out of reach or refusing an address does is what the tests see.
"""

import json
from dataclasses import dataclass, field

import httpx2
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

from marcel_agent.push import ApplePush


@dataclass
class AppleOverHttp:
    """What Apple takes: `sent` holds (address, title, body) for each notification it showed. `gone`: addresses it
    answers as gone for good. `down`: Apple cannot be reached at all."""

    sent: list[tuple[str, str, str]] = field(default_factory=list)
    gone: set[str] = field(default_factory=set)
    down: bool = False

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        if self.down:
            raise httpx2.ConnectError('Apple cannot be reached')
        address = request.url.path.rsplit('/', 1)[-1]
        if address in self.gone:
            return httpx2.Response(410, json={'reason': 'Unregistered'})
        alert = json.loads(request.content)['aps']['alert']
        self.sent.append((address, alert['title'], alert['body']))
        return httpx2.Response(200)

    def sender(self) -> ApplePush:
        """The real sender, on a client that reaches this stand-in."""
        key = ec.generate_private_key(ec.SECP256R1())
        pem = key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
        ).decode()
        client = httpx2.AsyncClient(transport=httpx2.MockTransport(self.handle))
        return ApplePush(
            key_pem=pem, key_id='KEY1234567', team_id='TEAM123456', topic='org.example.marcel', client=client
        )
