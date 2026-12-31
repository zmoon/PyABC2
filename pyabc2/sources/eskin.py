"""
Load data from the Eskin ABC Transcription Tools tunebook websites
(https://michaeleskin.com/tunebooks.html).

Requires:

* `requests <https://requests.readthedocs.io/>`__
"""

from __future__ import annotations

import functools
import json
import re
from collections import defaultdict
from html import unescape
from pathlib import Path
from typing import TYPE_CHECKING, Literal, NamedTuple
from urllib.parse import parse_qs, urljoin, urlsplit

from pyabc2 import Tune
from pyabc2._util import get_logger as _get_logger
from pyabc2.sources._lzstring import LZString

if TYPE_CHECKING:  # pragma: no cover
    import pandas
    import requests

logger = _get_logger(__name__)

HERE = Path(__file__).parent

SAVE_TO = HERE / "_eskin"

_TUNEBOOKS_URL = "https://michaeleskin.com/tunebooks.html"
_TBWS = "https://michaeleskin.com/tunebook_websites"
_CCE_SD = "https://michaeleskin.com/cce_sd"
_TUNEBOOK_KEY_TO_URL = {
    # https://michaeleskin.com/tunebooks.html#websites_irish
    "kss": f"{_TBWS}/king-street-session-tunebook-25jun2026.html",
    "oflaherty_2025": f"{_TBWS}/oflaherty-2025-retreat-tunes-played-slowly.html",
    "oflaherty_2026": f"{_TBWS}/oflaherty-2026-retreat-tunes-played-slowly.html",
    "carp": f"{_TBWS}/carp_celtic_jam_tunebook_29jun2026.html",
    "hardy_2024": f"{_TBWS}/paul_hardy_2024_8feb2025.html",
    "hardy_2025": f"{_TBWS}/paul_hardy_2025_29jun2026.html",
    "hardy_2026": f"{_TBWS}/paul_hardy_2026_3oct2026.html",
    "cce_dublin_2001": f"{_CCE_SD}/cce_dublin_2001_tunebook_29jun2026.html",
    "cce_san_diego_jan2025": f"{_CCE_SD}/cce_san_diego_tunes_31jan2025.html",
    "cce_san_diego_nov2026": f"{_TBWS}/comhaltas-san-diego-tunebook-3nov2026.html",
    # https://michaeleskin.com/tunebooks.html#websites_18th_century_collections
    "playford1": f"{_TBWS}/playford_1_partington_17jan2025.html",
    "playford2": f"{_TBWS}/playford_2_partington_17jan2025.html",
    "playford3": f"{_TBWS}/playford_3_partington_20jan2025.html",
}
"""Mapping of tunebook keys (defined here, not by Eskin; e.g. 'kss' for King Street Sessions)
to tunebook website URLs, which come from this page:
https://michaeleskin.com/tunebooks.html
"""

# Definitive versions
_TUNEBOOK_ALIAS = {
    "cce_san_diego": "cce_san_diego_nov2026",
}
for _alias, _target in _TUNEBOOK_ALIAS.items():
    _TUNEBOOK_KEY_TO_URL[_alias] = _TUNEBOOK_KEY_TO_URL[_target]

_URL_NETLOCS = {"michaeleskin.com", "www.michaeleskin.com"}


def _check_not_homepage_redirect(r: requests.Response, *, url: str) -> None:
    """Raise RuntimeError if `r` redirects (or redirected) to the Eskin homepage."""
    # HEAD / allow_redirects=False keeps 3xx + Location header;
    # GET (allow_redirects=True) follows redirects so r.history is non-empty and r.url is final.
    if r.is_redirect:
        target = r.headers.get("Location", "")
    elif r.history:
        target = r.url or ""
    else:
        return
    if not target:  # pragma: no cover
        return
    parts = urlsplit(urljoin(url, target))
    if parts.netloc in _URL_NETLOCS and parts.path in {"", "/"} and not parts.query:
        raise RuntimeError(f"URL {url} redirects to homepage ({target})")


