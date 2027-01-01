import re
import warnings

import pytest

from pyabc2 import Key
from pyabc2.parse import Tune
from pyabc2.sources import (
    bill_black,
    bill_black_tunefolders,
    eskin,
    examples,
    hardy,
    load_example,
    load_example_abc,
    load_file,
    load_url,
    norbeck,
    the_session,
)

NORBECK_IRISH_COUNT = 2813

ESKIN_COMPRESSED_ABC_DATA = {
    # For the Love of Music with `X:`
    # Compressed/encoded tune data only (no other query params)
    "lzw": "BoLgUAKiBiD2BOACCALApogMrAbhg8gGaICyArgM4CWAxmAEogUA2VADogFZUDmYAwiExUAXon4BDePFjNmYEiACcAegAcYTCACM6sAGkQAcTBGAogBFEFs0cQBBIwCFEAHwdG7zgCaI0333dzKxs7Rxo3RCc0DCd7F3MzRBBXMB5-PxVCFR4EpxUaFUDEdN80HgAjRAkAJmJ3Uszs3Id8wuL-F28nMKdAtIy0LJy8gqLIxvKq2olIipimnIxankjOxG7e+zdUoA",
    "def": "eJyFjbEKwkAQRPv9iv2DQyvd7jbGK0wQJIVtktucJ4FIghZyH-8aCWJlM_BmZ2fOBBXthxGri2AxPASPHZb3KbZwoqmPN7zGABkV8YlZPY5D30NJW7OBglaqB3Lg8h3ucofWMSZVh449ivdK31urxCLIltXNkRIE0ZjpTFCHTWveD7MXGqzX3UKfhF0S4hk9a6WO_OuolRodnROiRvgpsJgSvAAdaUjy",
}


@pytest.mark.parametrize("tune_name", examples)
def test_examples_load(tune_name):
    tune = load_example(tune_name)
    assert type(tune) is Tune


def test_bad_example_raises():
    with pytest.raises(ValueError):
        load_example_abc("asdf")


def test_example_random():
    tune = load_example()
    assert type(tune) is Tune


@pytest.mark.parametrize("separator", ["", "\n", " \t\n\n"])
def test_load_file_tunebook(tmp_path, separator):
    path = tmp_path / "tunes.abc"
    first = "X:1\nT:One\nK:G\nGAB | \n% X: not a tune\ncde |\n"
    second = "X:2\nT:Deuxième\nK:D\nDEF |"
    text = "%abc-2.1\nM:4/4\n\nSome introductory text\n" + first + separator + second
    path.write_bytes(text.replace("\n", "\r\n").encode("utf-8-sig"))

    tunes = load_file(path)
    assert tunes == [Tune(first), Tune(second)]
    assert [t.title for t in tunes] == ["One", "Deuxième"]
    assert [len(t.measures) for t in tunes] == [2, 1]


def test_load_file_unnumbered(tmp_path):
    path = tmp_path / "example.abc"
    abc = load_example_abc("Tell Her I Am")
    path.write_text(abc + "\nText after the tune.\n", encoding="utf-8")
    assert load_file(str(path)) == [Tune(abc)]


def test_load_file_encoding(tmp_path):
    path = tmp_path / "tune.abc"
    path.write_text("X:1\nT:Café\nK:C\nC |", encoding="latin-1")
    assert load_file(path, encoding="latin-1")[0].title == "Café"


@pytest.mark.parametrize("text", ["", "% X:1\n% K:G\n\nM:4/4\n"])
def test_load_file_no_tunes(tmp_path, text):
    path = tmp_path / "empty.abc"
    path.write_text(text, encoding="utf-8")
    assert load_file(path) == []


def test_load_file_parse_error(tmp_path):
    path = tmp_path / "bad.abc"
    path.write_text("X:1\nK:G\nG |\n\nX:2\nK:D\n[DF] |", encoding="utf-8")
    with pytest.raises(ValueError, match="chords"):
        load_file(path)


@pytest.mark.web
@pytest.mark.xdist_group("norbeck")
def test_norbeck_tune_type_file_prefix():
    norbeck._maybe_download()
    all_fps = list(norbeck.SAVE_TO.glob("*.abc"))
    fps_type = {}
    for typ in norbeck._TYPE_PREFIX:
        fps_type[typ] = norbeck._get_paths_type(typ)
        assert len(fps_type[typ]) > 0

    all_fps_type = [p for lst in fps_type.values() for p in lst]
    all_fps_type_set = set(all_fps_type)
    assert len(all_fps_type) == len(all_fps_type_set)
    assert set(all_fps) == all_fps_type_set


@pytest.mark.web
@pytest.mark.xdist_group("norbeck")
def test_norbeck_x_unique():
    # X value should be unique within tune type
    norbeck._maybe_download()
    xs = []
    for typ in norbeck._TYPE_PREFIX:
        for p in norbeck._get_paths_type(typ):
            with open(p) as f:
                for line in f:
                    line = line.strip()
                    if line.startswith("X:"):
                        x = int(line[2:])
                        xs.append((typ, x))

    assert len(set(xs)) == len(xs), "X unique"


@pytest.mark.web
@pytest.mark.xdist_group("norbeck")
def test_norbeck_x_vals():
    # Make sure they match with what file says
    norbeck._maybe_download()
    ntot = 0
    for p in norbeck.SAVE_TO.glob("*.abc"):
        with open(p) as f:
            s = f.read()
            lines = s.splitlines()
            m = re.fullmatch(
                r"This file contains ([0-9]{1,3}) .* \(#([0-9]+)\s*-\s*#([0-9]+)\).", lines[0]
            )
            assert m is not None
            n, a, b = (int(x) for x in m.groups())
            assert n >= 1
            assert b - a + 1 == n
            assert s.count("X:") == n
            xs = re.findall(r"^X:([0-9]+)\s*$", s, flags=re.MULTILINE)
            nums = [int(m) for m in xs]
            assert len(nums) == n
            assert set(range(a, b + 1)) == set(nums)
            ntot += n

    assert ntot == NORBECK_IRISH_COUNT


