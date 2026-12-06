from urllib.error import HTTPError

import pytest

from scripts.wait_for_pages_artifact import wait_for_artifact


def artifact(id=42, **changes):
    return {'id': id, 'name': 'github-pages', 'expired': False, 'size_in_bytes': 123, **changes}


def test_waits_for_exact_upload_to_become_visible():
    responses = iter([[], [artifact(41)], [artifact()]])
    delays = []
    wait_for_artifact('42', lambda: next(responses), delays.append)
    assert delays == [10, 10]


@pytest.mark.parametrize('item', [artifact(expired=True), artifact(size_in_bytes=0), artifact(name='other')])
def test_rejects_unusable_uploads(item):
    with pytest.raises(RuntimeError):
        wait_for_artifact(42, lambda: [item], lambda _: None, attempts=2)


def test_recovers_from_transient_api_failure():
    calls = []
    def fetch():
        calls.append(1)
        if len(calls) == 1:
            raise HTTPError('https://api.github.com', 503, 'unavailable', {}, None)
        return [artifact()]
    wait_for_artifact(42, fetch, lambda _: None)
    assert len(calls) == 2


def test_does_not_hide_permission_error():
    def fetch():
        raise HTTPError('https://api.github.com', 403, 'forbidden', {}, None)
    with pytest.raises(HTTPError):
        wait_for_artifact(42, fetch, lambda _: None)


def test_requires_uploaded_id():
    with pytest.raises(ValueError):
        wait_for_artifact('')
