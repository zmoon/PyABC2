"""
Test high-level Tune, HeaderInfo, and INFO_FIELDS integration.
"""

from fractions import Fraction

import pytest

from pyabc2 import HeaderInfo, Key, Tune
from pyabc2.parse import INFO_FIELDS, ABCParseError, FormatConfig, Measure, Meter

# Norbeck version
# http://www.norbeck.nu/abc/display.asp?rhythm=jig&ref=12
abc_have_a_drink = """
X:12
T:Have a Drink with Me
R:jig
D:Patrick Street 1.
Z:id:hn-jig-12
M:6/8
K:G
BAG E2D|EGD EGA|BAB GED|EAA ABc|BAG E2D|EGD EGA|BAB GED|EGG G3:|
|:GBd e2d|dgd B2A|GBd edB|cea ~a3|bag age|ged ege|dBG ABc|BGG G3:|
""".strip()


def test_simple_tune_and_lazy_parsing() -> None:
    t = Tune(abc_have_a_drink)

    # Header metadata is available immediately without parsing the music body.
    assert t.is_parsed is False
    assert t.reference_number == 12
    assert t.title == "Have a Drink with Me"
    assert t.key == Key("G")
    assert t.type == "jig"
    assert t.meter == Meter(6, 8)
    assert t.meter.duration == Fraction(6, 8)
    assert str(t.meter) == "6/8"
    assert t.unit_duration == Fraction(1, 8)

    # Accessing measures triggers lazy body parsing once and returns written measures.
    written = t.measures
    assert t.is_parsed is True
    assert len(written) == 16
    assert all(isinstance(m, Measure) for m in written)

    # play() unfolds repeats into 32 played measures.
    played = t.play()
    assert len(played) == 32
    assert t.validate() == []
    assert t.lint() == []


def test_info_fields() -> None:
    assert INFO_FIELDS["T"].name == "tune title"


def test_repeats_no_endings() -> None:
    abc = """
    T:?
    L:1
    M:4/4
    R:reel
    K:G
    G | A :|
    |: B | C :|
    """
    t = Tune(abc)

    assert len(t.measures) == 4
    assert len(t.play()) == 8
    assert " ".join(n.class_name for n in t.iter_notes()) == "G A G A B C B C"


def test_repeats_with_endings() -> None:
    abc = """
    T:?
    L:1
    M:4/4
    R:reel
    K:G
    G |1 A | A :|2 a | a ||
    |: B |1 C :|2 c ||
    """
    t = Tune(abc)

    # Honors header `L:1`, so pass `unit_duration=Fraction(1)` to `to_abc()`.
    assert (
        " ".join(n.to_abc(unit_duration=Fraction(1)) for n in t.iter_notes())
        == "G A A G a a B C B c"
    )


def test_header_info_mapping_and_multiple_fields() -> None:
    abc = """
    T: hi
    T: hii
    N: note1
    +: continued
    N:note2
    """.strip()

    t = Tune(abc)

    assert isinstance(t.header, HeaderInfo)
    assert t.titles == ["hi", "hii"]
    assert t.header["tune title"] == "hi"
    assert t.header["T"] == "hi"
    assert t.header["T:"] == "hi"
    assert t.header.get_all("T") == ("hi", "hii")
    assert t.header["notes"] == "note1 continued"
    assert t.header.get_all("notes") == ("note1 continued", "note2")
    assert "T" in t.header and "tune title" in t.header and "K" not in t.header
    assert dict(t.header) == {"tune title": "hi", "notes": "note1 continued"}
    # Header-only tune parses cleanly to an empty body
    assert t.measures == []


def test_tune_chords_three_endings_strict_and_helpers(capsys: pytest.CaptureFixture[str]) -> None:
    abc = (
        "X:1\n"
        "T:Rich Tune\n"
        "M:4/4\n"
        "L:1/8\n"
        "K:G clef=treble\n"
        "|: [Dd]2 ^c2 c2 =c2 |1 G8 :|2 A8 :|3 B8 ||\n"
    )
    t = Tune(abc)
    assert t.key == Key("G")
    assert len(t.measures) == 4
    assert len(t.play()) == 6
    notes = list(t.iter_notes())
    # Default chord_strategy="top" picks `d` from `[Dd]`, and bar-scoped `^c` applies to the next `c`
    assert [n.name for n in notes[:4]] == ["D5", "C#5", "C#5", "C=5"]

    # print_measures supports written (default) and played modes
    t.print_measures(2)
    out = capsys.readouterr().out
    assert "[D2d2]" in out and "1:" in out and "2:" in out

    # format() delegates to format_tune
    assert "T: Rich Tune" in t.format(FormatConfig())

    # strict=True raises ABCParseError on broken body syntax (only when parsed!)
    bad = Tune("T:Bad\nK:G\nG2 @@@ A2 |\n", strict=True)
    assert bad.is_parsed is False
    with pytest.raises(ABCParseError):
        bad.parse()

    # Re-parsing with strict=False succeeds and updates cached AST
    doc_tol = bad.parse(strict=False)
    assert bad.is_parsed is True and doc_tol is bad.doc
    assert any(d.code == "unparsed-syntax" for d in bad.validate())