@pytest.mark.slow
@pytest.mark.web
@pytest.mark.xdist_group("norbeck")
def test_norbeck_load():
    # NOTE: downloads files if not already present

    tunes = norbeck.load()  # all
    jigs = norbeck.load("jigs")  # jigs only
    hps = norbeck.load("hornpipes")

    # One of the expected failures (has chords)
    assert "Pride of Petravore, The" not in {t.title for t in tunes}
    assert "Pride of Petravore, The" not in {t.title for t in hps}

    n_exp_fail = sum(len(lst) for d in norbeck._EXPECTED_FAILURES.values() for lst in d.values())
    assert len(tunes) == NORBECK_IRISH_COUNT - n_exp_fail

    assert 0 < len(jigs) < len(tunes)
    assert all(t in tunes for t in jigs)
    assert set(jigs) < set(tunes)

    assert type(jigs[0]) is Tune

    assert len(set(jigs)) == len(jigs)

    # Some diacritic tests
    assert jigs[512].title == "Buachaillín Buí, An"
    assert jigs[539].title == "30-årsjiggen"
    assert jigs[486].header["composer"] == "Annlaug Børsheim, Norway"

    with pytest.raises(ValueError):
        norbeck.load("asdf")


@pytest.mark.web
@pytest.mark.xdist_group("the_session")
@pytest.mark.parametrize(
    "url,title,key,type",
    [
        ("https://thesession.org/tunes/182", "The Silver Spear", "D", "reel"),
        ("https://thesession.org/tunes/182#setting22284", "The Silver Spear", "C", "reel"),
    ],
)
def test_the_session_load_url(url, title, key, type):
    tune = the_session.load_url(url)
    assert tune.title == title
    assert tune.key == Key(key)
    assert tune.type == type
    if "#" in url:  # Currently always gets set to a specific setting
        assert tune.url == url
    if "#" not in url:  # First setting
        assert tune.header["reference number"] == "1"


@pytest.mark.xdist_group("the_session")
def test_the_session_url_check():
    with pytest.raises(AssertionError):
        the_session.load_url("https://www.google.com")


@pytest.mark.web
@pytest.mark.xdist_group("the_session")
def test_the_session_load_archive_threaded():
    # NOTE: downloads file if not already present
    with pytest.warns(UserWarning, match=r"The Session tune\(s\) failed to load"):
        tunes1 = the_session.load(n=200)
    with pytest.warns(UserWarning, match=r"The Session tune\(s\) failed to load"):
        tunes2 = the_session.load(n=200, num_workers=2)
    assert tunes1 == tunes2


@pytest.mark.xdist_group("the_session")
def test_the_session_download_invalid():
    with pytest.raises(ValueError):
        _ = the_session.download("asdf")


@pytest.mark.slow
@pytest.mark.web
@pytest.mark.xdist_group("the_session")
@pytest.mark.parametrize(
    "which", ["aliases", "events", "recordings", "sessions", "sets", "tune_popularity", "tunes"]
)
def test_the_session_load_meta(which):
    import numpy as np
    import pandas as pd
    from pandas.testing import assert_frame_equal

    df1 = the_session.load_meta(which)
    df1_csv = the_session.load_meta(which, format="csv")
    df2 = the_session.load_meta(which, downcast_ints=True)
    df3 = the_session.load_meta(which, convert_dtypes=True)

    try:
        assert df1.equals(df1_csv)
    except AssertionError:
        unequal = ~(df1 == df1_csv)
        df1_ = df1[unequal].dropna(axis="index", how="all").dropna(axis="columns", how="all")
        df1_csv_ = (
            df1_csv[unequal].dropna(axis="index", how="all").dropna(axis="columns", how="all")
        )
        cmp = pd.concat([df1_, df1_csv_.rename(columns=lambda c: f"{c}_csv")], axis="columns")
        warnings.warn(f"CSV and JSON for {which} have differences:\n{cmp}")

    assert_frame_equal(df1, df2, check_dtype=False)
    assert not (df2.dtypes == df1.dtypes).all()
    assert not (df3.dtypes == df1.dtypes).all()
    if "latitude" in df1:
        for df in [df1, df1_csv, df2]:
            assert df.latitude.dtype == np.float64
            assert df.longitude.dtype == np.float64
        # in df3, `pd.Float64Dtype()`


@pytest.mark.xdist_group("the_session")
def test_the_session_load_meta_invalid():
    with pytest.raises(ValueError):
        _ = the_session.load_meta("asdf")

    with pytest.raises(ValueError):
        _ = the_session.load_meta("sessions", format="asdf")


@pytest.mark.xdist_group("the_session")
def test_the_session_load_meta_doc_consistency():
    s_options = ", ".join(repr(x) for x in sorted(the_session._META_ALLOWED))
    expected_line = f"which : {{{s_options}}}"
    assert the_session.load_meta.__doc__ is not None
    assert expected_line in the_session.load_meta.__doc__


def test_int_downcast():
    import numpy as np
    import pandas as pd

    for x, expected_dtype, expected_dtype_ext in [
        # short short (8)
        ([int(1e2)], np.uint8, pd.UInt8Dtype()),
        ([int(1e2), -1], np.int8, pd.Int8Dtype()),
        # short (16)
        ([int(1e4)], np.uint16, pd.UInt16Dtype()),
        ([int(1e4), -1], np.int16, pd.Int16Dtype()),
        # long (32)
        ([int(1e9)], np.uint32, pd.UInt32Dtype()),
        ([int(1e9), -1], np.int32, pd.Int32Dtype()),
        # long long (64)
        ([int(1e18)], np.uint64, pd.UInt64Dtype()),
        ([int(1e18), -1], np.int64, pd.Int64Dtype()),
    ]:
        s = pd.Series(x)
        assert s.dtype == np.int64

        s2 = s.astype(the_session._choose_int_type(s))
        assert s2.dtype == expected_dtype

        s3 = s.astype(the_session._choose_int_type(s, ext=True))
        assert s3.dtype == expected_dtype_ext


@pytest.mark.web
@pytest.mark.xdist_group("the_session")
@pytest.mark.parametrize("netloc", sorted(the_session._URL_NETLOCS))
def test_load_url_the_session(netloc):
    tune = load_url(f"https://{netloc}/tunes/10000")
    assert tune.title == "Brian Quinn's"