class BotChallengeError(RuntimeError):
    """The host served a bot-protection interstitial instead of the requested page."""


def _check_not_bot_challenge(r: requests.Response, html: str, *, url: str) -> None:
    """Raise `BotChallengeError` if `r` is the host's "One moment, please..." interstitial."""
    m = re.search(r"<title[^>]*>\s*One moment, please\.\.\.\s*</title>", html, flags=re.IGNORECASE)
    if m:
        raise BotChallengeError(
            f"URL {url} returned a bot-protection challenge page. "
            f"Response: {_summarize_html_response(r, html)}"
        )


def _summarize_html_response(
    r: requests.Response,
    html: str,
    *,
    snippet_len: int = 200,
) -> str:
    """Build a concise single-line diagnostic summary of an HTML response."""
    parts = [f"status={r.status_code}"]
    if r.history:
        parts.append(f"final_url={r.url!r}")
        parts.append(f"redirects={len(r.history)}")
    if content_type := r.headers.get("Content-Type"):
        parts.append(f"content_type={content_type!r}")
    parts.append(f"len={len(html)}")
    if m_title := re.search(r"<title[^>]*>(.*?)</title>", html, flags=re.IGNORECASE | re.DOTALL):
        title = " ".join(unescape(m_title.group(1)).split())
        parts.append(f"title={title!r}")
    head = html[: snippet_len * 4]
    snippet = " ".join(head.split())
    if len(snippet) > snippet_len or len(html) > len(head):
        snippet = snippet[:snippet_len] + "..."
    parts.append(f"snippet={snippet!r}")
    return ", ".join(parts)


_TUNE_TYPE_PATTERN = r"[A-Za-z][A-Za-z &'/-]*"
_TUNE_TYPE_RE = re.compile(rf"^{_TUNE_TYPE_PATTERN}$")

_GROUP_ALPHA_SPLIT_RE = re.compile(
    rf"^(?P<tune_type>{_TUNE_TYPE_PATTERN}?) "
    r"(?P<alpha>[A-Za-z](?:-[A-Za-z])?)"
    r"(?: (?P<number>[0-9]+-[0-9]+))?$"
)

_GROUP_ALPHA_ONLY_RE = re.compile(
    r"^(?P<alpha>[A-Za-z](?:-[A-Za-z])?)(?: (?P<number>[0-9]+-[0-9]+))?$"
)


def _is_valid_alpha_split_group_name(s: str, /) -> bool:
    """Return whether `s` looks like an Eskin type + alpha split group label."""

    return _GROUP_ALPHA_SPLIT_RE.fullmatch(s) is not None


def _is_valid_alpha_only_group_name(s: str, /) -> bool:
    """Return whether `s` looks like an Eskin alpha-only split group label."""

    return _GROUP_ALPHA_ONLY_RE.fullmatch(s) is not None


def _is_valid_tune_type_group_name(s: str, /) -> bool:
    """Return whether `s` looks like a standalone tune type group label."""

    return _TUNE_TYPE_RE.fullmatch(s) is not None


def _normalize_tune_type(s: str, /) -> str:
    """Normalize tune type labels parsed from Eskin group names."""

    if s in {"Highland Schottish", "Highland Scottische"}:
        return "Highland Schottische"

    if s == "Set dance":
        return "Set Dance"

    m = re.fullmatch(r"(.+?) or ([A-Za-z][A-Za-z &'/-]*)", s)
    if m is not None:
        first, second = m.groups()
        return f"{first} or {second.title()}"

    return s


