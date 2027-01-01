"""
Sources of ABC
"""

from collections.abc import Iterable, Iterator
from os import PathLike

from ..parse import Tune

examples = {
    # https://www.norbeck.nu/abc/display.asp?rhythm=slip%20jig&ref=106
    # some header lines and variations removed
    "for the love of music": """\
T:For The Love Of Music
R:slip jig
C:Liz Carroll
M:9/8
L:1/8
K:G
GED DEG AGB | AGG GBd edd | GED DEG AGc | Bee BAB GEE :|
ged e/f/gB GB/c/d | ged egb a2f | ged e/f/gB AB/c/d | edB dBG ABd |
ged e/f/gB GB/c/d | ged egb a2a | bee e/f/ge a2g | edB dBG ABA ||
""",
    # http://www.norbeck.nu/abc/display.asp?rhythm=jig&ref=156
    # some header lines removed
    "tell her i am": """\
T:Tell Her I Am
R:jig
M:6/8
K:G
d|edB GAB|~D3 GAB|~D3 cBA|AGE GBd|edB GAB|~D3 GAB|~D3 cBA|AGF G2:|
|:c|~B3 def|gfe dBG|~A3 AGA|BAG ~E3|1 ~B3 def|gfe dBG|
~A3 cBA|AGF G2:|2 ~g3 aga|bge dBG|~A3 cBA|AGF G2||
""",
}


def load_example_abc(title: str | None = None) -> str:
    """Load an example ABC string,
    random if `title` not provided.
    Case ignored in the title.

    See Also
    --------
    :func:`load_example`

    :doc:`/examples/types`
        Example notebook.
    """
    if title is None:
        import random

        k = random.choice(list(examples))
    else:
        k = title.lower()

    abc = examples.get(k)

    if abc is None:
        example_list = "\n".join(f"  - {t!r}" for t in examples)
        raise ValueError(
            f"invalid tune title {title!r}. "
            f"Valid options are (case-insensitive):\n{example_list}"
        )

    return abc


def load_example(title: str | None = None) -> Tune:
    """Load an example tune,
    random if `title` not provided.
    Case ignored in the title.

    See Also
    --------
    load_example_abc
    """
    return Tune(load_example_abc(title))


def _iter_abc_blocks(lines: Iterable[str]) -> Iterator[list[str]]:
    """Split on blank lines, also handling adjacent tunes with no blank line."""
    block: list[str] = []
    for line in lines:
        stripped = line.lstrip()
        if block and (not stripped or stripped.startswith("X:")):
            yield block
            block = []
        if stripped:
            block.append(line)
    if block:
        yield block


def load_file(path: str | PathLike[str], *, encoding: str = "utf-8-sig") -> list[Tune]:
    """Load tunes from a local ABC file in file order.

    Returns a list even for a single tune. By default, reads UTF-8 with or
    without a byte order mark. Use ``encoding`` for other encodings.

    Tunes end at a blank line, the next ``X:`` field, or the end of the file.
    Unnumbered blocks with a ``K:`` field are also accepted. File headers and
    free text outside tunes are skipped, not copied into individual tunes.
    Parsing errors from :class:`~pyabc2.Tune` propagate to the caller.

    Examples
    --------
    .. code-block:: python

        from pyabc2.sources import load_file

        for tune in load_file("tunebook.abc"):
            print(tune.title)
    """
    with open(path, encoding=encoding) as f:
        return [
            Tune("".join(block))
            for block in _iter_abc_blocks(f)
            if any(line.lstrip().startswith(("X:", "K:")) for line in block)
        ]


def load_url(url: str) -> Tune:
    """Load tune from ABC found at the specified webpage.

    Currently these URL types are supported:

    - Norbeck (``norbeck.nu/abc/``)
    - The Session (``thesession.org``)
    - Eskin ABC Tools (``michaeleskin.com/abctools/``)

    See Also
    --------
    norbeck.load_url
    the_session.load_url
    eskin.load_url
    """
    from urllib.parse import urlsplit

    from . import eskin, norbeck, the_session

    res = urlsplit(url)
    if res.netloc in norbeck._URL_NETLOCS:
        return norbeck.load_url(url)
    elif res.netloc in the_session._URL_NETLOCS:
        return the_session.load_url(url)
    elif res.netloc in eskin._URL_NETLOCS:
        return eskin.load_url(url)
    else:
        raise NotImplementedError(f"loading URL from {res.netloc} not implemented.")


def _check_connections(*, verbose: bool = False) -> dict[str, str]:
    """Check that each web source is reachable, returning ``{name: error}`` for failures."""
    from . import bill_black, eskin, hardy, norbeck, the_session

    failures = {}
    for mod in (bill_black, eskin, hardy, norbeck, the_session):
        name = mod.__name__.rpartition(".")[2]
        try:
            mod._check_connection()
        except Exception as e:
            failures[name] = f"{type(e).__name__}: {e}"
        if verbose:
            print(f"{name}: {failures.get(name, 'ok')[:200]}")
    return failures