@pytest.mark.web
@pytest.mark.xdist_group("norbeck")
@pytest.mark.parametrize("netloc", sorted(norbeck._URL_NETLOCS))
def test_load_url_norbeck(netloc):
    import requests

    url = f"https://{netloc}/abc/display.asp?rhythm=slip+jig&ref=106"
    try:
        tune = load_url(url)
    except requests.exceptions.ReadTimeout as e:
        warnings.warn(f"reading Norbeck URL {url} timed out. ({e})")
    else:
        assert tune.title == "For The Love Of Music"


@pytest.mark.xdist_group("eskin")
@pytest.mark.parametrize("netloc", sorted(eskin._URL_NETLOCS))
@pytest.mark.parametrize("param", list(ESKIN_COMPRESSED_ABC_DATA))
def test_load_url_eskin(netloc, param):
    data = ESKIN_COMPRESSED_ABC_DATA[param]
    url = f"https://{netloc}/abctools/abctools.html?{param}={data}"
    tune = load_url(url)
    assert tune.title == "For The Love Of Music"
    assert str(tune.key) == "Gmaj"
    assert len(tune.measures) == 16
    assert len(tune.measures[0]) == len(tune.measures[-1]) == 9
    assert tune.abc + "\n" == "X:\n" + examples["for the love of music"]


def test_load_url_invalid_domain():
    with pytest.raises(NotImplementedError):
        _ = load_url("https://www.google.com")


@pytest.mark.web
@pytest.mark.xdist_group("eskin")
@pytest.mark.xfail(reason="now it does 404", strict=False)
def test_eskin_tunebook_bad_url_redirects():
    session = eskin._get_session()

    # Bad URL (2025 -> 3025)
    # Redirects to the home page.
    # Nothing in `r.history`. `allow_redirects=False` has no impact.
    url = "https://michaeleskin.com/cce_sd/cce_san_diego_tunes_10nov3025.html"
    r = session.head(url, timeout=5)
    r.raise_for_status()

    assert r.status_code == 302
    assert r.headers.get("Location", "").rstrip("/") == "https://michaeleskin.com"
    assert r.history == []
    assert r.is_redirect


@pytest.mark.web
@pytest.mark.xdist_group("eskin")
def test_eskin_tunebook_url_current():
    session = eskin._get_session()

    url = eskin._TUNEBOOKS_URL
    r = session.get(url, timeout=5)
    r.raise_for_status()
    eskin._check_not_homepage_redirect(r, url=url)
    html = r.content.decode("utf-8")
    eskin._check_not_bot_challenge(r, html, url=url)

    old_keys = {
        "cce_san_diego_jan2025",
        "hardy_2024",
        "hardy_2025",
    }
    for key, tb_url in eskin._TUNEBOOK_KEY_TO_URL.items():
        m = re.search(rf'href=["\']({tb_url})["\']', html)
        if key in old_keys:
            assert m is None
        else:
            if m is None:
                summary = eskin._summarize_html_response(r, html)
                raise ValueError(
                    f"Could not find link for tunebook {key!r} ({tb_url}) in tunebooks page. "
                    f"Response: {summary}"
                )


@pytest.mark.web
@pytest.mark.xdist_group("eskin")
@pytest.mark.parametrize("key", eskin._TUNEBOOK_KEY_TO_URL)
def test_eskin_tunebook_data_load(key):
    df = eskin.load_meta(key)

    assert len(df) >= 20

    tune_group_keys = {
        # Old KSS
        "airs_songs",
        "hornpipes",
        "jigs",
        "long_dances",
        "marches",
        "misc_tunes",
        "ocarolan",
        "polkas",
        "reels",
        "scotchreels",
        "slides",
        "slipjigs",
        "strathspeys",
        "waltzes",
        # New KSS
        "Air",
        "Barndance",
        "Bourree",
        "Fling",
        "Highland Schottische",
        "Hornpipe",
        "Jig",
        "Jig or March",
        "Long Dance",
        "March",
        "Mazurka",
        "Other",
        "Pipe Reel",
        "Polka",
        "Polka or March",
        "Polka or Reel",
        "Quadrille",
        "Reel",
        "Schottische",
        "Set Dance",
        "Single Jig",
        "Slide",
        "Slip Jig",
        "Slow Air",
        "Song",
        "Strathspey",
        "Waltz",
    }

    unique_groups = set(df.group.unique())
    if key in {"kss"}:
        assert unique_groups <= tune_group_keys
    else:
        assert unique_groups == {"tunes"}


@pytest.mark.xdist_group("eskin")
def test_eskin_abc_url_parsing():
    # From https://michaeleskin.com/cce_sd/cce_san_diego_tunes_10nov2025.html
    url = "https://michaeleskin.com/abctools/abctools.html?lzw=BoLgjAUApFAuCWsA2BTAZgewHawAQAUBDJQhLDXMADmigGcBXAIwWXWzyJLIrAGZa8LJkw4CxUkN4CYAB0IAnWHVGcJPSjLgoAtrIyrx3KZtqwUAD1iGuk8qYAqIBwAsUuAIJMmKAJ64IABlwAHoaAFkQABYQqIgARRAAJliAXgBOAAYIACUQHJQUJGg6AHchAHNcTIA6SABpEABxaEImAGMAKzoAfToMBiwAE0M0UiYMX1pwgEkAERncWQUMCoVCHWrp+cWmQjo6ZdWtmFmF3HaXDAUho6rs053cPYOANwwkXAA2OMfzy+uQ3enx+rSGQx6xCQPVkJF8e3aAGsekghIi6BAAEQeHSYzx8XAAIU8SVwTQAorgAD6eDxNDy4TFNPGE8HEmnY3G0jzEunkgBi1MZzLJTXpRLZ1KxOLxHlJPJJZMpNI8dIZTJZko5MsVCr5go5IrF4tZQyqVKp0q5KAqttwhFJeyFGtwFTaVUIFRQQ2dOptdodrsIzuZTDdaFd7iGpMtnLx-o9FTDIcxnuTnu9vutto9pLdKbDhAjXqG7IAukA&format=noten&ssp=10&name=The_Abbey&play=1"

    # default: explicit prefixes
    abc = eskin.abctools_url_to_abc(url)

    # any %
    abc_rm_any_pct = eskin.abctools_url_to_abc(url, remove_prefs="%")

    # no remove
    abc_no_rm = eskin.abctools_url_to_abc(url, remove_prefs=False)

    assert abc == abc_rm_any_pct
    assert sum(line.startswith("%") for line in abc_no_rm.splitlines()) > 0
    assert sum(line.startswith(r"%%") for line in abc_no_rm.splitlines()) > 0


