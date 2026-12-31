import pytest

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