def _normalize_group_name(s: str, /) -> str:
    """Normalize parsed Eskin group labels to expected style."""

    s = s.strip()
    s = s.replace(" · ", " ")
    s = s.replace("–", "-")

    if _is_valid_alpha_split_group_name(s):
        # Upstream alpha/number splits can churn; keep only tune type.
        m = _GROUP_ALPHA_SPLIT_RE.fullmatch(s)
        assert m is not None  # for typing
        return _normalize_tune_type(m.group("tune_type"))

    if _is_valid_alpha_only_group_name(s):
        # Some tunebooks split by alpha range only; collapse to one generic group.
        return "tunes"

    if _is_valid_tune_type_group_name(s):
        return _normalize_tune_type(s)

    return s


@functools.lru_cache(1)
def _get_session() -> requests.Session:
    import requests
    from requests.adapters import HTTPAdapter
    from urllib3.util import Retry

    session = requests.Session()
    session.headers.update({"User-Agent": "pyabc2"})
    retries = Retry(
        total=5,
        backoff_factor=0.5,
        backoff_jitter=0.5,
        allowed_methods={"GET", "HEAD"},
        status_forcelist=[415, 429, 500, 502, 503, 504],
        # Eskin seems to sporadically return 415 (unsupported media type)
        # possibly to indicate a temporary server issue or throttling/anti-bot
    )
    session.mount("https://", HTTPAdapter(max_retries=retries))
    session.mount("http://", HTTPAdapter(max_retries=retries))

    return session


def _check_connection() -> None:
    """Raise if the host can't be reached (or errors, or serves a challenge page)
    using our session.
    """
    url = _TUNEBOOKS_URL
    with _get_session().get(url, timeout=5) as r:
        r.raise_for_status()
        _check_not_homepage_redirect(r, url=url)
        _check_not_bot_challenge(r, r.content.decode("utf-8"), url=url)


def _deflate(s: str, /) -> str:
    """Use deflate (zlib) to compress and base64-encode `s`."""
    import base64
    import zlib

    b = s.encode("utf-8")
    c = zlib.compress(b)
    b64 = base64.b64encode(c).decode("ascii")
    b64_for_url = b64.replace("+", "-").replace("/", "_").rstrip("=")
    return b64_for_url


def _inflate(s: str, /) -> str:
    """Use inflate (zlib) to decompress and base64-decode `s`."""
    import base64
    import zlib

    b64 = s.replace("-", "+").replace("_", "/")
    pad = len(b64) % 4
    if pad == 2:
        b64 += "=="
    elif pad == 3:
        b64 += "="
    else:
        if pad != 0:
            raise ValueError(f"Invalid base64 string length {len(b64)}")
    c = base64.b64decode(b64)
    b = zlib.decompress(c)
    return b.decode("utf-8")


def abctools_url_to_abc(
    url: str,
    *,
    remove_prefs: str | tuple[str, ...] | Literal[False] = (
        r"%%titlefont ",
        r"%%subtitlefont ",
        r"%%infofont ",
        r"%%partsfont ",
        r"%%textfont ",
        r"%%tempofont ",
        r"%irish_rolls_on",
        r"%swing",
        r"%abcjs_",
        r"%%MIDI ",
        r"%add_all_playback_links",
    ),
) -> str:
    """Extract the ABC from an Eskin abctools (``michaeleskin.com/abctools/``) share URL.

    More info: https://michaeleskin.com/tools/generate_share_link.html

    Parameters
    ----------
    remove_prefs
        Remove lines starting with these prefixes.
        Use ``False`` or an empty iterable to keep all lines instead.

    Notes
    -----
    ``def`` takes preference if both ``def`` and ``lzw`` are present in the URL query parameters.

    See Also
    --------
    abc_to_abctools_url
    """

    if not remove_prefs:
        remove_prefs = ()
    elif isinstance(remove_prefs, str):
        remove_prefs = (remove_prefs,)

    res = urlsplit(url)
    if res.netloc not in _URL_NETLOCS:
        logger.debug(f"Unexpected Eskin URL netloc: {res.netloc}")
    if not res.path.startswith("/abctools/"):
        logger.debug(f"Unexpected Eskin URL path: {res.path}")

    query_params = parse_qs(res.query)
    # Note `+` is now replaced with space

    abc_params = ["def", "lzw"]
    todo = abc_params[:]
    while todo:
        param = todo.pop(0)
        try:
            (encoded,) = query_params[param]
        except KeyError:
            continue

        if param == "lzw":
            try:
                abc = LZString.decompressFromEncodedURIComponent(encoded)
            except Exception as e:
                raise RuntimeError("Failed to decompress LZString data") from e
            if abc is None:  # pragma: no cover
                raise RuntimeError("Failed to decompress LZString data")
            break
        elif param == "def":
            try:
                abc = _inflate(encoded)
            except Exception as e:
                raise RuntimeError("Failed to decompress deflate data") from e
            break
        else:  # pragma: no cover
            raise AssertionError(f"Unexpected ABC data parameter: {param!r}")
    else:
        s_params = ", ".join(repr(p) for p in abc_params)
        raise ValueError(f"No known ABC data parameter found in URL (tried {s_params})")

    wanted_lines = [
        line.strip() for line in abc.splitlines() if not line.lstrip().startswith(remove_prefs)
    ]

    return "\n".join(wanted_lines)