@pytest.mark.xdist_group("eskin")
def test_eskin_abc_url_missing_param():
    url = "https://michaeleskin.com/abctools/abctools.html?"
    with pytest.raises(
        ValueError,
        match=r"No known ABC data parameter found in URL \(tried 'def', 'lzw'\)",
    ):
        _ = eskin.abctools_url_to_abc(url)


@pytest.mark.xdist_group("eskin")
def test_eskin_abc_url_bad_param():
    url = "https://michaeleskin.com/abctools/abctools.html?lzw=hi"
    with pytest.raises(RuntimeError, match="Failed to decompress LZString data"):
        _ = eskin.abctools_url_to_abc(url)


@pytest.mark.xdist_group("eskin")
def test_eskin_abc_url_bad_param_def():
    url = "https://michaeleskin.com/abctools/abctools.html?def=hi"
    with pytest.raises(RuntimeError, match="Failed to decompress deflate data"):
        _ = eskin.abctools_url_to_abc(url)


@pytest.mark.xdist_group("eskin")
def test_eskin_abc_url_bad(caplog):
    url = "https://michaeleski.com/deftools/abctools.html?lzw=BoLgjAUApFAuCWsA2BTAZgewHawAQAUBDJQhLDXMADmigGcBXAIwWXWzyJLIrAGZa8LJkw4CxUkN4CYAB0IAnWHVGcJPSjLgoAtrIyrx3KZtqwUAD1iGuk8qYAqIBwAsUuAIJMmKAJ64IABlwAHoaAFkQABYQqIgARRAAJliAXgBOAAYIACUQHJQUJGg6AHchAHNcTIA6SABpEABxaEImAGMAKzoAfToMBiwAE0M0UiYMX1pwgEkAERncWQUMCoVCHWrp+cWmQjo6ZdWtmFmF3HaXDAUho6rs053cPYOANwwkXAA2OMfzy+uQ3enx+rSGQx6xCQPVkJF8e3aAGsekghIi6BAAEQeHSYzx8XAAIU8SVwTQAorgAD6eDxNDy4TFNPGE8HEmnY3G0jzEunkgBi1MZzLJTXpRLZ1KxOLxHlJPJJZMpNI8dIZTJZko5MsVCr5go5IrF4tZQyqVKp0q5KAqttwhFJeyFGtwFTaVUIFRQQ2dOptdodrsIzuZTDdaFd7iGpMtnLx-o9FTDIcxnuTnu9vutto9pLdKbDhAjXqG7IAukA&format=noten&ssp=10&name=The_Abbey&play=1"
    with caplog.at_level("DEBUG"):
        _ = eskin.abctools_url_to_abc(url)

    assert caplog.messages == [
        "Unexpected Eskin URL netloc: michaeleski.com",
        "Unexpected Eskin URL path: /deftools/abctools.html",
    ]


@pytest.mark.web
@pytest.mark.xdist_group("eskin")
@pytest.mark.parametrize("use_lzw", [True, False])
def test_eskin_abc_url_creation(use_lzw):
    session = eskin._get_session()

    abc = load_example_abc("For the Love of Music")

    url = eskin.abc_to_abctools_url(abc, lzw=use_lzw)
    r = session.head(url, timeout=5)
    r.raise_for_status()
    eskin._check_not_homepage_redirect(r, url=url)


@pytest.mark.xdist_group("eskin")
def test_eskin_invalid_tunebook_key():
    with pytest.raises(ValueError, match="Unknown Eskin tunebook key: 'asdf'"):
        _ = eskin.get_tunebook_info("asdf")


@pytest.mark.xdist_group("eskin")
def test_eskin_inflate_invalid_length():
    s = "eJyFjbEKwkAQRPv9iv2DQyvd7jbGK0wQJIVtktucJ4FIghZyH-abcdefg"
    with pytest.raises(
        ValueError,
        match=f"Invalid base64 string length {len(s)}",
    ):
        _ = eskin._inflate(s)


@pytest.mark.xdist_group("eskin")
def test_eskin_inflate_pad_3():
    s = "abc"
    assert eskin._inflate(eskin._deflate(s)) == s


@pytest.mark.xdist_group("eskin")
def test_eskin_normalize_group_name():
    assert eskin._normalize_group_name("Reel M · 1–50") == "Reel"
    assert eskin._normalize_group_name("Reel A-E") == "Reel"
    assert eskin._normalize_group_name("Highland Schottish") == "Highland Schottische"
    assert eskin._normalize_group_name("Highland Scottische") == "Highland Schottische"
    assert eskin._normalize_group_name("Set dance") == "Set Dance"
    assert eskin._normalize_group_name("Jig or march") == "Jig or March"
    assert eskin._normalize_group_name("Polka or march") == "Polka or March"


@pytest.mark.parametrize(
    "s",
    [
        "Reel M 51-56",
        "Reel C",
        "Jig C-E",
        "Reel L",
        "Reel T-Y",
        "Hornpipe O-W",
        "Reel S",
        "Reel G-I",
        "Reel J-K",
        "Reel M 1-50",
        "Jig I-L",
        "Reel N-P",
        "Reel D-F",
        "Reel A-B",
        "Jig A-B",
        "Jig M-R",
        "Jig F-H",
        "Jig S-Y",
        "Reel R",
        "Hornpipe A-N",
    ],
)
def test_eskin_alpha_split_group_validator(s):
    assert eskin._is_valid_alpha_split_group_name(s)


@pytest.mark.parametrize(
    "s, expected",
    [
        ("Reel M 51-56", "Reel"),
        ("Jig C-E", "Jig"),
        ("Hornpipe O-W", "Hornpipe"),
    ],
)
def test_eskin_alpha_split_group_normalization(s, expected):
    assert eskin._normalize_group_name(s) == expected


