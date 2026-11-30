import pytest
import requests

from sources.m5 import KaggleError, download_competition

TOKEN = "KGAT_secret_token_value"
SIGNED = "https://storage.googleapis.com/signed/m5.zip?X-Goog-Signature=abc"


class FakeResponse:
    def __init__(self, status_code=200, headers=None, body=b"", text=""):
        self.status_code = status_code
        self.headers = headers or {}
        self._body = body
        self.text = text
        self.closed = False

    def iter_content(self, chunk_size):
        assert chunk_size > 0
        for start in range(0, len(self._body), 4):  # tiny chunks, to prove it streams
            yield self._body[start : start + 4]

    def close(self):
        self.closed = True


class FakeGet:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls = []

    def __call__(self, url, headers=None, stream=False, allow_redirects=True, timeout=None):
        self.calls.append(
            {"url": url, "headers": headers or {}, "allow_redirects": allow_redirects}
        )
        outcome = self.responses.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def _redirect(location=SIGNED):
    return FakeResponse(302, {"Location": location})


def test_sends_the_token_to_kaggle_follows_the_redirect_and_streams_the_file(tmp_path):
    get = FakeGet(_redirect(), FakeResponse(200, body=b"zip bytes of the competition"))
    target = tmp_path / "raw" / "m5.zip"

    download_competition(
        "m5-forecasting-accuracy", TOKEN, target, scope="supply_chain_dev", get=get
    )

    assert target.read_bytes() == b"zip bytes of the competition"
    first, second = get.calls
    assert first["url"].endswith("/competitions/data/download-all/m5-forecasting-accuracy")
    assert first["headers"]["Authorization"] == f"Bearer {TOKEN}"
    assert first["allow_redirects"] is False
    # The signed URL carries its own authorization: the token must not travel to another host.
    assert second["url"] == SIGNED
    assert "Authorization" not in second["headers"]
    assert list(target.parent.iterdir()) == [target]  # no partial file left beside it


@pytest.mark.parametrize("status", [401, 403])
def test_a_refused_token_names_the_scope_and_key_but_not_the_token(tmp_path, status):
    get = FakeGet(FakeResponse(status, text=f"denied for {TOKEN}"))
    target = tmp_path / "m5.zip"

    with pytest.raises(KaggleError) as error:
        download_competition(
            "m5-forecasting-accuracy", TOKEN, target, scope="supply_chain_dev", get=get
        )

    message = str(error.value)
    assert str(status) in message
    assert "supply_chain_dev" in message and "kaggle_api_token" in message
    assert TOKEN not in message
    assert not target.exists()


@pytest.mark.parametrize(
    ("responses", "status"),
    [
        ([FakeResponse(500, text="boom")], 500),
        ([_redirect(), FakeResponse(503, text="unavailable")], 503),
    ],
)
def test_other_failures_raise_with_the_status_and_leave_no_file(tmp_path, responses, status):
    target = tmp_path / "m5.zip"
    with pytest.raises(KaggleError, match=str(status)):
        download_competition("c", TOKEN, target, scope="supply_chain_dev", get=FakeGet(*responses))
    assert list(tmp_path.iterdir()) == []


def test_a_dropped_connection_leaves_no_partial_file(tmp_path):
    class Drops(FakeResponse):
        def iter_content(self, chunk_size):
            assert chunk_size > 0
            yield b"half"
            raise requests.ConnectionError("reset")

    target = tmp_path / "m5.zip"
    get = FakeGet(_redirect(), Drops(200))
    with pytest.raises(requests.ConnectionError):
        download_competition("c", TOKEN, target, scope="supply_chain_dev", get=get)
    assert list(tmp_path.iterdir()) == []