def abc_to_abctools_url(abc: str, *, lzw: bool = True) -> str:
    """Create an Eskin abctools (``michaeleskin.com/abctools/``) share URL for `abc`.

    More info: https://michaeleskin.com/tools/generate_share_link.html

    Parameters
    ----------
    abc
        The tune.
    lzw
        Whether to use the original LZString compression method (``True``, default)
        or the newer deflate (zlib) compression method (``False``),
        which gives shorter URLs.

    See Also
    --------
    abctools_url_to_abc
    """

    # Must start with 'X:' (seems value is not required)
    if not abc.lstrip().startswith("X"):
        abc = "X:\n" + abc

    if lzw:
        param = "lzw"
        compressed = LZString.compressToEncodedURIComponent(abc)
    else:
        param = "def"
        compressed = _deflate(abc)

    return f"https://michaeleskin.com/abctools/abctools.html?{param}={compressed}"


class EskinTunebookInfo(NamedTuple):
    key: str
    url: str
    stem: str
    path: Path


def get_tunebook_info(key: str) -> EskinTunebookInfo:
    key = key.lower()
    try:
        url = _TUNEBOOK_KEY_TO_URL[key]
    except KeyError:
        raise ValueError(
            f"Unknown Eskin tunebook key: {key!r}. Valid options: {sorted(_TUNEBOOK_KEY_TO_URL)}."
        ) from None
    stem = Path(urlsplit(url).path).stem

    return EskinTunebookInfo(
        key=key,
        url=url,
        stem=stem,
        path=SAVE_TO / f"{stem}.json.gz",
    )


def _extract_data_from_html_2025(html: str, *, key: str):
    # First find the tune type options by searching for 'tunes = type;'
    types = sorted(set(re.findall(r"tunes = (.*?);", html)))
    if types:
        pass  # pragma: no cover
    elif "const tunes=[" in html:  # no types, just one list of tunes
        types = ["tunes"]
    else:
        raise RuntimeError("Unable to detect tune types")

    # Then the data are in like `const reels=[{...}, ...];`
    all_data = {}
    for type_ in types:
        m = re.search(rf"const {type_}=\[(.*?)\];", html, flags=re.DOTALL)
        if m is None:  # pragma: no cover
            raise RuntimeError(f"Unable to find data for type {type_!r}")
        s_data = "[" + m.group(1) + "]"

        try:
            data = json.loads(s_data)
        except json.JSONDecodeError as e:  # pragma: no cover
            w = 25
            a = max(0, e.pos - w)
            b = min(len(s_data), e.pos + w)
            raise RuntimeError(
                f"Error parsing JSON data for Eskin tunebook {key!r} group {type_!r}. "
                f"Context ({a}:{b}): {s_data[a:b]!r}"
            ) from e

        for d in data:
            d["name"] = d.pop("Name")
            d["abc"] = abctools_url_to_abc(d.pop("URL"))
            if d:  # pragma: no cover
                logger.debug(f"Extra fields in Eskin tune data: {sorted(d)}")

        all_data[type_] = data

    if not any(all_data.values()):
        raise RuntimeError(f"No tunes extracted from 2025-format HTML for Eskin tunebook {key!r}")

    return all_data