@pytest.mark.parametrize(
    "s",
    [
        "T-V",
        "A",
        "D-E",
        "J-L",
        "S 51-80",
        "C",
        "N-P",
        "W",
        "M 51-54",
        "F-G",
        "M 1-50",
        "B 1-50",
        "S 1-50",
        "B 51-51",
        "R",
        "H-I",
    ],
)
def test_eskin_alpha_only_group_validator(s):
    assert eskin._is_valid_alpha_only_group_name(s)


@pytest.mark.parametrize(
    "s",
    [
        "T-V",
        "S 51-80",
        "M 1-50",
    ],
)
def test_eskin_alpha_only_group_normalization(s):
    assert eskin._normalize_group_name(s) == "tunes"


def _make_fake_response(
    *,
    url: str,
    status_code: int = 200,
    content: bytes = b"",
    headers: dict[str, str] | None = None,
    history: list | None = None,
    json: object = None,
):
    import io
    import json as _json

    import requests

    r = requests.Response()
    r.status_code = status_code
    r.url = url
    r.request = requests.Request("GET", url).prepare()
    r.raw = io.BytesIO(content if json is None else _json.dumps(json).encode("utf-8"))
    if headers:
        r.headers.update(headers)
    r.history = history or []
    return r


def _patch_session(monkeypatch, module, get):
    from types import SimpleNamespace

    monkeypatch.setattr(module, "_get_session", lambda: SimpleNamespace(get=get))


@pytest.mark.xdist_group("eskin")
def test_eskin_extract_2025_empty_tunes():
    with pytest.raises(RuntimeError, match="No tunes extracted"):
        eskin._extract_data_from_html_2025("const tunes=[];", key="playford1")


@pytest.mark.xdist_group("eskin")
@pytest.mark.parametrize(
    "html, match",
    [
        ("<html><body>hello</body></html>", "Unable to find any ABC tune script tags"),
        (
            '<script type="text/plain" id="foo-abc">X:1\nT:Foo\nK:D\nD4</script>',
            r"Found 1 ABC tune script tag.*no matching TOC group assignments",
        ),
    ],
)
def test_eskin_extract_2026_errors(html, match):
    with pytest.raises(RuntimeError, match=match):
        eskin._extract_data_from_html_2026(html, key="kss")


@pytest.mark.xdist_group("eskin")
def test_eskin_extract_2026_single_group():
    html = (
        '<a href="#tune-foo" data-toc-entry="true" data-group="group-1" data-toc-title="Foo">'
        '</a><script type="text/plain" id="foo-abc">X:1\n% comment\nT:Foo\nK:D\nD4</script>'
    )
    data = eskin._extract_data_from_html_2026(html, key="kss")
    assert data == {"tunes": [{"id": "foo", "abc": "X:1\nT:Foo\nK:D\nD4"}]}


@pytest.mark.xdist_group("eskin")
def test_eskin_check_not_homepage_redirect():
    tb_url = eskin._TUNEBOOK_KEY_TO_URL["playford1"]

    for r in [
        _make_fake_response(
            url=tb_url, status_code=302, headers={"Location": "https://michaeleskin.com"}
        ),
        _make_fake_response(url=tb_url, status_code=302, headers={"Location": "/"}),
        _make_fake_response(
            url="https://michaeleskin.com/",
            status_code=200,
            history=[_make_fake_response(url=tb_url, status_code=302)],
        ),
    ]:
        with pytest.raises(RuntimeError, match="redirects to homepage"):
            eskin._check_not_homepage_redirect(r, url=tb_url)

    eskin._check_not_homepage_redirect(
        _make_fake_response(
            url="https://michaeleskin.com/other.html",
            status_code=200,
            history=[_make_fake_response(url=tb_url, status_code=302)],
        ),
        url=tb_url,
    )
    eskin._check_not_homepage_redirect(_make_fake_response(url=tb_url, status_code=200), url=tb_url)


@pytest.mark.xdist_group("eskin")
def test_eskin_summarize_html_response():
    req_url = "https://michaeleskin.com/tunebooks.html"
    r_plain = _make_fake_response(url=req_url, status_code=200)

    summary_empty = eskin._summarize_html_response(r_plain, "")
    assert "status=200" in summary_empty
    assert "len=0" in summary_empty
    assert "snippet=''" in summary_empty

    html_title = "<html>\n  <head><title>One   moment, &amp;\n please...</title></head></html>"
    assert "title='One moment, & please...'" in eskin._summarize_html_response(r_plain, html_title)

    long_html = "<div>" + ("a " * 300) + "</div>"
    assert "...'" in eskin._summarize_html_response(r_plain, long_html, snippet_len=50)

    final_url = "https://michaeleskin.com/other.html"
    r_redir = _make_fake_response(
        url=final_url,
        status_code=200,
        headers={"Content-Type": "text/html"},
        history=[_make_fake_response(url=req_url, status_code=302)],
    )
    summary_redir = eskin._summarize_html_response(r_redir, "<html></html>")
    assert "status=200" in summary_redir
    assert f"final_url={final_url!r}" in summary_redir
    assert "redirects=1" in summary_redir
    assert "content_type='text/html'" in summary_redir


@pytest.mark.xdist_group("eskin")
def test_eskin_download_data_unrecognized_html(monkeypatch, tmp_path):
    tb_info = eskin.get_tunebook_info("playford1")
    html = "<html><head><title>Something else</title></head><body>Checking...</body></html>"
    monkeypatch.setattr(eskin, "SAVE_TO", tmp_path)
    _patch_session(
        monkeypatch,
        eskin,
        lambda url, timeout=5: _make_fake_response(
            url=url, content=html.encode("utf-8"), headers={"Content-Type": "text/html"}
        ),
    )

    with pytest.raises(RuntimeError) as exc_info:
        eskin.load_meta("playford1")

    msg = str(exc_info.value)
    assert "'playford1'" in msg
    assert tb_info.url in msg
    assert "2025 parser failed" in msg
    assert "2026 parser failed" in msg
    assert "status=200" in msg
    assert "title='Something else'" in msg
    assert "snippet=" in msg
    assert not (tmp_path / f"{tb_info.stem}.json.gz").exists()