def test_tune_tolerant_malformed_headers_and_rest_printing(
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Malformed header M:/L:/K: must not crash lazy .measures / .play() / .validate() in strict=False
    for abc in (
        "T:Bad Meter\nM:free\nK:G\nG2 A2 |\n",
        "T:Bad Unit\nL:bad\nK:G\nG2 A2 |\n",
        "T:Bad Key\nK:Zzz\nG2 A2 |\n",
    ):
        t = Tune(abc, strict=False)
        assert len(t.measures) == 1
        assert len(t.play()) == 1
        assert isinstance(t.validate(), list)

    # Compound meter (`6/8`) tuplet default preserved when extracting measures via Tune
    t_comp = Tune("T:Comp\nM:6/8\nL:1/8\nK:G\n(5ABCDE c3 |\n")
    assert t_comp.measures[0].duration == Fraction(6, 8)
    assert t_comp.validate() == []

    # HeaderInfo keeps Mapping length invariant even if malformed header has both `W:` and `w:`
    t_w = Tune("T:X\nW:words1\nw:words2\nK:G\nG2 |\n")
    assert len(t_w.header) == len(dict(t_w.header)) == 4
    assert t_w.header["words"] == "words1" and t_w.header["w"] == "words2"

    # print_measures preserves rest durations (`z2`, `Z4`)
    t_rest = Tune("T:R\nM:4/4\nL:1/8\nK:C\nG2 z2 Z4 |\n")
    t_rest.print_measures()
    assert "G2 z2 Z4" in capsys.readouterr().out

    # reference_number defaults to 1 when X: is absent, empty, or invalid (strict=False)
    assert Tune("T:No X\nK:G\nG2 |\n").reference_number == 1
    assert Tune("X:0\nT:Zero X\nK:G\nG2 |\n", strict=True).reference_number == 0
    assert Tune("X:\nT:Empty X\nK:G\nG2 |\n").reference_number == 1
    assert Tune("X:-1\nT:Neg X\nK:G\nG2 |\n").reference_number == 1
    assert Tune("X:abc\nT:Bad X\nK:G\nG2 |\n", strict=False).reference_number == 1
    for bad_x in ("X:\n", "X:-1\n", "X:abc\n"):
        with pytest.raises(ValueError):
            Tune(f"{bad_x}T:Bad X\nK:G\nG2 |\n", strict=True)


def test_tune_edge_cases_and_header_info() -> None:
    # Body-only and empty ABC strings
    t_body = Tune("G2 A2 | B2 c2 |\n")
    assert len(t_body.header) == 0
    assert t_body.key == Key("C")
    assert len(t_body.measures) == 2

    t_empty = Tune("")
    assert t_empty.measures == []
    assert t_empty.parse(strict=False) is t_empty.parse(strict=False)  # cache hit

    # Header-only without `K:` followed by body lines
    t_nok = Tune("T:No K\nG2 A2 |\n")
    assert t_nok.title == "No K"
    assert len(t_nok.measures) == 1

    # strict=True raises on invalid K:, M:, L:
    for bad_hdr in ("K:NotAKey\nG |\n", "M:free\nK:G\nG |\n", "L:bad\nK:G\nG |\n"):
        with pytest.raises(ValueError):
            Tune(bad_hdr, strict=True)

    # HeaderInfo methods, Tune dunders, and invalid print_measures format
    t1 = Tune("X:1\nT:A\nK:G\nG |\n")
    t2 = Tune("X:1\nT:A\nK:G\nG |\n")
    assert 123 not in t1.header
    assert t1.header.get_all("Z") == ()
    assert t1.header.as_dict()["key"] == "G"
    assert "HeaderInfo(" in repr(t1.header)
    assert repr(t1) == "Tune(title='A', key=Gmaj, type='?')"
    assert t1 == t2 and hash(t1) == hash(t2)
    assert (t1 == "not a tune") is False
    with pytest.raises(ValueError, match="invalid note format"):
        t1.print_measures(note_format="SPN")