def _extract_data_from_html_2026(html: str, *, key: str):
    # The ABCs are in <script> tags, eg:
    # <script type="text/plain" id="sir-john-fenwick-s-the-flower-amang-them-all-abc">
    # Group IDs are `group-1`, `group-2`, etc.
    # with names in <option> tags, eg:
    # <option value="group-1">Air (13)</option>
    # AFAICT, group assignment is only given in the <div class="toc-links">,
    # using the data-group attribute, e.g.:
    # <a href="#tune-farewell-to-whiskey" data-toc-entry="true" data-group="group-1" data-toc-title="Farewell to whiskey"><span>2</span>Farewell to whiskey</a>

    logger.info(f"Extracting data from HTML for Eskin tunebook {key!r}")

    # Find group assignments
    group_assignments = {}
    for m in re.finditer(
        # Note groups that aren't the default active one have the hidden attribute
        # so we don't include the trailing `>` in the regex
        r'<a href="#tune-([^"]+)" data-toc-entry="true" data-group="([^"]+)" data-toc-title="([^"]+)"',
        html,
        flags=re.DOTALL | re.MULTILINE,
    ):
        tune_id, group_id, tune_name = m.groups()
        tune_name = unescape(tune_name)
        logger.debug(f"Found group assignment: {tune_id=}, {group_id=}, {tune_name=}")
        group_assignments[tune_id] = group_id
    if not group_assignments:  # pragma: no cover
        logger.debug("No group assignments found in HTML")

    # Find group names
    group_names = {}
    if len(unique_group_ids := set(group_assignments.values())) == 1:
        logger.info("One group, using name 'tunes'")
        (group_id,) = unique_group_ids
        group_names[group_id] = "tunes"
    else:
        for m in re.finditer(
            r'<option value="([^"]+)">([^<]+)</option>',
            html,
            flags=re.DOTALL,
        ):
            group_id, group_name_raw = m.groups()
            group_name = re.sub(r" *\([0-9]+\)$", "", unescape(group_name_raw))
            group_name = _normalize_group_name(group_name)
            logger.debug(f"Found group name: {group_id=}, {group_name=}")
            group_names[group_id] = group_name
        if not group_names:  # pragma: no cover
            logger.debug("No group names found in HTML")

    # Find tunes
    tunes = []
    for m in re.finditer(
        r'<script type="text/plain" id="([^"]+)-abc">(.+?)</script>',
        html,
        flags=re.DOTALL | re.MULTILINE,
    ):
        tune_id, abc_raw = m.groups()

        abc_lines = []
        for line in abc_raw.splitlines():
            line = line.strip()
            if not line or line.startswith("%"):
                continue
            abc_lines.append(line)

        tunes.append({"id": tune_id, "abc": "\n".join(abc_lines)})

    if not tunes:
        raise RuntimeError("Unable to find any ABC tune script tags in HTML")

    # Group tunes
    all_data = defaultdict(list)
    for tune in tunes:
        group_id = group_assignments.get(tune["id"])
        if group_id is None:  # pragma: no cover
            logger.warning(f"No group assignment found for tune {tune['id']}")
            continue
        group_name = group_names.get(group_id, f"Unknown group {group_id}")
        all_data[group_name].append(tune)

    if not any(all_data.values()):
        raise RuntimeError(
            f"Found {len(tunes)} ABC tune script tag(s) but no matching TOC group assignments"
        )

    return dict(all_data)