@pytest.mark.xdist_group("eskin")
def test_eskin_download_data_bot_challenge(monkeypatch, tmp_path):
    html = "<html><head><title>One moment, please...</title></head><body>Checking...</body></html>"
    monkeypatch.setattr(eskin, "SAVE_TO", tmp_path)
    _patch_session(
        monkeypatch,
        eskin,
        lambda url, timeout=5: _make_fake_response(url=url, content=html.encode("utf-8")),
    )

    with pytest.raises(eskin.BotChallengeError, match="bot-protection challenge") as exc_info:
        eskin.load_meta("playford1")
    assert "title='One moment, please...'" in str(exc_info.value)
    assert not list(tmp_path.iterdir())


@pytest.mark.xdist_group("eskin")
def test_eskin_download_data_homepage_redirect(monkeypatch, tmp_path):
    tb_info = eskin.get_tunebook_info("playford1")
    monkeypatch.setattr(eskin, "SAVE_TO", tmp_path)
    _patch_session(
        monkeypatch,
        eskin,
        lambda url, timeout=5: _make_fake_response(
            url="https://michaeleskin.com/",
            history=[_make_fake_response(url=url, status_code=302)],
        ),
    )

    with pytest.raises(RuntimeError, match="redirects to homepage"):
        eskin.load_meta("playford1")

    assert not (tmp_path / f"{tb_info.stem}.json.gz").exists()


@pytest.mark.xdist_group("eskin")
@pytest.mark.parametrize("payload", [{}, {"tunes": []}])
def test_eskin_load_meta_empty_cached_file(monkeypatch, tmp_path, payload):
    import gzip
    import json

    tb_info = eskin.get_tunebook_info("playford1")
    cache_path = tmp_path / f"{tb_info.stem}.json.gz"
    with gzip.open(cache_path, "wt") as f:
        json.dump(payload, f)

    monkeypatch.setattr(eskin, "SAVE_TO", tmp_path)

    with pytest.raises(
        RuntimeError,
        match=r"No tune data found for Eskin tunebook 'playford1'.*redownload=True",
    ):
        eskin.load_meta("playford1")


@pytest.mark.web
@pytest.mark.xdist_group("bill_black")
def test_bill_black_https():
    session = bill_black._get_session()

    url = "http://www.capeirish.com/ittl/tunefolders/"
    url_https = url.replace("http://", "https://")

    r = session.head(url, timeout=5)
    r.raise_for_status()
    assert "Strict-Transport-Security" not in r.headers

    r = session.head(url_https, timeout=5)
    r.raise_for_status()
    assert "Strict-Transport-Security" in r.headers


@pytest.mark.xfail(reason="Bill Black tunefolders are currently in flux", strict=False)
@pytest.mark.web
@pytest.mark.xdist_group("bill_black")
@pytest.mark.parametrize("key", list(bill_black_tunefolders._KEY_TO_COLLECTION))
def test_bill_black_tunefolders(key):
    lst = bill_black_tunefolders.load_meta(key, redownload=True)
    assert len(lst) > 0


@pytest.mark.xdist_group("bill_black")
def test_bill_black_tunefolders_invalid_key():
    with pytest.raises(ValueError, match="Unknown collection key: 'asdf'"):
        _ = bill_black_tunefolders.get_collection("asdf")


@pytest.mark.web
@pytest.mark.xdist_group("bill_black")
def test_bill_black_text_fns():
    session = bill_black._get_session()

    url = "http://www.capeirish.com/ittl/alltunes/"
    r = session.get(url, timeout=5)
    r.raise_for_status()

    subdirs_web = sorted(
        re.findall(r'href=["\']([a-zA-Z0-9\-]+/)["\']', r.text),
        key=lambda s: s.lower(),
    )

    assert [f"{p.parent.name}/" for p in bill_black.TXT_RELATIVE_PATHS] == subdirs_web


@pytest.mark.web
@pytest.mark.xdist_group("bill_black")
def test_bill_black_load():
    lst = bill_black.load_meta()
    assert len(lst) > 0
    assert lst[0].startswith("X:")


@pytest.mark.web
@pytest.mark.xdist_group("the_session")
def test_the_session_get_tune_collections():
    df = the_session.get_tune_collections(1)  # Cooley's
    assert not df.empty


@pytest.mark.web
@pytest.mark.xdist_group("the_session")
def test_the_session_get_member_set():
    tunes = the_session.get_member_set(65013, 106212)
    assert len(tunes) == 3
    d = tunes[0]
    assert d["name"] == "Garech's Wedding"
    assert d["tune_id"] == 2620
    assert d["setting_id"] == 31341


@pytest.mark.web
@pytest.mark.xdist_group("the_session")
def test_the_session_get_member_sets():
    sets = the_session.get_member_sets(65013)
    assert len(sets) >= 1
    d = sets[0][0]
    assert d["name"] == "Garech's Wedding"
    assert d["tune_id"] == 2620
    assert d["setting_id"] == 31341


@pytest.mark.web
@pytest.mark.xdist_group("the_session")
def test_the_session_get_member_sets_multipage():
    sets = the_session.get_member_sets(1, pages=3, size=2, max_threads=2, orderby="oldest")
    assert len(sets) == 6
    assert len(sets[0]) == 3
    d = sets[0][0]
    assert d["name"] == "The Tarbolton"
    assert d["tune_id"] == 560


@pytest.mark.xdist_group("the_session")
def test_the_session_consume_validation():
    f = the_session.get_member_sets

    with pytest.raises(ValueError, match="`size`"):
        _ = f(1, size=1000)

    with pytest.raises(ValueError, match="`pages`"):
        _ = f(1, pages=0)

    with pytest.raises(ValueError, match="`max_threads`"):
        _ = f(1, max_threads=0)


@pytest.mark.web
@pytest.mark.xdist_group("the_session")
def test_the_session_consume_auto_leading_slash():
    (d,) = the_session._consume("tunes/22878")
    assert d["name"] == "Jack Farrell's"


