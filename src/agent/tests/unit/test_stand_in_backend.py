"""The marcel-agent the app is tried against on the laptop (APP-TEST-1): the real backend, the scripted model."""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tests.support.app_driver import reply_text, turn_body
from tests.support.stand_in_backend import main, start


def test_pairs_a_phone_and_answers_with_the_scripted_model(tmp_path: Path) -> None:
    app, link = start(tmp_path, port=7466)
    address, _, code = link.partition('/pair#')
    assert address == 'http://127.0.0.1:7466'
    with TestClient(app) as client:
        paired = client.post('/pair', json={'code': code})
        assert paired.status_code == 200, paired.text
        token = paired.json()['token']
        first = client.post('/agent', json=turn_body('Hello'), headers={'Authorization': f'Bearer {token}'})
        second = client.post('/agent', json=turn_body('And again'), headers={'Authorization': f'Bearer {token}'})
    assert reply_text(first.text) == 'Heard 1. Last: Hello'
    assert reply_text(second.text) == 'Heard 2. Last: And again'


def test_the_family_is_one_member_called_tess_whose_marcel_has_no_avatar_yet(tmp_path: Path) -> None:
    start(tmp_path, port=7466)
    [member] = json.loads((tmp_path / 'family.json').read_text())
    assert (member['name'], member['role']) == ('Tess', 'owner')
    assert member['assistant'] == {'name': 'Marcel', 'tone': 'plain', 'avatar': None}


def test_a_new_start_makes_a_new_family_in_an_empty_folder(tmp_path: Path) -> None:
    start(tmp_path, port=7466)
    with pytest.raises(FileExistsError):
        start(tmp_path, port=7466)


def test_main_prints_the_link_and_serves_on_this_machine_only(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    served: list[tuple[object, str, int]] = []
    main(['--port', '7499', '--folder', str(tmp_path)], serve=lambda app, host, port: served.append((app, host, port)))
    [(_, host, port)] = served
    assert (host, port) == ('127.0.0.1', 7499)
    out = capsys.readouterr().out
    assert out.startswith('Pair the app with: http://127.0.0.1:7499/pair#')
