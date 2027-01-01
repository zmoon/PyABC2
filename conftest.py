from __future__ import annotations

import doctest
import sys
from collections.abc import Generator
from urllib.parse import urlsplit

import pytest

TRANSIENT_HOSTS = {
    "thesession.org",
    "michaeleskin.com",
    "www.michaeleskin.com",
}

WEB_DOCTESTS = {
    "pyabc2.sources.norbeck.load_url": "norbeck",
    "pyabc2.sources.the_session.load_url": "the_session",
}


def _transient_web_error_reason(exc: BaseException) -> str | None:
    """Reason string if `exc` is a transient network failure reaching one of our hosts
    (or Eskin's bot-protection interstitial, which CI runner IPs sometimes receive).

    Retry-exhausted HTTP statuses (429, 5xx, ...) surface as `RetryError`
    since the sessions use `Retry(status_forcelist=...)`.
    Anything else (404, SSL, homepage redirects, unexpected content, ...) is not transient.
    """
    if "requests" not in sys.modules:
        return None
    import requests

    if (eskin := sys.modules.get("pyabc2.sources.eskin")) and isinstance(
        exc, eskin.BotChallengeError
    ):
        return f"Bot-protection challenge from michaeleskin.com: {exc}"

    if isinstance(exc, doctest.UnexpectedException):
        inner = exc.exc_info[1]
        return None if inner is None else _transient_web_error_reason(inner)

    if not isinstance(
        exc,
        (
            requests.exceptions.ConnectionError,
            requests.exceptions.Timeout,
            requests.exceptions.RetryError,
        ),
    ) or isinstance(exc, requests.exceptions.SSLError):
        return None

    url = getattr(exc.request, "url", None)
    if url:
        host = urlsplit(url).hostname
    else:
        # e.g. read timeout while streaming the body: `requests` wraps the urllib3 error
        # without attaching the request, but the connection pool still knows the host
        host = getattr(getattr(exc.args[0], "pool", None), "host", None) if exc.args else None
    if host not in TRANSIENT_HOSTS:
        return None

    return f"Transient network error reaching {host}: {type(exc).__name__}: {exc}"


@pytest.hookimpl(wrapper=True)
def pytest_runtest_call(item: pytest.Item) -> Generator[None]:
    try:
        return (yield)
    except Exception as exc:
        if (
            item.get_closest_marker("web")  # web doctests are marked below
            and not item.config.option.runxfail
            and (reason := _transient_web_error_reason(exc))
        ):
            pytest.xfail(reason)
        raise


@pytest.hookimpl(tryfirst=True)
def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    for item in items:
        if isinstance(item, pytest.DoctestItem) and (group := WEB_DOCTESTS.get(item.name)):
            item.add_marker(pytest.mark.web)
            item.add_marker(pytest.mark.xdist_group(group))