@pytest.mark.xdist_group("the_session")
def test_the_session_session_config():
    from requests.adapters import HTTPAdapter

    s1 = the_session._build_session()
    s2 = the_session._build_session()
    assert s1 is not s2
    assert s1.headers["User-Agent"] == "pyabc2"
    for scheme in ("https://", "http://"):
        adapter = s1.get_adapter(scheme)
        assert isinstance(adapter, HTTPAdapter)
        retries = adapter.max_retries
        assert retries.total == 5
        assert retries.connect == 0
        assert retries.status_forcelist == [429, 500, 502, 503, 504]
        assert retries.allowed_methods == {"GET", "HEAD"}

    cached = the_session._get_session()
    assert cached is the_session._get_session()
    assert cached.headers["User-Agent"] == "pyabc2"


@pytest.mark.xdist_group("the_session")
def test_the_session_load_url_mocked(monkeypatch):
    calls = []
    payload = {
        "id": 182,
        "name": "The Silver Spear",
        "type": "reel",
        "settings": [
            {"id": 1, "key": "Dmaj", "abc": "FA|ABA!G2F"},
            {"id": 22284, "key": "Cmaj", "abc": "EG|GAG!F2E"},
        ],
    }

    def fake_get(url, timeout=5):
        calls.append(url)
        return _make_fake_response(url=url, json=payload)

    _patch_session(monkeypatch, the_session, fake_get)

    t1 = the_session.load_url("http://thesession.org/tunes/182")
    assert calls == ["https://thesession.org/tunes/182?format=json"]
    assert t1.title == "The Silver Spear"
    assert t1.key == Key("D")
    assert t1.type == "reel"
    assert t1.url == "https://thesession.org/tunes/182#setting1"
    assert t1.header["reference number"] == "1"

    t2 = the_session.load_url("https://thesession.org/tunes/182#setting22284")
    assert t2.key == Key("C")
    assert t2.url == "https://thesession.org/tunes/182#setting22284"
    assert t2.header["reference number"] == "2"


@pytest.mark.xdist_group("the_session")
def test_the_session_consume_mocked(monkeypatch):
    class FakeSession:
        def __init__(self):
            self.calls = []
            self.closed = False

        def get(self, url, timeout=5, params=None):
            self.calls.append((url, dict(params or {})))
            page = params["page"]
            return _make_fake_response(url=url, json={"pages": 1, "page": page})

        def close(self):
            self.closed = True

    shared = FakeSession()
    workers = []

    def build_worker():
        ws = FakeSession()
        workers.append(ws)
        return ws

    monkeypatch.setattr(the_session, "_get_session", lambda: shared)
    monkeypatch.setattr(the_session, "_build_session", build_worker)

    # Single-page auto leading slash
    (p1,) = the_session._consume("tunes/1")
    assert p1 == {"pages": 1, "page": 1}
    assert shared.calls == [
        ("https://thesession.org/tunes/1", {"format": "json", "perpage": 50, "page": 1})
    ]
    assert workers == []

    # Multi-page single-threaded reuses shared session
    shared.calls.clear()
    res_seq = the_session._consume(
        "/members/1/sets", pages=3, size=2, max_threads=1, orderby="oldest"
    )
    assert [r["page"] for r in res_seq] == [1, 2, 3]
    assert len(shared.calls) == 3
    assert workers == []
    assert not shared.closed

    # Multi-page threaded uses per-thread worker sessions and closes them all
    shared.calls.clear()
    res_par = the_session._consume(
        "/members/1/sets", pages=3, size=2, max_threads=2, orderby="oldest"
    )
    assert [r["page"] for r in res_par] == [1, 2, 3]
    assert len(shared.calls) == 1
    assert shared.calls[0][1]["page"] == 1
    assert len(workers) >= 1
    assert sum(len(ws.calls) for ws in workers) == 2
    assert all(ws.closed for ws in workers)
    assert not shared.closed


@pytest.mark.xdist_group("the_session")
def test_the_session_api_helpers_mocked(monkeypatch):
    setting = {
        "name": "Garech's Wedding",
        "url": "https://thesession.org/tunes/2620",
        "id": 31341,
        "type": "reel",
        "key": "Dmaj",
    }
    responses = {
        "https://thesession.org/tunes/1/collections": {
            "pages": 1,
            "collections": [
                {
                    "id": 10,
                    "name": "Coll",
                    "url": "https://thesession.org/tunes/collections/10",
                    "identifier": "10",
                }
            ],
        },
        "https://thesession.org/members/1/sets/2": {"pages": 1, "settings": [setting]},
        "https://thesession.org/members/1/sets": {"pages": 1, "sets": [{"settings": [setting]}]},
    }

    def fake_get(url, timeout=5, params=None):
        return _make_fake_response(url=url, json=responses[url])

    _patch_session(monkeypatch, the_session, fake_get)

    df = the_session.get_tune_collections(1)
    assert list(df.columns) == [
        "collection_id",
        "collection_name",
        "collection_page",
        "collection_tune_id",
    ]
    assert df["collection_id"].tolist() == [10]

    expected = [
        {
            "name": "Garech's Wedding",
            "tune_id": 2620,
            "setting_id": 31341,
            "type": "reel",
            "key": "Dmaj",
        }
    ]
    assert the_session.get_member_set(1, 2) == expected
    assert the_session.get_member_sets(1) == [expected]


def test_transient_web_error_reason():
    import doctest

    import requests
    from requests import exceptions as rexc
    from urllib3.connectionpool import HTTPConnectionPool
    from urllib3.exceptions import ReadTimeoutError

    import conftest

    def req(url):
        return requests.Request("GET", url).prepare()

    session_req = req("https://thesession.org/tunes/1")
    conn_err = rexc.ConnectionError("dropped", request=session_req)
    dtest = doctest.DocTest([], {}, "test", None, 0, None)
    example = doctest.Example(">>> 1\n", "1\n")

    transient = [
        conn_err,
        rexc.Timeout("timed out", request=session_req),
        rexc.RetryError("retries", request=req("https://michaeleskin.com/tunebooks.html")),
        rexc.ConnectionError("dropped", request=req("https://www.michaeleskin.com/")),
        doctest.UnexpectedException(dtest, example, (type(conn_err), conn_err, None)),
        eskin.BotChallengeError("challenge"),
        # read timeout mid-body: no `request` attached, host only on the pool
        rexc.ConnectionError(ReadTimeoutError(HTTPConnectionPool("michaeleskin.com"), "/x", "t")),
    ]
    not_transient = [
        rexc.HTTPError(response=_make_fake_response(url=session_req.url, status_code=404)),
        rexc.SSLError("bad cert", request=session_req),
        rexc.ConnectionError("dropped", request=req("https://github.com/adactio/TheSession-data")),
        rexc.ConnectionError(ReadTimeoutError(HTTPConnectionPool("github.com"), "/x", "t")),
        RuntimeError("boom"),
        doctest.DocTestFailure(dtest, example, "2\n"),
        doctest.UnexpectedException(dtest, example, (RuntimeError, RuntimeError("boom"), None)),
    ]
    for exc in transient:
        assert conftest._transient_web_error_reason(exc) is not None, exc
    for exc in not_transient:
        assert conftest._transient_web_error_reason(exc) is None, exc