def _download_data(key: str):
    """Extract and save the tune data from the tunebook webpage as JSON."""
    import gzip

    session = _get_session()

    tb_info = get_tunebook_info(key)

    r = session.get(tb_info.url, timeout=5)
    r.raise_for_status()
    _check_not_homepage_redirect(r, url=tb_info.url)
    html = r.content.decode("utf-8")
    _check_not_bot_challenge(r, html, url=tb_info.url)

    try:
        data = _extract_data_from_html_2025(html, key=key)
    except RuntimeError as e:
        if str(e) == "Unable to detect tune types":
            # Try the 2026 format
            logger.debug("Tune groups array not detected, trying 2026 format.")
            try:
                data = _extract_data_from_html_2026(html, key=key)
            except RuntimeError as e_2026:
                summary = _summarize_html_response(r, html)
                raise RuntimeError(
                    f"Failed to extract tune data for Eskin tunebook {key!r} from {tb_info.url}: "
                    f"2025 parser failed ({e}); 2026 parser failed ({e_2026}). "
                    f"Response: {summary}"
                ) from e_2026
        else:
            raise

    SAVE_TO.mkdir(exist_ok=True)
    with gzip.open(tb_info.path, "wt") as f:
        json.dump(data, f, indent=2)


def _load_data(key: str):
    """Load the data from the saved JSON."""
    import gzip

    with gzip.open(get_tunebook_info(key).path, "rt") as f:
        return json.load(f)


def load_meta(key: str, *, redownload: bool = False) -> pandas.DataFrame:
    """Load the tunebook data, no parsing.

    Parameters
    ----------
    key
        Tunebook key (ID), e.g. ``'kss'`` for King Street Sessions.

        .. list-table::
           :header-rows: 1
           :widths: 15 85

           * - Key
             - Description
           * - ``carp``
             - CARP Celtic Jam Tunebook
           * - ``cce_dublin_2001``
             - CCE Dublin 2001
           * - ``cce_san_diego``
             - CCE San Diego
           * - ``hardy_{2024,2025,2026}``
             - Paul Hardy's Session Tunebook
           * - ``kss``
             - King Street Sessions Tunebook
           * - ``oflaherty_{2025,2026}``
             - O'Flaherty's Retreat Tunes
           * - ``playford{1,2,3}``
             - Playford vols. 1--3

        See https://michaeleskin.com/tunebooks.html
        for more information.
    redownload
        Re-download the data file.

    See Also
    --------
    :doc:`/examples/sources`
    """
    import pandas as pd

    tb_info = get_tunebook_info(key)

    fp = tb_info.path
    if not fp.is_file() or redownload:
        print("downloading...", end=" ", flush=True)
        _download_data(key)
        print("done")

    data = _load_data(key)

    dfs = []
    for group, tunes in data.items():
        if not tunes:
            continue
        df_ = pd.DataFrame(tunes)
        df_["group"] = group
        dfs.append(df_)
    if not dfs:
        raise RuntimeError(
            f"No tune data found for Eskin tunebook {key!r} in cached file {fp}. "
            "Try calling `load_meta(..., redownload=True)`."
        )
    df = pd.concat(dfs, ignore_index=True)

    return df


def load_url(url: str) -> Tune:
    """Load tune from an Eskin abctools (``michaeleskin.com/abctools/``) share URL.

    Notes
    -----
    The ABC is encoded in the URL, so we don't need to load the page.

    See Also
    --------
    abctools_url_to_abc
    """
    abc = abctools_url_to_abc(url)
    return Tune(abc)


if __name__ == "__main__":  # pragma: no cover
    from . import load_example_abc

    abc = load_example_abc("For the Love of Music")
    url_lzw = abc_to_abctools_url(abc, lzw=True)
    print(url_lzw)
    url_def = abc_to_abctools_url(abc, lzw=False)
    print(url_def)

    kss = load_meta("kss")
    print(kss)
