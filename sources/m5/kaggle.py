"""Download a Kaggle competition's files over Kaggle's REST API.

Kaggle answers the download with a redirect to a signed storage URL. The token goes to Kaggle only:
the signed URL carries its own authorization. Errors name the secret scope and key, never the token.
"""

from collections.abc import Callable
from pathlib import Path
from typing import Any

import requests

BASE_URL = "https://www.kaggle.com/api/v1/competitions/data/download-all"
SECRET_KEY = "kaggle_api_token"
MAX_DETAIL_CHARS = 200
MAX_REDIRECTS = 3
CHUNK_BYTES = 1 << 20
HTTP_OK = 200
REDIRECTS = (301, 302, 303, 307, 308)
REFUSED = (401, 403)


class KaggleError(Exception):
    """A download that Kaggle refused or could not serve."""


def _refused(status: int, scope: str) -> KaggleError:
    return KaggleError(
        f"Kaggle refused the download (HTTP {status}). Check that the secret `{SECRET_KEY}` in "
        f"scope `{scope}` holds a valid Kaggle API token, and that the account behind it has "
        "accepted the competition rules."
    )


def _open(
    competition: str, token: str, scope: str, get: Callable[..., Any], timeout_s: float
) -> requests.Response:
    """GET the download and follow its redirects by hand, so the token never leaves Kaggle."""
    url = f"{BASE_URL}/{competition}"
    headers = {"Authorization": f"Bearer {token}"}
    for _ in range(MAX_REDIRECTS + 1):
        response = get(url, headers=headers, stream=True, allow_redirects=False, timeout=timeout_s)
        if response.status_code in REDIRECTS:
            url = response.headers["Location"]
            headers = {}
            response.close()
            continue
        if response.status_code in REFUSED:
            response.close()
            raise _refused(response.status_code, scope)
        if response.status_code != HTTP_OK:
            detail = response.text[:MAX_DETAIL_CHARS].replace(token, "***")
            response.close()
            raise KaggleError(f"Kaggle download failed (HTTP {response.status_code}): {detail}")
        return response
    raise KaggleError(f"Kaggle download redirected more than {MAX_REDIRECTS} times")


def download_competition(
    competition: str,
    token: str,
    target: Path,
    *,
    scope: str,
    get: Callable[..., Any] = requests.get,
    timeout_s: float = 60.0,
) -> None:
    """Stream the competition's zip to `target`; `scope` is only named in error messages.

    The file is written beside `target` and renamed when complete, so `target` is never partial.
    """
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(f".{target.name}.partial")
    response = _open(competition, token, scope, get, timeout_s)
    try:
        with partial.open("wb") as file:
            for chunk in response.iter_content(chunk_size=CHUNK_BYTES):
                file.write(chunk)
        partial.replace(target)
    except BaseException:
        partial.unlink(missing_ok=True)
        raise
    finally:
        response.close()