@pytest.mark.web
@pytest.mark.xdist_group("hardy")
@pytest.mark.parametrize("key", list(hardy._TUNEBOOK_KEY_TO_URL))
def test_hardy_load_meta(key):
    abcs = hardy.load_meta(key)
    assert isinstance(abcs, list)
    assert len(abcs) > 0
    for abc in abcs:
        assert abc.startswith("X:")
        assert any(line.startswith("T:") for line in abc.splitlines())
        assert "\n\n" not in abc, "no empty lines within a tune block"


@pytest.mark.web
@pytest.mark.xdist_group("hardy")
def test_hardy_load_meta_remove_prefs():
    # Default: no % lines
    key = "session"
    abcs = hardy.load_meta(key)
    abcs_single_pref_as_str = hardy.load_meta(key, remove_prefs="%")
    assert abcs == abcs_single_pref_as_str
    assert not any(line.lstrip().startswith("%") for abc in abcs for line in abc.splitlines())

    # With remove_prefs=False: % lines preserved
    abcs_raw = hardy.load_meta(key, remove_prefs=False)
    assert sum(line.lstrip().startswith("%") for abc in abcs_raw for line in abc.splitlines()) > 1


@pytest.mark.xdist_group("hardy")
def test_hardy_bad_key():
    with pytest.raises(ValueError, match="Unknown Hardy tunebook key"):
        _ = hardy.load_meta("asdf")


@pytest.mark.xdist_group("hardy")
def test_hardy_download_bad_key():
    with pytest.raises(ValueError, match="Unknown Hardy tunebook key"):
        _ = hardy.download("asdf")


@pytest.mark.web
@pytest.mark.xdist_group("hardy")
def test_hardy_annex_is_latest():
    """Confirm the hardcoded 'annex' URL points to the current (non-superseded) annex file."""
    import requests

    r = requests.get("https://pghardy.net/tunebooks/", timeout=10)
    r.raise_for_status()
    html = r.text

    # The current annex abc link should appear outside the 'superceded' path
    annex_url = hardy._TUNEBOOK_KEY_TO_URL["annex"]
    annex_fn = annex_url.split("/")[-1]  # e.g. 'pgh_annex_tunebook.abc'

    # Find all abc links on the page
    abc_links = re.findall(r'href="([^"]*\.abc)"', html)

    # The non-superseded link matching our filename should exist
    non_superseded = [lnk for lnk in abc_links if annex_fn in lnk and "superceded" not in lnk]
    assert non_superseded, (
        f"No non-superseded link found for {annex_fn!r} on the tunebooks page. "
        f"The 'annex' key URL may need updating. Found links: {abc_links}"
    )


def test_check_connections(monkeypatch, capsys):
    from pyabc2 import sources
    from pyabc2.sources import bill_black, eskin, hardy, norbeck, the_session

    def boom():
        raise ConnectionError("unreachable")

    monkeypatch.setattr(the_session, "_check_connection", boom)
    for mod in (bill_black, eskin, hardy, norbeck):
        monkeypatch.setattr(mod, "_check_connection", lambda: None)
    assert sources._check_connections(verbose=True) == {
        "the_session": "ConnectionError: unreachable"
    }
    out = capsys.readouterr().out
    assert "the_session: ConnectionError: unreachable" in out
    assert "eskin: ok" in out


@pytest.mark.parametrize("module", [bill_black, eskin, the_session])
def test_check_connection_uses_session(monkeypatch, module):
    urls = []

    def fake_get(url, timeout=5, **kwargs):
        urls.append(url)
        html = b"<html><title>ok</title></html>"
        return _make_fake_response(url=url, content=html)

    _patch_session(monkeypatch, module, fake_get)
    module._check_connection()
    assert len(urls) == 1


def test_check_connection_eskin_challenge(monkeypatch):
    html = b"<html><head><title>One moment, please...</title></head></html>"
    _patch_session(
        monkeypatch, eskin, lambda url, timeout=5: _make_fake_response(url=url, content=html)
    )
    with pytest.raises(eskin.BotChallengeError):
        eskin._check_connection()


@pytest.mark.parametrize("module", [hardy, norbeck])
def test_check_connection_plain_requests(monkeypatch, module):
    import requests

    urls = []

    def fake_get(url, timeout=5, **kwargs):
        urls.append(url)
        return _make_fake_response(url=url, status_code=500 if len(urls) > 1 else 200)

    monkeypatch.setattr(requests, "get", fake_get)
    module._check_connection()
    assert urls == [module._BASE_URL]

    with pytest.raises(requests.exceptions.HTTPError):
        module._check_connection()


@pytest.mark.parametrize(
    "marker, runxfail, xfails",
    [("web", False, True), (None, False, False), ("web", True, False)],
)
def test_conftest_xfail_hook(marker, runxfail, xfails):
    from types import SimpleNamespace

    import conftest

    item = SimpleNamespace(
        get_closest_marker=lambda name: marker if name == marker else None,
        config=SimpleNamespace(option=SimpleNamespace(runxfail=runxfail)),
    )
    exc = eskin.BotChallengeError("challenge")

    hook = conftest.pytest_runtest_call(item)
    next(hook)
    with pytest.raises(pytest.xfail.Exception if xfails else eskin.BotChallengeError):
        hook.throw(exc)
