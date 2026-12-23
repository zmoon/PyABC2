from __future__ import annotations

import doctest
import sys
from collections.abc import Generator
from urllib.parse import urlsplit

import pytest
from _pytest.doctest import MultipleDoctestFailures

_TRANSIENT_STATUS_BY_HOST: dict[str, frozenset[int]] = {
    "thesession.org": frozenset({429, 500, 502, 503, 504}),
    "michaeleskin.com": frozenset({415, 429, 500, 502, 503, 504}),
    "www.michaeleskin.com": frozenset({415, 429, 500, 502, 503, 504}),
}


def _transient_web_error_reason(exc: BaseException) -> str | None:
    if "requests" not in sys.modules:
        return None
    import requests

    if isinstance(exc, doctest.UnexpectedException):
        inner = exc.exc_info[1]
        return _transient_web_error_reason(inner) if inner is not None else None

    if isinstance(exc, MultipleDoctestFailures):
        if not exc.failures:
            return None
        reasons = [_transient_web_error_reason(f) for f in exc.failures]
        return reasons[0] if all(r is not None for r in reasons) else None

    if not isinstance(exc, requests.RequestException) or isinstance(
        exc, requests.exceptions.SSLError
    ):
        return None

    url = getattr(exc.request, "url", None) or getattr(exc.response, "url", None)
    host = urlsplit(url).hostname if url else None
    if host not in _TRANSIENT_STATUS_BY_HOST:
        return None

    if isinstance(
        exc,
        (
            requests.exceptions.ConnectionError,
            requests.exceptions.Timeout,
            requests.exceptions.RetryError,
        ),
    ):
        return f"Transient network error reaching {host}: {type(exc).__name__}: {exc}"

    if (
        isinstance(exc, requests.exceptions.HTTPError)
        and exc.response is not None
        and exc.response.status_code in _TRANSIENT_STATUS_BY_HOST[host]
    ):
        return f"Transient HTTP {exc.response.status_code} from {host}: {exc}"

    return None


@pytest.hookimpl(wrapper=True)
def pytest_runtest_call(item: pytest.Item) -> Generator[None]:
    if item.config.option.runxfail or not (
        item.get_closest_marker("web") is not None or isinstance(item, pytest.DoctestItem)
    ):
        return (yield)
    try:
        return (yield)
    except Exception as exc:
        if reason := _transient_web_error_reason(exc):
            pytest.xfail(reason)
        raise


WEB_DOCTESTS = {
    "pyabc2.sources.norbeck.load_url": "norbeck",
    "pyabc2.sources.the_session.load_url": "the_session",
}


@pytest.hookimpl(tryfirst=True)
def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    for item in items:
        if isinstance(item, pytest.DoctestItem) and (group := WEB_DOCTESTS.get(item.name)):
            item.add_marker(pytest.mark.web)
            item.add_marker(pytest.mark.xdist_group(group))
